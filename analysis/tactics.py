"""Tactics from my own games: missed shots, allowed shots and quiet "no tactic" control positions.

Usage:
    python -m analysis.tactics            # (re)build the puzzle table from cached engine evals
    python -m analysis.tactics --report   # print the weakness report

Works purely from the cached multi-PV engine evals (analysis/engine.py), so it's fast. A position is a
tactic for the side to move when:
  * the engine's best line wins >= MIN_GAIN points of material (settled, after the opponent's reply)
    within MAX_LINE_PLIES plies, or mates within that window;
  * the best move is clearly best: the 2nd line is UNIQUE_GAP win-% worse (or the best line mates);
  * the result at least roughly holds the balance (win% >= MIN_RESULT).
Material is measured against the position *before the opponent's last move* too, so simply recapturing
after a trade never counts as a tactic.

The solution line is the engine's main line, cut at the solver's move that banks the gain. When I solve
and play a different move, the app checks it with the engine (server/tactics_api.py), so lines don't
need to be unique after the first move.
"""
from __future__ import annotations

import argparse
import json
from collections import defaultdict
from datetime import date, timedelta

import chess

from analysis import motifs
from analysis.common import DB_PATH, connect, win_pct

MIN_GAIN = 2
MAX_LINE_PLIES = 9          # up to 5 solver moves
LOOKAHEAD = 4               # extra PV plies the gain must survive
MAX_QUIET_MOVES = 1         # solver moves that aren't captures, checks or promotions
UNIQUE_GAP = 10.0
MIN_RESULT = 45.0
FOUND_LOSS = 5.0            # within this of best = I found it
MISSED_LOSS = 10.0          # at least this = I missed it
ALLOWED_LOSS = 10.0         # my previous move must have cost this much for "allowed"
QUIET_MIN_PLY = 16
QUIET_BAND = (25.0, 75.0)
QUIET_MAX_GAP = 8.0
SESSION_MIN_SECONDS = 15 * 60   # a training session counts toward the plan's weekly target at 15 minutes ...
SESSION_MIN_PUZZLES = 10        # ... or ten puzzles

VALUE = {chess.PAWN: 1, chess.KNIGHT: 3, chess.BISHOP: 3, chess.ROOK: 5, chess.QUEEN: 9}
PIECE_NAME = {chess.PAWN: "pawn", chess.KNIGHT: "knight", chess.BISHOP: "bishop", chess.ROOK: "rook",
              chess.QUEEN: "queen", chess.KING: "king"}


def diff(b: chess.Board, color: chess.Color) -> int:
    return sum((len(b.pieces(pt, color)) - len(b.pieces(pt, not color))) * v for pt, v in VALUE.items())


def phase_of(b: chess.Board, ply: int) -> str:
    npm = sum(len(b.pieces(pt, c)) * VALUE[pt] for pt in (chess.KNIGHT, chess.BISHOP, chess.ROOK, chess.QUEEN)
              for c in (chess.WHITE, chess.BLACK))
    if npm <= 16:
        return "endgame"
    return "opening" if ply <= 20 else "middlegame"


def _win(line: dict, solver: chess.Color) -> float:
    w = win_pct(line.get("cp"), line.get("mate"))
    return w if solver == chess.WHITE else 100 - w


def solution(board: chess.Board, pv: list[str], baseline: int) -> tuple[list[str], int, int | None] | None:
    """(line, gain, mate_in) if the PV is a short tactic for the side to move, else None."""
    solver = board.turn
    b = board.copy()
    moves: list[chess.Move] = []
    for u in pv[:MAX_LINE_PLIES + LOOKAHEAD]:
        mv = chess.Move.from_uci(u)
        if mv not in b.legal_moves:
            break
        b.push(mv)
        moves.append(mv)
        if b.is_checkmate():
            if b.turn != solver and len(moves) <= MAX_LINE_PLIES:
                return [m.uci() for m in moves], 0, (len(moves) + 1) // 2
            return None
    # settled gain after each solver move (after the reply, if the PV has one)
    b = board.copy()
    settled: list[tuple[int, int]] = []
    for i, mv in enumerate(moves):
        b.push(mv)
        if b.turn == solver:                        # opponent just replied
            settled.append((i - 1, diff(b, solver) - baseline))
        elif i == len(moves) - 1:
            settled.append((i, diff(b, solver) - baseline))
    for k, (s, g) in enumerate(settled):
        if s > MAX_LINE_PLIES - 1:
            break
        if g >= MIN_GAIN and all(g2 >= MIN_GAIN for _, g2 in settled[k:]):
            line = moves[:s + 1]
            if _quiet_solver_moves(board, line) > MAX_QUIET_MOVES:
                return None          # a slow squeeze, not a tactic
            return [m.uci() for m in line], min(g2 for _, g2 in settled[k:]), None
    return None


