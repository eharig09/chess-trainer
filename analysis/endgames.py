"""Build the personal endgame book: positions from my own games where I spoiled a won or drawn ending.

Usage:  python -m analysis.endgames          (re-runnable; tablebase lookups are cached)

- ≤7 pieces: the tablebase gives the exact result before and after each of my moves.
- Bigger endgames (little material left): Stockfish evals from the background analysis are used
  where available, so re-run this after the engine pass finishes to find more.
"""
from __future__ import annotations

import time

import chess

from analysis import tablebase
from analysis.coach import RANK, _invert
from analysis.common import connect, win_pct

ENDGAME_MAX_PIECE_VALUE = 16      # non-pawn material on the board (both sides), e.g. R+B vs R+N


def non_pawn_material(board: chess.Board) -> int:
    vals = {chess.QUEEN: 9, chess.ROOK: 5, chess.BISHOP: 3, chess.KNIGHT: 3}
    return sum(len(board.pieces(pt, c)) * v for pt, v in vals.items() for c in (chess.WHITE, chess.BLACK))


def _pov(cp, mate, white: bool):
    if cp is None and mate is None:
        return None
    w = win_pct(cp, mate)
    return w if white else 100 - w


def scan(con, verbose: bool = True) -> int:
    done = {r[0] for r in con.execute("SELECT DISTINCT game_id FROM endgame_mine")}
    games = con.execute("SELECT id, my_color, date, opponent, speed FROM games ORDER BY date DESC").fetchall()
    added = probes = 0
    for g in games:
        if g["id"] in done:
            continue
        white = g["my_color"] == "white"
        me = chess.WHITE if white else chess.BLACK
        rows = con.execute(
            """SELECT m.ply, m.san, m.uci, m.fen_before, m.epd_before, m.epd_after,
                      eb.cp bcp, eb.mate bmate, eb.best_uci, ea.cp acp, ea.mate amate
               FROM moves m LEFT JOIN evals eb ON eb.epd = m.epd_before LEFT JOIN evals ea ON ea.epd = m.epd_after
               WHERE m.game_id = ? AND m.is_mine = 1 ORDER BY m.ply""", (g["id"],)).fetchall()
        for r in rows:
            board = chess.Board(r["fen_before"])
            if non_pawn_material(board) > ENDGAME_MAX_PIECE_VALUE:
                continue
            found = None
            if tablebase.applicable(board):
                e = tablebase.probe(con, board)
                probes += 1
                time.sleep(0.05)
                if not e:
                    continue
                before = tablebase.outcome_for(e, board, me)
                mv = next((m for m in e["moves"] if m["uci"] == r["uci"]), None)
                if mv and before:
                    after = _invert(tablebase._SIMPLE.get(mv["category"] or "unknown"))
                    if after and RANK[after] < RANK[before]:
                        best = e["moves"][0]["san"] if e["moves"] else None
                        found = (before, best, "tablebase")
            else:
                wb, wa = _pov(r["bcp"], r["bmate"], white), _pov(r["acp"], r["amate"], white)
                if wb is None or wa is None:
                    continue
                before = "win" if wb >= 80 else "draw" if wb >= 35 else None
                if before == "win" and wa < 60 or before == "draw" and wa < 20:
                    best = board.san(chess.Move.from_uci(r["best_uci"])) if r["best_uci"] else None
                    found = (before, best, "engine")
            if found:
                goal, best, src = found
                con.execute("INSERT OR REPLACE INTO endgame_mine (id, game_id, ply, fen, color, goal, played_san, "
                            "best_san, source, date, opponent, speed) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                            (f"mine-{g['id']}-{r['ply']}", g["id"], r["ply"], r["fen_before"], g["my_color"], goal,
                             r["san"], best, src, g["date"], g["opponent"], g["speed"]))
                con.commit()
                added += 1
                if verbose:
                    print(f"{g['date']} vs {g['opponent']}: move {(r['ply'] + 1) // 2} {r['san']} spoiled a {goal}"
                          f" (best {best}, {src})", flush=True)
                break   # first spoiled ending per game is the instructive one
    if verbose:
        print(f"{added} personal studies added ({probes} tablebase lookups)")
    return added


if __name__ == "__main__":
    scan(connect())
