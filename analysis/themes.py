"""Positional themes (plan weeks 5–8): detectors, examples from my games, notes for master games.

Usage:
    python -m analysis.themes          # rebuild theme examples from cached engine evals

Themes and the kinds of example found in my games (my move; the engine's choice shows the theme, I played
something else that cost win-%):
  activity   worst_piece  the engine improves my least mobile piece
             rook         the engine puts a rook on an open/half-open file or the 7th rank
             development  early on, the engine develops a minor piece; I didn't
  structure  pawn_break   the engine plays a pawn break
             passed       the engine pushes my passed pawn
             weakened     my move gave me a new isolated or doubled pawn
  exchanges  trade_ahead  I was ahead in material and the engine trades pieces
             bad_trade    my even trade made my position worse
  plans      convert      I was winning and let it slip
             patience     the engine's move is quiet; I lashed out with a capture or check
Positions that are already tactics puzzles are left to the tactics trainer.
"""
from __future__ import annotations

import json

import chess

from analysis.common import DB_PATH, connect, win_pct

VALUE = {chess.PAWN: 1, chess.KNIGHT: 3, chess.BISHOP: 3, chess.ROOK: 5, chess.QUEEN: 9, chess.KING: 0}
NAME = {chess.PAWN: "pawn", chess.KNIGHT: "knight", chess.BISHOP: "bishop", chess.ROOK: "rook",
        chess.QUEEN: "queen", chess.KING: "king"}
MIN_LOSS = 5.0
MASTER_GAME_MIN_GUESSES = 20    # guessing this many moves (or to the end) counts as studying a master game

THEMES = {
    "activity": {"week": 5, "title": "Piece activity", "kinds": {
        "worst_piece": "Improve the worst piece", "rook": "Activate the rooks", "development": "Develop first"}},
    "structure": {"week": 6, "title": "Pawn structure", "kinds": {
        "pawn_break": "Pawn breaks", "passed": "Push the passed pawn", "weakened": "Don't weaken your pawns"}},
    "exchanges": {"week": 7, "title": "Exchanges", "kinds": {
        "trade_ahead": "Trade when ahead", "bad_trade": "Trades that helped the opponent"}},
    "plans": {"week": 8, "title": "Plans", "kinds": {
        "convert": "Convert the advantage", "patience": "Prophylaxis and patience"}},
}

# Starting positions for master games, in my repertoire (I play the c6 side), chosen for each theme.
MASTER_STARTS = {
    "activity": [("Caro-Kann Classical", "e4 c6 d4 d5 Nc3 dxe4 Nxe4 Bf5 Ng3 Bg6"),
                 ("Caro-Kann Karpov", "e4 c6 d4 d5 Nc3 dxe4 Nxe4 Nd7")],
    "structure": [("Caro-Kann Panov (isolated pawn)", "e4 c6 d4 d5 exd5 cxd5 c4 Nf6 Nc3 e6"),
                  ("Caro-Kann Advance (pawn chain)", "e4 c6 d4 d5 e5 Bf5 Nf3 e6")],
    "exchanges": [("Caro-Kann Exchange", "e4 c6 d4 d5 exd5 cxd5 Bd3 Nc6 c3"),
                  ("Slav Exchange", "d4 d5 c4 c6 cxd5 cxd5 Nc3 Nf6")],
    "plans": [("Slav main line", "d4 d5 c4 c6 Nf3 Nf6 Nc3 dxc4 a4 Bf5"),
              ("Caro-Kann Advance, Short system", "e4 c6 d4 d5 e5 Bf5 Nf3 e6 Be2")],
}


# ---------------------------------------------------------------------------------------- board features
def mobility(b: chess.Board, sq: chess.Square) -> int:
    p = b.piece_at(sq)
    return len(b.attacks(sq) & ~b.occupied_co[p.color]) if p else 0


