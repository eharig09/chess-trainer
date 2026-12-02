"""Endgame variety: random positions per concept, checked against the tablebase.

Two uses:
  quiz     "Can it be done?" questions (can the king catch the pawn? win or draw?), with the answer from the
           tablebase, an explanation and a board overlay (the pawn's square, key squares)
  variant  a fresh position for a study ("new position like this"), with the goal decided by the tablebase

Every generated position is stored (endgame_generated), so it can be played out with the coach like any study
(id "gen-…"). When the side to move isn't the side with the task, the opponent's best tablebase move is
played first, so I always start with my move.
"""
from __future__ import annotations

import hashlib
import json
import random

import chess

from analysis import kpk
from analysis import tablebase as tb

FAMILIES = {
    "square": {"title": "The square of the pawn", "question": "Can the defender hold the draw?",
               "options": ["Yes", "No"], "study": "kp-square"},
    "kp": {"title": "King and pawn vs king", "question": "Win or draw?", "options": ["Win", "Draw"],
           "study": "kp-key"},
    "rookpawn": {"title": "Rook pawn", "question": "Win or draw?", "options": ["Win", "Draw"], "study": "kp-rookpawn"},
    "qp": {"title": "Queen vs pawn on the 7th", "question": "Win or draw?", "options": ["Win", "Draw"], "study": "q-vs-dpawn"},
    "mate_kq": {"title": "Mate with king and queen", "study": "mate-kq"},
    "mate_kr": {"title": "Mate with king and rook", "study": "mate-kr"},
    "lucena": {"title": "Rook ending: pawn on the 7th", "question": "Win or draw?", "options": ["Win", "Draw"],
               "study": "rook-lucena"},
    "philidor": {"title": "Rook ending: king in front", "question": "Win or draw?", "options": ["Win", "Draw"],
                 "study": "rook-philidor"},
    # teaching mini-games (played with the coach like any generated study)
    "race": {"title": "Pawn race"},
    "qpawns": {"title": "Queen against pawns"},
}
QUIZ_FAMILIES = ["square", "kp", "rookpawn", "qp", "lucena", "philidor"]
STUDY_TO_FAMILY = {v["study"]: k for k, v in FAMILIES.items() if v.get("study")}
OUTCOME_FAMILIES = ["race"]          # the goal follows from the tablebase, for whichever side has the task
STUDY_TO_FAMILY.update({"kp-sixth": "kp", "kp-opposition": "kp"})


def _sq(f: int, r: int) -> chess.Square:
    return chess.square(f, r)


def _cheb(a: chess.Square, b: chess.Square) -> int:
    return chess.square_distance(a, b)


def _legal(b: chess.Board) -> bool:
    return b.is_valid() and not b.is_game_over()


def _rand_sq(rng: random.Random, files=range(8), ranks=range(8)) -> chess.Square:
    return _sq(rng.choice(list(files)), rng.choice(list(ranks)))


# ---------------------------------------------------------------------------------------- generators
def _kpk(rng: random.Random, files, near: bool) -> chess.Board | None:
    """White king + pawn vs black king (mirrored to Black half the time later)."""
    f = rng.choice(list(files))
    r = rng.choice([1, 2, 3, 4, 5])
    pawn = _sq(f, r)
    if near:
        wk = _sq(min(7, max(0, f + rng.choice([-1, 0, 1]))), min(7, max(0, r + rng.choice([-1, 0, 1, 2]))))
        bk = _sq(min(7, max(0, f + rng.choice([-2, -1, 0, 1, 2]))), min(7, r + rng.choice([1, 2, 3, 4])))  # in front
    else:   # square-rule positions: attacker king out of play, defender king somewhere on the other wing
        wk = _sq(7 - f if abs(7 - 2 * f) > 3 else rng.choice([0, 7]), rng.choice([0, 1]))
        bk = _rand_sq(rng, files=range(max(0, f - 6), min(8, f + 7)), ranks=range(max(r, 2), 8))
    if len({pawn, wk, bk}) < 3:
        return None
    b = chess.Board(None)
    b.set_piece_at(pawn, chess.Piece(chess.PAWN, chess.WHITE))
    b.set_piece_at(wk, chess.Piece(chess.KING, chess.WHITE))
    b.set_piece_at(bk, chess.Piece(chess.KING, chess.BLACK))
    b.turn = rng.choice([chess.WHITE, chess.BLACK])
    return b if _legal(b) and _cheb(wk, bk) > 1 else None


def _mirror_colors(b: chess.Board, rng: random.Random) -> chess.Board:
    return b.mirror() if rng.random() < 0.5 else b


# ---------------------------------------------------------------------------------------- the square of the pawn
# Four kinds of position, so counting the square is never the whole question:
#   count     the other king is far away and only the count matters, but it's close: the king is just in time or a
#             move short (a pawn on its starting square can jump two, and who moves changes the count)
#   shoulder  by the count the king gets into the square, but the other king stands in its path and may block it
#   escort    the king is in the square, but the other king is near the pawn: catching up may not be enough
#   reti      the king is outside the square, but its own pawn on the other wing gives it a second target: walking
#             diagonally it chases the pawn and supports its own pawn at the same time (the Réti manoeuvre)
# Relative weights; the ones I judge wrong come up more often (square_weights).
SQUARE_SCENARIOS = {"count": 3.0, "shoulder": 2.5, "escort": 2.0, "reti": 2.5}


def queening_moves(pawn: chess.Square, color: chess.Color) -> int:
    """Moves a pawn needs to queen; from its starting square it can jump two."""
    rel = chess.square_rank(pawn) if color == chess.WHITE else 7 - chess.square_rank(pawn)
    return 5 if rel == 1 else 7 - rel


def queening_square(pawn: chess.Square, color: chess.Color) -> chess.Square:
    return _sq(chess.square_file(pawn), 7 if color == chess.WHITE else 0)


def square_margin(b: chess.Board, pawn: chess.Square, defender: chess.Color) -> int:
    """How many moves the defending king is short of the pawn's square by the count alone (≤ 0: in time).
    With the pawn's side to move the king has to be in the square already (after the push it's one smaller);
    with the defender to move, one step away is enough."""
    pc = not defender
    n = queening_moves(pawn, pc)
    return _cheb(b.king(defender), queening_square(pawn, pc)) - (n + 1 if b.turn == defender else n)


def _pick(rng: random.Random, squares) -> chess.Square | None:
    squares = list(squares)
    return rng.choice(squares) if squares else None