def _quiet_solver_moves(board: chess.Board, line: list[chess.Move]) -> int:
    b, n = board.copy(), 0
    for i, mv in enumerate(line):
        if i % 2 == 0 and not (b.is_capture(mv) or b.gives_check(mv) or mv.promotion):
            n += 1
        b.push(mv)
    return n


def _max_gain(board: chess.Board, pv: list[str], baseline: int, plies: int = 8) -> int:
    b, best = board.copy(), -99
    for u in pv[:plies]:
        mv = chess.Move.from_uci(u)
        if mv not in b.legal_moves:
            break
        b.push(mv)
        if b.is_checkmate():
            return 99
        if b.turn == board.turn:
            best = max(best, diff(b, board.turn) - baseline)
    return best


def _load_evals(con) -> dict[str, dict]:
    return {r["epd"]: {"cp": r["cp"], "mate": r["mate"], "best": r["best_uci"],
                       "lines": json.loads(r["multipv"]) if r["multipv"] else []}
            for r in con.execute("SELECT epd, cp, mate, best_uci, multipv FROM evals")}


def _game_rows(con):
    games = {r["id"]: dict(r) for r in con.execute("SELECT id, base_seconds, increment, my_color FROM games")}
    cur, rows = None, []
    for r in con.execute("SELECT game_id, ply, san, uci, fen_before, epd_before, epd_after, is_mine, clock_after "
                         "FROM moves ORDER BY game_id, ply"):
        if r["game_id"] != cur:
            if rows:
                yield games[cur], rows
            cur, rows = r["game_id"], []
        rows.append(dict(r))
    if rows:
        yield games[cur], rows


def _tactic(board: chess.Board, ev: dict, prev_board: chess.Board | None):
    lines = ev["lines"]
    if not lines or board.legal_moves.count() < 2:
        return None
    solver = board.turn
    baseline = diff(board, solver)
    if prev_board is not None:
        baseline = max(baseline, diff(prev_board, solver))
    w_best = _win(lines[0], solver)
    w_second = _win(lines[1], solver) if len(lines) > 1 else None
    sol = solution(board, lines[0]["pv"], baseline)
    if not sol:
        return None
    line, gain, mate_in = sol
    unique = w_second is None or w_best - w_second >= UNIQUE_GAP   # also for mates: not already won without it
    if not unique or w_best < MIN_RESULT:
        return None
    return {"line": line, "gain": gain, "mate_in": mate_in, "w_best": w_best, "w_second": w_second,
            "baseline": baseline}