def worst_piece(b: chess.Board, color: chess.Color) -> tuple[chess.Square, int] | None:
    cands = [(sq, mobility(b, sq)) for pt in (chess.KNIGHT, chess.BISHOP, chess.ROOK, chess.QUEEN)
             for sq in b.pieces(pt, color)]
    return min(cands, key=lambda x: (x[1], -VALUE[b.piece_type_at(x[0])])) if cands else None


def file_kind(b: chess.Board, f: int, color: chess.Color) -> str | None:
    mask = chess.BB_FILES[f]
    own = b.pieces_mask(chess.PAWN, color) & mask
    their = b.pieces_mask(chess.PAWN, not color) & mask
    if not own and not their:
        return "open"
    if not own:
        return "half-open"
    return None


def seventh(sq: chess.Square, color: chess.Color) -> bool:
    return chess.square_rank(sq) == (6 if color == chess.WHITE else 1)


def isolated(b: chess.Board, sq: chess.Square) -> bool:
    color = b.color_at(sq)
    f = chess.square_file(sq)
    adj = 0
    for ff in (f - 1, f + 1):
        if 0 <= ff < 8:
            adj |= chess.BB_FILES[ff]
    return not (b.pieces_mask(chess.PAWN, color) & adj)


def passed(b: chess.Board, sq: chess.Square) -> bool:
    color = b.color_at(sq)
    f, r = chess.square_file(sq), chess.square_rank(sq)
    for ff in (f - 1, f, f + 1):
        if not 0 <= ff < 8:
            continue
        for e in b.pieces(chess.PAWN, not color):
            if chess.square_file(e) == ff and (chess.square_rank(e) > r if color == chess.WHITE else chess.square_rank(e) < r):
                return False
    return True


def pawn_weaknesses(b: chess.Board, color: chess.Color) -> int:
    pawns = list(b.pieces(chess.PAWN, color))
    iso = sum(1 for p in pawns if isolated(b, p))
    files = [chess.square_file(p) for p in pawns]
    doubled = len(files) - len(set(files))
    return iso + doubled


def weakness_files(b: chess.Board, color: chess.Color) -> tuple[set[str], set[str]]:
    """(files with an isolated pawn, files with doubled pawns) for a side."""
    pawns = list(b.pieces(chess.PAWN, color))
    files = [chess.FILE_NAMES[chess.square_file(p)] for p in pawns]
    iso = {chess.FILE_NAMES[chess.square_file(p)] for p in pawns if isolated(b, p)}
    return iso, {f for f in files if files.count(f) > 1}


def is_break(b: chess.Board, mv: chess.Move) -> bool:
    if b.piece_type_at(mv.from_square) != chess.PAWN:
        return False
    if b.is_capture(mv):
        t = b.piece_at(mv.to_square)
        return t is not None and t.piece_type == chess.PAWN
    after = b.copy()
    after.push(mv)
    return any(after.piece_type_at(s) == chess.PAWN and after.color_at(s) != b.turn for s in after.attacks(mv.to_square))


def undeveloped(b: chess.Board, color: chess.Color) -> list[chess.Square]:
    home = [chess.B1, chess.G1, chess.C1, chess.F1] if color == chess.WHITE else [chess.B8, chess.G8, chess.C8, chess.F8]
    kinds = [chess.KNIGHT, chess.KNIGHT, chess.BISHOP, chess.BISHOP]
    return [s for s, k in zip(home, kinds) if b.piece_type_at(s) == k and b.color_at(s) == color]


def material(b: chess.Board, color: chess.Color) -> int:
    return sum(len(b.pieces(pt, color)) * v for pt, v in VALUE.items())


def is_even_trade(b: chess.Board, mv: chess.Move) -> bool:
    """A capture of an equal-value piece (not a pawn) on a square the opponent can recapture."""
    if not b.is_capture(mv) or b.is_en_passant(mv):
        return False
    t, p = b.piece_at(mv.to_square), b.piece_at(mv.from_square)
    if not t or t.piece_type == chess.PAWN or VALUE[t.piece_type] != VALUE[p.piece_type]:
        return False
    return bool(b.attackers(not b.turn, mv.to_square))


