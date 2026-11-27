"""Tactics trainer: puzzles from my own games, unannounced "is there a tactic?" sessions, weakness report.

Modes for /api/tactics/next:
  slow     the plan's slow session: positions that reward slow thinking (combinations of two or more of my moves,
           mates in two or more, and quiet positions where a capture or check tempts), without saying which is
           which (decide first, then solve). Due reviews stay in their own mode.
  missed   tactics I had and didn't play
  allowed  tactics my mistake gave the opponent (solve from their side)
  motif    one motif (?motif=fork)
  due      only puzzles due for review
"""
from __future__ import annotations

import json
import random
import re
from datetime import date, timedelta

import chess
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field

from analysis import motifs as mt
from analysis.common import win_pct
from analysis.engine import ensure_evals
from analysis.plan import SLOW_PUZZLE
from analysis.tactics import QUIET_MAX_GAP, SESSION_MIN_PUZZLES, SESSION_MIN_SECONDS, day_totals, recent_days, report
from server.deps import db
from server.filters import GameFilter, game_filter

router = APIRouter(prefix="/api/tactics")
INTERVALS = [1, 3, 7, 16, 35, 80]
MAX_SECONDS_PER_PUZZLE = 15 * 60    # idle time beyond this isn't counted
QUIET_SHARE = 0.3                   # share of quiet positions in a slow session
ALT_TOLERANCE = 6.0                 # a different move is fine if it keeps this close to the main line

TACTIC_POOL = "((p.source='mine' AND p.found=0) OR p.source='opponent') AND p.dup=0"


def _san_line(fen: str, line: list[str]) -> list[str]:
    b, out = chess.Board(fen), []
    for u in line:
        mv = chess.Move.from_uci(u)
        out.append(b.san(mv))
        b.push(mv)
    return out


def _label(ply: int, san: str) -> str:
    return f"{(ply + 1) // 2}{'.' if ply % 2 else '...'}{san}"


def _payload(con, p) -> dict:
    p = dict(p)
    g = con.execute("SELECT date, opponent, opp_elo, speed, time_control, my_color, result FROM games WHERE id=?",
                    (p["game_id"],)).fetchone()
    board = chess.Board(p["fen"])
    line = json.loads(p["line"]) if p["line"] else []
    tags = json.loads(p["motifs"] or "[]")
    played = chess.Move.from_uci(p["played_uci"])
    prev_san = prev_fen = None
    if p["prev_uci"]:
        prev_row = con.execute("SELECT san, fen_before FROM moves WHERE game_id=? AND ply=?", (p["game_id"], p["ply"] - 1)).fetchone()
        prev_san = _label(p["ply"] - 1, prev_row["san"]) if prev_row else None
        prev_fen = prev_row["fen_before"] if prev_row else None
    forcing = sorted({board.san(m) for m in board.legal_moves if board.is_capture(m) or board.gives_check(m)})
    best = []
    if p["source"] == "quiet":
        e = con.execute("SELECT multipv FROM evals WHERE epd=?", (board.epd(),)).fetchone()
        best = [board.san(chess.Move.from_uci(x["uci"])) for x in json.loads(e["multipv"])[:2]] if e else []
    rv = con.execute("SELECT streak, due FROM puzzle_review WHERE puzzle_id=?", (p["id"],)).fetchone()
    return {
        "id": p["id"], "game_id": p["game_id"], "ply": p["ply"], "fen": p["fen"], "solver": p["solver"],
        "source": p["source"], "is_tactic": p["source"] != "quiet", "found": bool(p["found"]),
        "line": line, "line_san": _san_line(p["fen"], line),
        "motifs": [t for t in tags if t != "quietMove"], "motif_labels": [mt.label(t) for t in tags if t != "quietMove"],
        "gain": p["gain"], "mate_in": p["mate_in"], "phase": p["phase"], "piece": p["piece"],
        "win_best": p["win_best"], "false_alarm": bool(p["false_alarm"]),
        "played_san": _label(p["ply"], board.san(played)), "played_uci": p["played_uci"], "prev_san": prev_san,
        "prev_uci": p["prev_uci"], "prev_fen": prev_fen, "best_moves": best,
        "forcing": forcing, "time_trouble": bool(p["time_trouble"]), "clock": p["clock"],
        "game": dict(g) if g else None, "review": dict(rv) if rv else None,
    }


