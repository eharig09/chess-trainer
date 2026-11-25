"""Endgame coach: judges my moves, picks the opponent's replies, and decides when a study is passed.

Uses the Lichess tablebase (perfect play, ≤7 pieces) and falls back to Stockfish for bigger positions.
All outcomes are from *my* point of view: win / draw / loss.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field

import chess

from analysis import tablebase
from analysis.common import win_pct
from analysis.engine import ensure_evals

RANK = {"loss": 0, "draw": 1, "win": 2}
CONVERTED_WIN = 97.0        # "convert" goal: engine win chance ...
CONVERTED_LEAD = 5          # ... with at least this material lead
ENGINE_NODES = 500_000
PIECE_VALUE = {chess.QUEEN: 9, chess.ROOK: 5, chess.BISHOP: 3, chess.KNIGHT: 3, chess.PAWN: 1}


def _invert(o: str | None) -> str | None:
    return {"win": "loss", "loss": "win", "draw": "draw"}.get(o) if o else None


def _win_for(cp, mate, me: chess.Color) -> float:
    w = win_pct(cp, mate)
    return w if me == chess.WHITE else 100 - w


def _outcome_from_win(w: float) -> str:
    return "win" if w >= 80 else "loss" if w <= 20 else "draw"


@dataclass
class MoveInfo:
    uci: str
    san: str
    outcome: str | None          # for me, after this move
    dtm: int | None = None       # plies to mate for me after the move (+ = I mate)
    dtz: int | None = None
    win: float | None = None     # engine win% for me


@dataclass
class Assessment:
    source: str                  # tablebase | engine
    outcome: str | None
    dtm: int | None = None
    win: float | None = None
    moves: dict[str, MoveInfo] = field(default_factory=dict)   # only when it's the mover's assessment
    best_uci: str | None = None


def assess(con, board: chess.Board, me: chess.Color) -> Assessment:
    e = tablebase.probe(con, board)
    if e:
        sign = 1 if board.turn == me else -1
        a = Assessment("tablebase", tablebase.outcome_for(e, board, me),
                       dtm=e["dtm"] * sign if e.get("dtm") is not None else None)
        for m in e["moves"]:
            mover_outcome = _invert(tablebase._SIMPLE.get(m.get("category") or "unknown"))
            mine = mover_outcome if board.turn == me else _invert(mover_outcome)
            # move dtm/dtz are from the opponent-after-move's view; flip to the mover, then to me
            dtm = -m["dtm"] * sign if m.get("dtm") is not None else None
            dtz = -m["dtz"] * sign if m.get("dtz") is not None else None
            a.moves[m["uci"]] = MoveInfo(m["uci"], m["san"], mine, dtm, dtz)
        a.best_uci = e["moves"][0]["uci"] if e["moves"] else None
        return a
    ensure_evals(con, [board.epd()], nodes=ENGINE_NODES, multipv=3)
    r = con.execute("SELECT cp, mate, best_uci, multipv FROM evals WHERE epd=?", (board.epd(),)).fetchone()
    w = _win_for(r["cp"], r["mate"], me)
    a = Assessment("engine", _outcome_from_win(w), win=w, best_uci=r["best_uci"])
    for ln in json.loads(r["multipv"] or "[]"):
        mv = chess.Move.from_uci(ln["uci"])
        lw = _win_for(ln["cp"], ln["mate"], me)
        a.moves[ln["uci"]] = MoveInfo(ln["uci"], board.san(mv), _outcome_from_win(lw), win=lw)
    return a


def _move_info(con, board: chess.Board, move: chess.Move, me: chess.Color, a: Assessment) -> MoveInfo:
    if move.uci() in a.moves:
        return a.moves[move.uci()]
    after = board.copy()
    after.push(move)
    b = assess(con, after, me)
    return MoveInfo(move.uci(), board.san(move), b.outcome, dtm=b.dtm, win=b.win)


def distance_text(outcome: str | None, dtm: int | None) -> str:
    if outcome == "win" and dtm:
        return f"mate in {(abs(dtm) + 1) // 2}"
    if outcome == "loss" and dtm:
        return f"you get mated in {(abs(dtm) + 1) // 2}"
    return {"win": "winning", "draw": "a draw", "loss": "losing"}.get(outcome or "", "unclear")


def judge(con, board: chess.Board, move: chess.Move, me: chess.Color) -> dict:
    """Verdict on my move: best | good | inaccuracy | mistake, with a short coaching line."""
    a = assess(con, board, me)
    info = _move_info(con, board, move, me, a)
    best = a.moves.get(a.best_uci) if a.best_uci else None
    best_san = best.san if best else None
    before, after = a.outcome, info.outcome
    v = {"san": board.san(move), "best_san": best_san, "best_uci": a.best_uci, "outcome_before": before,
         "outcome_after": after, "source": a.source}

    if before and after and RANK[after] < RANK[before]:
        v["kind"] = "mistake"
        v["text"] = {("win", "draw"): "That lets the win slip: the position is now a draw.",
                     ("win", "loss"): "That turns a win into a loss!",
                     ("draw", "loss"): "That loses: the draw is gone."}[(before, after)]
        return v

    if before == "win":
        if a.source == "tablebase" and best and info.dtm is not None and best.dtm is not None:
            extra = info.dtm - best.dtm                       # extra plies to mate
            dist = distance_text("win", info.dtm)
            if extra <= 0:
                v["kind"], v["text"] = "best", f"Best move: {dist}."
            elif extra <= 6:
                v["kind"], v["text"] = "good", f"Good, still winning ({dist}; best was {best_san}, a bit faster)."
            else:
                v["kind"], v["text"] = "inaccuracy", (f"Still winning, but much slower: {dist} instead of "
                                                      f"{distance_text('win', best.dtm)}. Best was {best_san}.")
        elif a.source == "tablebase":
            same = info.uci == a.best_uci
            v["kind"], v["text"] = ("best", "Best move. Still winning.") if same else ("good", "Still winning.")
        else:
            drop = (best.win if best and best.win is not None else a.win or 0) - (info.win or 0)
            if drop <= 3:
                v["kind"], v["text"] = "best", "Excellent: the engine agrees."
            elif drop <= 10:
                v["kind"], v["text"] = "good", f"Good, still winning (engine slightly preferred {best_san})."
            else:
                v["kind"], v["text"] = "inaccuracy", f"Still winning, but {best_san} was much stronger."
        return v

    if before == "draw":
        holding = [m for m in a.moves.values() if m.outcome == "draw"] if a.source == "tablebase" else []
        if a.source == "tablebase" and len(holding) == 1:
            v["kind"], v["text"] = "best", "The only move that holds. Well found!"
        else:
            v["kind"], v["text"] = "good", "Holds the draw."
        return v

    v["kind"], v["text"] = "good", "Fighting on."
    return v


def choose_reply(con, board: chess.Board, me: chess.Color, scripted: chess.Move | None = None) -> chess.Move | None:
    """Opponent's move: the book reply if it's just as good, otherwise perfect/strongest defence."""
    if board.is_game_over():
        return None
    a = assess(con, board, not me)   # from the opponent's point of view
    if scripted and scripted in board.legal_moves:
        if a.source == "engine":
            return scripted
        best_outcome = a.moves[a.best_uci].outcome if a.best_uci in a.moves else None
        info = a.moves.get(scripted.uci())
        if info and info.outcome == best_outcome:
            return scripted
    if a.best_uci:
        best = chess.Move.from_uci(a.best_uci)
        if a.source == "tablebase" and best.promotion and best.promotion != chess.QUEEN:
            # equal results: promote to a queen like a human would, rather than an odd underpromotion
            target = a.moves[a.best_uci].outcome
            for u, info in a.moves.items():
                mv = chess.Move.from_uci(u)
                if mv.promotion == chess.QUEEN and info.outcome == target:
                    return mv
        return best
    return next(iter(board.legal_moves))


def material(board: chess.Board, color: chess.Color) -> int:
    return sum(len(board.pieces(pt, color)) * v for pt, v in PIECE_VALUE.items())


def heavy_count(board: chess.Board, color: chess.Color) -> int:
    return len(board.pieces(chess.QUEEN, color)) + len(board.pieces(chess.ROOK, color))


def status(con, board: chess.Board, start: chess.Board, me: chess.Color, goal: str, my_moves: int,
           max_moves: int, hold_moves: int) -> tuple[str, str]:
    """('ongoing'|'success'|'failed', explanation) after the latest ply."""
    if board.is_checkmate():
        if board.turn != me:
            return ("success", "Checkmate!") if goal in ("mate", "win") else ("success", "Checkmate, even better than a draw!")
        return "failed", "You were checkmated."
    drawn = (board.is_stalemate() and "Stalemate.") or (board.is_insufficient_material() and "Insufficient material.") \
        or (board.is_repetition(3) and "Threefold repetition.") or (board.is_fifty_moves() and "Fifty-move rule.")
    if drawn:
        return ("success", f"Draw secured: {drawn.lower()}") if goal == "draw" else ("failed", f"{drawn} The game is drawn.")

    opp = not me
    if goal == "draw":
        # holding is enough once the opponent can no longer win, or after surviving long enough
        if material(board, opp) == 0 or (not board.pieces(chess.PAWN, opp) and material(board, opp) <= 3):
            return "success", "Draw secured: your opponent has no winning material left."
        if my_moves >= hold_moves:
            a = assess(con, board, me)
            if a.outcome in ("draw", "win"):
                return "success", f"You held for {hold_moves} moves. The draw is safe."
        return "ongoing", ""

    if goal == "convert":
        # converted once the advantage is decisive: a tablebase win, or a big material lead the engine calls won
        a = assess(con, board, me)
        lead = material(board, me) - material(board, opp)
        if a.source == "tablebase" and a.outcome == "win":
            return "success", "Converted: the tablebase says this is a win."
        if a.source == "engine" and (a.win or 0) >= CONVERTED_WIN and lead >= CONVERTED_LEAD:
            return "success", f"Converted: you're {lead} points up and the engine gives you {round(a.win)}%."
        if material(board, opp) == 0:
            return "success", "Converted: only a bare king is left."
        if my_moves >= max_moves:
            return "failed", f"Move limit reached ({max_moves} moves) before the win was secure."
        return "ongoing", ""

    if my_moves >= max_moves:
        return "failed", f"Move limit reached ({max_moves} moves)."
    if goal == "win":
        a = None
        bare = material(board, opp) == 0
        promoted = heavy_count(board, me) > heavy_count(start, me)
        if bare or promoted:
            a = assess(con, board, me)
            if a.outcome == "win":
                return "success", ("Won: only a bare king is left; mating from here is routine." if bare
                                   else "Promoted with a winning position. Well done!")
    return "ongoing", ""
