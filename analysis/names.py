"""Opening names: load the Lichess chess-openings TSVs and label each game with its deepest named position.

Usage: python -m analysis.names        (also runs automatically at the end of ingest)
"""
from __future__ import annotations

import csv

import chess

from analysis.common import BUNDLE, connect

OPENINGS_DIR = BUNDLE / "data" / "ref" / "openings"
NAME_DEPTH = 40  # plies scanned per game


def _board_from_pgn(pgn: str) -> tuple[chess.Board, int]:
    board = chess.Board()
    for tok in pgn.split():
        if tok.endswith(".") or tok[0].isdigit() and "." in tok:
            continue
        board.push_san(tok)
    return board, board.ply()


def load_names(con) -> int:
    files = sorted(OPENINGS_DIR.glob("*.tsv"))
    if not files:
        return 0
    rows = []
    for f in files:
        with open(f, encoding="utf-8", newline="") as fh:
            for r in csv.DictReader(fh, delimiter="\t"):
                board, ply = _board_from_pgn(r["pgn"])
                rows.append((board.epd(), r["eco"], r["name"], ply))
    rows.sort(key=lambda r: r[3])  # shortest line wins when two names share a position
    con.executemany("INSERT OR IGNORE INTO opening_names VALUES (?,?,?,?)", rows)
    con.commit()
    return len(rows)


def label_games(con, relabel: bool = False) -> int:
    if not con.execute("SELECT 1 FROM opening_names LIMIT 1").fetchone():
        load_names(con)                     # a new database: the names come with the app (data/ref/openings)
    names = {r["epd"]: (r["eco"], r["name"]) for r in con.execute("SELECT epd, eco, name FROM opening_names")}
    if not names:
        return 0
    if relabel:
        con.execute("DELETE FROM game_openings")
    todo = [r[0] for r in con.execute(
        "SELECT id FROM games WHERE id NOT IN (SELECT game_id FROM game_openings)")]
    out = []
    for gid in todo:
        best = None
        for m in con.execute("SELECT ply, epd_after FROM moves WHERE game_id=? AND ply<=? ORDER BY ply",
                             (gid, NAME_DEPTH)):
            if m["epd_after"] in names:
                best = (m["ply"], *names[m["epd_after"]])
        if best:
            ply, eco, name = best
            out.append((gid, eco, name, name.split(":")[0].strip(), ply))
        else:
            out.append((gid, None, "Uncommon opening", "Uncommon opening", 0))
    con.executemany("INSERT OR REPLACE INTO game_openings VALUES (?,?,?,?,?)", out)
    con.commit()
    return len(out)


def main() -> None:
    con = connect()
    n = load_names(con)
    g = label_games(con, relabel=True)
    print(f"{n} named positions loaded; {g} games labelled")


if __name__ == "__main__":
    main()
