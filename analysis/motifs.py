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
    """A piece attacks two or more valuable targets, then wins one of them itself from the fork square."""
    for i, mv in enumerate(line[:-1]):
        b = boards[i]
        if b.turn != solver:
            continue
        a = boards[i + 1]
        piece = a.piece_at(mv.to_square)
        if piece is None or piece.piece_type == chess.KING:
            continue
        mine = VALUE[piece.piece_type]
        targets = {}
        for sq in a.attacks(mv.to_square):
            t = a.piece_at(sq)
            if t is None or t.color == solver:
                continue
            if t.piece_type == chess.KING or VALUE[t.piece_type] > mine or not a.attackers(not solver, sq):
                targets[sq] = t
        if len(targets) < 2:
            continue
        # the forking piece itself later captures one of the (non-king) targets, which hasn't moved
        for j in range(i + 2, len(line), 2):
            m2 = line[j]
            if m2.from_square == mv.to_square and m2.to_square in targets and boards[j].piece_at(m2.to_square) == targets[m2.to_square]:
                return True
            if m2.from_square == mv.to_square:
                break                      # the forking piece moved elsewhere first
    return False


def _pinned_targets(b: chess.Board, solver: chess.Color) -> set[chess.Square]:
    """Opponent pieces (not pawns) pinned by a solver slider to their king or to a more valuable piece."""
    out = set()
    for pt in SLIDERS:
        for att in b.pieces(pt, solver):
            for sq in b.attacks(att):
                t = b.piece_at(sq)
                if t is None or t.color == solver or t.piece_type in (chess.KING, chess.PAWN):
                    continue
                beh = _behind(b, att, sq)
                if beh is None or not _slider_can_use_ray(b.piece_at(att), att, sq):
                    continue
                bp = b.piece_at(beh)
                if bp.color != solver and (bp.piece_type == chess.KING or VALUE[bp.piece_type] > VALUE[t.piece_type]):
                    out.add(sq)
    return out


def pin(boards, line, solver) -> bool:
    """A pinned piece is won: it was pinned before the opponent's last move (not just a piece forced to block a check)."""
    for i, sq, t in _solver_captures(boards, line, solver):
        if t is None or sq not in _pinned_targets(boards[i], solver):
            continue
        before = boards[i - 1] if i >= 1 else boards[0]
        if before.piece_at(sq) == t and sq in _pinned_targets(before, solver):
            return True
    if len(line) >= 3:
        new = _pinned_targets(boards[1], solver) - _pinned_targets(boards[0], solver)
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
    """A move uncovers a line for another piece: discovered check, or the uncovered piece then wins material."""
    for i, mv in enumerate(line):
        b = boards[i]
        if b.turn != solver:
            continue
        a = boards[i + 1]
        if any(c != mv.to_square for c in a.checkers()):
            return True
        for pt in SLIDERS:
            for s in a.pieces(pt, solver):
                if s == mv.to_square:
                    continue
                new = a.attacks(s) & ~b.attacks(s)
                for j in range(i + 2, len(line), 2):
                    m2 = line[j]
                    if m2.from_square == s and m2.to_square in new and boards[j].is_capture(m2):
                        t = boards[j].piece_at(m2.to_square)
                        if t is not None and t.piece_type != chess.PAWN:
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


def _escapes(b: chess.Board, m: chess.Move) -> bool:
    """Does move m get the piece to safety: a square the other side doesn't attack, or one only attacked by
    pieces worth at least as much and defended; or a capture worth at least the piece (a trade)?"""
    piece = b.piece_at(m.from_square)
    worth = VALUE[piece.piece_type]
    if b.is_capture(m) and not b.is_en_passant(m) and VALUE[b.piece_type_at(m.to_square)] >= worth:
        return True
    a = b.copy(stack=False)
    a.push(m)
    attackers = a.attackers(not piece.color, m.to_square)
    if not attackers:
        return True
    if any(VALUE[a.piece_type_at(s)] < worth for s in attackers):
        return False
    return bool(a.attackers(piece.color, m.to_square))