def sq_name(b: chess.Board, sq: chess.Square) -> str:
    p = b.piece_at(sq)
    return f"{NAME[p.piece_type]} on {chess.square_name(sq)}" if p else chess.square_name(sq)


# ---------------------------------------------------------------------------------------- notes on a move
def move_notes(b: chess.Board, mv: chess.Move, ply: int, prev: chess.Move | None = None,
               later: list[chess.Board] | None = None) -> list[tuple[str, str]]:
    """(theme, text) notes describing what a move does positionally. Used to annotate master games."""
    out: list[tuple[str, str]] = []
    color = b.turn
    p = b.piece_at(mv.from_square)
    if p is None:
        return out
    after = b.copy()
    after.push(mv)
    side = "White" if color == chess.WHITE else "Black"
    if p.piece_type in (chess.KNIGHT, chess.BISHOP, chess.ROOK, chess.QUEEN):
        wp = worst_piece(b, color)
        before, now = mobility(b, mv.from_square), mobility(after, mv.to_square)
        if wp and wp[0] == mv.from_square and before <= 3 and now >= before + 3:
            out.append(("activity", f"{side} improves the worst piece: the {NAME[p.piece_type]} goes from {before} to {now} squares."))
    if p.piece_type == chess.ROOK:
        fk = file_kind(after, chess.square_file(mv.to_square), color)
        was = file_kind(b, chess.square_file(mv.from_square), color)
        if fk and fk != was and chess.square_file(mv.to_square) != chess.square_file(mv.from_square):
            out.append(("activity", f"Rook to the {fk} {chess.FILE_NAMES[chess.square_file(mv.to_square)]}-file."))
        elif seventh(mv.to_square, color) and not seventh(mv.from_square, color):
            out.append(("activity", "Rook to the 7th rank."))
    # development: said once, when the last minor piece comes out (or still isn't out by move 12), and castling
    home = undeveloped(b, color)
    if ply <= 40 and mv.from_square in home and len(home) == 1:
        out.append(("activity", f"{side} has all four minor pieces out (move {(ply + 1) // 2})."))
    if b.is_castling(mv):
        out.append(("activity", f"{side} castles: the king is safe and a rook heads for the centre."))
    if ply in (23, 24):
        left = undeveloped(after, color)
        if len(left) >= 2:
            out.append(("activity", f"Move 12 and {side} still has {len(left)} minor pieces at home."))
    # a pawn break proper: a pawn move that challenges an enemy pawn (captures of pawns are exchanges, not breaks)
    if is_break(b, mv) and not b.is_capture(mv):
        out.append(("structure", f"Pawn break: {b.san(mv)} challenges the pawn chain."))
    # pawn weaknesses: created by this move (present right after it) and still there once the position settles
    # (two and four plies later), so mid-trade states don't count and later moves don't get credited here
    checks_at = [after, *(later or [])]
    for c in (chess.WHITE, chess.BLACK):
        iso0, dbl0 = weakness_files(b, c)
        if not (b.is_capture(mv) or p.piece_type == chess.PAWN):
            continue
        iso1, dbl1 = weakness_files(checks_at[0], c)
        for bb in checks_at[1:]:          # must still be there later
            i2, d2 = weakness_files(bb, c)
            iso1 &= i2
            dbl1 &= d2
        who = "White" if c == chess.WHITE else "Black"
        for f in sorted(iso1 - iso0):
            out.append(("structure", f"{who}'s {f}-pawn is now isolated."))
        for f in sorted(dbl1 - dbl0):
            out.append(("structure", f"{who} now has doubled {f}-pawns."))
    if p.piece_type == chess.PAWN and passed(after, mv.to_square) and not passed(b, mv.from_square):
        out.append(("structure", f"{side} creates a passed pawn on {chess.square_name(mv.to_square)}."))
    elif p.piece_type == chess.PAWN and passed(b, mv.from_square) and chess.square_rank(mv.to_square) in ((4, 5, 6) if color else (3, 2, 1)):
        out.append(("structure", f"Pushes the passed pawn to {chess.square_name(mv.to_square)}."))
    if b.is_capture(mv) and not b.is_en_passant(mv):
        t = b.piece_at(mv.to_square)
        if t and t.piece_type in (chess.KNIGHT, chess.BISHOP) and p.piece_type in (chess.KNIGHT, chess.BISHOP) and t.piece_type != p.piece_type \
                and after.attackers(not color, mv.to_square):
            out.append(("exchanges", f"Gives {NAME[p.piece_type]} for {NAME[t.piece_type]}: minor-piece quality matters now."))
        elif is_even_trade(b, mv):
            lead = material(b, color) - material(b, not color)
            extra = " Trading while ahead." if lead >= 2 else " Trading while behind." if lead <= -2 else ""
            out.append(("exchanges", f"Trades {NAME[t.piece_type]}s.{extra}"))
    return out


