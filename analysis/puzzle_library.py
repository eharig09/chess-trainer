"""Puzzle library from the Lichess puzzle database (CC0: https://database.lichess.org/#puzzles).

`import_db` reads the downloaded lichess_db_puzzle.csv.zst and keeps a balanced selection: well-rated, often
played puzzles, up to PER_CELL for each (theme, 200-point rating band). Each Lichess puzzle starts one move early:
the FEN is before the opponent's move, and the first move in `moves` is that move (played automatically).

Sets are themes ("lib:fork", "lib:rookEndgame"). Puzzles are picked near my library rating, which moves with
every attempt (a simple Elo update), so a set gets harder as I get better at it.

    python -m analysis.puzzle_library data/raw/lichess_db_puzzle.csv.zst
"""
from __future__ import annotations

import csv
import io
import random
import sys
import time
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS lib_puzzles (
    id         TEXT PRIMARY KEY,
    fen        TEXT NOT NULL,
    moves      TEXT NOT NULL,       -- uci, space separated; the first is the opponent's
    rating     INTEGER NOT NULL,
    popularity INTEGER,
    plays      INTEGER,
    themes     TEXT NOT NULL,       -- space separated Lichess theme keys
    game_url   TEXT,
    opening    TEXT
);
CREATE INDEX IF NOT EXISTS lib_puzzles_rating ON lib_puzzles(rating);
CREATE TABLE IF NOT EXISTS lib_puzzle_themes (
    theme     TEXT NOT NULL,
    puzzle_id TEXT NOT NULL,
    rating    INTEGER NOT NULL,
    PRIMARY KEY (theme, puzzle_id)
);
CREATE INDEX IF NOT EXISTS lib_puzzle_themes_rating ON lib_puzzle_themes(theme, rating);
CREATE TABLE IF NOT EXISTS lib_rating (
    key    TEXT PRIMARY KEY,        -- "library"
    rating REAL NOT NULL,
    games  INTEGER NOT NULL DEFAULT 0
);
"""

ENDGAME_SETS = [
    ("pawnEndgame", "Pawn endings"), ("rookEndgame", "Rook endings"), ("bishopEndgame", "Bishop endings"),
    ("knightEndgame", "Knight endings"), ("queenEndgame", "Queen endings"), ("queenRookEndgame", "Queen and rook endings"),
]
TACTIC_SETS = [
    ("hangingPiece", "Hanging pieces"), ("fork", "Forks"), ("pin", "Pins"), ("skewer", "Skewers"),
    ("discoveredAttack", "Discovered attacks"), ("doubleCheck", "Double check"), ("trappedPiece", "Trapped pieces"),
    ("capturingDefender", "Removing the defender"), ("deflection", "Deflection"), ("attraction", "Attraction"),
    ("clearance", "Clearance"), ("interference", "Interference"), ("intermezzo", "In-between moves"),
    ("xRayAttack", "X-ray attacks"), ("backRankMate", "Back-rank mates"), ("mateIn1", "Mate in 1"),
    ("mateIn2", "Mate in 2"), ("mateIn3", "Mate in 3"), ("smotheredMate", "Smothered mates"),
    ("sacrifice", "Sacrifices"), ("quietMove", "Quiet moves"), ("defensiveMove", "Defensive moves"),
    ("promotion", "Promotion"), ("advancedPawn", "Advanced pawns"), ("zugzwang", "Zugzwang"),
    ("exposedKing", "Exposed king"), ("kingsideAttack", "Kingside attack"),
]
SETS = {k: v for k, v in ENDGAME_SETS + TACTIC_SETS}
PER_CELL = 400                    # puzzles per (theme, 200-point band)
BANDS = range(800, 2600, 200)     # 800-999 ... 2400-2599
MIN_POPULARITY, MIN_PLAYS, MAX_RD = 85, 500, 90
K = 24                            # rating step


def ensure(con) -> None:
    con.executescript(SCHEMA)


def import_db(con, path: str | Path, per_cell: int = PER_CELL, log=print) -> dict:
    import zstandard
    ensure(con)
    t0 = time.time()
    cells: dict[tuple[str, int], int] = {}
    rows, links, seen = [], [], 0
    with open(path, "rb") as f:
        reader = csv.DictReader(io.TextIOWrapper(zstandard.ZstdDecompressor().stream_reader(f), encoding="utf-8"))
        for r in reader:
            seen += 1
            try:
                rating, pop, plays, rd = int(r["Rating"]), int(r["Popularity"]), int(r["NbPlays"]), int(r["RatingDeviation"])
            except ValueError:
                continue
            if pop < MIN_POPULARITY or plays < MIN_PLAYS or rd > MAX_RD or not BANDS.start <= rating < BANDS.stop:
                continue
            band = rating // 200 * 200
            themes = r["Themes"].split()
            wanted = [t for t in themes if t in SETS and cells.get((t, band), 0) < per_cell]
            if not wanted:
                continue
            for t in wanted:
                cells[(t, band)] = cells.get((t, band), 0) + 1
            rows.append((r["PuzzleId"], r["FEN"], r["Moves"], rating, pop, plays, " ".join(themes), r["GameUrl"], r["OpeningTags"] or None))
            links.extend((t, r["PuzzleId"], rating) for t in themes if t in SETS)
            if len(rows) >= 5000:
                _flush(con, rows, links)
                rows, links = [], []
    _flush(con, rows, links)
    n = con.execute("SELECT COUNT(*) FROM lib_puzzles").fetchone()[0]
    log(f"read {seen:,} puzzles, library now has {n:,} ({time.time() - t0:.0f}s)")
    return {"read": seen, "library": n}


def _flush(con, rows, links) -> None:
    con.executemany("INSERT OR IGNORE INTO lib_puzzles (id, fen, moves, rating, popularity, plays, themes, game_url, opening) "
                    "VALUES (?,?,?,?,?,?,?,?,?)", rows)
    con.executemany("INSERT OR IGNORE INTO lib_puzzle_themes (theme, puzzle_id, rating) VALUES (?,?,?)", links)
    con.commit()


def rating(con, start: float = 1500) -> dict:
    ensure(con)
    r = con.execute("SELECT rating, games FROM lib_rating WHERE key='library'").fetchone()
    return {"rating": round(r[0]) if r else round(start), "games": r[1] if r else 0}


def update_rating(con, puzzle_rating: int, solved: bool, start: float = 1500) -> dict:
    cur = rating(con, start)
    exp = 1 / (1 + 10 ** ((puzzle_rating - cur["rating"]) / 400))
    k = K * (1.5 if cur["games"] < 20 else 1)          # settle faster at the start
    new = cur["rating"] + k * ((1 if solved else 0) - exp)
    con.execute("INSERT INTO lib_rating (key, rating, games) VALUES ('library', ?, ?) "
                "ON CONFLICT(key) DO UPDATE SET rating=excluded.rating, games=excluded.games", (new, cur["games"] + 1))
    return {"rating": round(new), "change": round(new - cur["rating"])}


def next_puzzle(con, theme: str, around: int, exclude: set[str] | None = None, rng: random.Random | None = None) -> dict | None:
    """A puzzle of this theme near my rating that I haven't tried recently (widening the window if needed)."""
    rng = rng or random.Random()
    recent = {r[0] for r in con.execute(
        "SELECT item_id FROM practice_log WHERE set_key LIKE 'lib:%' ORDER BY id DESC LIMIT 400")} | (exclude or set())
    for width in (100, 200, 350, 600, 2000):
        ids = [r[0] for r in con.execute(
            "SELECT puzzle_id FROM lib_puzzle_themes WHERE theme=? AND rating BETWEEN ? AND ? LIMIT 400",
            (theme, around - width, around + width)) if r[0] not in recent]
        if ids:
            pid = rng.choice(ids)
            r = con.execute("SELECT * FROM lib_puzzles WHERE id=?", (pid,)).fetchone()
            return dict(zip([d[0] for d in con.execute("SELECT * FROM lib_puzzles LIMIT 0").description], r))
    return None


def next_mixed(con, themes: list[str], around: int, rng: random.Random | None = None) -> tuple[str, dict] | None:
    """A random puzzle from any of these themes, near my rating: the theme is drawn first (so a small theme
    comes up as often as a big one), then a puzzle of it. Returns (theme, puzzle)."""
    rng = rng or random.Random()
    pool = [t for t in themes if t in SETS]
    rng.shuffle(pool)
    for t in pool:
        p = next_puzzle(con, t, around, rng=rng)
        if p:
            return t, p
    return None


def counts(con) -> dict[str, int]:
    ensure(con)
    return {t: n for t, n in con.execute("SELECT theme, COUNT(*) FROM lib_puzzle_themes GROUP BY theme")}


if __name__ == "__main__":
    from analysis.common import connect
    path = sys.argv[1] if len(sys.argv) > 1 else "data/raw/lichess_db_puzzle.csv.zst"
    import_db(connect(), path)
