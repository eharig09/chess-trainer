"""Thinking-routine drill and calculation worksheet, graded from the board and the engine.

Routine (the plan's four in-game questions, on positions from my games):
  1 changed     What did the opponent's last move change?  -> click my pieces it newly attacks
                (also shown: what they threaten, from a null-move engine probe)
  2 checks      Find every legal check, for me and for my opponent
  3 candidates  Two or three reasonable moves                -> engine grades each
  4 hanging     Is anything hanging? Click every piece en prise (either side)
  5 move        Play the move                                 -> engine grades it

Calculation worksheet (no moving pieces): candidates, a main line typed in SAN, the opponent's best
defence and an evaluation of the final position; each part graded by the engine.
"""
from __future__ import annotations

import json
import re

import chess

from analysis.common import win_pct
from analysis.engine import ensure_evals

OK_LOSS = 8.0               # a move within this many win-% of the best is "reasonable"
NODES = 300_000
VALUE = {chess.PAWN: 1, chess.KNIGHT: 3, chess.BISHOP: 3, chess.ROOK: 5, chess.QUEEN: 9, chess.KING: 100}
NAME = {chess.PAWN: "pawn", chess.KNIGHT: "knight", chess.BISHOP: "bishop", chess.ROOK: "rook",
        chess.QUEEN: "queen", chess.KING: "king"}
CALC_SESSION_MIN_SECONDS = 15 * 60   # a calculation session counts toward the plan at 15 min ...
CALC_SESSION_MIN_WORKSHEETS = 3      # ... or three worksheets
EVAL_BUCKETS = [("winning", 80), ("better", 60), ("equal", 40), ("worse", 20), ("losing", -1)]


# ---------------------------------------------------------------------------------------- engine helpers
def _eval(con, board: chess.Board, multipv: int = 1) -> dict | None:
    if board.is_checkmate():
        return {"cp": None, "mate": -1 if board.turn == chess.WHITE else 1, "best": None, "lines": []}
    if board.is_stalemate() or board.is_insufficient_material():
        return {"cp": 0, "mate": None, "best": None, "lines": []}
    ensure_evals(con, [board.epd()], nodes=NODES, multipv=multipv)
    r = con.execute("SELECT cp, mate, best_uci, multipv FROM evals WHERE epd=?", (board.epd(),)).fetchone()
    if not r:
        return None
    return {"cp": r["cp"], "mate": r["mate"], "best": r["best_uci"], "lines": json.loads(r["multipv"] or "[]")}


def win_for(e: dict | None, color: chess.Color) -> float | None:
    if not e or (e["cp"] is None and e["mate"] is None):
        return None
    w = win_pct(e["cp"], e["mate"])
    return w if color == chess.WHITE else 100 - w


def judge_move(con, board: chess.Board, mv: chess.Move, best_win: float | None = None) -> dict:
    """How good `mv` is for the side to move: win% after it and the loss vs the best move."""
    me = board.turn
    if best_win is None:
        best_win = win_for(_eval(con, board), me)
    after = board.copy()
    after.push(mv)
    w = win_for(_eval(con, after), me)
    loss = None if w is None or best_win is None else max(0.0, best_win - w)
    return {"uci": mv.uci(), "san": board.san(mv), "win": None if w is None else round(w, 1),
            "loss": None if loss is None else round(loss, 1), "ok": loss is not None and loss <= OK_LOSS}


def best_moves(con, board: chess.Board, n: int = 3) -> list[dict]:
    e = _eval(con, board, multipv=3)
    out = []
    for line in (e or {}).get("lines", [])[:n]:
        mv = chess.Move.from_uci(line["uci"])
        out.append({"uci": line["uci"], "san": board.san(mv), "win": round(win_for(line, board.turn), 1)})
    return out


# ---------------------------------------------------------------------------------------- routine steps
def _attackers(board: chess.Board, by: chess.Color, sq: chess.Square) -> set[int]:
    return set(board.attackers(by, sq))


