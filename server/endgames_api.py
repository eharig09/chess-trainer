"""Endgame books: list, play a study move by move (coach or test), hints, and spaced-repetition progress."""
from __future__ import annotations

from datetime import date, timedelta

import chess
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from analysis import coach
from analysis.endgame_books import BOOKS, STUDIES, Study, solution_moves
from server.deps import db

router = APIRouter(prefix="/api/endgames")

REVIEW_INTERVALS = [1, 3, 7, 16, 35, 80]   # days after 1st, 2nd, … consecutive test pass


# ---------------------------------------------------------------- studies
def _mine_study(row) -> Study:
    spoiled = "threw away the win" if row["goal"] == "win" else "turned a draw into a loss"
    return Study(
        id=row["id"],
        title=f"{row['date']} vs {row['opponent']} (move {(row['ply'] + 1) // 2})",
        fen=row["fen"], goal=row["goal"],
        summary=f"In the game you played {row['played_san']} here, which {spoiled}. "
                f"{'Win' if row['goal'] == 'win' else 'Hold'} it this time.",
        ideas=("This is the moment the game turned. Slow down and compare candidate moves.",
               "Check every capture, check and threat for both sides before moving.",
               "In endgames, an active king is often worth a piece."),
        hints=("What does your opponent threaten if you make a quiet move?",
               "Look for the most active move for your king or rook."),
        difficulty=2, max_moves=40, hold_moves=15,
        source=f"Your game ({row['speed']}) · tablebase" if row["source"] == "tablebase" else f"Your game ({row['speed']}) · engine",
    )


def get_study(con, study_id: str) -> Study:
    if study_id in STUDIES:
        return STUDIES[study_id]
    if study_id.startswith("mine-"):
        row = con.execute("SELECT * FROM endgame_mine WHERE id=?", (study_id,)).fetchone()
        if row:
            return _mine_study(row)
    raise HTTPException(404, "unknown study")


def _progress(con) -> dict[str, dict]:
    out: dict[str, dict] = {}
    for r in con.execute(
        """SELECT study_id,
                  SUM(mode='train') train_attempts, SUM(mode='train' AND result='success') train_wins,
                  SUM(mode='test') test_attempts, SUM(mode='test' AND result='success') test_passes,
                  MAX(ts) last_ts
           FROM endgame_attempts GROUP BY study_id"""):
        out[r["study_id"]] = dict(r)
    for r in con.execute("SELECT * FROM endgame_review"):
        out.setdefault(r["study_id"], {}).update(
            streak=r["streak"], due=r["due"], last_result=r["last_result"], interval_days=r["interval_days"])
    return out


def _summary(s: Study, prog: dict) -> dict:
    p = prog.get(s.id, {})
    return {"id": s.id, "title": s.title, "goal": s.goal, "color": s.color, "difficulty": s.difficulty,
            "summary": s.summary, "source": s.source, "progress": p,
            "mastered": (p.get("streak") or 0) >= 2,
            "due": bool(p.get("due")) and p["due"] <= date.today().isoformat()}


@router.get("/books")
def books(con=Depends(db)):
    prog = _progress(con)
    out = [{"id": b.id, "title": b.title, "description": b.description,
            "studies": [_summary(s, prog) for s in b.studies]} for b in BOOKS]
    mine = [_mine_study(r) for r in con.execute("SELECT * FROM endgame_mine ORDER BY date DESC")]
    out.append({"id": "mine", "title": "From my games",
                "description": "Endings from your own games where the result slipped away. "
                               "Grows as the engine analysis finishes (run analysis.endgames again).",
                "studies": [_summary(s, prog) for s in mine]})
    return out


@router.get("/studies/{study_id}")
def study(study_id: str, con=Depends(db)):
    s = get_study(con, study_id)
    d = s.to_dict()
    d["progress"] = _progress(con).get(s.id, {})
    if s.solution:
        board, sans = chess.Board(s.fen), []
        for mv in solution_moves(s):
            sans.append({"uci": mv.uci(), "san": board.san(mv)})
            board.push(mv)
        d["solution_moves"] = sans
    return d


# ---------------------------------------------------------------- play
class PlayIn(BaseModel):
    study_id: str
    moves: list[str] = Field(default_factory=list, max_length=400)   # all plies so far, my new move last
    mode: str = Field(default="train", pattern="^(train|test)$")


def _replay(s: Study, moves: list[str]) -> chess.Board:
    board = chess.Board(s.fen)
    for u in moves:
        try:
            mv = chess.Move.from_uci(u)
        except ValueError:
            raise HTTPException(400, f"bad move {u}")
        if mv not in board.legal_moves:
            raise HTTPException(400, f"illegal move {u}")
        board.push(mv)
    return board


def _on_script(s: Study, moves: list[str]) -> chess.Move | None:
    """Next book move for the opponent if I have followed the classic solution so far."""
    if not s.solution:
        return None
    sol = [m.uci() for m in solution_moves(s)]
    if moves == sol[: len(moves)] and len(moves) < len(sol):
        return chess.Move.from_uci(sol[len(moves)])
    return None