def _kpk_square_board(rng: random.Random, scenario: str, want_saved: bool | None) -> chess.Board | None:
    """White king and pawn against the black king, for the count / shoulder / escort scenarios."""
    turn = rng.choice([chess.WHITE, chess.BLACK])
    f = rng.choice(range(8) if scenario == "count" else range(1, 7))     # rook pawns have their own topic
    r = rng.choice([1, 1, 2, 3, 4, 5] if scenario == "count" else [1, 2, 3, 4])
    pawn, q = _sq(f, r), _sq(f, 7)
    n = 5 if r == 1 else 7 - r
    need = n + 1 if turn == chess.BLACK else n          # king distance to the queening square that's just in time
    # How far inside the square (by the count) the defending king starts. The count scenario is a close call either
    # way; in the others the king is in time by the count and the other king may change that, and a king with a
    # move to spare (or one already in front of the pawn) is likelier to hold.
    if scenario == "count":
        margin = rng.choice([-1, 0, 0, 0] if want_saved else [1, 1, 1, 2] if want_saved is False else [-1, 0, 0, 1, 1, 2])
    elif scenario == "shoulder":
        margin = rng.choice([-2, -1] if want_saved else [-1, 0, 0])
    else:
        margin = rng.choice([-3, -2, -1] if want_saved else [-1, 0])
    in_front = scenario == "escort" and want_saved
    guarded = chess.BB_PAWN_ATTACKS[chess.WHITE][pawn]
    dk = _pick(rng, (s for s in chess.SQUARES if _cheb(s, q) == need + margin and _cheb(s, pawn) >= 2
                     and not chess.BB_SQUARES[s] & guarded and (scenario != "shoulder" or _cheb(s, q) >= 3)
                     and (not in_front or (chess.square_rank(s) > r and abs(chess.square_file(s) - f) <= 1))))
    if dk is None:
        return None
    if scenario == "count":         # out of play: far from the pawn and its queening square, and not in the way
        aks = (s for s in chess.SQUARES if _cheb(s, pawn) >= 4 and _cheb(s, q) >= n + 2 and _cheb(s, dk) >= 3)
    elif scenario == "shoulder":
        # one square from the defending king, between it and the pawn's file; usually nearer the queening square,
        # where it blocks the way, sometimes level with or behind the king, where it only looks as if it does
        lo, hi = sorted((chess.square_file(dk), f))
        ahead = not want_saved or rng.random() < 0.35
        aks = (s for s in chess.SQUARES if _cheb(s, dk) == 2 and (_cheb(s, q) < _cheb(dk, q)) == ahead
               and lo <= chess.square_file(s) <= hi and _cheb(s, pawn) >= 2 + (not ahead))
    else:                           # escort: right next to the pawn or one square away
        aks = (s for s in chess.SQUARES if 1 <= _cheb(s, pawn) <= 2 and _cheb(s, dk) >= 2)
    ak = _pick(rng, (s for s in aks if s not in (pawn, dk)))
    if ak is None:
        return None
    b = chess.Board(None)
    b.set_piece_at(pawn, chess.Piece(chess.PAWN, chess.WHITE))
    b.set_piece_at(ak, chess.Piece(chess.KING, chess.WHITE))
    b.set_piece_at(dk, chess.Piece(chess.KING, chess.BLACK))
    b.turn = turn
    return b if _legal(b) else None


# Réti draws found with the tablebase (Black's king outside the square of White's pawn, saved by its own pawn).
# Random positions of this shape rarely draw, so most Réti questions are one of these nudged by a square: some
# nudges keep the draw and some lose it, which is what makes them worth judging.
RETI_SEEDS = [
    "8/8/8/8/6P1/3p4/6k1/1K6 w - - 0 1", "8/8/8/7P/3p4/1K4k1/8/8 b - - 0 1", "8/8/8/6P1/8/1K1p4/7k/8 b - - 0 1",
    "8/8/8/8/5P2/2p5/K4k2/8 w - - 0 1", "8/8/8/8/3p4/6P1/1K6/7k w - - 0 1", "8/8/8/6P1/3p4/1K6/6k1/8 b - - 0 1",
    "8/8/8/8/2p3P1/8/K4k2/8 w - - 0 1", "8/8/8/8/5P2/K1p5/6k1/8 w - - 0 1", "8/8/8/6P1/1K1p4/5k2/8/8 w - - 0 1",
    "8/8/8/6P1/3p4/5k2/1K6/8 b - - 0 1", "8/8/8/8/2p2P2/8/K4k2/8 b - - 0 1", "8/8/8/7P/3p4/5k2/1K6/8 b - - 0 1",
    "8/8/8/8/8/2p4P/8/K6k b - - 0 1", "8/8/8/8/8/1p3P2/3k4/K7 w - - 0 1", "8/8/8/8/7P/2p5/5k2/K7 w - - 0 1",
    "8/8/8/8/3p2P1/8/2K3k1/8 b - - 0 1", "8/8/8/8/3p3P/8/1K5k/8 b - - 0 1",
    "8/8/8/8/7P/K1p5/8/7k b - - 0 1",           # Réti's own study (1921), seen from the other side
]


def _reti_like(b: chess.Board) -> bool:
    """Still the Réti question: Black's king outside the square of White's pawn, both pawns free to run."""
    wp = next(iter(b.pieces(chess.PAWN, chess.WHITE)), None)
    bp = next(iter(b.pieces(chess.PAWN, chess.BLACK)), None)
    if wp is None or bp is None or not _legal(b):
        return False
    if not 1 <= chess.square_rank(wp) <= 6 or not 1 <= chess.square_rank(bp) <= 6:
        return False
    if abs(chess.square_file(wp) - chess.square_file(bp)) < 3:
        return False
    return square_margin(b, wp, chess.BLACK) >= 1


def _nudged_reti(rng: random.Random) -> chess.Board | None:
    """A Réti seed as it is, or with one piece moved a square (or the other side to move)."""
    b = chess.Board(rng.choice(RETI_SEEDS))
    roll = rng.random()
    if roll < 0.15:
        b.turn = not b.turn
    elif roll < 0.85:
        sq = rng.choice([s for s in chess.SQUARES if b.piece_at(s)])
        piece = b.remove_piece_at(sq)
        b.set_piece_at(rng.choice(list(chess.SquareSet(chess.BB_KING_ATTACKS[sq]))), piece)
        if chess.popcount(b.occupied) < 4:
            return None
    return b if _reti_like(b) else None


def _reti_board(rng: random.Random) -> chess.Board | None:
    """White's pawn runs on one wing and Black's king is outside its square, below it on the pawn's side of the
    board; Black has a pawn of its own on the other wing, higher up, so walking diagonally towards it also climbs
    towards the runner's square. White's king is near Black's pawn and could stop it alone."""
    if rng.random() < 0.7:
        return _nudged_reti(rng)
    turn = chess.BLACK if rng.random() < 0.75 else chess.WHITE
    f = rng.choice([5, 6, 7])
    r = rng.choice([2, 3, 4])                           # 5, 4 or 3 moves to queen
    pawn, q = _sq(f, r), _sq(f, 7)
    need = (7 - r) + (1 if turn == chess.BLACK else 0)
    bp = _sq(rng.choice(range(0, f - 2)), rng.choice([2, 3]))       # 2 or 3 moves to queen, three or more files away
    bq = _sq(chess.square_file(bp), 0)
    dk = _pick(rng, (s for s in chess.SQUARES if _cheb(s, q) - need in (1, 2) and chess.square_rank(s) < chess.square_rank(bp)
                     and chess.square_file(s) >= f - 2 and _cheb(s, pawn) >= 2
                     and not chess.BB_SQUARES[s] & chess.BB_PAWN_ATTACKS[chess.WHITE][pawn]))
    if dk is None:
        return None
    ak = _pick(rng, (s for s in chess.SQUARES if _cheb(s, bp) == 2 and _cheb(s, dk) >= 2 and s != pawn
                     and _cheb(s, bq) <= chess.square_rank(bp)                       # in the square of Black's pawn
                     and not (chess.square_file(s) == chess.square_file(bp) and chess.square_rank(s) < chess.square_rank(bp))))
    if ak is None or len({pawn, dk, bp, ak}) < 4:
        return None
    b = chess.Board(None)
    b.set_piece_at(pawn, chess.Piece(chess.PAWN, chess.WHITE))
    b.set_piece_at(bp, chess.Piece(chess.PAWN, chess.BLACK))
    b.set_piece_at(ak, chess.Piece(chess.KING, chess.WHITE))
    b.set_piece_at(dk, chess.Piece(chess.KING, chess.BLACK))
    b.turn = turn
    return b if _legal(b) else None


