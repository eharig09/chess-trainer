"""Thinking-routine drill and calculation worksheet (positions from my games, graded by board + engine)."""
from __future__ import annotations

import json
import random

import chess
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field

from analysis import drills as dr
from analysis.plan import THINKING_ROUTINE
from server.deps import db

router = APIRouter(prefix="/api/drills")
CALC_SESSION_MIN_SECONDS = dr.CALC_SESSION_MIN_SECONDS
CALC_SESSION_MIN_WORKSHEETS = dr.CALC_SESSION_MIN_WORKSHEETS


def _label(ply: int, san: str) -> str:
    return f"{(ply + 1) // 2}{'.' if ply % 2 else '...'}{san}"


def _position(con, game_id: str, ply: int) -> dict:
    m = con.execute("SELECT * FROM moves WHERE game_id=? AND ply=?", (game_id, ply)).fetchone()
    g = con.execute("SELECT date, opponent, opp_elo, speed, time_control, my_color, result FROM games WHERE id=?",
                    (game_id,)).fetchone()
    prev = con.execute("SELECT uci, san, fen_before FROM moves WHERE game_id=? AND ply=?", (game_id, ply - 1)).fetchone()
    board = chess.Board(m["fen_before"])
    return {"game_id": game_id, "ply": ply, "fen": m["fen_before"], "color": g["my_color"],
            "played_san": _label(ply, m["san"]), "played_uci": m["uci"],
            "last_move": {"uci": prev["uci"], "san": prev["san"], "label": _label(ply - 1, prev["san"]),
                          "fen_before": prev["fen_before"]} if prev else None,
            "game": dict(g), "in_check": board.is_check()}


@router.get("/position")
def position(kind: str = Query(pattern="^(routine|calc)$"), con=Depends(db)):
    done = {(r[0], r[1]) for r in con.execute("SELECT game_id, ply FROM drill_attempts WHERE kind=?", (kind,))}
    if kind == "calc":
        # positions where I had a tactic (found or missed): there is something concrete to calculate
        rows = con.execute("""SELECT p.game_id, p.ply FROM puzzles p JOIN games g ON g.id = p.game_id
                              WHERE p.source='mine' AND p.dup=0""").fetchall()
    elif random.random() < 0.5:
        rows = con.execute("""SELECT p.game_id, p.ply FROM puzzles p JOIN games g ON g.id = p.game_id
                              WHERE p.solver = g.my_color AND p.source IN ('mine', 'quiet') AND p.dup=0""").fetchall()
    else:
        rows = con.execute("""SELECT m.game_id, m.ply FROM moves m JOIN evals e ON e.epd = m.epd_before
                              WHERE m.is_mine=1 AND m.ply BETWEEN 12 AND 90""").fetchall()
    rows = [(r[0], r[1]) for r in rows if r[1] > 1]
    fresh = [r for r in rows if r not in done] or rows
    if not fresh:
        raise HTTPException(404, "no positions yet: the engine pass and tactics build come first")
    for _ in range(20):
        gid, ply = random.choice(fresh)
        pos = _position(con, gid, ply)
        if not pos["in_check"] or kind == "calc":
            break
    pos["routine"] = [{"label": a, "text": b} for a, b in THINKING_ROUTINE]
    return pos


# ---------------------------------------------------------------- routine steps
class StepIn(BaseModel):
    game_id: str
    ply: int
    step: str = Field(pattern="^(changed|checks|candidates|hanging|move)$")
    squares: list[str] = Field(default_factory=list)
    moves: list[str] = Field(default_factory=list)          # UCI
    their_moves: list[str] = Field(default_factory=list)    # UCI, for the opponent's checks


@router.post("/routine/step")
def routine_step(s: StepIn, con=Depends(db)):
    pos = _position(con, s.game_id, s.ply)
    board = chess.Board(pos["fen"])
    me = board.turn
    if s.step == "changed":
        lm = pos["last_move"]
        before = chess.Board(lm["fen_before"]) if lm else board
        truth = dr.newly_attacked(before, board, me)
        res = dr.grade_set(s.squares, truth)
        res["details"] = [dr.describe_sq(board, sq) for sq in truth]
        cap = before.piece_at(chess.Move.from_uci(lm["uci"]).to_square) if lm else None
        res["captured"] = dr.NAME[cap.piece_type] if cap and cap.color == me else None
        res["check"] = board.is_check()
        res["threat"] = dr.threat(con, board)
        return res
    if s.step == "checks":
        mine = dr.checks(board)
        fl = dr.flipped(board)
        theirs = dr.checks(fl) if fl else []
        got_m, got_t = set(s.moves), set(s.their_moves)
        all_m, all_t = {m.uci() for m in mine}, {m.uci() for m in theirs}
        total = len(all_m | all_t) + 0
        found = len(got_m & all_m) + len(got_t & all_t)
        score = 1.0 if total == 0 else found / total
        return {"mine": [board.san(m) for m in mine], "theirs": [fl.san(m) for m in theirs] if fl else [],
                "missed_mine": [board.san(m) for m in mine if m.uci() not in got_m],
                "missed_theirs": [fl.san(m) for m in theirs if m.uci() not in got_t] if fl else [],
                "captures": sorted({board.san(m) for m in board.legal_moves if board.is_capture(m)}),
                "score": round(score, 2)}
    if s.step == "candidates":
        top = dr.best_moves(con, board)
        best_win = top[0]["win"] if top else None
        judged = [dr.judge_move(con, board, chess.Move.from_uci(u), best_win) for u in s.moves
                  if chess.Move.from_uci(u) in board.legal_moves]
        has_best = bool(top) and any(j["uci"] == top[0]["uci"] for j in judged)
        score = (0.5 * has_best + 0.5 * sum(j["ok"] for j in judged) / len(judged)) if judged else 0
        return {"moves": judged, "engine_best": top, "has_best": has_best, "score": round(score, 2)}
    if s.step == "hanging":
        truth = dr.hanging(board)
        res = dr.grade_set(s.squares, truth)
        res["details"] = [f"{'your' if board.color_at(sq) == me else 'their'} {dr.describe_sq(board, sq)}" for sq in truth]
        return res
    # move
    if not s.moves:
        raise HTTPException(400, "move required")
    mv = chess.Move.from_uci(s.moves[0])
    if mv not in board.legal_moves:
        raise HTTPException(400, "illegal move")
    top = dr.best_moves(con, board)
    j = dr.judge_move(con, board, mv, top[0]["win"] if top else None)
    return {**j, "engine_best": top, "played_in_game": pos["played_san"], "score": 1.0 if j["ok"] else 0.0}