def newly_attacked(before: chess.Board, after: chess.Board, me: chess.Color) -> list[chess.Square]:
    """My pieces that the opponent's last move attacked anew (new attacker, discovered attack or check)."""
    opp = not me
    out = []
    for sq, piece in after.piece_map().items():
        if piece.color != me:
            continue
        new = _attackers(after, opp, sq)
        if not new:
            continue
        old = _attackers(before, opp, sq) if before.piece_at(sq) == piece else set()
        # the moved piece's new square counts as a new attacker even if it attacked from elsewhere before
        if new - old:
            out.append(sq)
    return out


def threat(con, board: chess.Board) -> dict | None:
    """What the opponent would play if it were their move again (null-move probe)."""
    if board.is_check():
        return None
    me = board.turn
    null = board.copy()
    null.push(chess.Move.null())
    if null.is_check() or not any(null.legal_moves):
        return None
    e = _eval(con, null)
    if not e or not e["best"]:
        return None
    now = win_for(_eval(con, board), me)
    if_pass = win_for(e, me)
    if now is None or if_pass is None:
        return None
    mv = chess.Move.from_uci(e["best"])
    swing = now - if_pass
    return {"uci": e["best"], "san": null.san(mv), "swing": round(swing, 1), "real": swing >= 10}


def hanging(board: chess.Board) -> list[chess.Square]:
    """Pieces (either side, not kings) attacked and undefended, or attacked by a cheaper piece."""
    out = []
    for sq, p in board.piece_map().items():
        if p.piece_type == chess.KING:
            continue
        att = board.attackers(not p.color, sq)
        if not att:
            continue
        defenders = board.attackers(p.color, sq)
        cheapest = min(VALUE[board.piece_type_at(a)] for a in att)
        if not defenders or cheapest < VALUE[p.piece_type]:
            out.append(sq)
    return out


def checks(board: chess.Board) -> list[chess.Move]:
    return [m for m in board.legal_moves if board.gives_check(m)]


def flipped(board: chess.Board) -> chess.Board | None:
    """Same position with the other side to move (for 'your opponent's checks'); None if illegal."""
    if board.is_check():
        return None
    b = board.copy()
    b.push(chess.Move.null())
    return None if b.is_check() else b


def describe_sq(board: chess.Board, sq: chess.Square) -> str:
    p = board.piece_at(sq)
    return f"{NAME[p.piece_type]} on {chess.square_name(sq)}" if p else chess.square_name(sq)


def grade_set(picked: list[str], truth: list[chess.Square]) -> dict:
    want = {chess.square_name(s) for s in truth}
    got = set(picked)
    hit = got & want
    score = 1.0 if not want and not got else (len(hit) / max(len(want | got), 1))
    return {"correct": sorted(want), "found": sorted(hit), "missed": sorted(want - got), "extra": sorted(got - want),
            "score": round(score, 2)}


# ---------------------------------------------------------------------------------------- worksheet
_TOK = re.compile(r"^(\d+\.+)?(.*?)[!?]*$")


def parse_moves(board: chess.Board, text: str, sequence: bool) -> tuple[list[chess.Move], str | None]:
    """SAN tokens from text. sequence=True plays them one after another; else all from the same position."""
    b, out = board.copy(), []
    for raw in re.split(r"[\s,;]+", text.strip()):
        if not raw:
            continue
        m = _TOK.match(raw)
        tok = (m.group(2) if m else raw).strip()
        if not tok or re.fullmatch(r"\d+\.*", tok):
            continue
        try:
            mv = b.parse_san(tok)
        except ValueError:
            where = f"move {len(out) + 1}" if sequence else f"'{raw}'"
            return out, f"{raw} isn't legal there ({where})."
        out.append(mv)
        if sequence:
            b.push(mv)
    return out, None


def bucket(w: float) -> str:
    return next(name for name, lo in EVAL_BUCKETS if w > lo or name == "losing")


