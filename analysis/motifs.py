"""Tactical motif tags for a puzzle solution line.

Heuristics in the spirit of Lichess's puzzle tagger (ideas only; no code copied). Each tagger gets the
start board and the solution line (solver moves at even indices) and returns True if the motif is present.
Tags are suggestions for training and reports, not proofs.
"""
from __future__ import annotations

import chess

VALUE = {chess.PAWN: 1, chess.KNIGHT: 3, chess.BISHOP: 3, chess.ROOK: 5, chess.QUEEN: 9, chess.KING: 99}
SLIDERS = (chess.BISHOP, chess.ROOK, chess.QUEEN)

LABELS = {
    "mate": "Checkmate", "backRankMate": "Back-rank mate", "smotheredMate": "Smothered mate",
    "fork": "Fork", "pin": "Pin", "skewer": "Skewer", "discoveredAttack": "Discovered attack",
    "doubleCheck": "Double check", "hangingPiece": "Hanging piece", "trappedPiece": "Trapped piece",
    "capturingDefender": "Removing the defender", "deflection": "Deflection", "promotion": "Promotion",
    "sacrifice": "Sacrifice", "quietMove": "Quiet move",
}
# what the "name the motif" step offers (mate-in-N is derived, not guessed)
GUESSABLE = ["fork", "pin", "skewer", "discoveredAttack", "doubleCheck", "hangingPiece", "trappedPiece",
             "capturingDefender", "deflection", "backRankMate", "mate", "promotion", "sacrifice"]


def _boards(start: chess.Board, line: list[chess.Move]) -> list[chess.Board]:
    """boards[i] = position before line[i]; boards[-1] = final position."""
    out, b = [start.copy()], start.copy()
    for mv in line:
        b.push(mv)
        out.append(b.copy())
    return out


def _material(b: chess.Board, color: chess.Color) -> int:
    return sum(len(b.pieces(pt, color)) * v for pt, v in VALUE.items() if pt != chess.KING)


def _solver_captures(boards, line, solver) -> list[tuple[int, chess.Square, chess.Piece]]:
    """(index, square, captured piece) for each solver capture in the line."""
    out = []
    for i, mv in enumerate(line):
        b = boards[i]
        if b.turn == solver and b.is_capture(mv):
            sq = mv.to_square
            if b.is_en_passant(mv):
                sq = chess.square(chess.square_file(mv.to_square), chess.square_rank(mv.from_square))
            out.append((i, sq, b.piece_at(sq)))
    return out


def _behind(b: chess.Board, attacker: chess.Square, through: chess.Square) -> chess.Square | None:
    """First occupied square beyond `through` on the line attacker→through (sliders only)."""
    ray = chess.ray(attacker, through)
    if not ray:
        return None
    df = chess.square_file(through) - chess.square_file(attacker)
    dr = chess.square_rank(through) - chess.square_rank(attacker)
    step_f = (df > 0) - (df < 0)
    step_r = (dr > 0) - (dr < 0)
    f, r = chess.square_file(through) + step_f, chess.square_rank(through) + step_r
    while 0 <= f < 8 and 0 <= r < 8:
        sq = chess.square(f, r)
        if b.piece_at(sq):
            return sq
        f, r = f + step_f, r + step_r
    return None


def _slider_can_use_ray(piece: chess.Piece, a: chess.Square, b_: chess.Square) -> bool:
    diag = chess.square_file(a) != chess.square_file(b_) and chess.square_rank(a) != chess.square_rank(b_)
    if piece.piece_type == chess.QUEEN:
        return True
    return (piece.piece_type == chess.BISHOP) == diag


def is_mate(boards, line, solver) -> bool:
    return boards[-1].is_checkmate() and boards[-1].turn != solver


def back_rank_mate(boards, line, solver) -> bool:
    if not is_mate(boards, line, solver):
        return False
    b = boards[-1]
    k = b.king(not solver)
    home = 0 if solver == chess.BLACK else 7   # mated side's back rank
    if chess.square_rank(k) != home:
        return False
    checkers = b.checkers()
    if not all(b.piece_type_at(c) in (chess.ROOK, chess.QUEEN) and chess.square_rank(c) == home for c in checkers):
        return False
    fwd = 1 if home == 0 else -1
    f = chess.square_file(k)
    front = [chess.square(ff, home + fwd) for ff in (f - 1, f, f + 1) if 0 <= ff < 8]
    return all((p := b.piece_at(s)) is not None and p.color == (not solver) for s in front)