# ---------------------------------------------------------------- worksheet
class WorksheetIn(BaseModel):
    game_id: str
    ply: int
    candidates: str = ""
    line: str = ""
    defence: str = ""
    evaluation: str = Field(default="", pattern="^(|winning|better|equal|worse|losing)$")


@router.post("/calc/grade")
def calc_grade(w: WorksheetIn, con=Depends(db)):
    pos = _position(con, w.game_id, w.ply)
    res = dr.grade_worksheet(con, pos["fen"], w.candidates, w.line, w.defence, w.evaluation)
    res["played_in_game"] = pos["played_san"]
    return res


# ---------------------------------------------------------------- sessions & attempts
class SessionIn(BaseModel):
    kind: str = Field(pattern="^(routine|calc)$")


@router.post("/session")
def start_session(s: SessionIn, con=Depends(db)):
    cur = con.execute("INSERT INTO drill_sessions (kind, last_at) VALUES (?, datetime('now'))", (s.kind,))
    con.commit()
    return {"id": cur.lastrowid}


class AttemptIn(BaseModel):
    session_id: int | None = None
    kind: str = Field(pattern="^(routine|calc)$")
    game_id: str
    ply: int
    seconds: float = 0
    score: float = 0
    detail: dict = Field(default_factory=dict)


def _session(con, sid: int) -> dict | None:
    r = con.execute("SELECT * FROM drill_sessions WHERE id=?", (sid,)).fetchone()
    if not r:
        return None
    s = dict(r)
    s["counted"] = s["kind"] == "calc" and (s["seconds"] >= CALC_SESSION_MIN_SECONDS or s["attempted"] >= CALC_SESSION_MIN_WORKSHEETS)
    return s


@router.post("/attempt")
def attempt(a: AttemptIn, con=Depends(db)):
    secs = max(0.0, min(a.seconds, 30 * 60))
    fen = con.execute("SELECT fen_before FROM moves WHERE game_id=? AND ply=?", (a.game_id, a.ply)).fetchone()
    con.execute("""INSERT INTO drill_attempts (session_id, kind, game_id, ply, fen, seconds, score, detail)
                   VALUES (?,?,?,?,?,?,?,?)""",
                (a.session_id, a.kind, a.game_id, a.ply, fen[0] if fen else None, secs, a.score, json.dumps(a.detail)))
    if a.session_id:
        con.execute("UPDATE drill_sessions SET attempted=attempted+1, seconds=seconds+?, last_at=datetime('now') WHERE id=?",
                    (secs, a.session_id))
    con.commit()
    return {"ok": True, "session": _session(con, a.session_id) if a.session_id else None}


@router.get("/summary")
def summary(con=Depends(db)):
    steps: dict[str, list[float]] = {}
    for r in con.execute("SELECT detail FROM drill_attempts WHERE kind='routine' ORDER BY id DESC LIMIT 40"):
        for k, v in json.loads(r["detail"] or "{}").items():
            if isinstance(v, (int, float)):
                steps.setdefault(k, []).append(v)
    parts: dict[str, list[float]] = {}
    for r in con.execute("SELECT detail FROM drill_attempts WHERE kind='calc' ORDER BY id DESC LIMIT 40"):
        for k, v in json.loads(r["detail"] or "{}").items():
            if isinstance(v, (int, float)):
                parts.setdefault(k, []).append(v)
    avg = lambda d: {k: {"n": len(v), "avg": round(100 * sum(v) / len(v))} for k, v in d.items()}
    sessions = [_session(con, r[0]) for r in con.execute(
        "SELECT id FROM drill_sessions WHERE attempted > 0 ORDER BY id DESC LIMIT 8")]
    counts = {k: n for k, n in con.execute("SELECT kind, COUNT(*) FROM drill_attempts GROUP BY kind")}
    return {"routine": avg(steps), "calc": avg(parts), "sessions": sessions, "counts": counts,
            "rule": {"minutes": CALC_SESSION_MIN_SECONDS // 60, "worksheets": CALC_SESSION_MIN_WORKSHEETS},
            "routine_questions": [{"label": a, "text": b} for a, b in THINKING_ROUTINE]}