def square_board(rng: random.Random, scenario: str, want_saved: bool | None = None) -> tuple[chess.Board, chess.Color] | None:
    """A position for a square scenario and the defending side (whose king has to stop the pawn). Built with a
    white pawn and a black defender, then flipped left-right and switched colour at random."""
    b = _reti_board(rng) if scenario == "reti" else _kpk_square_board(rng, scenario, want_saved)
    if b is None:
        return None
    defender = chess.BLACK
    if rng.random() < 0.5:
        b = b.transform(chess.flip_horizontal)
    if rng.random() < 0.5:
        b, defender = b.mirror(), chess.WHITE
    return b, defender


def _put(b: chess.Board, sq: chess.Square, kind: chess.PieceType, color: chess.Color) -> bool:
    if b.piece_at(sq):
        return False
    b.set_piece_at(sq, chess.Piece(kind, color))
    return True


def _quiet(b: chess.Board) -> bool:
    """Legal, nobody in check, and the side to move can't simply take a piece that isn't defended: the question is
    about the ending, not a loose piece."""
    if not _legal(b) or b.is_check():
        return False
    for m in b.generate_legal_captures():
        target = b.piece_at(m.to_square)
        if target and target.piece_type != chess.PAWN and not b.is_attacked_by(not b.turn, m.to_square):
            return False
    return True


def _flip_and_mirror(b: chess.Board, rng: random.Random) -> chess.Board:
    if rng.random() < 0.5:
        b = b.transform(chess.flip_horizontal)
    return _mirror_colors(b, rng)


def _clamp(f: int) -> int:
    return min(7, max(0, f))


def _qp_board(rng: random.Random) -> chess.Board | None:
    """Queen against a pawn on the 7th with its king beside it. Mostly rook's and bishop's pawns, where the result
    depends on how close White's king is; now and then a knight's or centre pawn (the queen always wins those)."""
    f = rng.choice([0, 2, 5, 7] * 3 + [1, 3, 4, 6])
    b = chess.Board(None)
    pawn, bk = _sq(f, 1), _sq(_clamp(f + rng.choice([-1, 1])), rng.choice([0, 1, 2]))
    if not (_put(b, pawn, chess.PAWN, chess.BLACK) and _put(b, bk, chess.KING, chess.BLACK)
            and _put(b, _rand_sq(rng, ranks=range(3, 8)), chess.QUEEN, chess.WHITE)
            and _put(b, _rand_sq(rng, ranks=range(1, 8)), chess.KING, chess.WHITE)):
        return None
    b.turn = chess.WHITE
    return b if _quiet(b) else None


def _race_board(rng: random.Random) -> chess.Board | None:
    """Pawns on opposite wings and a close count (the fastest pawns within a move of each other). Each king is
    usually by its own pawns; sometimes it starts in the middle, where it may catch the other pawn instead."""
    b = chess.Board(None)
    for f in rng.sample(range(0, 3), rng.choice([1, 2])):
        _put(b, _sq(f, rng.choice([1, 2, 3])), chess.PAWN, chess.WHITE)
    for f in rng.sample(range(5, 8), rng.choice([1, 2])):
        _put(b, _sq(f, rng.choice([4, 5, 6])), chess.PAWN, chess.BLACK)
    wk = (_rand_sq(rng, files=range(0, 4), ranks=range(0, 3)) if rng.random() < 0.6
          else _rand_sq(rng, files=range(2, 7), ranks=range(2, 6)))
    bk = (_rand_sq(rng, files=range(4, 8), ranks=range(5, 8)) if rng.random() < 0.6
          else _rand_sq(rng, files=range(1, 6), ranks=range(2, 6)))
    if not (_put(b, wk, chess.KING, chess.WHITE) and _put(b, bk, chess.KING, chess.BLACK)):
        return None
    b.turn = rng.choice([chess.WHITE, chess.BLACK])
    if not _legal(b):
        return None
    nw = min(queening_moves(p, chess.WHITE) for p in b.pieces(chess.PAWN, chess.WHITE))
    nb = min(queening_moves(p, chess.BLACK) for p in b.pieces(chess.PAWN, chess.BLACK))
    if abs(nw - nb) > 1 and rng.random() < 0.85:
        return None
    return _flip_and_mirror(b, rng)


def _lucena_board(rng: random.Random) -> chess.Board | None:
    """Rook ending with the pawn on the 7th. What varies is what decides it: how far the defending king is cut
    off (or whether it is at all), where the defending rook checks from (the short side, the long side, behind),
    where the attacking king and rook stand, and who moves."""
    f = rng.choice(range(1, 7))
    side = rng.choice([1, -1])                         # the black king's side of the pawn
    b = chess.Board(None)
    pawn = _sq(f, 6)
    if not 0 <= f - side <= 7:
        return None
    wk = _sq(f, 7) if rng.random() < 0.75 else _sq(f - side, rng.choice([6, 7]))
    cut_files = rng.choice([0, 1, 1, 1, 2])            # files between the black king and the pawn
    bf = f + side * (cut_files + 1)
    if not 0 <= bf <= 7:
        return None
    bk = _sq(bf, rng.choice([4, 5]) if cut_files == 0 else rng.choice([5, 6, 7]))
    if cut_files and rng.random() < 0.8:               # the white rook on a file between them, cutting the king off
        wr = _sq(f + side * rng.randint(1, cut_files), rng.choice([0, 1, 2, 3]))
    else:
        wr = _rand_sq(rng, ranks=range(0, 4))
    if rng.random() < 0.2:                             # behind the pawn
        br = _sq(f, rng.choice([0, 1, 2]))
    else:                                              # on the other side, one to five files away
        rf = f - side * rng.randint(1, 5)
        if not 0 <= rf <= 7:
            return None
        br = _sq(rf, rng.choice([0, 1, 2, 3]))
    if not all(_put(b, sq, kind, color) for sq, kind, color in (
            (pawn, chess.PAWN, chess.WHITE), (wk, chess.KING, chess.WHITE), (bk, chess.KING, chess.BLACK),
            (wr, chess.ROOK, chess.WHITE), (br, chess.ROOK, chess.BLACK))):
        return None
    b.turn = rng.choice([chess.WHITE, chess.BLACK])
    return _flip_and_mirror(b, rng) if _quiet(b) else None


def _philidor_board(rng: random.Random) -> chess.Board | None:
    """Rook ending with the defending king in front of the pawn. What varies is the defending rook (on its third
    rank, the Philidor defence; passive on the back rank; behind; somewhere else), how far the pawn and the
    attacking king have come, and who moves."""
    f = rng.choice(range(1, 7))
    pr = rng.choice([4, 4, 4, 5, 3])                   # the pawn on the 5th, sometimes the 6th or the 4th
    b = chess.Board(None)
    pawn = _sq(f, pr)
    bk = _sq(_clamp(f + rng.choice([-1, 0, 0, 1])), rng.choice([r for r in (6, 7) if r > pr + 1] or [7]))
    wk = rng.choice([_sq(_clamp(f + d), pr - dr) for d, dr in ((-1, 0), (1, 0), (-1, 1), (1, 1), (0, 1))])
    far = [x for x in range(8) if abs(x - f) >= 2]
    roll = rng.random()
    if roll < 0.4:
        br = _sq(rng.choice(far), 5)                   # its third rank: the Philidor defence
    elif roll < 0.65:
        br = _sq(rng.choice(far), 7)                   # passive on the back rank
    elif roll < 0.8:
        br = _sq(rng.choice(range(8)), rng.choice([0, 1]))   # behind
    else:
        br = _rand_sq(rng, ranks=range(2, 7))
    wr = _sq(rng.choice(far), 6) if rng.random() < 0.4 else _rand_sq(rng, ranks=range(0, 7))
    if not all(_put(b, sq, kind, color) for sq, kind, color in (
            (pawn, chess.PAWN, chess.WHITE), (wk, chess.KING, chess.WHITE), (bk, chess.KING, chess.BLACK),
            (wr, chess.ROOK, chess.WHITE), (br, chess.ROOK, chess.BLACK))):
        return None
    b.turn = chess.BLACK if rng.random() < 0.7 else chess.WHITE
    return _flip_and_mirror(b, rng) if _quiet(b) else None