def trapped_piece(boards, line, solver) -> bool:
    """A piece (knight or more) is won because it had no safe square on the opponent's turn: either it stayed and
    was taken, or it ran to its only square and was taken there (bishop trapped by a pawn: ...c4, Bxc4 dxc4)."""
    for i, sq, t in _solver_captures(boards, line, solver):
        if i == 0 or t is None or VALUE[t.piece_type] < 3:
            continue
        prev, reply = boards[i - 1], line[i - 1]
        if prev.is_check():
            continue                  # blocking a check or answering it: forced, not trapped
        if prev.piece_at(sq) == t:
            origin = sq
        elif (reply.to_square == sq and prev.piece_at(reply.from_square) == t
              and prev.piece_type_at(sq) in (None, chess.PAWN)):
            origin = reply.from_square   # (taking a piece there would be a lure or a trade, not a trap)
        else:
            continue
        if not prev.is_attacked_by(solver, origin):
            continue                  # nothing threatened it: it was lured, not trapped
        moves = [m for m in prev.legal_moves if m.from_square == origin]
        if moves and not any(_escapes(prev, m) for m in moves):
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
    """A forced reply pulls a defender away from what it guarded, and the solver then takes it (or mates there).
    Forced: the solver's previous move gave check, captured, or attacked the defender, or the defender recaptured."""
    caps = _solver_captures(boards, line, solver)
    mate = is_mate(boards, line, solver)
    for i in range(1, len(line), 2):
        b = boards[i]                         # opponent to move
        if b.turn == solver:
            continue
        reply, prev = line[i], line[i - 1]
        defender = b.piece_at(reply.from_square)
        if defender is None or defender.piece_type == chess.KING:
            continue
        pb = boards[i - 1]
        attacked = reply.from_square in boards[i].attacks(prev.to_square)
        forced = pb.gives_check(prev) or pb.is_capture(prev) or attacked or reply.to_square == prev.to_square
        if not forced:
            continue
        guarded = set(b.attacks(reply.from_square))
        lost = guarded - set(boards[i + 1].attacks(reply.to_square))
        lost.discard(reply.to_square)
        for j, sq, t in caps:
            if j > i and sq in lost and t is not None and VALUE[t.piece_type] >= 3 and boards[i].piece_at(sq) == t:
                return True
        if mate and line[-1].to_square in lost:
            return True
    return False


def promotion(boards, line, solver) -> bool:
    return any(mv.promotion and boards[i].turn == solver for i, mv in enumerate(line))


def sacrifice(boards, line, solver) -> bool:
    """The solver gives up material that isn't won straight back (trades and recaptures don't count)."""
    start = _material(boards[0], solver) - _material(boards[0], not solver)
    for i in range(1, len(line), 2):
        if not boards[i].is_capture(line[i]):
            continue
        d1 = _material(boards[i + 1], solver) - _material(boards[i + 1], not solver) - start
        if d1 > -2:
            continue
        if i + 2 < len(boards):
            d2 = _material(boards[i + 2], solver) - _material(boards[i + 2], not solver) - start
            if d2 > -1:
                continue                      # won straight back: a trade, not a sacrifice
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


# Bump when a tagger changes: puzzles already stored are re-tagged once at startup (retag_stored).
VERSION = 2


def retag_stored(con) -> int:
    """Re-tag the puzzles from my games if they were tagged by an older version. Returns how many changed."""
    import json
    key = "motif_tagger_version"
    r = con.execute("SELECT value FROM plan_settings WHERE key=?", (key,)).fetchone()
    if r and int(r[0]) >= VERSION:
        return 0
    changed = []
    for pid, fen, line, old in con.execute("SELECT id, fen, line, motifs FROM puzzles WHERE line IS NOT NULL").fetchall():
        new = tag(fen, json.loads(line))
        if new != json.loads(old or "[]"):
            changed.append((json.dumps(new), pid))
    con.executemany("UPDATE puzzles SET motifs=? WHERE id=?", changed)
    con.execute("INSERT INTO plan_settings (key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                (key, str(VERSION)))
    con.commit()
    return len(changed)


def label(tag_: str) -> str:
    if tag_.startswith("mateIn"):
        return f"Mate in {tag_[6:]}"
    return LABELS.get(tag_, tag_)