def generate(con) -> dict:
    ev = _load_evals(con)
    out: list[dict] = []
    for g, mv in _game_rows(con):
        base = g["base_seconds"] or 0
        clocks = {True: float(base), False: float(base)}
        for idx, m in enumerate(mv):
            mine = bool(m["is_mine"])
            clock_before = clocks[mine] if base else None
            if m["clock_after"] is not None:
                clocks[mine] = m["clock_after"]
            e, e_after = ev.get(m["epd_before"]), ev.get(m["epd_after"])
            if not e or not e_after:
                continue
            board = chess.Board(m["fen_before"])
            if board.is_check() and board.legal_moves.count() < 3:
                continue
            prev = mv[idx - 1] if idx else None
            prev_board = chess.Board(prev["fen_before"]) if prev else None
            solver = board.turn
            w_played = _win(e_after, solver) if e_after["cp"] is not None or e_after["mate"] is not None else None
            after = board.copy()
            after.push_uci(m["uci"])
            if after.is_checkmate():
                w_played = 100.0
            if w_played is None:
                continue
            row = {"id": f"{g['id']}-{m['ply']}", "game_id": g["id"], "ply": m["ply"], "fen": m["fen_before"],
                   "solver": "white" if solver == chess.WHITE else "black", "played_uci": m["uci"],
                   "prev_uci": prev["uci"] if prev else None, "phase": phase_of(board, m["ply"]),
                   "clock": clock_before if mine else None,
                   "time_trouble": int(bool(mine and clock_before is not None and base and
                                            clock_before < max(30.0, 0.1 * base))),
                   "w_played": w_played, "false_alarm": 0}
            t = _tactic(board, e, prev_board)
            if t:
                played_best = m["uci"] == t["line"][0]
                loss = 0.0 if played_best else max(0.0, t["w_best"] - w_played)
                if mine:
                    if played_best or loss < FOUND_LOSS:
                        found = 1
                    elif loss >= MISSED_LOSS:
                        found = 0
                    else:
                        continue
                    source = "mine"
                else:
                    # the opponent's chance only counts as "allowed" if my previous move was a real mistake
                    if not prev or not prev["is_mine"]:
                        continue
                    pe = ev.get(prev["epd_before"])
                    if not pe or not pe["lines"]:
                        continue
                    me = not solver
                    my_loss = _win(pe["lines"][0], me) - _win({"cp": e["cp"], "mate": e["mate"]}, me)
                    if my_loss < ALLOWED_LOSS:
                        continue
                    source, found = "opponent", int(played_best or loss < FOUND_LOSS)
                first = chess.Move.from_uci(t["line"][0])
                row.update(source=source, found=found, line=t["line"], gain=t["gain"], mate_in=t["mate_in"],
                           win_best=t["w_best"], win_second=t["w_second"],
                           piece=PIECE_NAME[board.piece_type_at(first.from_square)],
                           motifs=motifs.tag(m["fen_before"], t["line"]))
                out.append(row)
                continue
            # quiet control positions: I was to move, nothing tactical, several reasonable moves
            # (both sides, so "opponent to move" never gives away that a position is tactical)
            if m["ply"] < QUIET_MIN_PLY or board.is_check() or len(e["lines"]) < 2:
                continue
            if prev_board is not None and prev_board.is_capture(chess.Move.from_uci(prev["uci"])):
                continue           # just recapture: not an "is there a tactic?" moment
            w_best, w_second = _win(e["lines"][0], solver), _win(e["lines"][1], solver)
            if not (QUIET_BAND[0] <= w_best <= QUIET_BAND[1]) or w_best - w_second > QUIET_MAX_GAP:
                continue
            baseline = diff(board, solver)
            if prev_board is not None:
                baseline = max(baseline, diff(prev_board, solver))
            if _max_gain(board, e["lines"][0]["pv"], baseline) >= 1:
                continue
            forcing = [x for x in board.legal_moves if board.is_capture(x) or board.gives_check(x)]
            if not forcing:
                continue
            played = chess.Move.from_uci(m["uci"])
            loss = w_best - w_played
            row.update(source="quiet", found=int(loss < QUIET_MAX_GAP), line=None, gain=0, mate_in=None,
                       win_best=w_best, win_second=w_second, piece=None, motifs=[],
                       false_alarm=int(mine and (board.is_capture(played) or board.gives_check(played))
                                       and loss >= QUIET_MAX_GAP))
            out.append(row)

    seen: set[tuple] = set()
    for r in out:              # the same shot missed on consecutive moves: train it once
        key = (r["game_id"], r["source"], r["line"][0] if r["line"] else None)
        r["dup"] = int(r["source"] != "quiet" and key in seen)
        seen.add(key)
    ids = {r["id"] for r in out}
    con.executemany(
        """INSERT INTO puzzles (id, game_id, ply, source, found, fen, solver, line, played_uci, prev_uci, motifs, piece,
                                phase, gain, mate_in, win_best, win_second, win_played, clock, time_trouble, false_alarm, dup)
           VALUES (:id, :game_id, :ply, :source, :found, :fen, :solver, :line, :played_uci, :prev_uci, :motifs, :piece,
                   :phase, :gain, :mate_in, :win_best, :win_second, :w_played, :clock, :time_trouble, :false_alarm, :dup)
           ON CONFLICT(id) DO UPDATE SET source=excluded.source, found=excluded.found, fen=excluded.fen,
               solver=excluded.solver, line=excluded.line, played_uci=excluded.played_uci, prev_uci=excluded.prev_uci,
               motifs=excluded.motifs, piece=excluded.piece, phase=excluded.phase, gain=excluded.gain,
               mate_in=excluded.mate_in, win_best=excluded.win_best, win_second=excluded.win_second,
               win_played=excluded.win_played, clock=excluded.clock, time_trouble=excluded.time_trouble,
               false_alarm=excluded.false_alarm, dup=excluded.dup""",
        [{**r, "line": json.dumps(r["line"]) if r["line"] else None, "motifs": json.dumps(r["motifs"]),
          "win_second": r["win_second"]} for r in out])
    stale = [r[0] for r in con.execute("SELECT id FROM puzzles") if r[0] not in ids]
    for table, col in (("puzzles", "id"), ("puzzle_attempts", "puzzle_id"), ("puzzle_review", "puzzle_id")):
        # positions that no longer qualify (stricter rules, re-analysed) go, with their history
        con.executemany(f"DELETE FROM {table} WHERE {col}=?", [(s,) for s in stale])
    con.commit()
    counts = defaultdict(int)
    for r in out:
        counts[f"{r['source']}{'' if r['source'] == 'quiet' else ('-found' if r['found'] else '-missed')}"] += 1
    return dict(counts)


