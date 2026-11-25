"""Game review: my pre-engine notes vs the engine, mistake detection and error-type suggestions.

Mistakes are my moves that lost at least MISTAKE win-% points. Each gets a suggested category from
my plan's error journal list, decided from the board and the engine's main line after the move:

  Time trouble              my clock was low when I moved
  King safety               the engine line mates me or checks my king repeatedly
  Missed opponent threats   the opponent's winning capture/check was already on the board before my move
  Hanging pieces            the opponent's first reply takes a piece I left undefended
  Calculation errors        I started an exchange / the line wins material by force
  Opening misunderstandings no material lost, early in the game
  Endgames                  no material lost, in an endgame
  Poor trades               no material lost, I traded and the position got worse
"""
from __future__ import annotations

import json

import chess

from analysis.common import win_pct
from analysis.engine import ensure_evals

MISTAKE = 10.0          # win-% lost to list a move
BLUNDER = 30.0
TURNING = 15.0          # first mistake this big = the engine's turning point
PIECE = {chess.QUEEN: 9, chess.ROOK: 5, chess.BISHOP: 3, chess.KNIGHT: 3, chess.PAWN: 1}
PIECE_NAME = {chess.QUEEN: "queen", chess.ROOK: "rook", chess.BISHOP: "bishop", chess.KNIGHT: "knight",
              chess.PAWN: "pawn", chess.KING: "king"}
CATEGORY_KIND = {   # plan question: was the deciding error tactical, strategic, opening-related, or time-related?
    "Time trouble": "time", "Opening misunderstandings": "opening", "Hanging pieces": "tactical",
    "Missed opponent threats": "tactical", "Calculation errors": "tactical", "King safety": "tactical",
    "Poor trades": "strategic", "Endgames": "strategic", None: "strategic",
}


def material(board: chess.Board, color: chess.Color) -> int:
    return sum(len(board.pieces(pt, color)) * v for pt, v in PIECE.items())


def move_label(ply: int, san: str) -> str:
    return f"{(ply + 1) // 2}{'.' if ply % 2 else '...'}{san}"


def game_moves(con, game_id: str) -> tuple[dict, list[dict]]:
    g = con.execute("""SELECT g.*, o.name opening FROM games g LEFT JOIN game_openings o ON o.game_id = g.id
                       WHERE g.id=?""", (game_id,)).fetchone()
    if not g:
        raise KeyError(game_id)
    moves = [dict(r) for r in con.execute(
        "SELECT ply, san, uci, fen_before, epd_before, epd_after, is_mine, clock_after, time_spent "
        "FROM moves WHERE game_id=? ORDER BY ply", (game_id,))]
    # my clock *before* each of my moves = my clock after my previous move (or the starting time)
    last = {True: float(g["base_seconds"] or 0), False: float(g["base_seconds"] or 0)}
    for m in moves:
        mine = bool(m["is_mine"])
        m["clock_before"] = last[mine] if g["base_seconds"] else None
        if m["clock_after"] is not None:
            last[mine] = m["clock_after"]
        b = chess.Board(m["fen_before"])
        b.push_uci(m["uci"])
        m["fen_after"] = b.fen()
    return dict(g), moves


def ensure_game_evals(con, moves: list[dict]) -> int:
    """Quick engine pass for any positions of this game the background job hasn't reached."""
    epds = [m["epd_before"] for m in moves] + [moves[-1]["epd_after"]] if moves else []
    return ensure_evals(con, epds, nodes=300_000, multipv=1)


def _evals(con, epds: list[str]) -> dict[str, dict]:
    out = {}
    for i in range(0, len(epds), 500):
        chunk = epds[i:i + 500]
        for r in con.execute(f"SELECT epd, cp, mate, best_uci, multipv FROM evals WHERE epd IN ({','.join('?' * len(chunk))})", chunk):
            out[r["epd"]] = dict(r)
    return out


def _pov(e: dict | None, white: bool) -> float | None:
    if not e or (e["cp"] is None and e["mate"] is None):
        return None
    w = win_pct(e["cp"], e["mate"])
    return w if white else 100 - w