@router.post("/play")
def play(p: PlayIn, con=Depends(db)):
    s = get_study(con, p.study_id)
    if not p.moves:
        raise HTTPException(400, "no move")
    start = chess.Board(s.fen)
    me = start.turn
    board = _replay(s, p.moves[:-1])
    if board.turn != me:
        raise HTTPException(400, "not your turn")
    move = chess.Move.from_uci(p.moves[-1])
    if move not in board.legal_moves:
        raise HTTPException(400, "illegal move")

    verdict = coach.judge(con, board, move, me)
    board.push(move)
    my_moves = sum(1 for i in range(len(p.moves)) if i % 2 == 0)
    st, text = coach.status(con, board, start, me, s.goal, my_moves, s.max_moves, s.hold_moves)

    # Classic studies: following the book line, the study ends when the whole solution is played
    sol = [m.uci() for m in solution_moves(s)] if s.solution else []

    def book_override(played: list[str], st: str, text: str) -> tuple[str, str]:
        if not sol or played != sol[: len(played)] or verdict["kind"] == "mistake":
            return st, text
        if len(played) >= len(sol):
            return "success", "Study solved: you played the whole classic solution!"
        if st == "success" and not board.is_checkmate():
            return "ongoing", ""
        return st, text

    st, text = book_override(p.moves, st, text)

    reply = None
    if st == "ongoing" and verdict["kind"] == "mistake":
        if p.mode == "test":
            st, text = "failed", verdict["text"]
        else:
            # coach mode: stop here so I can take the move back
            return {"verdict": verdict, "reply": None, "status": "off_track", "status_text": verdict["text"],
                    "fen": board.fen(), "my_moves": my_moves, "position": None}
    if st == "ongoing":
        rm = coach.choose_reply(con, board, me, _on_script(s, p.moves))
        if rm:
            reply = {"uci": rm.uci(), "san": board.san(rm)}
            board.push(rm)
            st, text = coach.status(con, board, start, me, s.goal, my_moves, s.max_moves, s.hold_moves)
            st, text = book_override([*p.moves, rm.uci()], st, text)

    position = None
    if p.mode == "train" and st == "ongoing":
        a = coach.assess(con, board, me)
        position = {"outcome": a.outcome, "text": coach.distance_text(a.outcome, a.dtm), "source": a.source}
    return {"verdict": verdict, "reply": reply, "status": st, "status_text": text, "fen": board.fen(),
            "my_moves": my_moves, "position": position}


class HintIn(BaseModel):
    study_id: str
    moves: list[str] = Field(default_factory=list, max_length=400)


@router.post("/hint")
def hint(h: HintIn, con=Depends(db)):
    s = get_study(con, h.study_id)
    board = _replay(s, h.moves)
    me = chess.Board(s.fen).turn
    if board.turn != me:
        raise HTTPException(400, "not your turn")
    a = coach.assess(con, board, me)
    if not a.best_uci:
        return {"best_uci": None}
    best = chess.Move.from_uci(a.best_uci)
    good = [m.san for m in a.moves.values() if a.source == "tablebase" and m.outcome == a.outcome]
    return {"best_uci": a.best_uci, "best_san": board.san(best), "outcome": a.outcome,
            "text": coach.distance_text(a.outcome, a.dtm), "n_good": len(good)}


# ---------------------------------------------------------------- attempts & review schedule
class AttemptIn(BaseModel):
    study_id: str
    mode: str = Field(pattern="^(train|test)$")
    result: str = Field(pattern="^(success|failed|abandoned)$")
    my_moves: int = 0
    hints: int = 0
    mistakes: int = 0


@router.post("/attempts")
def record_attempt(a: AttemptIn, con=Depends(db)):
    get_study(con, a.study_id)
    con.execute("INSERT INTO endgame_attempts (study_id, mode, result, my_moves, hints, mistakes) VALUES (?,?,?,?,?,?)",
                (a.study_id, a.mode, a.result, a.my_moves, a.hints, a.mistakes))
    today = date.today()
    row = con.execute("SELECT * FROM endgame_review WHERE study_id=?", (a.study_id,)).fetchone()
    review = None
    if a.mode == "test" and a.result != "abandoned":
        streak = (row["streak"] if row else 0) + 1 if a.result == "success" else 0
        days = REVIEW_INTERVALS[min(streak, len(REVIEW_INTERVALS)) - 1] if streak else 1
        review = {"streak": streak, "interval_days": days, "due": (today + timedelta(days=days)).isoformat()}
    elif a.mode == "train" and a.result == "success" and not row:
        review = {"streak": 0, "interval_days": 1, "due": (today + timedelta(days=1)).isoformat()}  # test it tomorrow
    if review:
        con.execute(
            "INSERT INTO endgame_review (study_id, streak, interval_days, due, last_result, last_ts) "
            "VALUES (?,?,?,?,?,datetime('now')) ON CONFLICT(study_id) DO UPDATE SET streak=excluded.streak, "
            "interval_days=excluded.interval_days, due=excluded.due, last_result=excluded.last_result, "
            "last_ts=excluded.last_ts",
            (a.study_id, review["streak"], review["interval_days"], review["due"], a.result))
    con.commit()
    return {"ok": True, "review": review}