def gen_board(family: str, rng: random.Random) -> chess.Board | None:
    if family == "square":
        made = square_board(rng, rng.choice(list(SQUARE_SCENARIOS)))
        return made[0] if made else None
    if family == "kp":
        b = _kpk(rng, range(1, 7), near=True)
        return _mirror_colors(b, rng) if b else None
    if family == "rookpawn":
        b = _kpk(rng, [0, 7], near=True)
        if b is None:
            return None
        if rng.random() < 0.5:           # half the time the defending king starts further from the corner
            pawn = next(iter(b.pieces(chess.PAWN, chess.WHITE)))
            f = chess.square_file(pawn)
            far = _sq(min(7, max(0, f + (rng.choice([3, 4, 5]) if f == 0 else -rng.choice([3, 4, 5])))),
                      rng.choice(range(chess.square_rank(pawn), 8)))
            if far not in (pawn, b.king(chess.WHITE)) and _cheb(far, b.king(chess.WHITE)) > 1:
                b.remove_piece_at(b.king(chess.BLACK))
                b.set_piece_at(far, chess.Piece(chess.KING, chess.BLACK))
        return _mirror_colors(b, rng) if _legal(b) else None
    if family == "qp":
        return _qp_board(rng)
    if family == "lucena":
        return _lucena_board(rng)
    if family == "philidor":
        return _philidor_board(rng)
    if family == "race":
        return _race_board(rng)
    if family in ("mate_kq", "mate_kr"):
        b = chess.Board(None)
        sqs = rng.sample(range(64), 3)
        b.set_piece_at(sqs[0], chess.Piece(chess.KING, chess.WHITE))
        b.set_piece_at(sqs[1], chess.Piece(chess.QUEEN if family == "mate_kq" else chess.ROOK, chess.WHITE))
        b.set_piece_at(sqs[2], chess.Piece(chess.KING, chess.BLACK))
        b.turn = chess.WHITE
        if not _legal(b) or _cheb(sqs[0], sqs[2]) < 2 or b.is_check():
            return None
        # not an immediate giveaway: the rook/queen isn't en prise to the king
        if b.is_attacked_by(chess.BLACK, sqs[1]) and not b.is_attacked_by(chess.WHITE, sqs[1]):
            return None
        return _mirror_colors(b, rng)
    if family == "qpawns":       # queen and king against two or three advanced pawns
        b = chess.Board(None)
        n = rng.choice([2, 3])
        if rng.random() < 0.6:
            f0 = rng.choice(range(0, 9 - n))
            files = list(range(f0, f0 + n))
        else:
            files = sorted(rng.sample(range(8), n))
        for f in files:
            b.set_piece_at(_sq(f, rng.choice([1, 2, 3])), chess.Piece(chess.PAWN, chess.BLACK))
        bk = _sq(min(7, max(0, files[0] + rng.choice([-1, 0, 1, 2]))), rng.choice([0, 1, 2, 3, 4]))
        q, wk = _rand_sq(rng, ranks=range(4, 8)), _rand_sq(rng, ranks=range(5, 8))
        if len({bk, q, wk}) < 3 or any(b.piece_at(s) for s in (bk, q, wk)):
            return None
        b.set_piece_at(bk, chess.Piece(chess.KING, chess.BLACK))
        b.set_piece_at(q, chess.Piece(chess.QUEEN, chess.WHITE))
        b.set_piece_at(wk, chess.Piece(chess.KING, chess.WHITE))
        b.turn = chess.WHITE
        if not _legal(b) or b.is_check() or _cheb(wk, bk) < 2:
            return None
        if b.is_attacked_by(chess.BLACK, q) and not b.is_attacked_by(chess.WHITE, q):
            return None
        return _mirror_colors(b, rng)
    return None


# ---------------------------------------------------------------------------------------- overlays & words
def pawn_square(b: chess.Board, color: chess.Color | None = None) -> tuple[list[str], dict]:
    """Squares of 'the square of the pawn' for `color`'s pawn (default: the side with a pawn)."""
    if color is None:
        color = chess.WHITE if b.pieces(chess.PAWN, chess.WHITE) else chess.BLACK
    pawn = next(iter(b.pieces(chess.PAWN, color)))
    f, r = chess.square_file(pawn), chess.square_rank(pawn)
    promo = 7 if color == chess.WHITE else 0
    start = r + (1 if color == chess.WHITE else -1) if r == (1 if color == chess.WHITE else 6) else r  # double step
    n = abs(promo - start)
    ranks = range(min(start, promo), max(start, promo) + 1)
    files = range(max(0, f - n), min(7, f + n) + 1)
    # the square extends to one side (toward the defender's king)
    dk = b.king(not color)
    if chess.square_file(dk) < f:
        files = range(max(0, f - n), f + 1)
    else:
        files = range(f, min(7, f + n) + 1)
    squares = [chess.square_name(_sq(ff, rr)) for ff in files for rr in ranks]
    moves_to_queen = n
    king_dist = _cheb(dk, _sq(f, promo))
    return squares, {"pawn": chess.square_name(pawn), "n": moves_to_queen, "king_dist": king_dist, "color": color}


def key_squares(b: chess.Board) -> list[str]:
    color = chess.WHITE if b.pieces(chess.PAWN, chess.WHITE) else chess.BLACK
    pawn = next(iter(b.pieces(chess.PAWN, color)))
    f, r = chess.square_file(pawn), chess.square_rank(pawn)
    rel = r if color == chess.WHITE else 7 - r
    ahead = [2] if rel <= 3 else [1, 2]
    out = []
    for d in ahead:
        rr = r + d if color == chess.WHITE else r - d
        if not 0 <= rr <= 7:
            continue
        for ff in (f - 1, f, f + 1):
            if 0 <= ff <= 7:
                out.append(chess.square_name(_sq(ff, rr)))
    return out


def _side(c: chess.Color) -> str:
    return "White" if c == chess.WHITE else "Black"


def _moves(n: int) -> str:
    return f"{n} move{'' if n == 1 else 's'}"


_FLIP = {"win": "loss", "loss": "win", "draw": "draw"}