# ---------------------------------------------------------------------------------------- weakness report
def _rate(rows: list[dict]) -> dict:
    n = len(rows)
    missed = sum(1 for r in rows if not r["found"])
    return {"n": n, "missed": missed, "rate": round(100 * missed / n, 1) if n else None}


def report(con, where: str = "1=1", params: tuple = ()) -> dict:
    """How often I miss the tactics I get, broken down the way the plan asks (motif, phase, piece, clock, speed)."""
    rows = [dict(r) for r in con.execute(
        f"""SELECT p.*, g.speed FROM puzzles p JOIN games g ON g.id = p.game_id
            WHERE p.source IN ('mine', 'opponent') AND {where}""", params)]
    for r in rows:
        r["motifs"] = json.loads(r["motifs"] or "[]")
    mine = [r for r in rows if r["source"] == "mine"]
    opp = [r for r in rows if r["source"] == "opponent"]

    def group(key_fn, src):
        acc = defaultdict(list)
        for r in src:
            for k in key_fn(r):
                acc[k].append(r)
        return acc

    motif_groups = group(lambda r: [m for m in r["motifs"] if not m.startswith("mateIn") and m != "quietMove"] or ["other"], mine)
    by_motif = sorted(({"key": k, "label": motifs.label(k) if k != "other" else "Material win (no pattern)", **_rate(v)}
                       for k, v in motif_groups.items()), key=lambda x: (-x["missed"], -x["n"]))
    bucket = lambda fn: [{"key": k, **_rate(v)} for k, v in sorted(group(lambda r: [fn(r)], mine).items())]
    quiet = [dict(r) for r in con.execute(
        f"""SELECT p.found, p.false_alarm FROM puzzles p JOIN games g ON g.id=p.game_id
            WHERE p.source='quiet' AND p.solver = g.my_color AND {where}""",
        params)]
    return {
        "mine": _rate(mine),
        "allowed": {"n": len(opp), "punished": sum(1 for r in opp if r["found"])},
        "by_motif": by_motif,
        "by_phase": bucket(lambda r: r["phase"]),
        "by_piece": bucket(lambda r: r["piece"] or "?"),
        "by_clock": bucket(lambda r: "time trouble" if r["time_trouble"] else "normal"),
        "by_speed": bucket(lambda r: r["speed"]),
        "by_kind": bucket(lambda r: "mate" if r["mate_in"] else "material"),
        "false_alarms": {"n": len(quiet), "count": sum(1 for r in quiet if r["false_alarm"])},
    }


def credit(seconds: float, attempted: int) -> int:
    """The slow session a day's slow work earns (0 or 1): it adds up across the day's sittings, and 15 minutes or ten
    puzzles of it is the day's session. A day counts once, however long it runs (decided 2026-12-01: the weekly
    target is days of slow tactics, so one long day can't fill the week). `seconds` includes the day's Lichess
    puzzle time and book tactics; `attempted` counts the app's slow puzzles and the ones from books."""
    return int(seconds >= SESSION_MIN_SECONDS or attempted >= SESSION_MIN_PUZZLES)


