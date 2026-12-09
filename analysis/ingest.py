"""Import Lichess PGN files into SQLite.

Usage:  python -m analysis.ingest [path/to/file.pgn ...]
With no arguments, imports every .pgn in data/raw/. Re-running is safe: known games are skipped.
"""
from __future__ import annotations

import sys
from pathlib import Path

import chess
import chess.pgn

from analysis.common import RAW_DIR, connect, local_day, speed_of


def _int(v: str | None) -> int | None:
    try:
        return int(v)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return None


def _result(result: str, my_color: str) -> str:
    if result == "1/2-1/2":
        return "draw"
    if result not in ("1-0", "0-1"):
        return "unknown"
    return "win" if (result == "1-0") == (my_color == "white") else "loss"


def import_file(con, path: Path) -> tuple[int, int]:
    with open(path, encoding="utf-8") as fh:
        added, skipped, _ = import_pgn(con, fh)
    return added, skipped


def import_pgn(con, fh, keep=None) -> tuple[int, int, list[str]]:
    """Import games from an open PGN text stream. Returns (added, skipped, new game ids).
    `keep(headers)`, when given, decides which games to import (the others count as skipped)."""
    from analysis import profile
    me_name = (profile.username(con) or "").lower()
    if not me_name:
        raise RuntimeError("No Lichess account yet: connect your token in Settings first.")
    added = skipped = 0
    new_ids: list[str] = []
    known = {r[0] for r in con.execute("SELECT id FROM games")}
    while (game := chess.pgn.read_game(fh)) is not None:
        h = game.headers
        if h.get("Variant", "Standard") != "Standard" or (keep and not keep(h)):
            skipped += 1
            continue
        gid = h.get("GameId") or h.get("Site", "").rsplit("/", 1)[-1]
        if not gid or gid in known:
            skipped += 1
            continue

        players = (h.get("White", "").lower(), h.get("Black", "").lower())
        if me_name not in players:          # someone else's game (another player's PGN in data/raw)
            skipped += 1
            continue
        my_color = "white" if players[0] == me_name else "black"
        me, opp = ("White", "Black") if my_color == "white" else ("Black", "White")
        tc = h.get("TimeControl", "-")
        base, inc = (int(x) for x in tc.split("+")) if "+" in tc else (0, 0)

        board = game.board()
        rows = []
        last_clock = {chess.WHITE: float(base), chess.BLACK: float(base)}
        for ply, node in enumerate(game.mainline(), start=1):
            mover = board.turn
            fen_before, epd_before = board.fen(), board.epd()
            san = board.san(node.move)
            board.push(node.move)
            clk = node.clock()
            spent = None
            if clk is not None and base:
                spent = max(0.0, last_clock[mover] - clk + (inc if ply > 2 else 0))
                last_clock[mover] = clk
            rows.append((gid, ply, san, node.move.uci(), fen_before, epd_before, board.epd(),
                         int((mover == chess.WHITE) == (my_color == "white")), clk, spent))

        utc_date = h.get("UTCDate", h.get("Date", "")).replace(".", "-")
        con.execute(
            "INSERT INTO games (id, site, date, utc_date, utc_time, event, rated, speed, time_control, base_seconds, "
            "increment, my_color, opponent, my_elo, opp_elo, result, termination, ply_count, final_epd, pgn, "
            "my_rating_diff) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (gid, h.get("Site"), local_day(utc_date, h.get("UTCTime")), utc_date, h.get("UTCTime"), h.get("Event"),
             int("rated" in h.get("Event", "").lower()), speed_of(base, inc) if base else "correspondence",
             tc, base, inc, my_color, h.get(opp), _int(h.get(f"{me}Elo")), _int(h.get(f"{opp}Elo")),
             _result(h.get("Result", "*"), my_color), h.get("Termination"), len(rows), board.epd(),
             str(game), _int(h.get(f"{me}RatingDiff"))),
        )
        con.executemany("INSERT INTO moves VALUES (?,?,?,?,?,?,?,?,?,?)", rows)
        known.add(gid)
        new_ids.append(gid)
        added += 1
    con.commit()
    return added, skipped, new_ids


def main(argv: list[str]) -> None:
    paths = [Path(p) for p in argv] or sorted(RAW_DIR.glob("*.pgn"))
    con = connect()
    for p in paths:
        added, skipped = import_file(con, p)
        print(f"{p.name}: {added} games added, {skipped} skipped")
    from analysis.names import label_games, load_names
    if not con.execute("SELECT 1 FROM opening_names LIMIT 1").fetchone():
        load_names(con)
    label_games(con)
    n_games = con.execute("SELECT COUNT(*) FROM games").fetchone()[0]
    n_pos = con.execute("SELECT COUNT(DISTINCT epd_before) FROM moves").fetchone()[0]
    print(f"DB now has {n_games} games, {n_pos} distinct positions")


if __name__ == "__main__":
    main(sys.argv[1:])