def smothered_mate(boards, line, solver) -> bool:
    if not is_mate(boards, line, solver):
        return False
    b = boards[-1]
    k = b.king(not solver)
    if not all(b.piece_type_at(c) == chess.KNIGHT for c in b.checkers()):
        return False
    return all((p := b.piece_at(s)) is not None and p.color == (not solver) for s in chess.SquareSet(chess.BB_KING_ATTACKS[k]))


def fork(boards, line, solver) -> bool:
    captured = {sq for _, sq, _ in _solver_captures(boards, line, solver)}
    for i, mv in enumerate(line[:-1]):
        b = boards[i]
        if b.turn != solver:
            continue
        a = boards[i + 1]
        piece = a.piece_at(mv.to_square)
        if piece is None or piece.piece_type == chess.KING:
            continue
        mine = VALUE[piece.piece_type]
        targets = []
        for sq in a.attacks(mv.to_square):
            t = a.piece_at(sq)
            if t is None or t.color == solver:
                continue
            if t.piece_type == chess.KING or VALUE[t.piece_type] > mine or not a.attackers(not solver, sq):
                targets.append(sq)
        if len(targets) >= 2 and (captured & set(targets) or is_mate(boards, line, solver)):
            # the forking piece must survive the reply (otherwise it's a different idea)
            if line[i + 1].to_square != mv.to_square or a.piece_type_at(targets[0]) == chess.KING:
                return True
    return False


def _pinned_targets(b: chess.Board, solver: chess.Color) -> set[chess.Square]:
    """Opponent pieces pinned by a solver slider to their king or to a more valuable/undefended piece."""
    out = set()
    for pt in SLIDERS:
        for att in b.pieces(pt, solver):
            for sq in b.attacks(att):
                t = b.piece_at(sq)
                if t is None or t.color == solver or t.piece_type == chess.KING:
                    continue
                beh = _behind(b, att, sq)
                if beh is None or not _slider_can_use_ray(b.piece_at(att), att, sq):
                    continue
                bp = b.piece_at(beh)
                if bp.color != solver and (bp.piece_type == chess.KING or VALUE[bp.piece_type] > VALUE[t.piece_type]):
                    out.add(sq)
    return out


def pin(boards, line, solver) -> bool:
    # a solver capture takes a pinned piece, or a pinned piece is what the opponent couldn't use to defend
    for i, sq, _ in _solver_captures(boards, line, solver):
        if sq in _pinned_targets(boards[i], solver):
            return True
    first = boards[1] if len(boards) > 1 else None
    if first is not None and len(line) >= 3:
        new = _pinned_targets(first, solver) - _pinned_targets(boards[0], solver)
        caps = {sq for _, sq, _ in _solver_captures(boards, line, solver)}
        if new & caps:
            return True
    return False


def skewer(boards, line, solver) -> bool:
    for i in range(0, len(line) - 2):
        b = boards[i]
        if b.turn != solver:
            continue
        mv, reply, cap = line[i], line[i + 1], line[i + 2]
        a = boards[i + 1]
        p = a.piece_at(mv.to_square)
        if p is None or p.piece_type not in SLIDERS:
            continue
        moved_from = reply.from_square
        t = a.piece_at(moved_from)
        if t is None or t.color == solver or moved_from not in a.attacks(mv.to_square):
            continue
        beh = _behind(a, mv.to_square, moved_from)
        if beh is None or cap.to_square != beh or not boards[i + 2].is_capture(cap):
            continue
        bp = a.piece_at(beh)
        if bp.color != solver and (t.piece_type == chess.KING or VALUE[t.piece_type] > VALUE[bp.piece_type]):
            return True
    return False


def discovered_attack(boards, line, solver) -> bool:
    caps = {sq for _, sq, _ in _solver_captures(boards, line, solver)}
    for i, mv in enumerate(line):
        b = boards[i]
        if b.turn != solver:
            continue
        a = boards[i + 1]
        for c in a.checkers():
            if c != mv.to_square:
                return True        # discovered check
        for pt in SLIDERS:
            for s in a.pieces(pt, solver):
                if s == mv.to_square:
                    continue
                new = a.attacks(s) & ~b.attacks(s)
                for sq in new:
                    t = a.piece_at(sq)
                    if t and t.color != solver and t.piece_type != chess.PAWN and sq in caps:
                        return True
    return False


