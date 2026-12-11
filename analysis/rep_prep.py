"""How well my repertoire is prepared: which moves in a line are flexible and which are key, and which replies
I face but haven't prepared.

Move orders (per line, `order_states`, no engine needed):
  My next LOOKAHEAD moves in a line may be played in any order, while the opponent's moves of the line stay where
  they are, as long as every move is legal and the position comes back to the line. Every position on such a way
  through the line is a state (keyed by ply and position), with the moves of mine that keep a way back open.
  The drill accepts those moves wherever I am, so any number of reorderings, one after another, are recognised.

Grading (`grade`, with the engine): at each state with a choice, one engine search compares just those moves
(root moves), so the moves are scored against each other in the same search. A move's loss is measured against
the line's move (on the line) or against the best way back (off it):
    fine       loses less than FLEX_CP: accepted
    loose      loses less than SLIP_CP: accepted with a note, not a slip
    slip       loses SLIP_CP or more: a slip, and the drill shows the opponent's punishing reply
    unchecked  the engine hasn't compared these moves yet: accepted, since the order comes back to the line
  Another order for my first two moves (they pick the opening, so in a game it gives the opponent other choices)
  is noted, never silently accepted.

Key moments (per line, engine-checked once and cached in rep_moments):
    flexible  every other order loses less than FLEX_CP
    key       some other order loses SLIP_CP or more, or the line move is the only good move (the engine's second
              choice is ONLY_GAP_CP worse): play this one exactly
  Recaptures are never "only moves": everyone sees those.

Gaps: positions in my lines where the opponent is to move, and their replies (from my games and from club
players on Lichess) that lead out of my lines, ranked by how often they come up when my repertoire is played.
"""
from __future__ import annotations

import json
import threading
import time
from typing import Callable

import chess
import chess.engine

from analysis.coach import _score_for

FLEX_CP = 60          # another order this close to the line's move is fine
SLIP_CP = 150         # one that loses this much is a slip, and makes the line's move a key move
ONLY_GAP_CP = 150     # the line's move is the engine's choice and the next best is this much worse
LOOKAHEAD = 4         # how many of my next moves in a line may be played in any order
OPENING_PLIES = 4     # my first two moves pick the opening: another order there is noted
COMPARE_NODES = 400_000   # engine nodes per move compared
VERSION = 3           # bump to recompute every line's moments

# evaluate(board, multi) -> {"cp": int|None, "mate": int|None, "best": uci|None, "lines": [{"uci", "cp", "mate"}]}
# (White's point of view, as in the evals table). `lines` only needs to be filled when `multi`.
Evaluate = Callable[[chess.Board, bool], dict]
# compare(board, ucis) -> one engine search over just those moves: [{"uci", "cp", "mate", "pv"}] (White's point of
# view), or None when they haven't been compared (the cache-only lookup the drill uses)
Compare = Callable[[chess.Board, list[str]], "list[dict] | None"]


def _san_path(path: list[str]) -> list[str]:
    b, out = chess.Board(), []
    for u in path:
        mv = chess.Move.from_uci(u)
        out.append(b.san(mv))
        b.push(mv)
    return out


def _recapture(b: chess.Board, mv: chess.Move) -> bool:
    return bool(b.move_stack) and b.is_capture(mv) and mv.to_square == b.peek().to_square


def state_key(ply: int, b: chess.Board) -> str:
    """A state: the ply and the position (pieces, side to move, castling), as the drill matches it."""
    return f"{ply} {' '.join(b.epd().split()[:3])}"