def day_totals(con, day: str | None = None, slow: bool = True) -> dict:
    """One local day's tactics, either the slow sessions (which count for the plan) or everything else (puzzle
    practice: due reviews, missed and allowed shots, motifs, a game's tactics), added up across sittings.
    The slow side also carries the day's Lichess puzzles (`lichess`), whose time counts toward the credit, and the
    tactics I logged from books (`book`), whose time and puzzles both do."""
    from analysis import books, lichess_puzzles
    r = con.execute(
        f"""SELECT COUNT(*), COALESCE(SUM(seconds), 0), COALESCE(SUM(attempted), 0), COALESCE(SUM(solved), 0)
            FROM puzzle_sessions WHERE attempted > 0 AND mode {'=' if slow else '!='} 'slow'
              AND date(started_at, 'localtime') = COALESCE(?, date('now', 'localtime'))""", (day,)).fetchone()
    out = {"sittings": r[0], "seconds": r[1], "attempted": r[2], "solved": r[3]}
    if slow:
        li = lichess_puzzles.day_totals(con, day)
        out["lichess"] = li
        d = day or con.execute("SELECT date('now', 'localtime')").fetchone()[0]
        out["book"] = bk = books.tactics_on(con, d)
        out["credit"] = credit(r[1] + li["seconds"] + bk["seconds"], r[2] + bk["puzzles"])
    return out


def recent_days(con, limit: int = 8) -> list[dict]:
    """The last days with any tactics: the slow work (and the sessions it earned, Lichess puzzles and book
    tactics included) beside the puzzle practice."""
    from analysis import books, lichess_puzzles
    days = {r[0] for r in con.execute(
        """SELECT DISTINCT date(started_at, 'localtime') d FROM puzzle_sessions WHERE attempted > 0
           ORDER BY d DESC LIMIT ?""", (limit,))}
    since = (date.today() - timedelta(days=60)).isoformat()
    days |= {r["day"] for r in lichess_puzzles.timed(con, since)} | set(books.tactics_by_day(con, since, "9999"))
    out = []
    for d in sorted(days, reverse=True)[:limit]:
        modes = [r[0] for r in con.execute(
            """SELECT mode FROM puzzle_sessions WHERE attempted > 0 AND mode != 'slow'
                 AND date(started_at, 'localtime') = ? GROUP BY mode ORDER BY SUM(attempted) DESC""", (d,))]
        out.append({"day": d, "slow": day_totals(con, d, True), "practice": {**day_totals(con, d, False), "modes": modes}})
    return out


def week_sessions(con, a: str, b: str) -> int:
    """Slow tactics sessions earned in [a, b] (local dates) toward the plan's weekly target, Lichess puzzle time
    and book tactics included."""
    from analysis import books, lichess_puzzles
    days: dict[str, list[float]] = {}
    for d, secs, n in con.execute(
            """SELECT date(started_at, 'localtime'), SUM(seconds), SUM(attempted) FROM puzzle_sessions WHERE mode = 'slow'
                 AND date(started_at, 'localtime') BETWEEN ? AND ? GROUP BY date(started_at, 'localtime')""", (a, b)):
        days[d] = [secs or 0, n or 0]
    for d, secs in lichess_puzzles.seconds_by_day(con, a, b).items():
        days.setdefault(d, [0, 0])[0] += secs
    for d, bk in books.tactics_by_day(con, a, b).items():
        x = days.setdefault(d, [0, 0])
        x[0] += bk["seconds"]
        x[1] += bk["puzzles"]
    return sum(credit(secs, n) for secs, n in days.values())


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--report", action="store_true")
    args = ap.parse_args()
    con = connect(DB_PATH)
    if not args.report:
        print(generate(con))
    rep = report(con)
    print("my tactics:", rep["mine"], " allowed:", rep["allowed"], " false alarms:", rep["false_alarms"])
    for k in ("by_phase", "by_clock", "by_speed", "by_kind", "by_piece"):
        print(k, [(x["key"], x["n"], x["rate"]) for x in rep[k]])
    for x in rep["by_motif"]:
        print(f"  {x['label']:28} n={x['n']:4} missed={x['missed']:4} rate={x['rate']}")


if __name__ == "__main__":
    main()
