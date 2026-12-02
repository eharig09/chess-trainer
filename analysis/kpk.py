"""King and pawn against king, solved on the spot: win or draw for every position, no tablebase lookups.

The endgame drills generate many king-and-pawn positions and keep the few worth asking about (a close count, a king
in the way, a position where who moves decides). Asking the online tablebase about each candidate is slow and gets
rate limited, so this solves the whole ending once (about 400,000 positions, a few seconds) and answers from memory.

Retrograde analysis with a white pawn (a black pawn is handled by mirroring the board): start from the positions
White wins at once (a pawn that promotes safely, mate), then work backwards. A White-to-move position is won if one
move reaches a won position; a Black-to-move position is won once every Black move does. Everything never reached
is a draw. Same idea as Stockfish's KPK bitbase.
"""
from __future__ import annotations

import threading
from collections import deque

import chess

WIN, DRAW = 1, 2
_WHITE, _BLACK = 0, 1
_db: bytearray | None = None
_lock = threading.Lock()


def _idx(stm: int, p: int, wk: int, bk: int) -> int:
    return ((stm * 64 + p) * 64 + wk) * 64 + bk


_NEIGHBOURS = [list(chess.SquareSet(chess.BB_KING_ATTACKS[s])) for s in range(64)]
_PAWN_ATTACKS = [chess.BB_PAWN_ATTACKS[chess.WHITE][s] for s in range(64)]


def _near(a: int, b: int) -> bool:
    return chess.square_distance(a, b) <= 1


def _valid(stm: int, p: int, wk: int, bk: int) -> bool:
    if not 1 <= p >> 3 <= 6 or p in (wk, bk) or wk == bk or _near(wk, bk):
        return False
    return stm == _BLACK or not _PAWN_ATTACKS[p] & (1 << bk)      # Black isn't in check with White to move


def _solve() -> bytearray:
    db = bytearray(2 * 64 ** 3)           # 0: unknown (or not a legal position), WIN, DRAW
    left = {}                             # Black to move: Black moves not yet known to lose
    queue: deque[int] = deque()
    for p in range(8, 56):
        for wk in range(64):
            for bk in range(64):
                if _valid(_WHITE, p, wk, bk):
                    i = _idx(_WHITE, p, wk, bk)
                    t = p + 8
                    if t >> 3 == 7 and t not in (wk, bk) and (not _near(bk, t) or _near(wk, t)):
                        db[i] = WIN       # promotes and the new queen can't be taken
                        queue.append(i)
                    elif not _white_moves(p, wk, bk):
                        db[i] = DRAW      # stalemate
                if _valid(_BLACK, p, wk, bk):
                    i = _idx(_BLACK, p, wk, bk)
                    if _near(bk, p) and not _near(wk, p):
                        db[i] = DRAW      # takes the pawn
                        continue
                    n = sum(1 for s in _NEIGHBOURS[bk] if _black_can_go(s, p, wk))
                    if n == 0:
                        db[i] = WIN if _PAWN_ATTACKS[p] & (1 << bk) else DRAW
                        if db[i] == WIN:
                            queue.append(i)
                    else:
                        left[i] = n
    while queue:
        i = queue.popleft()
        stm, rest = divmod(i, 64 ** 3)
        p, rest = divmod(rest, 64 * 64)
        wk, bk = divmod(rest, 64)
        if stm == _BLACK:                 # White just moved into this won position: that White position is won
            for j in _white_predecessors(p, wk, bk):
                if not db[j]:
                    db[j] = WIN
                    queue.append(j)
        else:                             # Black just moved into it: one fewer way out for that Black position
            for prev in _NEIGHBOURS[bk]:
                if prev in (wk, p) or _near(prev, wk) or not _valid(_BLACK, p, wk, prev):
                    continue
                j = _idx(_BLACK, p, wk, prev)
                if db[j] or j not in left:
                    continue
                left[j] -= 1
                if left[j] == 0:
                    db[j] = WIN
                    queue.append(j)
    for p in range(8, 56):
        for wk in range(64):
            for bk in range(64):
                for stm in (_WHITE, _BLACK):
                    i = _idx(stm, p, wk, bk)
                    if not db[i] and _valid(stm, p, wk, bk):
                        db[i] = DRAW
    return db


def _black_can_go(s: int, p: int, wk: int) -> bool:
    return s != wk and s != p and not _near(s, wk) and not _PAWN_ATTACKS[p] & (1 << s)


def _white_moves(p: int, wk: int, bk: int) -> bool:
    if any(s != p and not _near(s, bk) for s in _NEIGHBOURS[wk]):
        return True
    return p + 8 not in (wk, bk)


def _white_predecessors(p: int, wk: int, bk: int):
    """White-to-move positions with a move to (p, wk, bk) with Black to move."""
    for prev in _NEIGHBOURS[wk]:          # the king came from a neighbouring square
        if prev not in (p, bk) and not _near(prev, bk) and _valid(_WHITE, p, prev, bk):
            yield _idx(_WHITE, p, prev, bk)
    back = p - 8                          # the pawn came from one square back, or two from its starting square
    if back >> 3 >= 1 and back not in (wk, bk) and _valid(_WHITE, back, wk, bk):
        yield _idx(_WHITE, back, wk, bk)
    if p >> 3 == 3 and back not in (wk, bk) and p - 16 not in (wk, bk) and _valid(_WHITE, p - 16, wk, bk):
        yield _idx(_WHITE, p - 16, wk, bk)


def _table() -> bytearray:
    global _db
    with _lock:
        if _db is None:
            _db = _solve()
        return _db


def warm() -> None:
    """Solve now (in the background at startup), so the first drill doesn't wait for it."""
    _table()


def is_kpk(b: chess.Board) -> bool:
    pawns = b.pieces(chess.PAWN, chess.WHITE) | b.pieces(chess.PAWN, chess.BLACK)
    return chess.popcount(b.occupied) == 3 and len(pawns) == 1


def outcome(b: chess.Board, color: chess.Color) -> str | None:
    """win / draw / loss for `color` in a king-and-pawn-against-king position (None for anything else)."""
    if not is_kpk(b):
        return None
    pawn_side = chess.WHITE if b.pieces(chess.PAWN, chess.WHITE) else chess.BLACK
    n = b if pawn_side == chess.WHITE else b.mirror()
    p = next(iter(n.pieces(chess.PAWN, chess.WHITE)))
    stm = _WHITE if n.turn == chess.WHITE else _BLACK
    if not _valid(stm, p, n.king(chess.WHITE), n.king(chess.BLACK)):
        return None
    if n.turn == chess.BLACK and _near(n.king(chess.BLACK), p) and not _near(n.king(chess.WHITE), p):
        return "draw"
    v = _table()[_idx(stm, p, n.king(chess.WHITE), n.king(chess.BLACK))]
    if v == DRAW:
        return "draw"
    return "win" if color == pawn_side else "loss"