def describe_square(b: chess.Board, defender: chess.Color, scenario: str, res_def: str) -> dict:
    """Question, answer, explanation and overlay for a square position. `res_def`: the result for the defender."""
    atk = not defender
    pawn = next(iter(b.pieces(chess.PAWN, atk)))
    n, q = queening_moves(pawn, atk), queening_square(pawn, atk)
    margin = square_margin(b, pawn, defender)
    by_count = margin <= 0
    saved = res_def != "loss"
    dk, ak = b.king(defender), b.king(atk)
    d, a = _side(defender), _side(atk)
    fname = chess.FILE_NAMES[chess.square_file(pawn)]
    zone, _ = pawn_square(b, atk)
    marks: dict[str, str] = {}

    rel = chess.square_rank(pawn) if atk == chess.WHITE else 7 - chess.square_rank(pawn)
    jump = " (from its starting square it can jump two)" if rel == 1 else ""
    text = f"The {fname}-pawn needs {_moves(n)} to queen{jump}; its square is shaded. "
    if b.turn == defender:
        if _cheb(dk, q) <= n:
            text += f"The {d.lower()} king is already inside it"
        elif by_count:
            text += f"With {d} to move, the king {'can just' if margin == 0 else 'can'} step into it"
        else:
            text += f"Even with {d} to move, the king is {_moves(margin)} short of it"
    else:
        text += (f"With {a} to move, the pawn goes first and the square shrinks: the {d.lower()} king "
                 + ("is just in time" if margin == 0 else "still gets in" if by_count else f"is left {_moves(margin)} short"))
    text += ". "

    if scenario == "count":
        if by_count == saved:
            text += f"{a}'s king is too far away to matter, so the count decides: " + (
                "the pawn is caught." if saved else "the pawn queens.")
            if margin == 0 and b.turn == defender:
                text += f" It's that close: with {a} to move, the king would be a move short."
            elif margin == 1 and b.turn == atk:
                text += f" It's that close: with {d} to move, the king would be just in time."
        else:
            text += ("But the count is wrong here: the king's shortest routes run through squares it can't use "
                     "(guarded by the pawn or the other king), and the detour costs a move. " +
                     ("It still gets there." if saved else "The pawn queens."))
    elif scenario == "shoulder":
        blocked = [s for s in chess.SquareSet(chess.BB_KING_ATTACKS[ak]) if chess.square_name(s) in zone]
        marks = {chess.square_name(s): "bad" for s in blocked}
        if not saved:
            text += (f"But {a}'s king is in the way. Kings can't stand next to each other, so it shoulders the "
                     f"{d.lower()} king off the squares it needs (marked), and the detour costs the move it didn't have. "
                     "The pawn queens.")
        elif _cheb(ak, q) < _cheb(dk, q):
            text += (f"{a}'s king stands in the way, but it can't cover every route: the {d.lower()} king goes round "
                     "it and still arrives in time. Draw.")
        else:
            text += (f"{a}'s king is close, but it's no nearer the queening square than the {d.lower()} king, so it "
                     "can't get in front of it: the king takes a route the other king doesn't guard and arrives in time. Draw.")
    elif scenario == "escort":
        marks = {s: "good" for s in key_squares(b)}
        if not saved:
            text += (f"But the square rule only counts the pawn on its own. {a}'s king is close enough to escort it: "
                     "it reaches a key square (marked) and the pawn can't be stopped. Catching up isn't enough.")
        else:
            text += (f"{a}'s king is close, but the {d.lower()} king gets there first: it blocks the pawn (taking the "
                     "opposition) or wins it before the escort arrives. Draw.")
    else:   # reti
        own = next(iter(b.pieces(chess.PAWN, defender)))
        oname = chess.square_name(own)
        if saved:
            text += (f"Chasing the pawn straight doesn't work. But the {d.lower()} king has a second target: its own "
                     f"pawn on {oname}. Walking diagonally, every step brings it closer to both. {a}'s king has to "
                     f"spend time on the {oname} pawn, and that time lets the king get into the square: the Réti "
                     "manoeuvre.")
        else:
            text += (f"The {d.lower()} king can head for its own pawn on {oname} as well as the {fname}-pawn, but here "
                     f"it's too slow for both: {a}'s king deals with the {oname} pawn in time and the {fname}-pawn queens.")
    mover = _side(b.turn)
    return {"question": f"{mover} to move. Can {d} hold the draw?", "answer": "Yes" if saved else "No",
            "explanation": text, "zone": zone, "marks": marks,
            "task_color": defender if saved else atk, "task_goal": "draw" if saved else "win"}


def _ordinal(n: int) -> str:
    return f"{n}{'st' if n == 1 else 'nd' if n == 2 else 'rd' if n == 3 else 'th'}"


def _rel_rank(sq: chess.Square, color: chess.Color) -> int:
    """Rank 1–8 from `color`'s side of the board."""
    r = chess.square_rank(sq)
    return (r if color == chess.WHITE else 7 - r) + 1


def opposition(b: chess.Board) -> str | None:
    """'The kings stand in opposition …' when they face each other on a file or rank with an odd number of squares
    between them; the side to move is the one that has to give way."""
    wk, bk = b.king(chess.WHITE), b.king(chess.BLACK)
    df = abs(chess.square_file(wk) - chess.square_file(bk))
    dr = abs(chess.square_rank(wk) - chess.square_rank(bk))
    gap = dr if df == 0 else df if dr == 0 else 0
    if gap < 2 or gap % 2:
        return None
    kind = "direct opposition" if gap == 2 else "distant opposition"
    mover = _side(b.turn)
    return (f"The kings stand in {kind} ({chess.square_name(wk)} and {chess.square_name(bk)}) with {mover} to move, "
            f"so {mover} has to give way first.")


def _pawn_of(b: chess.Board) -> tuple[chess.Square, chess.Color]:
    pc = chess.WHITE if b.pieces(chess.PAWN, chess.WHITE) else chess.BLACK
    return next(iter(b.pieces(chess.PAWN, pc))), pc