def order_states(path: list[str], color: str, lookahead: int = LOOKAHEAD) -> dict[str, dict]:
    """Every position (at my move) on the way through the line with my next `lookahead` moves in any order:
    key -> {ply, epd, on_line, moves: {uci: san}}. A move is listed when, played there, my other moves of that
    stretch in some order, with the opponent's moves of the line where they are, come back to the line."""
    me = chess.WHITE if color == "white" else chess.BLACK
    boards = [chess.Board()]
    for u in path:
        b = boards[-1].copy(stack=False)
        b.push_uci(u)
        boards.append(b)
    line_keys = {state_key(p, boards[p]) for p in range(len(path) + 1)}
    states: dict[str, dict] = {}

    for k in range(len(path)):
        if boards[k].turn != me:
            continue
        window = path[k:k + 2 * lookahead:2]          # my moves at plies k, k+2, …
        end = k + 2 * len(window) - 1                 # the ply after my last move of the stretch
        target = state_key(end, boards[end])
        b = boards[k].copy(stack=False)
        trail: list[tuple[str, int, str, str, str]] = []   # (key, ply, epd, uci, san) of my moves on the way

        def walk(ply: int, left: list[str]) -> None:
            if not left:
                if state_key(ply, b) == target:
                    for key, p, epd, u, san in trail:
                        s = states.setdefault(key, {"ply": p, "epd": epd, "on_line": key in line_keys, "moves": {}})
                        s["moves"].setdefault(u, san)
                return
            if b.turn == me:
                key, epd, tried = state_key(ply, b), b.epd(), set()
                for i, u in enumerate(left):
                    mv = chess.Move.from_uci(u)
                    if u in tried or mv not in b.legal_moves:
                        continue
                    tried.add(u)
                    trail.append((key, ply, epd, u, b.san(mv)))
                    b.push(mv)
                    walk(ply + 1, left[:i] + left[i + 1:])
                    b.pop()
                    trail.pop()
            else:
                mv = chess.Move.from_uci(path[ply])        # the opponent plays the line's move at this ply
                if mv in b.legal_moves:
                    b.push(mv)
                    walk(ply + 1, left)
                    b.pop()

        walk(k, list(window))
    return states


def grade(states: dict[str, dict], path: list[str], color: str, compare: Compare) -> dict[str, dict]:
    """The moves at each state graded for the drill: key -> {ply, on_line, prefer, moves: {uci: {san, loss, tier,
    reply, reply_uci, opening}}}. `prefer` is the move the drill expects there: the line's move on the line,
    elsewhere the cheapest way back (ties: the move that comes first in the line)."""
    me = chess.WHITE if color == "white" else chess.BLACK
    first_at = {}
    for i, u in enumerate(path):
        first_at.setdefault(u, i)
    out = {}
    for key, s in states.items():
        ply, ucis = s["ply"], list(s["moves"])
        board = chess.Board()
        board.set_epd(s["epd"])
        line_u = path[ply] if s["on_line"] else None
        scores: dict[str, int] = {}
        replies: dict[str, str] = {}
        if len(ucis) > 1:
            for ln in compare(board, ucis) or []:
                scores[ln["uci"]] = _score_for(ln.get("cp"), ln.get("mate"), me)
                if len(ln.get("pv") or []) > 1:
                    replies[ln["uci"]] = ln["pv"][1]
        ref = scores.get(line_u) if line_u else max(scores.values(), default=None)
        moves = {}
        for u, san in s["moves"].items():
            loss = 0 if len(ucis) == 1 else max(0, ref - scores[u]) if ref is not None and u in scores else None
            tier = ("line" if u == line_u else "unchecked" if loss is None else "fine" if loss < FLEX_CP
                    else "loose" if loss < SLIP_CP else "slip")
            reply_uci, reply = replies.get(u), None
            if reply_uci:
                after = board.copy(stack=False)
                after.push_uci(u)
                try:
                    reply = after.san(chess.Move.from_uci(reply_uci))
                except (ValueError, AssertionError):
                    reply_uci = None
            moves[u] = {"san": san, "loss": loss, "tier": tier, "reply": reply, "reply_uci": reply_uci,
                        "opening": bool(s["on_line"] and ply < OPENING_PLIES and u != line_u)}
        rank = {"line": 0, "fine": 1, "unchecked": 1, "loose": 2, "slip": 3}
        prefer = line_u or min(moves, key=lambda u: (rank[moves[u]["tier"]], moves[u]["loss"] or 0, first_at.get(u, 999)))
        out[key] = {"ply": ply, "on_line": s["on_line"], "prefer": prefer, "moves": moves}
    return out


