"""Endgame positions played with the coach: classic positions, endings from my games, and the plays behind the
endgame path's drills. Train or test a position move by move, hints, and spaced-repetition progress.

The endgame path (analysis/endgame_drills.TOPICS, server/practice_api.py) is the main course. Classic studies that it
covers are retired: their links open the matching path topic, and their old reviews no longer come due. Generated
positions (gen-*) are the plays behind drills and teaching mini-games; they're never scheduled for review."""
from __future__ import annotations

from datetime import date, timedelta

import chess
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

import json

from analysis import coach, conversion
from analysis import endgame_drills as drills
from analysis.endgame_books import BOOKS, STUDIES, Study, solution_moves
from server.deps import db

router = APIRouter(prefix="/api/endgames")

REVIEW_INTERVALS = [1, 3, 7, 16, 35, 80]   # days after 1st, 2nd, … consecutive test pass

# classic studies the endgame path now teaches (study id -> path topic)
RETIRED = {"kp-square": "square", "kp-key": "kp", "kp-opposition": "kp", "kp-rookpawn": "rookpawn",
           "q-vs-dpawn": "qp", "mate-kq": "mate_kq", "mate-kr": "mate_kr", "rook-lucena": "lucena",
           "rook-philidor": "philidor"}


def reviewed(study_id: str) -> bool:
    """Whether this position keeps its own review schedule (classic positions not on the path, and my games)."""
    return study_id not in RETIRED and not study_id.startswith("gen-")


def due_studies(con, today: str | None = None) -> list[str]:
    today = today or date.today().isoformat()
    return [r[0] for r in con.execute("SELECT study_id FROM endgame_review WHERE due <= ? ORDER BY due", (today,))
            if reviewed(r[0])]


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


GEN_IDEAS = {
    "square": ("Count the pawn's moves to queen and the king's moves to the queening square; a pawn on its starting "
               "square can jump two.",
               "Draw the square of the pawn: if the defending king can step into it, the pawn is caught.",
               "Kings can't stand next to each other: the attacking king can shoulder the defender off its path.",
               "If the attacking king is near the pawn, catching up isn't enough: get in front of it.",
               "A king walking diagonally can chase a pawn and support its own at the same time (Réti)."),
    "kp": ("Key squares: get the attacking king two squares in front of the pawn (one, from the 5th rank on).",
           "The defender holds with the opposition: kings facing each other with one square between, the attacker to move."),
    "rookpawn": ("With a rook's pawn the defending king draws once it reaches the corner in front of the pawn.",
                 "The attacker must shut the defending king out, usually by a knight's move away from the corner."),
    "qp": ("Check from far away, or pin the pawn, until the king has to stand in front of it; then bring your king.",
           "Against rook and bishop pawns watch for stalemate in the corner."),
    "mate_kq": ("Box the king in with the queen a knight's move away, then bring your king.", "Never leave the king without moves: stalemate."),
    "mate_kr": ("Use the rook to cut the king off rank by rank; bring your king opposite theirs.", "Waiting moves with the rook keep the box."),
    "lucena": ("Winning: get your king out from in front of the pawn, then build a bridge with the rook on the 4th rank.",
               "Winning: keep the defending king cut off; one file is enough.",
               "Defending: check from the long side, at least three files from the pawn, so the king can't hide.",
               "Defending: if your king isn't cut off, bring it to the pawn."),
    "philidor": ("Defending: keep your rook on your third rank until the pawn advances, then check from behind.",
                 "Defending: keep your king in front of the pawn; a passive rook on the back rank usually loses.",
                 "Winning: if the defending rook is passive, bring your king up beside the pawn and cut the king off."),
    "race": ("Count: how many moves does each pawn need to queen? Who moves first?",
             "If both queen, look for the first check: a new queen can often be won with a skewer.",
             "Can your king step into the square of the enemy pawn and still let your own pawn run?"),
    "qpawns": ("Stop the most advanced pawn first: put the queen in front of it or pin it.",
               "Use checks to gain time, then bring your king; the queen alone can't always win against connected pawns.",
               "Take pawns only when the capture is safe and doesn't leave another pawn free to run."),
}


def _gen_study(row) -> Study:
    fam = drills.FAMILIES.get(row["family"], {})
    meta = json.loads(row["meta"] or "{}")
    goal = row["goal"]
    verb = {"mate": "Mate", "win": "Win it", "draw": "Hold the draw"}[goal]
    optimal = meta.get("optimal")
    if optimal:
        about = (f"Perfect play mates in {optimal} moves; you have {meta['max_moves']}, so every move should "
                 "tighten the box.")
    elif meta.get("from_quiz"):
        about = "You answered the question; now prove it on the board."
    else:
        about = "A random position of this kind, checked with the tablebase."
    return Study(
        id=row["id"], title=f"{fam.get('title', 'Endgame')}: new position", fen=row["fen"], goal=goal,
        summary=f"{verb}. {about}",
        ideas=GEN_IDEAS.get(row["family"], ("Play actively with your king.",)),
        hints=("What is the most active move for your king?", "Check what your opponent threatens first."),
        difficulty=2, max_moves=meta.get("max_moves") or 40, hold_moves=15,
        source="Generated · tablebase checked",
    )


