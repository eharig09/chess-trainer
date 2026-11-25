"""Winning positions I didn't win: practise converting them against the engine.

A position qualifies when, in a game I drew or lost,
  - I was 3+ points of material up after two opponent replies in a row (the plan's "lasting material lead"), and
  - the engine agreed I was winning there (win chance >= MIN_WIN), so it isn't a lead with full compensation.
The drill starts at that moment, with me to move. It is played with the endgame coach (goal "convert"): the
coach defends with the engine, flags a move that throws the win away, and counts the position as converted once
the advantage is decisive (see coach.status).

For each position I also record where the advantage slipped in the game: my first later move that dropped my win
chance below SLIP_BELOW, and the engine's better move there.
"""
from __future__ import annotations

import json

import chess

from analysis.common import win_pct

PIECE = {chess.QUEEN: 9, chess.ROOK: 5, chess.BISHOP: 3, chess.KNIGHT: 3, chess.PAWN: 1}
MIN_LEAD = 3
MIN_WIN = 80.0
SLIP_BELOW = 65.0
MAX_MOVES = 30


def material(b: chess.Board, c: chess.Color) -> int:
    return sum(len(b.pieces(pt, c)) * v for pt, v in PIECE.items())


def _win(cp, mate, me: chess.Color) -> float | None:
    if cp is None and mate is None:
        return None
    w = win_pct(cp, mate)
    return w if me == chess.WHITE else 100 - w


def find(con) -> list[dict]:
    out = []
    games = con.execute("""SELECT id, my_color, result, termination, date, opponent, speed, time_control FROM games
                           WHERE result IN ('loss', 'draw') ORDER BY date DESC""").fetchall()
    for g in games:
        me = chess.WHITE if g["my_color"] == "white" else chess.BLACK
        rows = con.execute(
            """SELECT m.ply, m.san, m.uci, m.fen_before, m.epd_after, m.is_mine, eb.cp bcp, eb.mate bmate, eb.best_uci,
                      ea.cp acp, ea.mate amate
               FROM moves m LEFT JOIN evals eb ON eb.epd = m.epd_before LEFT JOIN evals ea ON ea.epd = m.epd_after
               WHERE m.game_id=? ORDER BY m.ply""", (g["id"],)).fetchall()
        streak, start = 0, None
        for i, r in enumerate(rows):
            if r["is_mine"]:
                continue
            b = chess.Board()
            b.set_epd(r["epd_after"])
            streak = streak + 1 if material(b, me) - material(b, not me) >= MIN_LEAD else 0
            if streak >= 2 and i + 1 < len(rows):
                nxt = rows[i + 1]                       # my move from here
                w = _win(nxt["bcp"], nxt["bmate"], me)
                if w is not None and w >= MIN_WIN:
                    start = (i + 1, nxt, b, w)
                    break
        if not start:
            continue
        k, mv, board, w = start
        slip = None
        for r in rows[k:]:
            if not r["is_mine"]:
                continue
            wa = _win(r["acp"], r["amate"], me)
            if wa is not None and wa < SLIP_BELOW:
                bb = chess.Board(r["fen_before"])
                best = None
                if r["best_uci"]:
                    try:
                        best = bb.san(chess.Move.from_uci(r["best_uci"]))
                    except ValueError:
                        best = None
                n = (r["ply"] + 1) // 2
                slip = {"ply": r["ply"], "label": f"{n}{'.' if r['ply'] % 2 else '...'}{r['san']}", "best": best,
                        "win_after": round(wa)}
                break
        out.append({
            "id": f"conv-{g['id']}-{mv['ply']}", "game_id": g["id"], "ply": mv["ply"], "fen": mv["fen_before"],
            "date": g["date"], "opponent": g["opponent"], "color": g["my_color"], "speed": g["speed"],
            "time_control": g["time_control"], "result": g["result"], "termination": g["termination"],
            "lead": material(board, me) - material(board, not me), "win": round(w), "slip": slip,
            "move_no": (mv["ply"] + 1) // 2,
        })
    return out


def by_id(con, cid: str) -> dict | None:
    try:
        _, rest = cid.split("-", 1)
        gid, ply = rest.rsplit("-", 1)
    except ValueError:
        return None
    for p in find_for_game(con, gid):
        if p["id"] == cid:
            return p
    return None


def find_for_game(con, gid: str) -> list[dict]:
    # cheap enough to recompute (one game); keeps the data in step with new engine evals
    return [p for p in find(con) if p["game_id"] == gid]


IDEAS = (
    "Trade pieces, not pawns: every exchange makes your extra material count for more.",
    "Before each move, check your opponent's threats: checks, captures, attacks on loose pieces.",
    "Keep your king safe and your pieces protected; the opponent's only hope is a tactic.",
    "Don't hurry: a slow, safe move that keeps the advantage beats a flashy one that risks it.",
    "Create a passed pawn on the side where you're stronger and push it with support.",
)


def summary_text(p: dict) -> str:
    res = "drew" if p["result"] == "draw" else ("lost on time" if p["termination"] == "Time forfeit" else "lost")
    s = f"You were {p['lead']} points up here (win chance {p['win']}%) and {res}."
    if p["slip"]:
        s += f" The advantage slipped with {p['slip']['label']}" + (f" (better: {p['slip']['best']})." if p["slip"]["best"] else ".")
    return s + " Convert it this time."


def to_json(p: dict) -> str:
    return json.dumps(p)