def line_moments(path: list[str], color: str, evaluate: Evaluate, compare: Compare) -> list[dict]:
    """One entry per my move in the line: {ply, uci, san, epd, kind: key|flexible|plain, why, alts, bad}.
    alts: the other orders the drill accepts there, bad: the ones that are slips, each {uci, san, loss (cp), reply}."""
    me = chess.WHITE if color == "white" else chess.BLACK
    sans = _san_path(path)
    graded = grade(order_states(path, color), path, color, compare)
    b = chess.Board()
    out = []
    for k, u in enumerate(path):
        if b.turn == me:
            mv = chess.Move.from_uci(u)
            g = graded.get(state_key(k, b), {"moves": {}})["moves"]
            others = [{"uci": x, "san": m["san"], "loss": m["loss"], "reply": m["reply"]}
                      for x, m in g.items() if x != u and m["loss"] is not None]
            others.sort(key=lambda a: -a["loss"])
            alts = [a for a in others if a["loss"] < SLIP_CP]
            bad = [a for a in others if a["loss"] >= SLIP_CP]
            kind, why = "plain", None
            # my first two moves pick the opening (2.c4 may come back to a London line, but it's a Queen's Gambit
            # and gives the opponent other choices): the drill notes other orders there, but they don't make the
            # move flexible or key
            if k >= OPENING_PLIES and bad:
                a = bad[0]
                kind = "key"
                why = (f"{a['san']} first (before {sans[k]}) " + (f"allows {a['reply']}" if a["reply"] else "is worse")
                       + f": about {_pawns(a['loss'])} worse.")
            elif k >= OPENING_PLIES and alts and all(a["loss"] < FLEX_CP for a in alts):
                kind = "flexible"
                names = [a["san"] for a in alts]
                either = names[0] if len(names) == 1 else ", ".join(names[:-1]) + " or " + names[-1]
                why = f"The order is flexible here: {either} first also comes back to the line."
            if kind != "key" and not _recapture(b, mv) and b.legal_moves.count() > 1:
                lines = evaluate(b, True).get("lines") or []
                if len(lines) >= 2 and lines[0]["uci"] == u:
                    first, second = (_score_for(l["cp"], l["mate"], me) for l in lines[:2])
                    if first - second >= ONLY_GAP_CP:
                        second_san = b.san(chess.Move.from_uci(lines[1]["uci"]))
                        kind = "key"
                        why = f"{sans[k]} is the only good move here: the next best ({second_san}) is about {_pawns(first - second)} worse."
            out.append({"ply": k, "uci": u, "san": sans[k], "epd": b.epd(), "kind": kind, "why": why,
                        "alts": alts if k >= OPENING_PLIES else [], "bad": bad if k >= OPENING_PLIES else []})
        b.push_uci(u)
    return out


def _cm(e: dict) -> tuple:
    return e.get("cp"), e.get("mate")


def _pawns(cp: int) -> str:
    p = round(cp / 100, 1)
    return f"{p:g} pawn" + ("" if p == 1 else "s")


# ------------------------------------------------------------------------------------------- with the real engine
def engine_evaluate(con) -> Evaluate:
    """Evaluate through the evals cache, running the live engine for what's missing."""
    from analysis.engine import ensure_evals

    def ev(board: chess.Board, multi: bool) -> dict:
        if board.is_checkmate():
            return {"cp": None, "mate": -1 if board.turn == chess.WHITE else 1, "best": None, "lines": []}
        epd = board.epd()
        ensure_evals(con, [epd], nodes=600_000, multipv=3 if multi else 1)
        r = con.execute("SELECT cp, mate, best_uci, multipv FROM evals WHERE epd=?", (epd,)).fetchone()
        if not r:
            return {"cp": 0, "mate": None, "best": None, "lines": []}
        return {"cp": r["cp"], "mate": r["mate"], "best": r["best_uci"], "lines": json.loads(r["multipv"] or "[]")}
    return ev


def _compare_key(ucis: list[str]) -> str:
    return " ".join(sorted(ucis))


def cached_compare(con) -> Compare:
    """Compare from the move_compare cache only: None for moves the engine hasn't compared yet."""
    def cmp(board: chess.Board, ucis: list[str]) -> list[dict] | None:
        r = con.execute("SELECT data FROM move_compare WHERE epd=? AND moves=?", (board.epd(), _compare_key(ucis))).fetchone()
        return json.loads(r[0]) if r else None
    return cmp