def describe(family: str, b: chess.Board, result_for_mover: str) -> dict | None:
    """Question text, the correct option, explanation and overlay for a quiz position (None: not a question this
    family asks, such as the defender winning)."""
    mover = b.turn
    pawn, pc = _pawn_of(b)
    if family == "qp":                     # the side trying to win is the queen's, not the pawn's
        pc = chess.WHITE if b.pieces(chess.QUEEN, chess.WHITE) else chess.BLACK
    res_att = result_for_mover if mover == pc else _FLIP[result_for_mover]
    if res_att == "loss":
        return None
    win = res_att == "win"
    dfd = not pc
    a, d = _side(pc), _side(dfd)
    ak, dk = b.king(pc), b.king(dfd)
    fname = chess.FILE_NAMES[chess.square_file(pawn)]
    pname = chess.square_name(pawn)
    marks: dict[str, str] = {}
    side = pc
    question = f"{_side(mover)} to move. Is this a win for {a}, or a draw?"

    if family == "kp":
        keys = key_squares(b)
        zone = keys
        text = (f"The key squares for the pawn on {pname} are shaded: if {a}'s king reaches one, it wins. "
                + ("It already stands on one." if chess.square_name(ak) in keys else "It isn't on one yet."))
        opp = opposition(b)
        if opp and (b.turn == dfd) == win:     # only when the opposition is what decides it
            text += " " + opp
        text += (f" {a} gets there and wins." if win else
                 f" {d} keeps the king off them (or wins the pawn): draw.")
    elif family == "rookpawn":
        q = queening_square(pawn, pc)
        corner = [q, _sq(1 if chess.square_file(q) == 0 else 6, chess.square_rank(q))]
        zone = [chess.square_name(s) for s in corner]
        reach = min(_cheb(dk, s) for s in corner)
        text = ("With a rook's pawn the defender draws once its king reaches the corner in front of the pawn (shaded): "
                "it can never be driven out without stalemate. "
                + (f"{d}'s king is already there." if reach == 0 else
                   f"{d}'s king is {_moves(reach)} from it; {a}'s king is {_moves(min(_cheb(ak, s) for s in corner))} away.")
                + (f" Here {a} keeps it out and wins." if win else " Here it gets there (or stays there): draw."))
    elif family == "qp":
        if pc != chess.WHITE or mover != chess.WHITE:
            return None
        art = "an" if fname in "aefh" else "a"
        dist = _cheb(ak, pawn)                         # White's king to the pawn
        text = (f"Queen against {art} {fname}-pawn on the 7th. Against b-, d-, e- and g-pawns the queen wins on her own: "
                "check until the king has to stand in front of its pawn, then use that move to bring your king. Against "
                "a rook's or bishop's pawn the defending king hides in the corner, where taking the pawn would be "
                "stalemate, so the queen only wins if her king is close enough to help. "
                f"White's king is {_moves(dist)} from the pawn. ")
        text += "Here White wins." if win else "Here it's a draw."
        zone = [pname]
        question = "White to move. Win or draw?"
    elif family == "lucena":
        rooks = {c: next(iter(b.pieces(chess.ROOK, c)), None) for c in (chess.WHITE, chess.BLACK)}
        f = chess.square_file(pawn)
        kd = abs(chess.square_file(dk) - f)
        ar, dr = rooks[pc], rooks[dfd]
        facts = []
        between = ar is not None and kd >= 2 and min(chess.square_file(dk), f) < chess.square_file(ar) < max(chess.square_file(dk), f)
        if between:
            facts.append(f"{d}'s king is cut off from the pawn by the rook on the {chess.FILE_NAMES[chess.square_file(ar)]}-file "
                         f"({_moves(kd - 1).replace('move', 'file')} between them).")
        else:
            facts.append(f"{d}'s king isn't cut off: it's {_moves(kd).replace('move', 'file')} from the pawn's file.")
        if dr is not None:
            rd = abs(chess.square_file(dr) - f)
            if rd == 0:
                facts.append(f"{d}'s rook is behind the pawn.")
            elif (chess.square_file(dr) - f) * (chess.square_file(dk) - f) < 0:
                facts.append(f"{d}'s rook is {_moves(rd).replace('move', 'file')} from the pawn on the other side"
                             + (": far enough to check from the side." if rd >= 3 else ": too close to check from the side."))
        in_front = chess.square_file(ak) == f and _rel_rank(ak, pc) == 8
        if in_front:
            facts.append(f"{a}'s king is in front of its pawn and has to get out of the way.")
        if win:
            text = " ".join(facts) + (f" {a} wins: the king steps out and the rook shields it from the checks "
                                      "(building a bridge)." if in_front else f" Here {a} wins.")
        else:
            text = " ".join(facts) + f" Here {d} holds the draw."
        zone = [chess.square_name(queening_square(pawn, pc))]
    elif family == "philidor":
        side = dfd
        dr = next(iter(b.pieces(chess.ROOK, dfd)), None)
        facts = []
        if abs(chess.square_file(dk) - chess.square_file(pawn)) <= 1 and _rel_rank(dk, pc) > _rel_rank(pawn, pc):
            facts.append(f"{d}'s king is in front of the pawn.")
        if dr is not None:
            own = _rel_rank(dr, dfd)
            if own == 3:
                facts.append(f"{d}'s rook is on its third rank (the Philidor defence): {a}'s king can't come forward "
                             "without losing its shelter, and once the pawn advances the rook goes behind it to check.")
            elif own == 1:
                facts.append(f"{d}'s rook is passive on the back rank, where it can't stop {a}'s king coming forward.")
            elif own >= 6:
                facts.append(f"{d}'s rook is behind the pawn, ready to check from a distance.")
        facts.append(f"The pawn is on the {_ordinal(_rel_rank(pawn, pc))} rank and {a}'s king on the "
                     f"{_ordinal(_rel_rank(ak, pc))}.")
        text = " ".join(facts) + (f" Here {a} wins." if win else f" Here {d} holds the draw.")
        zone = []
    else:
        raise ValueError(family)
    return {"question": question, "answer": "Win" if win else "Draw", "explanation": text, "zone": zone,
            "marks": marks, "side": "white" if side == chess.WHITE else "black",
            "task_color": pc if win else dfd, "task_goal": "win" if win else "draw"}


def describe_race(b: chess.Board, winner: chess.Color | None) -> str:
    """The count for a pawn race: each side's fastest pawn, who moves first, and which kings are in a square."""
    fast = {}
    for c in (chess.WHITE, chess.BLACK):
        p = min(b.pieces(chess.PAWN, c), key=lambda s: queening_moves(s, c))
        fast[c] = (p, queening_moves(p, c))
    mover = b.turn
    nm, no = fast[mover][1], fast[not mover][1]
    first = mover if nm <= no else not mover
    spare = (no - nm) if first == mover else (nm - no - 1)
    text = (f"Count: White's fastest pawn ({chess.square_name(fast[chess.WHITE][0])}) needs "
            f"{_moves(fast[chess.WHITE][1])}, Black's ({chess.square_name(fast[chess.BLACK][0])}) needs "
            f"{_moves(fast[chess.BLACK][1])}, and {_side(mover)} moves first, so {_side(first)} queens first"
            + (f" with {_moves(spare)} to spare." if spare else ", just."))
    for c in (chess.WHITE, chess.BLACK):
        p = fast[c][0]
        if square_margin(b, p, not c) <= 0:
            text += (f" {_side(not c)}'s king is in the square of the {chess.FILE_NAMES[chess.square_file(p)]}-pawn, "
                     "so it can catch it.")
    text += " If both queen, look for the first check: a new queen can often be won with a skewer. "
    text += f"With best play here, {_side(winner)} wins." if winner is not None else "With best play here, it's a draw."
    return text


# ---------------------------------------------------------------------------------------- storage & study
def _store(con, family: str, kind: str, fen: str, goal: str, meta: dict) -> str:
    gid = "gen-" + hashlib.sha1(f"{family}|{kind}|{fen}|{goal}".encode()).hexdigest()[:12]
    # a position seen before keeps its id; its details (explanation, move limit) are brought up to date
    con.execute("""INSERT INTO endgame_generated (id, family, kind, fen, goal, meta) VALUES (?,?,?,?,?,?)
                   ON CONFLICT(id) DO UPDATE SET meta = excluded.meta""",
                (gid, family, kind, fen, goal, json.dumps(meta)))
    con.commit()
    return gid


def _probe_outcome(con, b: chess.Board) -> str | None:
    """win / draw / loss for the side to move: king and pawn against king is solved locally, the rest is looked up."""
    if kpk.is_kpk(b):
        return kpk.outcome(b, b.turn)
    e = tb.probe(con, b)
    if not e:
        return None
    return tb.outcome_for(e, b, b.turn)


def _lookup_cost(b: chess.Board) -> int:
    """Tablebase lookups (web requests, the first time) needed to judge a position."""
    return 0 if kpk.is_kpk(b) else 1


_RANK = {"win": 2, "draw": 1, "loss": 0}


def _start_for(con, b: chess.Board, task_color: chess.Color) -> chess.Board | None:
    """Position where it's my move: if the opponent is to move, play their best tablebase move first."""
    if b.turn == task_color:
        return b
    e = tb.probe(con, b)
    if e and e.get("moves"):
        move = chess.Move.from_uci(e["moves"][0]["uci"])    # Lichess orders moves best-first for the side to move
    elif kpk.is_kpk(b):
        # offline: a move that keeps the opponent's result, with its king as close to the pawn as possible
        pawn = next(iter(b.pieces(chess.PAWN, chess.WHITE) | b.pieces(chess.PAWN, chess.BLACK)))

        def score(m: chess.Move):
            nb = b.copy(stack=False)
            nb.push(m)
            res = kpk.outcome(nb, b.turn) if kpk.is_kpk(nb) else "draw"
            return _RANK.get(res or "draw", 1), -_cheb(nb.king(b.turn), pawn)
        move = max(b.legal_moves, key=score, default=None)
        if move is None:
            return None
    else:
        return None
    nb = b.copy()
    nb.push(move)
    return nb if not nb.is_game_over() else None