def _conversions(con) -> dict[str, dict]:
    from server.cache import cached
    return {p["id"]: p for p in cached(con, "conversion.find", None, lambda: conversion.find(con))}


def _conv_study(p: dict) -> Study:
    return Study(
        id=p["id"], title=f"vs {p['opponent']}, {p['date']} (move {p['move_no']})", fen=p["fen"], goal="convert",
        summary=conversion.summary_text(p), ideas=conversion.IDEAS,
        hints=("What is your opponent threatening right now?", "Which trade makes your extra material count?"),
        difficulty=2, max_moves=conversion.MAX_MOVES, hold_moves=15,
        source=f"Your game ({p['speed']}) · engine",
    )


def get_study(con, study_id: str) -> Study:
    if study_id in STUDIES:
        return STUDIES[study_id]
    if study_id.startswith("conv-"):
        p = _conversions(con).get(study_id)
        if p:
            return _conv_study(p)
    if study_id.startswith("gen-"):
        row = con.execute("SELECT * FROM endgame_generated WHERE id=? AND kind='play'", (study_id,)).fetchone()
        if row:
            return _gen_study(row)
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
            "due": reviewed(s.id) and bool(p.get("due")) and p["due"] <= date.today().isoformat()}


@router.get("/books")
def books(con=Depends(db)):
    """Classic positions the path doesn't cover (by book), then the endings from my games (id "mine")."""
    prog = _progress(con)
    out = []
    for b in BOOKS:
        studies = [_summary(s, prog) for s in b.studies if s.id not in RETIRED]
        if studies:
            out.append({"id": b.id, "title": b.title, "description": b.description, "studies": studies})
    mine = [_mine_study(r) for r in con.execute("SELECT * FROM endgame_mine ORDER BY date DESC")]
    out.append({"id": "mine", "title": "From my games",
                "description": "Endings from your own games where the result slipped away. "
                               "New ones are added automatically after each sync and engine pass.",
                "studies": [_summary(s, prog) for s in mine]})
    return out


@router.get("/studies/{study_id}")
def study(study_id: str, con=Depends(db)):
    s = get_study(con, study_id)
    d = s.to_dict()
    d["progress"] = _progress(con).get(s.id, {})
    d["variant_family"] = _family_of(con, s.id) if s.id not in RETIRED else None   # "New position like this"
    d["retired_to"] = RETIRED.get(s.id)                  # the path topic that replaced this study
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
    if not reviewed(a.study_id):
        pass                                  # path topics and generated positions keep no schedule of their own
    elif a.mode == "test" and a.result != "abandoned":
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


# ---------------------------------------------------------------- variety: quizzes and new positions
def _family_of(con, study_id: str) -> str | None:
    if study_id in drills.STUDY_TO_FAMILY:
        return drills.STUDY_TO_FAMILY[study_id]
    if study_id.startswith("gen-"):
        r = con.execute("SELECT family FROM endgame_generated WHERE id=?", (study_id,)).fetchone()
        return r["family"] if r else None
    return None


@router.get("/conversion")
def conversion_list(con=Depends(db)):
    """Winning positions from my games that I didn't win, with my practice progress on each."""
    prog = _progress(con)
    out = []
    for p in _conversions(con).values():
        s = _summary(_conv_study(p), prog)
        out.append({**p, "progress": s["progress"], "mastered": s["mastered"], "due": s["due"], "summary": s["summary"]})
    return out


class QuizAnswer(BaseModel):
    answer: str
    prove: bool = False      # a test: play out my answer, not the right one (and learn which it was afterwards)


@router.post("/quiz/{qid}/answer")
def quiz_answer(qid: str, a: QuizAnswer, con=Depends(db)):
    """The endgame path's judging step: check the answer (positions come from /api/practice/endgames/{topic}/next).
    With `prove`, the play-out is the side and goal my answer commits me to; the page keeps the verdict hidden
    until it's played."""
    r = con.execute("SELECT * FROM endgame_generated WHERE id=? AND kind='quiz'", (qid,)).fetchone()
    if not r:
        raise HTTPException(404, "no such quiz")
    meta = json.loads(r["meta"])
    correct = a.answer.lower() == meta["answer"].lower()
    play_id, goal = meta["play_id"], meta["task_goal"]
    if a.prove:
        got = drills.proof_play(con, r, a.answer)
        if got is None:
            raise HTTPException(503, "Couldn't set up the play-out (the tablebase may be busy); try again.")
        play_id, _, goal = got
    con.execute("INSERT INTO endgame_quiz_attempts (quiz_id, family, answer, correct) VALUES (?,?,?,?)",
                (qid, r["family"], a.answer, int(correct)))
    con.commit()
    return {"correct": correct, "answer": meta["answer"], "explanation": meta["explanation"], "zone": meta["zone"],
            "marks": meta.get("marks") or {}, "play_id": play_id, "task_goal": goal}


@router.post("/variant/{study_id}")
def new_variant(study_id: str, con=Depends(db)):
    fam = _family_of(con, study_id)
    if not fam:
        raise HTTPException(400, "no variants for this study")
    gid = drills.variant(con, fam)
    if not gid:
        raise HTTPException(503, "Couldn't build a checked position right now; try again.")
    return {"id": gid}