def engine_compare(con, nodes_per_move: int = COMPARE_NODES) -> Compare:
    """One search over just these moves (root moves), so they're scored against each other; cached in move_compare."""
    from analysis.engine import _live, _score
    cached = cached_compare(con)

    def cmp(board: chess.Board, ucis: list[str]) -> list[dict]:
        have = cached(board, ucis)
        if have is not None:
            return have
        moves = [chess.Move.from_uci(u) for u in ucis]

        def search(eng) -> list[dict]:
            infos = eng.analyse(board, chess.engine.Limit(nodes=nodes_per_move * len(moves)), multipv=len(moves), root_moves=moves)
            lines = []
            for info in infos:
                if "pv" not in info:
                    continue
                cp, mate = _score(info["score"])
                pv = [m.uci() for m in info["pv"][:6]]
                if len(pv) < 2:
                    # the weaker moves of a multi-line search often come back without the answer to them: the drill
                    # shows that answer, so find it after the move
                    after = board.copy(stack=False)
                    after.push(info["pv"][0])
                    if not after.is_game_over():
                        more = eng.analyse(after, chess.engine.Limit(nodes=nodes_per_move)).get("pv") or []
                        pv += [m.uci() for m in more[:5]]
                lines.append({"uci": pv[0], "cp": cp, "mate": mate, "pv": pv})
            return lines
        lines = _live.run(search)
        con.execute("INSERT OR REPLACE INTO move_compare (epd, moves, data, nodes) VALUES (?,?,?,?)",
                    (board.epd(), _compare_key(ucis), json.dumps(lines), nodes_per_move * len(moves)))
        con.commit()
        return lines
    return cmp


def line_orders(con, color: str) -> dict[str, dict[str, dict]]:
    """path -> graded states, for every line of that colour (engine comparisons from the cache; lines not checked
    yet come back with their other orders 'unchecked')."""
    cmp = cached_compare(con)
    return {r["path"]: grade(_states(r["path"], color), r["path"].split(), color, cmp)
            for r in con.execute("SELECT DISTINCT path FROM repertoire WHERE color=?", (color,))}


_states_cache: dict[tuple[str, str], dict] = {}


def _states(path: str, color: str) -> dict[str, dict]:
    k = (path, color)
    if k not in _states_cache:
        if len(_states_cache) > 2000:
            _states_cache.clear()
        _states_cache[k] = order_states(path.split(), color)
    return _states_cache[k]


def stored_moments(con, color: str) -> dict[str, list[dict]]:
    """path -> moments, for the lines of that colour that have been checked (an older check stands in until the
    current one is done)."""
    return {r["path"]: json.loads(r["data"]) for r in con.execute(
        "SELECT path, data FROM rep_moments WHERE color=?", (color,))}


def missing_lines(con) -> list[tuple[str, str]]:
    return [(r["color"], r["path"]) for r in con.execute(
        """SELECT DISTINCT r.color, r.path FROM repertoire r
           LEFT JOIN rep_moments m ON m.color = r.color AND m.path = r.path AND m.version = ?
           WHERE m.path IS NULL ORDER BY r.id""", (VERSION,))]


def check_line(con, color: str, path: str, evaluate: Evaluate | None = None, compare: Compare | None = None) -> list[dict]:
    data = line_moments(path.split(), color, evaluate or engine_evaluate(con), compare or engine_compare(con))
    con.execute("INSERT OR REPLACE INTO rep_moments (color, path, version, data) VALUES (?,?,?,?)",
                (color, path, VERSION, json.dumps(data)))
    con.commit()
    return data


# ------------------------------------------------------------------------------------------------------- gaps
def club_cached(con) -> Callable[[chess.Board], dict | None]:
    """Lichess club stats from the cache only (the background worker fetches what's missing)."""
    from analysis import explorer
    prefix = f"lichess|{','.join(explorer.SPEEDS)}|{','.join(map(str, explorer.RATINGS))}|"

    def get(board: chess.Board) -> dict | None:
        r = con.execute("SELECT json FROM explorer_cache WHERE key=?", (prefix + board.epd(),)).fetchone()
        return json.loads(r[0]) if r else None
    return get