def classify(board: chess.Board, move: chess.Move, after_eval: dict | None, ply: int,
             clock_before: float | None, base: int | None) -> tuple[str | None, str]:
    """Suggested journal category + a one-line reason, for my move `move` in `board`."""
    me, opp = board.turn, not board.turn
    san = board.san(move)
    if clock_before is not None and base and clock_before < max(30.0, 0.1 * base):
        return "Time trouble", f"You had only {int(clock_before)}s left when you played {san}."

    after = board.copy()
    after.push(move)
    pv: list[str] = []
    if after_eval and after_eval.get("multipv"):
        lines = json.loads(after_eval["multipv"])
        pv = lines[0]["pv"] if lines else []
    mate_against_me = after_eval and after_eval.get("mate") is not None and (
        (after_eval["mate"] < 0) == (me == chess.WHITE))

    # play out the engine line (opponent first) and measure what I lose
    b = after.copy()
    start = material(board, me) - material(board, opp)     # before my move, so my own captures count
    checks_on_me, first_opp, diffs = 0, None, []
    for i, u in enumerate(pv[:8]):
        mv = chess.Move.from_uci(u)
        if mv not in b.legal_moves:
            break
        if i == 0:
            first_opp = mv
        if b.turn == opp and b.gives_check(mv):
            checks_on_me += 1
        b.push(mv)
        if b.turn == opp:            # after my recapture/reply: material is "settled"
            diffs.append(material(b, me) - material(b, opp))
    lost = start - (diffs[-1] if diffs else material(after, me) - material(after, opp))

    if mate_against_me or checks_on_me >= 2:
        return "King safety", (f"After {san} the engine finds a mating attack." if mate_against_me
                               else f"After {san} your king gets hit by repeated checks.")
    if lost >= 2 and first_opp is not None:
        opp_san = after.san(first_opp)
        target = after.piece_at(first_opp.to_square)
        if not board.is_check():
            null = board.copy()
            null.push(chess.Move.null())
            same_target = board.piece_at(first_opp.to_square)
            if first_opp in null.legal_moves and (null.is_capture(first_opp) or null.gives_check(first_opp)) \
                    and first_opp.to_square != move.to_square and same_target == target:
                return "Missed opponent threats", f"{opp_san} was already on the board before your move, and {san} didn't stop it."
        if target and target.color == me and after.is_capture(first_opp) and not after.attackers(me, first_opp.to_square):
            where = chess.square_name(first_opp.to_square)
            return "Hanging pieces", f"After {san}, your {PIECE_NAME[target.piece_type]} on {where} was undefended and {opp_san} took it."
        if board.is_capture(move):
            return "Calculation errors", f"{san} started an exchange that loses material: the engine line comes out {lost} points ahead for your opponent."
        return "Calculation errors", f"After {san} the opponent wins material by force (starting with {opp_san})."
    if ply <= 24:
        return "Opening misunderstandings", f"No material was lost, but {san} left you with a worse opening position."
    npm = sum(material(board, c) - len(board.pieces(chess.PAWN, c)) for c in (chess.WHITE, chess.BLACK))
    if npm <= 16:
        return "Endgames", f"An endgame decision: {san} made the ending harder without losing material."
    if board.is_capture(move):
        return "Poor trades", f"{san} traded into a worse position."
    return None, f"No forced material loss: a positional choice the engine dislikes."


# move-quality symbols, for both players
ONLY_GAP = 15.0         # "!": the played move is the engine's choice and the next best is this much worse
INTERESTING_LOSS = 5.0  # "!?": a sacrifice within this much of the best move
GLYPHS = ["!!", "!", "!?", "?!", "?", "??"]


def _gave_material(board: chess.Board, move: chess.Move, after: dict | None) -> bool:
    """Did the mover really give up material? Follow the engine's best line after the move (up to 6 plies) and
    look at the material balance after each of the mover's turns: a sacrifice only if even the best of those
    is at least 2 points worse than before the move. Trades and in-between checks don't count, and a line
    too short to judge (under 4 plies) isn't called a sacrifice."""
    me = board.turn
    bal = lambda b: material(b, me) - material(b, not me)
    before = bal(board)
    lines = json.loads((after or {}).get("multipv") or "[]")
    pv = lines[0]["pv"][:6] if lines else []
    if len(pv) < 4:
        return False
    b = board.copy(stack=False)
    b.push(move)
    seen = []
    for i, u in enumerate(pv):
        try:
            b.push(chess.Move.from_uci(u))
        except ValueError:
            break
        if i % 2 == 1:          # after my reply: the material I've actually got back
            seen.append(bal(b))
    return bool(seen) and max(seen) <= before - 2


def move_glyph(board: chess.Board, move: chess.Move, ev_before: dict | None, ev_after: dict | None,
               prev: chess.Move | None) -> tuple[str | None, float | None]:
    """The engine's symbol for a move (!!, !, !?, ?!, ?, ??) and the win-% it lost, from the mover's side."""
    white = board.turn == chess.WHITE
    before, after = _pov(ev_before, white), _pov(ev_after, white)
    if before is None or after is None:
        return None, None
    loss = before - after
    if loss >= BLUNDER:
        return "??", loss
    if loss >= 20:
        return "?", loss
    if loss >= MISTAKE:
        return "?!", loss
    lines = json.loads((ev_before or {}).get("multipv") or "[]")
    wins = [win_pct(l.get("cp"), l.get("mate")) if white else 100 - win_pct(l.get("cp"), l.get("mate")) for l in lines]
    if not lines or board.legal_moves.count() <= 2:
        return None, loss
    recapture = prev is not None and board.is_capture(move) and move.to_square == prev.to_square
    sac = _gave_material(board, move, ev_after)
    is_best = move.uci() == lines[0]["uci"] or loss < 1
    only = is_best and len(wins) > 1 and wins[0] - wins[1] >= ONLY_GAP and after >= 30 and not recapture
    if only:
        return ("!!" if sac else "!"), loss
    if not is_best and loss < INTERESTING_LOSS and sac and after >= 30:
        return "!?", loss
    return None, loss