# ---------------------------------------------------------------------------------------- examples in my games
def _pov(cp, mate, white: bool) -> float | None:
    if cp is None and mate is None:
        return None
    w = win_pct(cp, mate)
    return w if white else 100 - w


def _find(b: chess.Board, best: chess.Move, played: chess.Move, loss: float, ply: int, w_before: float) -> list[tuple[str, str, str]]:
    """(theme, kind, note) for one of my positions."""
    out = []
    me = b.turn
    bp = b.piece_at(best.from_square)
    played_p = b.piece_at(played.from_square)
    differ = best != played
    quiet_best = not (b.is_capture(best) or b.gives_check(best))   # activity is about quiet improving moves
    after_best = b.copy()
    after_best.push(best)
    if differ and quiet_best and loss >= MIN_LOSS and ply >= 14 and bp and bp.piece_type in (chess.KNIGHT, chess.BISHOP, chess.ROOK, chess.QUEEN):
        wp = worst_piece(b, me)
        before, now = mobility(b, best.from_square), mobility(after_best, best.to_square)
        if wp and wp[0] == best.from_square and before <= 3 and now >= before + 2:
            out.append(("activity", "worst_piece",
                        f"Your {sq_name(b, best.from_square)} was your worst piece ({before} squares). {b.san(best)} gives it {now}."))
    if differ and quiet_best and loss >= MIN_LOSS and bp and bp.piece_type == chess.ROOK:
        fk = file_kind(after_best, chess.square_file(best.to_square), me)
        if fk and chess.square_file(best.to_square) != chess.square_file(best.from_square) and not file_kind(b, chess.square_file(best.from_square), me):
            out.append(("activity", "rook", f"{b.san(best)} puts the rook on the {fk} {chess.FILE_NAMES[chess.square_file(best.to_square)]}-file."))
        elif seventh(best.to_square, me) and not seventh(best.from_square, me):
            out.append(("activity", "rook", f"{b.san(best)}: a rook on the 7th rank."))
    if differ and quiet_best and loss >= MIN_LOSS and 9 <= ply <= 24 and len(undeveloped(b, me)) >= 2 and best.from_square in undeveloped(b, me) \
            and played.from_square not in undeveloped(b, me):
        out.append(("activity", "development",
                    f"You still had {len(undeveloped(b, me))} minor pieces at home; {b.san(best)} develops one."))
    if differ and loss >= MIN_LOSS and ply >= 10 and is_break(b, best):
        out.append(("structure", "pawn_break", f"{b.san(best)} is a pawn break: it attacks the opponent's pawn chain."))
    if differ and loss >= MIN_LOSS and bp and bp.piece_type == chess.PAWN and passed(b, best.from_square):
        out.append(("structure", "passed", f"Your pawn on {chess.square_name(best.from_square)} is passed: {b.san(best)} pushes it."))
    after_played = b.copy()
    after_played.push(played)
    if loss >= 8 and played_p and (played_p.piece_type == chess.PAWN or b.is_capture(played)) \
            and pawn_weaknesses(after_played, me) > pawn_weaknesses(b, me) and pawn_weaknesses(after_best, me) <= pawn_weaknesses(b, me):
        out.append(("structure", "weakened", f"{b.san(played)} left you with a new isolated or doubled pawn."))
    lead = material(b, me) - material(b, not me)
    if differ and loss >= 3 and lead >= 2 and is_even_trade(b, best):
        out.append(("exchanges", "trade_ahead", f"You were {lead} points up: {b.san(best)} trades pieces toward an easier ending."))
    if loss >= 8 and is_even_trade(b, played):
        t = b.piece_at(played.to_square)
        out.append(("exchanges", "bad_trade", f"{b.san(played)} traded {NAME[played_p.piece_type]} for {NAME[t.piece_type]}, but the "
                                               f"trade helped your opponent (−{loss:.0f}%)."))
    if loss >= 10 and ply >= 20 and w_before >= 85 and lead >= 3:
        out.append(("plans", "convert", f"You were winning ({w_before:.0f}%) and {lead} points up; {b.san(played)} let it slip. "
                                        f"{b.san(best)} keeps control."))
    if loss >= 10 and differ and not (b.is_capture(best) or b.gives_check(best)) and (b.is_capture(played) or b.gives_check(played)):
        out.append(("plans", "patience", f"The engine's {b.san(best)} is a quiet move; your forcing {b.san(played)} cost {loss:.0f}%."))
    return out