def square_weights(con) -> dict[str, float]:
    """How often each square scenario comes up: the base mix, with the kinds I judged wrong lately weighted up."""
    w = dict(SQUARE_SCENARIOS)
    seen: dict[str, int] = {}
    missed: dict[str, int] = {}
    for meta, ok in con.execute(
            """SELECT g.meta, q.correct FROM endgame_quiz_attempts q JOIN endgame_generated g ON g.id = q.quiz_id
               WHERE q.family = 'square' ORDER BY q.id DESC LIMIT 30"""):
        s = json.loads(meta or "{}").get("scenario")
        if s in w:
            seen[s] = seen.get(s, 0) + 1
            missed[s] = missed.get(s, 0) + (not ok)
    for s in w:
        if seen.get(s):
            w[s] *= 1 + 2 * missed[s] / seen[s]
    return w


MAX_LOOKUPS = 10      # tablebase lookups per new position (each one is a web request the first time)


def _square_pick(con, rng: random.Random) -> tuple[chess.Board, chess.Color, str, dict, chess.Board] | None:
    """A square position of a scenario picked by square_weights, with a balanced mix of Yes and No. Réti positions
    need the online tablebase; without it, another kind comes up."""
    weights = square_weights(con)
    scenario = rng.choices(list(weights), list(weights.values()))[0]
    want = rng.choice(["Yes", "No"])
    got = _square_try(con, rng, scenario, want)
    if got is None and scenario == "reti":
        got = _square_try(con, rng, rng.choice(["count", "shoulder", "escort"]), want)
    return got


def _square_try(con, rng: random.Random, scenario: str, want: str):
    cands = []                                # (answer is the one wanted, board, defender, description)
    lookups = 0
    for _ in range(400):                      # building positions is free; web lookups are what's limited
        made = square_board(rng, scenario, want == "Yes")
        if made is None:
            continue
        b, defender = made
        lookups += _lookup_cost(b)
        out = _probe_outcome(con, b)
        if out is not None:
            res_def = out if b.turn == defender else _FLIP[out]
            if res_def != "win":              # the defender's own pawn running through is a different lesson
                d = describe_square(b, defender, scenario, res_def)
                cands.append((d["answer"] == want, b, defender, d))
                if d["answer"] == want:
                    break
        if lookups >= MAX_LOOKUPS:
            break
    for _, b, defender, d in sorted(cands, key=lambda c: not c[0])[:3]:
        play = _start_for(con, b, d["task_color"])
        if play is not None:
            return b, defender, scenario, d, play
    return None


def square_quiz(con, rng: random.Random) -> dict | None:
    got = _square_pick(con, rng)
    if not got:
        return None
    b, defender, scenario, d, play = got
    side = "white" if defender == chess.WHITE else "black"
    study_id = _store(con, "square", "play", play.fen(), d["task_goal"],
                      {"from_quiz": True, "task_side": "white" if d["task_color"] == chess.WHITE else "black",
                       "scenario": scenario})
    qid = _store(con, "square", "quiz", b.fen(), d["answer"].lower(),
                 {"question": d["question"], "answer": d["answer"], "explanation": d["explanation"], "zone": d["zone"],
                  "marks": d["marks"], "play_id": study_id, "task_goal": d["task_goal"], "scenario": scenario})
    return {"id": qid, "family": "square", "fen": b.fen(), "question": d["question"], "side": side,
            "options": FAMILIES["square"]["options"], "title": FAMILIES["square"]["title"]}


def _flipped_outcome(con, b: chess.Board, color: chess.Color) -> str | None:
    """The result for `color` if it were the other side's move (None when that position isn't legal)."""
    fb = b.copy(stack=False)
    fb.turn = not fb.turn
    fb.ep_square = None
    if not _legal(fb):
        return None
    out = _probe_outcome(con, fb)
    return None if out is None else out if fb.turn == color else _FLIP[out]


def quiz(con, family: str, seed: int | None = None) -> dict | None:
    """A quiz position with a balanced mix of answers. In king-and-pawn endings most positions are ones where who
    moves decides the result (the opposition), since those are the ones worth judging."""
    rng = random.Random(seed)
    if family == "square":
        return square_quiz(con, rng)
    want = rng.choice(FAMILIES[family]["options"])
    want_critical = family in ("kp", "rookpawn") and rng.random() < 0.65
    cands = []                                # (score, board, description, (pawn side, result if the other side moved))
    lookups = 0
    for _ in range(300):
        b = gen_board(family, rng)
        if b is None:
            continue
        lookups += _lookup_cost(b)
        out = _probe_outcome(con, b)
        if out is None:
            continue
        d = describe(family, b, out)
        if d is None:
            continue
        flipped = None
        if want_critical:
            lookups += _lookup_cost(b)
            pc = chess.WHITE if b.pieces(chess.PAWN, chess.WHITE) else chess.BLACK
            other = _flipped_outcome(con, b, pc)
            if other is not None and other != (out if b.turn == pc else _FLIP[out]):
                flipped = (pc, other)
        score = (d["answer"] == want) + ((flipped is not None) == want_critical)
        cands.append((score, b, d, flipped))
        if score == 2 or lookups >= MAX_LOOKUPS:
            break
    for _, b, d, flipped in sorted(cands, key=lambda c: -c[0])[:3]:
        play = _start_for(con, b, d["task_color"])
        if play is not None:
            break
    else:
        return None
    if flipped:
        pc, other = flipped
        d["explanation"] += (f" Who moves decides it: with {_side(not b.turn)} to move, it would be "
                             f"{'a win for ' + _side(pc) if other == 'win' else 'a draw'}.")
    study_id = _store(con, family, "play", play.fen(), d["task_goal"],
                      {"from_quiz": True, "task_side": "white" if d["task_color"] == chess.WHITE else "black"})
    qid = _store(con, family, "quiz", b.fen(), d["answer"].lower(),
                 {"question": d["question"], "answer": d["answer"], "explanation": d["explanation"], "zone": d["zone"],
                  "marks": d["marks"], "play_id": study_id, "task_goal": d["task_goal"]})
    return {"id": qid, "family": family, "fen": b.fen(), "question": d["question"], "side": d["side"],
            "options": FAMILIES[family]["options"], "title": FAMILIES[family]["title"]}


def variant(con, family: str, seed: int | None = None) -> str | None:
    """A new study position of the same kind; the goal follows from the tablebase."""
    rng = random.Random(seed)
    if family == "square":
        got = _square_pick(con, rng)
        if not got:
            return None
        _, _, scenario, d, play = got
        return _store(con, family, "play", play.fen(), d["task_goal"], {"scenario": scenario})
    for _ in range(40):
        b = gen_board(family, rng)
        if b is None:
            continue
        if family in ("mate_kq", "mate_kr"):
            return _mate_variant(con, family, rng, b)
        out = _probe_outcome(con, b)
        if out is None:
            continue
        if family == "qpawns":        # the queen's side has the task, and it must be a win
            q_side = chess.WHITE if b.pieces(chess.QUEEN, chess.WHITE) else chess.BLACK
            if (out == "win") == (b.turn == q_side) and out != "draw":
                return _store(con, family, "play", b.fen(), "win", {})
            continue
        if family in OUTCOME_FAMILIES:
            task = b.turn if out in ("win", "draw") else (not b.turn)
            play = _start_for(con, b, task)
            if play is not None and not play.is_game_over():
                return _store(con, family, "play", play.fen(), "draw" if out == "draw" else "win", {})
            continue
        if family in QUIZ_FAMILIES:
            d = describe(family, b, out)
            if d is None:
                continue
            play = _start_for(con, b, d["task_color"])
            if play is not None:
                return _store(con, family, "play", play.fen(), d["task_goal"], {})
    return None


# Mating exercises start from positions where perfect play needs at least this many moves (a king already on the
# edge is too easy), and must be finished within that number plus some slack: technique, not just any mate.
MATE_MIN_MOVES = {"mate_kq": 7, "mate_kr": 12}