def engine_view(con, game: dict, moves: list[dict]) -> dict:
    white = game["my_color"] == "white"
    ev = _evals(con, list({m["epd_before"] for m in moves} | {m["epd_after"] for m in moves}))
    curve, mistakes = [{"ply": 0, "win": _pov(ev.get(moves[0]["epd_before"]), white) if moves else None}], []
    for m in moves:
        before, after = _pov(ev.get(m["epd_before"]), white), _pov(ev.get(m["epd_after"]), white)
        curve.append({"ply": m["ply"], "win": round(after, 1) if after is not None else None})
        if not m["is_mine"] or before is None or after is None:
            continue
        loss = before - after
        if loss < MISTAKE:
            continue
        board = chess.Board(m["fen_before"])
        best_uci = (ev.get(m["epd_before"]) or {}).get("best_uci")
        best_san = board.san(chess.Move.from_uci(best_uci)) if best_uci else None
        cat, reason = classify(board, chess.Move.from_uci(m["uci"]), ev.get(m["epd_after"]), m["ply"],
                               m["clock_before"], game["base_seconds"])
        mistakes.append({"ply": m["ply"], "label": move_label(m["ply"], m["san"]), "san": m["san"], "uci": m["uci"],
                         "fen": m["fen_before"], "best_san": best_san, "best_uci": best_uci,
                         "best_label": move_label(m["ply"], best_san) if best_san else None,
                         "before": round(before, 1), "after": round(after, 1), "loss": round(loss, 1),
                         "severity": "blunder" if loss >= BLUNDER else "mistake" if loss >= 20 else "inaccuracy",
                         "category": cat, "reason": reason, "kind": CATEGORY_KIND.get(cat, "strategic")})
    turning = next((x for x in mistakes if x["loss"] >= TURNING), max(mistakes, key=lambda x: x["loss"], default=None))
    coverage = sum(1 for c in curve[1:] if c["win"] is not None) / max(1, len(moves))
    # symbols for every move, both players
    marks, prev = [], None
    counts = {side: {g: 0 for g in GLYPHS} for side in ("me", "opponent")}
    for m in moves:
        board = chess.Board(m["fen_before"])
        mv = chess.Move.from_uci(m["uci"])
        glyph, loss = move_glyph(board, mv, ev.get(m["epd_before"]), ev.get(m["epd_after"]), prev)
        prev = mv
        if glyph:
            side = "me" if m["is_mine"] else "opponent"
            counts[side][glyph] += 1
            marks.append({"ply": m["ply"], "glyph": glyph, "side": side, "label": move_label(m["ply"], m["san"]),
                          "loss": round(loss, 1) if loss is not None else None})
    return {"curve": curve, "mistakes": mistakes, "turning": turning, "coverage": round(coverage, 2),
            "marks": marks, "glyph_counts": counts}


def compare(review: dict, view: dict, moves: list[dict]) -> list[dict]:
    """Plain-language comparison of my notes with the engine (the point of pre-engine analysis)."""
    out = []
    t = view["turning"]
    by_ply = {c["ply"]: c["win"] for c in view["curve"]}
    label = lambda ply: move_label(ply, moves[ply - 1]["san"]) if 1 <= ply <= len(moves) else f"ply {ply}"
    mine = review.get("turning_ply")
    if mine and t:
        gap = abs(mine - t["ply"]) // 2
        if mine == t["ply"]:
            out.append({"ok": True, "text": f"You found the turning point exactly: {t['label']} (−{t['loss']:.0f}%)."})
        elif gap <= 2:
            out.append({"ok": True, "text": f"Close: you marked {label(mine)}, the engine's turning point is {t['label']} (−{t['loss']:.0f}%)."})
        else:
            when = "earlier" if t["ply"] < mine else "later"
            out.append({"ok": False, "text": f"You marked {label(mine)}, but the engine's turning point came {when}: "
                                             f"{t['label']} lost {t['loss']:.0f}% (best was {t['best_san']})."})
    elif not t:
        out.append({"ok": True, "text": "The engine found no serious mistakes by you in this game."})
    if review.get("confused_ply"):
        w = by_ply.get(review["confused_ply"])
        if w is not None:
            out.append({"ok": None, "text": f"You first felt confused at {label(review['confused_ply'])}; your winning chances were {w:.0f}% there."})
    if review.get("distrust_ply"):
        hit = next((x for x in view["mistakes"] if x["ply"] == review["distrust_ply"]), None)
        out.append({"ok": bool(hit), "text": (f"Your instinct was right: {hit['label']} cost {hit['loss']:.0f}%." if hit else
                                              f"The engine doesn't rate {label(review['distrust_ply'])} as a mistake.")})
    if review.get("deciding_error") and t:
        same = review["deciding_error"] == t["kind"]
        out.append({"ok": same, "text": f"You called the deciding error {review['deciding_error']}; "
                                        f"the app suggests {t['kind']} ({t['category'] or 'positional'})." if not same else
                                        f"You and the app agree the deciding error was {t['kind']}."})
    return out