def generate(con) -> dict:
    ev = {r["epd"]: dict(r) for r in con.execute("SELECT epd, cp, mate, best_uci FROM evals")}
    tactic_ids = {r[0] for r in con.execute("SELECT id FROM puzzles WHERE source='mine'")}
    rows = []
    for m in con.execute("""SELECT m.game_id, m.ply, m.uci, m.fen_before, m.epd_before, m.epd_after, g.my_color
                            FROM moves m JOIN games g ON g.id = m.game_id WHERE m.is_mine=1 ORDER BY m.game_id, m.ply"""):
        if f"{m['game_id']}-{m['ply']}" in tactic_ids:
            continue
        e0, e1 = ev.get(m["epd_before"]), ev.get(m["epd_after"])
        if not e0 or not e1 or not e0["best_uci"]:
            continue
        white = m["my_color"] == "white"
        w0, w1 = _pov(e0["cp"], e0["mate"], white), _pov(e1["cp"], e1["mate"], white)
        if w0 is None or w1 is None:
            continue
        b = chess.Board(m["fen_before"])
        best, played = chess.Move.from_uci(e0["best_uci"]), chess.Move.from_uci(m["uci"])
        loss = 0.0 if best == played else max(0.0, w0 - w1)
        for theme, kind, note in _find(b, best, played, loss, m["ply"], w0):
            rows.append((f"{m['game_id']}-{m['ply']}-{kind}", theme, kind, m["game_id"], m["ply"], m["fen_before"],
                         best.uci(), played.uci(), round(loss, 1), note))
    con.execute("DELETE FROM theme_examples WHERE id NOT IN (SELECT example_id FROM theme_attempts)")
    con.executemany("""INSERT OR REPLACE INTO theme_examples (id, theme, kind, game_id, ply, fen, best_uci, played_uci, loss, note)
                       VALUES (?,?,?,?,?,?,?,?,?,?)""", rows)
    con.commit()
    counts: dict[str, int] = {}
    for r in rows:
        counts[f"{r[1]}/{r[2]}"] = counts.get(f"{r[1]}/{r[2]}", 0) + 1
    return counts


def week_master_games(con, a: str, b: str) -> int:
    """Master games studied (guess-the-move finished, or gone through in a book) in [a, b], for the plan's weekly target."""
    from analysis import books
    return books.games(con, a, b) + con.execute("SELECT COUNT(DISTINCT game_id) FROM master_attempts WHERE finished=1 AND substr(ts,1,10) BETWEEN ? AND ?",
                       (a, b)).fetchone()[0]


def main() -> None:
    con = connect(DB_PATH)
    for k, v in sorted(generate(con).items()):
        print(f"{k:28} {v}")


if __name__ == "__main__":
    main()