# ---------------------------------------------------------------- overview & report
@router.get("/overview")
def overview(f: GameFilter = Depends(game_filter), con=Depends(db)):
    where, params = f.where("g")
    row = con.execute("""SELECT SUM(source='mine' AND found=0 AND dup=0), SUM(source='opponent' AND dup=0),
                                SUM(source='quiet'), SUM(source='mine' AND found=1) FROM puzzles""").fetchone()
    counts = dict(zip(("missed", "allowed", "quiet", "found"), (x or 0 for x in row)))
    today = date.today().isoformat()
    counts["due"] = con.execute("SELECT COUNT(*) FROM puzzle_review WHERE due <= ?", (today,)).fetchone()[0]
    counts["seen"] = con.execute("SELECT COUNT(DISTINCT puzzle_id) FROM puzzle_attempts").fetchone()[0]
    rep = report(con, where, tuple(params))
    # training accuracy by motif (from my attempts here)
    acc: dict[str, list[int]] = {}
    for r in con.execute("""SELECT p.motifs, a.solved FROM puzzle_attempts a JOIN puzzles p ON p.id = a.puzzle_id
                            WHERE p.source != 'quiet'"""):
        for t in json.loads(r["motifs"] or "[]"):
            if t.startswith("mateIn") or t == "quietMove":
                continue
            acc.setdefault(t, [0, 0])
            acc[t][0] += 1
            acc[t][1] += r["solved"]
    decisions = con.execute("""SELECT SUM(p.source!='quiet' AND a.decision='tactic'), SUM(p.source!='quiet'),
                                      SUM(p.source='quiet' AND a.decision='quiet'), SUM(p.source='quiet')
                               FROM puzzle_attempts a JOIN puzzles p ON p.id=a.puzzle_id
                               WHERE a.decision IS NOT NULL""").fetchone()
    motif_options = [{"key": k, "label": mt.label(k), "n": n} for k, n in con.execute(
        f"""SELECT j.value, COUNT(*) FROM puzzles p, json_each(p.motifs) j WHERE {TACTIC_POOL}
            GROUP BY j.value ORDER BY COUNT(*) DESC""") if not k.startswith("mateIn") and k != "quietMove"]
    return {
        "counts": counts, "report": rep, "motif_options": motif_options, "slow_puzzle": SLOW_PUZZLE,
        "training": [{"key": k, "label": mt.label(k), "n": v[0], "solved": v[1]} for k, v in
                     sorted(acc.items(), key=lambda kv: -kv[1][0])],
        "decisions": {"tactic_seen": decisions[0] or 0, "tactic_n": decisions[1] or 0,
                      "quiet_seen": decisions[2] or 0, "quiet_n": decisions[3] or 0},
        "days": recent_days(con),
        "session_rule": {"minutes": SESSION_MIN_SECONDS // 60, "puzzles": SESSION_MIN_PUZZLES},
        "guessable": [{"key": k, "label": mt.label(k)} for k in mt.GUESSABLE],
    }


# ---------------------------------------------------------------- sessions
class SessionIn(BaseModel):
    mode: str = Field(pattern="^(slow|missed|allowed|motif|due|game)$")


@router.post("/session")
def start_session(s: SessionIn, con=Depends(db)):
    cur = con.execute("INSERT INTO puzzle_sessions (mode, last_at) VALUES (?, datetime('now'))", (s.mode,))
    con.commit()
    return {"id": cur.lastrowid, "day": day_totals(con, slow=s.mode == "slow")}


@router.get("/session/{sid}")
def get_session(sid: int, con=Depends(db)):
    s = con.execute("SELECT * FROM puzzle_sessions WHERE id=?", (sid,)).fetchone()
    if not s:
        raise HTTPException(404, "no session")
    s = dict(s)
    # the day's sittings add up: today's slow work (or today's puzzle practice) including this session
    d = con.execute("SELECT date(?, 'localtime')", (s["started_at"],)).fetchone()[0]
    s["day"] = day_totals(con, d, slow=s["mode"] == "slow")
    s["counted"] = s["mode"] == "slow" and s["day"]["credit"] > 0
    return s


# ---------------------------------------------------------------- next puzzle
@router.get("/next")
def next_puzzle(mode: str = Query("slow", pattern="^(slow|missed|allowed|motif|due|game)$"), motif: str | None = None,
                session: int | None = None, game: str | None = Query(None, max_length=40), con=Depends(db)):
    today = date.today().isoformat()
    done_here = {r[0] for r in con.execute("SELECT puzzle_id FROM puzzle_attempts WHERE session_id=?", (session,))} \
        if session else set()
    seen = {r[0] for r in con.execute("SELECT DISTINCT puzzle_id FROM puzzle_attempts")}

    def pick(sql: str, params: tuple = (), prefer_unseen: bool = True):
        rows = [r for r in con.execute(f"SELECT p.* FROM puzzles p WHERE {sql}", params) if r["id"] not in done_here]
        if not rows:
            return None
        fresh = [r for r in rows if r["id"] not in seen] if prefer_unseen else []
        return random.choice(fresh or rows)

    due_sql = "p.id IN (SELECT puzzle_id FROM puzzle_review WHERE due <= ?)"
    p = None
    if mode == "due":
        p = pick(due_sql, (today,), prefer_unseen=False)
    if p is None and mode == "slow":
        p = _pick_slow(con, done_here, seen)
    elif p is None and mode == "missed":
        p = pick("p.source='mine' AND p.found=0 AND p.dup=0")
    elif p is None and mode == "allowed":
        p = pick("p.source='opponent' AND p.dup=0")
    elif p is None and mode == "game":
        # the tactics from one reviewed game, in game order: the ones not yet tried since the review first
        from analysis.followups import GAME_PUZZLES
        if not game:
            raise HTTPException(400, "game required")
        rows = [r for r in con.execute(f"SELECT p.* FROM puzzles p WHERE {GAME_PUZZLES} ORDER BY p.ply", (game,))
                if r["id"] not in done_here]
        since = con.execute("SELECT COALESCE(revealed_at, completed_at, '0000') FROM game_reviews WHERE game_id=?",
                            (game,)).fetchone()
        tried = {r[0] for r in con.execute("SELECT DISTINCT puzzle_id FROM puzzle_attempts WHERE ts >= ?",
                                           (since[0] if since else "0000",))}
        p = next((r for r in rows if r["id"] not in tried), rows[0] if rows else None)
    elif p is None and mode == "motif":
        if not motif:
            raise HTTPException(400, "motif required")
        p = pick(f"{TACTIC_POOL} AND EXISTS (SELECT 1 FROM json_each(p.motifs) j WHERE j.value = ?)", (motif,))
    return {"puzzle": _payload(con, p) if p else None}


SLOW_TACTICS = f"{TACTIC_POOL} AND (json_array_length(p.line) >= 3 OR p.mate_in >= 2)"


def _tempting(row) -> int:
    """Captures and checks on offer: a quiet position is worth a slow look when there's something to resist."""
    b = chess.Board(row["fen"])
    return sum(1 for m in b.legal_moves if b.is_capture(m) or b.gives_check(m))


def _pick_slow(con, done_here: set, seen: set):
    """A position that rewards thinking slowly. Combinations of two or more of my moves (or mates in two or more),
    and about a third of the time a quiet position where captures or checks tempt: the false alarms from my games
    first. Never-tried positions first, then the ones tried longest ago."""
    last = dict(con.execute("SELECT puzzle_id, MAX(ts) FROM puzzle_attempts GROUP BY puzzle_id").fetchall())

    def choose(rows, tempting=False):
        rows = [r for r in rows if r["id"] not in done_here]
        fresh = [r for r in rows if r["id"] not in seen]
        if tempting:      # a sample is enough: move generation for every quiet position would be slow
            fresh = [r for r in random.sample(fresh, min(40, len(fresh))) if _tempting(r) >= 2]
        if fresh:
            return random.choice(fresh)
        rows.sort(key=lambda r: last.get(r["id"], ""))
        return random.choice(rows[:10]) if rows else None

    q = lambda where: con.execute(f"SELECT p.* FROM puzzles p WHERE {where}").fetchall()
    p = None
    if random.random() < QUIET_SHARE:
        p = (choose(q("p.source='quiet' AND p.false_alarm=1")) if random.random() < 0.5 else None)             or choose(q("p.source='quiet'"), tempting=True)
    return p or choose(q(SLOW_TACTICS)) or choose(q(TACTIC_POOL))


@router.get("/puzzle/{pid}")
def get_puzzle(pid: str, con=Depends(db)):
    p = con.execute("SELECT * FROM puzzles WHERE id=?", (pid,)).fetchone()
    if not p:
        raise HTTPException(404, "no puzzle")
    return _payload(con, p)


# ---------------------------------------------------------------- engine check of a move that isn't the main line
class CheckIn(BaseModel):
    fen: str
    uci: str


@router.post("/puzzle/{pid}/check")
def check_move(pid: str, c: CheckIn, con=Depends(db)):
    p = con.execute("SELECT * FROM puzzles WHERE id=?", (pid,)).fetchone()
    if not p:
        raise HTTPException(404, "no puzzle")
    board = chess.Board(c.fen)
    mv = chess.Move.from_uci(c.uci)
    if mv not in board.legal_moves:
        raise HTTPException(400, "illegal move")
    white = board.turn == chess.WHITE
    san = board.san(mv)
    after = board.copy()
    after.push(mv)
    if after.is_checkmate():
        return {"ok": True, "mate": True, "san": san, "win": 100.0}
    ensure_evals(con, [after.epd()], nodes=400_000, multipv=1)
    e = con.execute("SELECT cp, mate FROM evals WHERE epd=?", (after.epd(),)).fetchone()
    w = win_pct(e["cp"], e["mate"])
    w = w if white else 100 - w
    if p["source"] == "quiet":
        ok = w >= p["win_best"] - QUIET_MAX_GAP
    elif p["mate_in"]:
        ok = e["mate"] is not None and (e["mate"] > 0) == white      # must keep a forced mate
    else:
        ok = w >= p["win_best"] - ALT_TOLERANCE
    return {"ok": ok, "mate": False, "san": san, "win": round(w, 1), "expected": round(p["win_best"], 1)}


# ---------------------------------------------------------------- attempts
class AttemptIn(BaseModel):
    session_id: int | None = None
    decision: str | None = Field(default=None, pattern="^(tactic|quiet)$")
    solved: bool
    first_uci: str | None = None
    seconds: float = 0
    line_text: str | None = None
    motif_guess: str | None = None
    hints: int = 0


_SAN_TOKEN = re.compile(r"^(\d+\.+)?(.+?)[!?]*$")


def line_match(fen: str, text: str, solution_san: list[str]) -> tuple[int, list[str]]:
    """How many plies of my written line match the solution, plus the line as SAN I actually wrote."""
    b, mine = chess.Board(fen), []
    for tok in text.replace(",", " ").split():
        m = _SAN_TOKEN.match(tok)
        tok = m.group(2) if m else tok
        if not tok or re.fullmatch(r"\d+\.+", tok):
            continue
        try:
            mv = b.parse_san(tok)
        except ValueError:
            break
        mine.append(b.san(mv))
        b.push(mv)
    strip = lambda s: s.rstrip("+#")
    n = 0
    for a, s in zip(mine, solution_san):
        if strip(a) != strip(s):
            break
        n += 1
    return n, mine


@router.post("/puzzle/{pid}/attempt")
def attempt(pid: str, a: AttemptIn, con=Depends(db)):
    p = con.execute("SELECT * FROM puzzles WHERE id=?", (pid,)).fetchone()
    if not p:
        raise HTTPException(404, "no puzzle")
    is_tactic = p["source"] != "quiet"
    decision_ok = None if a.decision is None else (a.decision == "tactic") == is_tactic
    sol_san = _san_line(p["fen"], json.loads(p["line"])) if p["line"] else []
    lm, written = (line_match(p["fen"], a.line_text, sol_san) if a.line_text and sol_san else (None, []))
    tags = [t for t in json.loads(p["motifs"] or "[]") if t != "quietMove"]
    motif_ok = None
    if a.motif_guess and is_tactic:
        mates = {"mate", "backRankMate", "smotheredMate"}
        motif_ok = a.motif_guess in tags or (a.motif_guess in mates and "mate" in tags)
    correct = a.solved and decision_ok is not False
    seconds = max(0.0, min(a.seconds, MAX_SECONDS_PER_PUZZLE))
    con.execute(
        """INSERT INTO puzzle_attempts (puzzle_id, session_id, decision, decision_ok, solved, first_uci, seconds,
                                        line_text, line_match, motif_guess, motif_ok, hints)
           VALUES (?,?,?,?,?,?,?,?,?,?,?,?)""",
        (pid, a.session_id, a.decision, None if decision_ok is None else int(decision_ok), int(a.solved), a.first_uci,
         seconds, a.line_text, lm, a.motif_guess, None if motif_ok is None else int(motif_ok), a.hints))
    r = con.execute("SELECT streak FROM puzzle_review WHERE puzzle_id=?", (pid,)).fetchone()
    streak = (r["streak"] + 1 if r else 1) if correct else 0
    days = INTERVALS[min(streak, len(INTERVALS)) - 1] if streak else 1
    due = (date.today() + timedelta(days=days)).isoformat()
    con.execute("""INSERT INTO puzzle_review (puzzle_id, streak, interval_days, due, last_result, last_ts)
                   VALUES (?,?,?,?,?,datetime('now'))
                   ON CONFLICT(puzzle_id) DO UPDATE SET streak=excluded.streak, interval_days=excluded.interval_days,
                       due=excluded.due, last_result=excluded.last_result, last_ts=excluded.last_ts""",
                (pid, streak, days, due, "solved" if correct else "failed"))
    session = None
    if a.session_id:
        con.execute("""UPDATE puzzle_sessions SET attempted=attempted+1, solved=solved+?, seconds=seconds+?,
                       last_at=datetime('now') WHERE id=?""", (int(correct), seconds, a.session_id))
        session = get_session(a.session_id, con)
    con.commit()
    return {"correct": correct, "decision_ok": decision_ok, "line_match": lm, "line_written": written,
            "line_len": len(sol_san), "motif_ok": motif_ok, "motif_labels": [mt.label(t) for t in tags],
            "due": due, "streak": streak, "session": session}



# ---------------------------------------------------------------- pre-game warm-up
@router.get("/warmup")
def warmup(con=Depends(db)):
    """Five minutes before a serious game: three quick shots on my most-missed motifs, plus my clock benchmarks.
    Nothing here is recorded: it's a warm-up, not a test."""
    from analysis import timeuse
    rep = report(con)
    named = [m for m in rep["by_motif"] if m["key"] != "other" and m["n"] >= 8]
    top = sorted(named, key=lambda m: (-m["missed"], -m["rate"]))[:2]
    keys = [m["key"] for m in top]
    recent = {r[0] for r in con.execute(
        "SELECT DISTINCT puzzle_id FROM puzzle_attempts WHERE ts >= datetime('now', '-3 days')")}
    pool = [p for p in con.execute(
        """SELECT * FROM puzzles WHERE source IN ('mine', 'opponent') AND dup = 0 AND json_array_length(line) <= 3""")
        if p["id"] not in recent and set(json.loads(p["motifs"] or "[]")) & set(keys)]
    random.shuffle(pool)
    picked, per = [], {k: 0 for k in keys}
    for p in pool:                                  # alternate the motifs: 2 of the most missed, 1 of the next
        ms = set(json.loads(p["motifs"] or "[]"))
        k = next((k for k in keys if k in ms), None)
        if k and per[k] < (2 if k == keys[0] else 1):
            per[k] += 1
            picked.append(_payload(con, p))
        if len(picked) == 3:
            break
    t = timeuse.report(con, "g.speed = 'rapid'", [])
    return {
        "motifs": [{"key": m["key"], "label": m["label"], "missed": m["missed"], "n": m["n"], "rate": m["rate"]} for m in top],
        "puzzles": picked,
        "clock": {"at20": t["checkpoints"].get(20), "at30": t["checkpoints"].get(30), "rushed": t["rushed_total"],
                  "lost_on_time": t["lost_on_time"], "games": t["games"]},
    }