def double_check(boards, line, solver) -> bool:
    return any(len(boards[i + 1].checkers()) >= 2 for i in range(len(line)) if boards[i].turn == solver)


def hanging_piece(boards, line, solver) -> bool:
    b, mv = boards[0], line[0]
    if not b.is_capture(mv) or b.is_en_passant(mv):
        return False
    t = b.piece_at(mv.to_square)
    return t is not None and t.piece_type != chess.PAWN and not b.attackers(not solver, mv.to_square) and len(line) <= 3


def trapped_piece(boards, line, solver) -> bool:
    for i, sq, t in _solver_captures(boards, line, solver):
        if i == 0 or t is None or VALUE[t.piece_type] < 3:
            continue
        b = boards[i]
        # the piece had nowhere safe to go on the opponent's previous turn
        prev = boards[i - 1]
        if prev.piece_at(sq) != t:
            continue
        dests = [m.to_square for m in prev.legal_moves if m.from_square == sq]
        if dests and all(prev.is_attacked_by(solver, d) for d in dests):
            return True
    return False


def capturing_defender(boards, line, solver) -> bool:
    caps = _solver_captures(boards, line, solver)
    for k, (i, sq, t) in enumerate(caps):
        b = boards[i]
        defended = [s for s in b.attacks(sq) if (p := b.piece_at(s)) and p.color != solver and p.piece_type != chess.PAWN]
        for j, sq2, t2 in caps[k + 1:]:
            if sq2 in defended and t2 is not None and VALUE[t2.piece_type] >= 3:
                return True
    return False


def deflection(boards, line, solver) -> bool:
    caps = _solver_captures(boards, line, solver)
    for i in range(1, len(line), 2):
        b = boards[i]                         # opponent to move
        if b.turn == solver:
            continue
        reply = line[i]
        forcing = boards[i - 1].is_capture(line[i - 1]) or boards[i - 1].gives_check(line[i - 1]) or b.is_capture(reply)
        if not forcing:
            continue
        defender = b.piece_at(reply.from_square)
        if defender is None or defender.piece_type == chess.KING:
            continue
        guarded = {s for s in b.attacks(reply.from_square)}
        a = boards[i + 1]
        still = a.attacks(reply.to_square)
        lost = guarded - set(still)
        for j, sq, t in caps:
            if j > i and sq in lost and sq != reply.to_square and t is not None and VALUE[t.piece_type] >= 3:
                return True
        if is_mate(boards, line, solver) and line[-1].to_square in lost:
            return True
    return False


def promotion(boards, line, solver) -> bool:
    return any(mv.promotion and boards[i].turn == solver for i, mv in enumerate(line))


def sacrifice(boards, line, solver) -> bool:
    start = _material(boards[0], solver) - _material(boards[0], not solver)
    for i in range(1, len(line), 2):
        after_reply = boards[i + 1]
        if _material(after_reply, solver) - _material(after_reply, not solver) <= start - 2:
            return True
    return False


def quiet_move(boards, line, solver) -> bool:
    for i, mv in enumerate(line):
        b = boards[i]
        if b.turn == solver and not (b.is_capture(mv) or b.gives_check(mv) or mv.promotion) and i < len(line) - 1:
            return True
    return False


TAGGERS = [
    ("mate", is_mate), ("backRankMate", back_rank_mate), ("smotheredMate", smothered_mate),
    ("doubleCheck", double_check), ("discoveredAttack", discovered_attack), ("fork", fork), ("skewer", skewer),
    ("pin", pin), ("capturingDefender", capturing_defender), ("deflection", deflection),
    ("trappedPiece", trapped_piece), ("hangingPiece", hanging_piece), ("promotion", promotion),
    ("sacrifice", sacrifice), ("quietMove", quiet_move),
]


def tag(fen: str, line_uci: list[str]) -> list[str]:
    start = chess.Board(fen)
    line = [chess.Move.from_uci(u) for u in line_uci]
    boards = _boards(start, line)
    solver = start.turn
    tags = []
    for name, fn in TAGGERS:
        try:
            if fn(boards, line, solver):
                tags.append(name)
        except Exception:      # a heuristic must never break generation
            continue
    if "mate" in tags:
        tags.append(f"mateIn{(len(line) + 1) // 2}")
    return tags


def label(tag_: str) -> str:
    if tag_.startswith("mateIn"):
        return f"Mate in {tag_[6:]}"
    return LABELS.get(tag_, tag_)