def grade_worksheet(con, fen: str, candidates: str, line: str, defence: str, evaluation: str) -> dict:
    board = chess.Board(fen)
    me = board.turn
    top = best_moves(con, board)
    best_win = top[0]["win"] if top else None
    out: dict = {"engine_best": top}

    # candidates
    cands, err = parse_moves(board, candidates, sequence=False)
    judged = [judge_move(con, board, mv, best_win) for mv in cands]
    has_best = bool(top) and any(j["uci"] == top[0]["uci"] for j in judged)
    out["candidates"] = {"moves": judged, "error": err, "has_best": has_best,
                         "score": round((0.5 * has_best + 0.5 * (sum(j["ok"] for j in judged) / len(judged))) if judged else 0, 2)}

    # main line, ply by ply
    seq, err = parse_moves(board, line, sequence=True)
    plies, b = [], board.copy()
    for i, mv in enumerate(seq):
        mover_is_me = b.turn == me
        bm = best_moves(con, b, 1)
        j = judge_move(con, b, mv, bm[0]["win"] if bm else None)
        j.update(mine=mover_is_me, best_san=bm[0]["san"] if bm else None, best_uci=bm[0]["uci"] if bm else None)
        plies.append(j)
        b.push(mv)
    end_win = win_for(_eval(con, b), me) if seq else None
    out["line"] = {"plies": plies, "error": err, "legal": err is None and bool(seq),
                   # a move that can't be played counts as a wrong move: the line broke down there
                   "score": round(sum(p["ok"] for p in plies) / (len(plies) + (1 if err else 0)), 2) if plies else 0,
                   "end_win": None if end_win is None else round(end_win, 1)}

    # opponent's best defence to my first move of the line
    d = {"score": 0, "given": None, "engine": None}
    if seq:
        after1 = board.copy()
        after1.push(seq[0])
        if after1.is_game_over():
            d["na"] = True               # nothing to defend: mate or stalemate
        eng = best_moves(con, after1, 1) if not after1.is_game_over() else []
        d["engine"] = eng[0]["san"] if eng else None
        dm, derr = parse_moves(after1, defence, sequence=False) if defence.strip() else ([], None)
        if derr:
            d["error"] = derr
        if dm:
            jd = judge_move(con, after1, dm[0], eng[0]["win"] if eng else None)
            d["given"] = jd["san"]
            d["exact"] = bool(eng) and dm[0].uci() == eng[0]["uci"]
            d["ok"] = jd["ok"]
            d["score"] = 1.0 if d["exact"] else 0.5 if jd["ok"] else 0
    out["defence"] = d

    # evaluation at the end of my line (or of the position, without a line)
    target = end_win if end_win is not None else best_win
    e = {"given": evaluation or None, "engine": bucket(target) if target is not None else None,
         "win": None if target is None else round(target, 1), "score": 0}
    if evaluation and e["engine"]:
        names = [n for n, _ in EVAL_BUCKETS]
        gap = abs(names.index(evaluation) - names.index(e["engine"]))
        e["score"] = 1.0 if gap == 0 else 0.5 if gap == 1 else 0
    out["evaluation"] = e
    parts = [out["candidates"]["score"], out["line"]["score"], e["score"]] + ([] if d.get("na") else [d["score"]])
    out["score"] = round(sum(parts) / len(parts), 2)
    return out


def week_calc_sessions(con, a: str, b: str) -> int:
    """Calculation sessions in [a, b] that count toward the plan's weekly target (a day of book calculation is one)."""
    from analysis import books
    return len(books.calc_days(con, a, b)) + con.execute(
        """SELECT COUNT(*) FROM drill_sessions WHERE kind='calc' AND substr(started_at,1,10) BETWEEN ? AND ?
           AND (seconds >= ? OR attempted >= ?)""",
        (a, b, CALC_SESSION_MIN_SECONDS, CALC_SESSION_MIN_WORKSHEETS)).fetchone()[0]