def mate_limit(optimal: int) -> int:
    return optimal + max(4, optimal // 2)


def _mate_variant(con, family: str, rng: random.Random, first: chess.Board) -> str:
    best: tuple[chess.Board, int] | None = None
    b, looked = first, 0
    while looked < 5:
        if b is not None:
            looked += 1
            e = tb.probe(con, b)
            if e and e.get("dtm"):
                n = (abs(e["dtm"]) + 1) // 2           # the tablebase counts half-moves
                if best is None or n > best[1]:
                    best = (b, n)
                if n >= MATE_MIN_MOVES[family]:
                    break
            elif e is None:
                break                                   # offline: no move limit beyond the usual one
        b = gen_board(family, rng)
    if best is None:
        return _store(con, family, "play", first.fen(), "mate", {})
    b, n = best
    return _store(con, family, "play", b.fen(), "mate", {"optimal": n, "max_moves": mate_limit(n)})


# ---------------------------------------------------------------------------------------- drill topics
# The endgame path, in the plan's order. "judge": first say what the result is, then play it out.
TOPICS = [
    {"id": "square", "family": "square", "title": "The square of the pawn", "judge": True,
     "about": "Count the square, then look at the other king: in the way, escorting the pawn, or a Réti walk."},
    {"id": "kp", "family": "kp", "title": "King and pawn vs king", "judge": True,
     "about": "Key squares and the opposition: win it as the attacker, hold it as the defender."},
    {"id": "rookpawn", "family": "rookpawn", "title": "The rook's pawn", "judge": True,
     "about": "The corner draw: when a rook's pawn wins and when the defender gets there first."},
    {"id": "race", "family": "race", "title": "Pawn races", "judge": True,
     "about": "Both sides queen: count the moves, watch for checks and skewers."},
    {"id": "qp", "family": "qp", "title": "Queen vs pawn on the 7th", "judge": True,
     "about": "Which pawns the queen beats alone, and when the stalemate trick saves the defender."},
    {"id": "mate_kq", "family": "mate_kq", "title": "Mate with king and queen", "judge": False,
     "about": "Box the king in, bring your own king, mate. No stalemates, and within a move limit."},
    {"id": "mate_kr", "family": "mate_kr", "title": "Mate with king and rook", "judge": False,
     "about": "Cut the king off and walk it to the edge with your king's help, within a move limit."},
    {"id": "qpawns", "family": "qpawns", "title": "Queen against pawns", "judge": False,
     "about": "Stop the pawns with checks and pins, then win them."},
    {"id": "lucena", "family": "lucena", "title": "The Lucena position", "judge": True,
     "about": "Pawn on the 7th: is the king cut off, can the rook check from the long side? Then build the bridge or hold."},
    {"id": "philidor", "family": "philidor", "title": "The Philidor defence", "judge": True,
     "about": "King in front of the pawn: is the rook active on its third rank or passive? Then hold, or win."},
]
TOPIC = {t["id"]: t for t in TOPICS}
RACE_OPTIONS = ["White wins", "Draw", "Black wins"]


def outcome_quiz(con, family: str, seed: int | None = None) -> dict | None:
    """A "who wins?" question for families without a special rule (pawn races): then play the side with a task."""
    rng = random.Random(seed)
    want = rng.choice(RACE_OPTIONS)
    cands = []
    lookups = 0
    for _ in range(300):
        b = gen_board(family, rng)
        if b is None:
            continue
        lookups += _lookup_cost(b)
        out = _probe_outcome(con, b)
        if out is not None:
            winner = None if out == "draw" else (b.turn if out == "win" else (not b.turn))
            answer = "Draw" if winner is None else f"{_side(winner)} wins"
            cands.append((answer == want, b, answer, winner))
            if answer == want:
                break
        if lookups >= MAX_LOOKUPS:
            break
    for _, b, answer, winner in sorted(cands, key=lambda c: not c[0])[:3]:
        task = b.turn if winner is None else winner
        play = _start_for(con, b, task)
        if play is not None and not play.is_game_over():
            break
    else:
        return None
    goal = "draw" if winner is None else "win"
    question = f"{_side(b.turn)} to move. With best play, what's the result?"
    study_id = _store(con, family, "play", play.fen(), goal,
                      {"from_quiz": True, "task_side": "white" if task == chess.WHITE else "black"})
    qid = _store(con, family, "quiz", b.fen(), answer.lower(),
                 {"question": question, "answer": answer, "explanation": describe_race(b, winner), "zone": [],
                  "play_id": study_id, "task_goal": goal})
    return {"id": qid, "family": family, "fen": b.fen(), "question": question, "options": RACE_OPTIONS,
            "side": "white" if b.turn == chess.WHITE else "black", "title": FAMILIES[family]["title"]}


def drill_item(con, topic: str, seed: int | None = None) -> dict | None:
    """The next position for a topic: a question to judge (then play it out), or a position to play."""
    t = TOPIC[topic]
    if t["judge"]:
        q = quiz(con, t["family"], seed) if t["family"] in QUIZ_FAMILIES else outcome_quiz(con, t["family"], seed)
        return {"topic": topic, "kind": "judge", **q} if q else None
    sid = variant(con, t["family"], seed)
    return {"topic": topic, "kind": "play", "study_id": sid} if sid else None


# ---------------------------------------------------------------------------------------- proving a judgement
# In a test, the play-out proves my judgement rather than the right answer: I play the side and goal my answer
# commits me to, against perfect play. A wrong answer then fails on the board: a draw I called a win can't be won
# (it ends after PROOF_MOVES moves), and a lost position I called a draw gets beaten.
PROOF_MOVES = 15


def claim_task(family: str, answer: str, task_color: chess.Color, task_goal: str, claim: str) -> tuple[chess.Color, str]:
    """The side and goal an answer commits to. `answer`, `task_color` and `task_goal` describe the right answer."""
    if claim.lower() == answer.lower():
        return task_color, task_goal
    if family == "square":                   # Yes: the defender holds; No: the pawn's side wins
        defender = task_color if answer == "Yes" else not task_color
        return (defender, "draw") if claim == "Yes" else (not defender, "win")
    if claim in ("White wins", "Black wins"):
        return (chess.WHITE if claim == "White wins" else chess.BLACK), "win"
    if claim == "Draw" and answer in ("White wins", "Black wins"):
        winner = chess.WHITE if answer == "White wins" else chess.BLACK
        return not winner, "draw"            # hold it against the side that really wins
    attacker = task_color if answer == "Win" else not task_color
    return (attacker, "win") if claim == "Win" else (not attacker, "draw")


def proof_play(con, quiz_row, claim: str) -> tuple[str, chess.Color, str] | None:
    """The play-out for my answer to a quiz: (study id, my side, my goal)."""
    meta = json.loads(quiz_row["meta"])
    play = con.execute("SELECT meta, goal FROM endgame_generated WHERE id=?", (meta["play_id"],)).fetchone()
    if play is None:
        return None
    task_color = chess.WHITE if json.loads(play["meta"] or "{}").get("task_side", "white") == "white" else chess.BLACK
    color, goal = claim_task(quiz_row["family"], meta["answer"], task_color, play["goal"], claim)
    if claim.lower() == meta["answer"].lower():
        return meta["play_id"], color, goal
    start = _start_for(con, chess.Board(quiz_row["fen"]), color)
    if start is None:
        return None
    extra = {"max_moves": PROOF_MOVES} if goal == "win" else {}
    sid = _store(con, quiz_row["family"], "play", start.fen(), goal,
                 {"from_quiz": True, "task_side": "white" if color == chess.WHITE else "black", **extra})
    return sid, color, goal
