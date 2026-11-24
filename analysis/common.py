"""Shared paths, DB helpers and chess utilities for the analysis pipeline and server."""
from __future__ import annotations

import math
import sqlite3
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"
RAW_DIR = DATA_DIR / "raw"
DB_PATH = DATA_DIR / "trainer.db"
STOCKFISH = ROOT / "engines" / "stockfish.exe"
USERNAME = "eharig09"

SCHEMA = """
CREATE TABLE IF NOT EXISTS games (
    id            TEXT PRIMARY KEY,
    site          TEXT,
    date          TEXT,          -- YYYY-MM-DD (UTC)
    utc_time      TEXT,
    event         TEXT,
    rated         INTEGER,
    speed         TEXT,          -- bullet | blitz | rapid | classical (Lichess definition)
    time_control  TEXT,          -- e.g. "300+3"
    base_seconds  INTEGER,
    increment     INTEGER,
    my_color      TEXT,          -- white | black
    opponent      TEXT,
    my_elo        INTEGER,
    opp_elo       INTEGER,
    result        TEXT,          -- win | draw | loss  (from my perspective)
    termination   TEXT,
    ply_count     INTEGER,
    final_epd     TEXT,
    pgn           TEXT
);
CREATE INDEX IF NOT EXISTS idx_games_date ON games(date);
CREATE INDEX IF NOT EXISTS idx_games_speed ON games(speed);

CREATE TABLE IF NOT EXISTS moves (
    game_id     TEXT NOT NULL REFERENCES games(id),
    ply         INTEGER NOT NULL,       -- 1 = White's first move
    san         TEXT NOT NULL,
    uci         TEXT NOT NULL,
    fen_before  TEXT NOT NULL,
    epd_before  TEXT NOT NULL,          -- FEN without move counters; join key to evals
    epd_after   TEXT NOT NULL,
    is_mine     INTEGER NOT NULL,
    clock_after REAL,                   -- seconds left after the move
    time_spent  REAL,                   -- seconds spent on the move
    PRIMARY KEY (game_id, ply)
);
CREATE INDEX IF NOT EXISTS idx_moves_epd ON moves(epd_before);

-- Engine cache keyed by position (transpositions share an entry).
CREATE TABLE IF NOT EXISTS evals (
    epd        TEXT PRIMARY KEY,
    cp         INTEGER,      -- centipawns, White's point of view (NULL if mate)
    mate       INTEGER,      -- mate in N, White's POV (+ White mates), NULL otherwise
    best_uci   TEXT,
    multipv    TEXT,         -- JSON list of {uci, cp, mate, pv[]} (White POV)
    nodes      INTEGER,
    depth      INTEGER,
    engine     TEXT,
    created_at TEXT DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS square_attempts (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    ts          TEXT DEFAULT (datetime('now')),
    session_id  TEXT,
    mode        TEXT NOT NULL,     -- find | name | color
    orientation TEXT NOT NULL,     -- white | black
    target      TEXT NOT NULL,     -- e.g. "e4"
    answer      TEXT,
    correct     INTEGER NOT NULL,
    ms          INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_sq_target ON square_attempts(target);

-- Opening names from the Lichess chess-openings dataset (CC0), keyed by position.
CREATE TABLE IF NOT EXISTS opening_names (
    epd  TEXT PRIMARY KEY,
    eco  TEXT,
    name TEXT,
    ply  INTEGER
);
-- Deepest named position each game reached.
CREATE TABLE IF NOT EXISTS game_openings (
    game_id TEXT PRIMARY KEY REFERENCES games(id),
    eco     TEXT,
    name    TEXT,
    family  TEXT,      -- part of the name before ':' (e.g. "French Defense")
    ply     INTEGER
);
-- Lines I have chosen to learn (adopted suggestions or confirmed current lines).
CREATE TABLE IF NOT EXISTS repertoire (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    color      TEXT NOT NULL,          -- which side I play in this line
    path       TEXT NOT NULL,          -- space-separated UCI moves from the start, including my move
    san_line   TEXT NOT NULL,
    name       TEXT,
    source     TEXT NOT NULL,          -- adopted | current
    note       TEXT,
    created_at TEXT DEFAULT (datetime('now')),
    UNIQUE (color, path)
);
-- Personal endgame studies: positions from my games where I spoiled a won/drawn ending.
CREATE TABLE IF NOT EXISTS endgame_mine (
    id          TEXT PRIMARY KEY,
    game_id     TEXT NOT NULL,
    ply         INTEGER NOT NULL,
    fen         TEXT NOT NULL,
    color       TEXT NOT NULL,
    goal        TEXT NOT NULL,      -- win | draw
    played_san  TEXT,
    best_san    TEXT,
    source      TEXT,               -- tablebase | engine
    date        TEXT,
    opponent    TEXT,
    speed       TEXT,
    created_at  TEXT DEFAULT (datetime('now'))
);
-- Endgame training history and spaced-repetition schedule (test mode).
CREATE TABLE IF NOT EXISTS endgame_attempts (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    study_id   TEXT NOT NULL,
    mode       TEXT NOT NULL,          -- train | test
    result     TEXT NOT NULL,          -- success | failed | abandoned
    my_moves   INTEGER,
    hints      INTEGER DEFAULT 0,
    mistakes   INTEGER DEFAULT 0,
    ts         TEXT DEFAULT (datetime('now'))
);
CREATE INDEX IF NOT EXISTS idx_eg_attempts ON endgame_attempts(study_id);
CREATE TABLE IF NOT EXISTS endgame_review (
    study_id      TEXT PRIMARY KEY,
    streak        INTEGER NOT NULL DEFAULT 0,
    interval_days REAL NOT NULL DEFAULT 0,
    due           TEXT NOT NULL,       -- YYYY-MM-DD
    last_result   TEXT,
    last_ts       TEXT
);
-- Cached Lichess endgame tablebase responses (≤7 pieces).
CREATE TABLE IF NOT EXISTS tb_cache (
    epd        TEXT PRIMARY KEY,
    json       TEXT NOT NULL,
    fetched_at TEXT DEFAULT (datetime('now'))
);
-- Cached Lichess Opening Explorer responses.
CREATE TABLE IF NOT EXISTS explorer_cache (
    key        TEXT PRIMARY KEY,
    json       TEXT NOT NULL,
    fetched_at TEXT DEFAULT (datetime('now'))
);
"""


def connect(path: Path = DB_PATH, *, schema: bool = True, check_same_thread: bool = True) -> sqlite3.Connection:
    """Open the DB. The server passes schema=False (created once at startup) and
    check_same_thread=False (FastAPI may close a dependency in a different worker thread)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(path, timeout=30, check_same_thread=check_same_thread)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA journal_mode=WAL")   # lets the engine job write while the app reads
    con.execute("PRAGMA foreign_keys=ON")
    if schema:
        con.executescript(SCHEMA)
    return con


def speed_of(base: int, inc: int) -> str:
    """Lichess speed category from estimated game duration (base + 40 * increment)."""
    est = base + 40 * inc
    if est < 30:
        return "ultrabullet"
    if est < 180:
        return "bullet"
    if est < 480:
        return "blitz"
    if est < 1500:
        return "rapid"
    return "classical"


def win_pct(cp: int | None, mate: int | None) -> float:
    """Lichess win-probability (0-100) from White's POV."""
    if mate is not None:
        return 100.0 if mate > 0 else 0.0
    cp = max(-1000, min(1000, cp or 0))
    return 50 + 50 * (2 / (1 + math.exp(-0.00368208 * cp)) - 1)