def gaps(con, color: str, club: Callable[[chess.Board], dict | None] | None = None, limit: int = 20) -> dict:
    """Opponent replies that leave my lines, ranked by how often they'd come up.
    Each: {path (to the position before their move), uci, san, label, kind: hole|line_end, mine (my games),
    club_pct (share of my club games reaching it, as my repertoire is played), score}."""
    from analysis.repertoire import rep_index
    club = club or club_cached(con)
    me = chess.WHITE if color == "white" else chess.BLACK
    pos = rep_index(con, color)["pos"]
    my_games = con.execute("SELECT COUNT(*) FROM games WHERE my_color=?", (color,)).fetchone()[0] or 0
    faced: dict[str, dict[str, int]] = {}
    for r in con.execute("""SELECT m.epd_before, m.uci, COUNT(DISTINCT m.game_id) n FROM moves m
                            JOIN games g ON g.id = m.game_id WHERE g.my_color=? AND m.is_mine=0
                            GROUP BY m.epd_before, m.uci""", (color,)):
        if r["epd_before"] in pos:
            faced.setdefault(r["epd_before"], {})[r["uci"]] = r["n"]

    reach_cache: dict[str, float | None] = {}

    def reach(path: list[str]) -> float | None:
        """Share of club games, with my repertoire played, that reach the position after `path`."""
        key = " ".join(path)
        if key in reach_cache:
            return reach_cache[key]
        b, p = chess.Board(), 1.0
        for u in path:
            if b.turn != me:
                d = club(b)
                if not d:
                    reach_cache[key] = None
                    return None
                total = sum(m["white"] + m["draws"] + m["black"] for m in d.get("moves", [])) or 0
                n = next((m["white"] + m["draws"] + m["black"] for m in d.get("moves", []) if m["uci"] == u), 0)
                p *= (n / total) if total else 0.0
            b.push_uci(u)
        reach_cache[key] = p
        return p

    out = []
    for epd, e in pos.items():
        b = chess.Board(epd + " 0 1")
        if b.turn == me:
            continue
        prepared = {u for u, _ in _replies_in_lines(b, pos)}
        d = club(b)
        moves: dict[str, dict] = {}
        total = sum(m["white"] + m["draws"] + m["black"] for m in (d or {}).get("moves", [])) or 0
        for m in (d or {}).get("moves", []):
            moves.setdefault(m["uci"], {})["club"] = (m["white"] + m["draws"] + m["black"]) / total if total else 0
        for u, n in faced.get(epd, {}).items():
            moves.setdefault(u, {})["mine"] = n
        r = reach(e["path"]) if d else None
        for u, v in moves.items():
            if u in prepared:
                continue
            mv = chess.Move.from_uci(u)
            if mv not in b.legal_moves:
                continue
            nb = b.copy()
            nb.push(mv)
            if pos.get(nb.epd(), {}).get("moves"):
                continue                      # transposes into my lines
            club_pct = round(100 * r * v["club"], 2) if r is not None and "club" in v else None
            mine = v.get("mine", 0)
            mine_pct = 100 * mine / my_games if my_games else 0
            score = (mine_pct + club_pct) / 2 if club_pct is not None else mine_pct
            ply = len(e["path"])
            out.append({"path": e["path"], "uci": u, "san": b.san(mv), "label": f"{ply // 2 + 1}{'.' if ply % 2 == 0 else '...'}{b.san(mv)}",
                        "line": " ".join(_san_path(e["path"])), "names": sorted(e["names"]),
                        "kind": "hole" if prepared else "line_end", "mine": mine, "club_pct": club_pct,
                        "score": round(score, 3)})
    out.sort(key=lambda g: (-g["score"], -g["mine"], len(g["path"])))
    kept = [g for g in out if g["mine"] or (g["club_pct"] or 0) >= 0.5][:limit]
    missing = sum(1 for epd in pos if chess.Board(epd + " 0 1").turn != me and club(chess.Board(epd + " 0 1")) is None)
    return {"gaps": kept, "my_games": my_games, "club_missing": missing}


def _replies_in_lines(b: chess.Board, pos: dict) -> list[tuple[str, str]]:
    e = pos.get(b.epd())
    return list(e["moves"].items()) if e else []


# --------------------------------------------------------------------------------------- background worker
_started = False


def start_worker(interval_s: int = 60) -> None:
    """Server background thread: engine-check new repertoire lines, then fetch missing club stats for my lines."""
    global _started
    if _started:
        return
    _started = True

    def run():
        from analysis import explorer
        from analysis.common import DB_PATH, connect
        from analysis.repertoire import rep_index
        while True:
            try:
                con = connect(DB_PATH, schema=False)
                try:
                    for color, path in missing_lines(con):
                        check_line(con, color, path)
                    for color in ("white", "black"):
                        me = chess.WHITE if color == "white" else chess.BLACK
                        cached = club_cached(con)
                        for epd in rep_index(con, color)["pos"]:
                            b = chess.Board(epd + " 0 1")
                            if b.turn != me and cached(b) is None:
                                if explorer.lookup(con, b) is None:
                                    break           # no token, offline, or asked to wait: try again later
                                time.sleep(1)
                finally:
                    con.close()
            except Exception:
                pass
            time.sleep(interval_s)
    threading.Thread(target=run, name="repertoire-prep", daemon=True).start()
