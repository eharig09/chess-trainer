"""Shared paths, DB helpers and chess utilities for the analysis pipeline and server."""
from __future__ import annotations

import math
import os
import sqlite3
import sys
from datetime import datetime
from pathlib import Path

APP_NAME = "Chess Lab"
FROZEN = getattr(sys, "frozen", False)      # running as the packaged Chess Lab.exe (PyInstaller)

# Files shipped with the app (read-only): the built web UI, opening names. In the packaged app they're unpacked
# next to the code; otherwise they're in the project folder.
BUNDLE = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent.parent))


def _home() -> Path:
    """Where my data lives (data/, engines/stockfish.exe, logs/, .env). From source: the project folder. The packaged
    app uses CHESS_LAB_HOME if set, else a home.txt beside the exe (an override), else the home.txt built into the
    exe (the project folder it was built from, so the exe works wherever it's copied and shares the source's
    database), else %LOCALAPPDATA%\\Chess Lab."""
    if not FROZEN:
        return Path(__file__).resolve().parent.parent
    if os.environ.get("CHESS_LAB_HOME"):
        return Path(os.environ["CHESS_LAB_HOME"])
    for marker in (Path(sys.executable).with_name("home.txt"), BUNDLE / "home.txt"):
        try:
            home = Path(marker.read_text(encoding="utf-8-sig").strip())
            if home.is_dir():
                return home
        except OSError:
            pass
    return Path(os.environ.get("LOCALAPPDATA", Path.home())) / APP_NAME


ROOT = _home()
DATA_DIR = ROOT / "data"
RAW_DIR = DATA_DIR / "raw"
DB_PATH = DATA_DIR / "trainer.db"
STOCKFISH = ROOT / "engines" / "stockfish.exe"

SCHEMA = """
CREATE TABLE IF NOT EXISTS games (
    id            TEXT PRIMARY KEY,
    site          TEXT,
    date          TEXT,          -- YYYY-MM-DD, the local day I played it (Lichess dates games in UTC)
    utc_date      TEXT,          -- YYYY-MM-DD (UTC), with utc_time: when it started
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
    chapter    TEXT,                   -- the group it's studied in (analysis/repertoire.py: chapters)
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
-- Study plan: settings (JSON values), ticked checklist items, weekly review fields.
CREATE TABLE IF NOT EXISTS plan_settings (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS plan_checks (
    key        TEXT PRIMARY KEY,      -- e.g. "day-1", "w1-tactics-2", "analyzed-<game id>"
    done       INTEGER NOT NULL DEFAULT 1,
    note       TEXT,
    updated_at TEXT DEFAULT (datetime('now'))
);
CREATE TABLE IF NOT EXISTS plan_weekly (
    week       INTEGER NOT NULL,
    field      TEXT NOT NULL,
    value      TEXT,
    updated_at TEXT DEFAULT (datetime('now')),
    PRIMARY KEY (week, field)
);
CREATE TABLE IF NOT EXISTS sync_log (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    ts         TEXT DEFAULT (datetime('now')),
    added      INTEGER,
    error      TEXT
);
-- Game review (the plan's post-game workflow): my notes come first, the engine is shown after.
-- fuller engine lines for display, when the cached eval only kept a move or two of each line
CREATE TABLE IF NOT EXISTS engine_lines (
    epd TEXT PRIMARY KEY,
    multipv TEXT NOT NULL,
    nodes INTEGER,
    created_at TEXT DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS game_reviews (
    game_id        TEXT PRIMARY KEY REFERENCES games(id),
    status         TEXT NOT NULL DEFAULT 'notes',   -- notes | revealed | done
    confused_ply   INTEGER,      -- where I first felt confused
    distrust_ply   INTEGER,      -- first move I now distrust
    turning_ply    INTEGER,      -- where the game became difficult (my judgement)
    considered     TEXT,         -- moves I seriously considered
    expected       TEXT,         -- what I expected my opponent to play
    deciding_error TEXT,         -- tactical | strategic | opening | time
    lesson         TEXT,         -- one sentence
    created_at     TEXT DEFAULT (datetime('now')),
    revealed_at    TEXT,
    completed_at   TEXT
);
CREATE TABLE IF NOT EXISTS move_notes (
    game_id TEXT NOT NULL,
    ply     INTEGER NOT NULL,
    note    TEXT NOT NULL,
    PRIMARY KEY (game_id, ply)
);
-- Error journal ("My Chess Errors"), organised by the plan's categories; entries are review cards.
CREATE TABLE IF NOT EXISTS journal (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    game_id       TEXT NOT NULL,
    ply           INTEGER NOT NULL,
    fen           TEXT NOT NULL,        -- position before my move
    color         TEXT NOT NULL,
    played_san    TEXT,
    played_uci    TEXT,
    best_san      TEXT,
    best_uci      TEXT,
    loss          REAL,                 -- win-% lost
    category      TEXT NOT NULL,
    auto_category TEXT,                 -- what the app suggested
    lesson        TEXT,
    created_at    TEXT DEFAULT (datetime('now')),
    streak        INTEGER NOT NULL DEFAULT 0,
    interval_days REAL NOT NULL DEFAULT 0,
    due           TEXT,
    UNIQUE (game_id, ply)
);
CREATE TABLE IF NOT EXISTS journal_attempts (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    journal_id INTEGER NOT NULL,
    uci        TEXT,
    correct    INTEGER NOT NULL,
    ts         TEXT DEFAULT (datetime('now'))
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
-- Tactical positions from my games (analysis/tactics.py). One row per position:
--   source=mine      I was to move and had a tactic (found = I played it)
--   source=opponent  my previous move allowed the opponent a tactic (found = they played it)
--   source=quiet     I was to move, no tactic existed (the "is there a tactic?" control positions)
CREATE TABLE IF NOT EXISTS puzzles (
    id          TEXT PRIMARY KEY,        -- <game_id>-<ply>
    game_id     TEXT NOT NULL,
    ply         INTEGER NOT NULL,        -- ply of the move to find (the position is before it)
    source      TEXT NOT NULL,
    found       INTEGER,                 -- 1 if the side to move found it in the game
    fen         TEXT NOT NULL,
    solver      TEXT NOT NULL,           -- white | black
    line        TEXT,                    -- JSON UCI list, solver's move first (NULL for quiet)
    played_uci  TEXT,                    -- what was played in the game here
    prev_uci    TEXT,                    -- the move just before (for allowed: my mistake)
    motifs      TEXT,                    -- JSON list of tags (analysis/motifs.py)
    piece       TEXT,                    -- piece that makes the first move
    phase       TEXT,                    -- opening | middlegame | endgame
    gain        INTEGER,                 -- material won by the line (points)
    mate_in     INTEGER,
    win_best    REAL,                    -- solver's win% with the best move
    win_second  REAL,
    win_played  REAL,
    clock       REAL,                    -- my clock before the move (seconds), source mine/quiet
    time_trouble INTEGER,
    false_alarm INTEGER NOT NULL DEFAULT 0,  -- quiet: I played a losing capture/check here
    dup         INTEGER NOT NULL DEFAULT 0,  -- same shot as an earlier position of this game (kept for reports)
    created_at  TEXT DEFAULT (datetime('now'))
);
CREATE INDEX IF NOT EXISTS idx_puzzles_source ON puzzles(source, found);
CREATE TABLE IF NOT EXISTS puzzle_sessions (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    mode        TEXT NOT NULL,
    started_at  TEXT DEFAULT (datetime('now')),
    last_at     TEXT,
    seconds     REAL NOT NULL DEFAULT 0,  -- active solving time
    attempted   INTEGER NOT NULL DEFAULT 0,
    solved      INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS puzzle_attempts (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    puzzle_id   TEXT NOT NULL,
    session_id  INTEGER,
    ts          TEXT DEFAULT (datetime('now')),
    decision    TEXT,                    -- 'tactic' | 'quiet' (unannounced mode), NULL otherwise
    decision_ok INTEGER,
    solved      INTEGER NOT NULL,        -- found the line (or a safe move for quiet positions)
    first_uci   TEXT,
    seconds     REAL,
    line_text   TEXT,                    -- the line I wrote before moving
    line_match  INTEGER,                 -- plies of it that match the solution
    motif_guess TEXT,
    motif_ok    INTEGER,
    hints       INTEGER NOT NULL DEFAULT 0
);
-- Thinking-routine drills and calculation worksheets (analysis/drills.py).
CREATE TABLE IF NOT EXISTS drill_sessions (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    kind        TEXT NOT NULL,           -- routine | calc
    started_at  TEXT DEFAULT (datetime('now')),
    last_at     TEXT,
    seconds     REAL NOT NULL DEFAULT 0,
    attempted   INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS drill_attempts (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id  INTEGER,
    kind        TEXT NOT NULL,
    game_id     TEXT NOT NULL,
    ply         INTEGER NOT NULL,
    fen         TEXT,
    ts          TEXT DEFAULT (datetime('now')),
    seconds     REAL,
    score       REAL,                    -- 0..1 overall
    detail      TEXT                     -- JSON per-step / per-part scores
);
-- Positional themes (analysis/themes.py): examples from my games and master games for guess-the-move.
CREATE TABLE IF NOT EXISTS theme_examples (
    id          TEXT PRIMARY KEY,        -- <game>-<ply>-<kind>
    theme       TEXT NOT NULL,           -- activity | structure | exchanges | plans
    kind        TEXT NOT NULL,
    game_id     TEXT NOT NULL,
    ply         INTEGER NOT NULL,
    fen         TEXT NOT NULL,
    best_uci    TEXT NOT NULL,
    played_uci  TEXT NOT NULL,
    loss        REAL,
    note        TEXT
);
CREATE TABLE IF NOT EXISTS theme_attempts (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    example_id  TEXT NOT NULL,
    uci         TEXT,
    correct     INTEGER NOT NULL,
    ts          TEXT DEFAULT (datetime('now'))
);
CREATE TABLE IF NOT EXISTS master_games (
    id          TEXT PRIMARY KEY,        -- Lichess masters database id
    theme       TEXT NOT NULL,
    start_name  TEXT,
    start_line  TEXT,                    -- SAN moves shown before guessing starts
    white       TEXT, black TEXT, white_elo INTEGER, black_elo INTEGER,
    year        INTEGER,
    winner      TEXT,
    pgn         TEXT,                    -- fetched when first opened
    fetched_at  TEXT DEFAULT (datetime('now'))
);
CREATE TABLE IF NOT EXISTS master_attempts (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    game_id     TEXT NOT NULL,
    side        TEXT NOT NULL,
    guessed     INTEGER NOT NULL,        -- moves guessed
    exact       INTEGER NOT NULL,
    points      INTEGER NOT NULL,
    max_points  INTEGER NOT NULL,
    finished    INTEGER NOT NULL,        -- reached the end (or 20+ guesses): counts as a studied master game
    ts          TEXT DEFAULT (datetime('now'))
);
-- Repertoire workflow (analysis/repertoire.py): notes on positions in my lines, line drills.
CREATE TABLE IF NOT EXISTS repertoire_notes (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    color       TEXT NOT NULL,
    path        TEXT NOT NULL,           -- space-separated UCI from the start (a path in my repertoire tree)
    epd         TEXT NOT NULL,           -- position the note is about (transpositions share notes)
    field       TEXT NOT NULL,           -- placement | breaks | tactics | exchanges | sidelines | reminder
    text        TEXT NOT NULL,
    game_id     TEXT,                    -- the game that prompted it, if any
    ply         INTEGER,
    created_at  TEXT DEFAULT (datetime('now'))
);
CREATE TABLE IF NOT EXISTS repertoire_drill (
    rep_id      INTEGER PRIMARY KEY,
    streak      INTEGER NOT NULL DEFAULT 0,
    due         TEXT NOT NULL,
    last_result TEXT,
    last_ts     TEXT
);
-- Engine check of each line (analysis/rep_prep.py): my moves that are flexible in order, and the key ones.
CREATE TABLE IF NOT EXISTS rep_moments (
    color       TEXT NOT NULL,
    path        TEXT NOT NULL,           -- the line, space-separated UCI
    version     INTEGER NOT NULL,
    data        TEXT NOT NULL,           -- JSON list, one entry per my move
    computed_at TEXT DEFAULT (datetime('now')),
    PRIMARY KEY (color, path)
);
-- One engine search over just some moves of a position (analysis/rep_prep.py): the move orders in my lines.
CREATE TABLE IF NOT EXISTS move_compare (
    epd         TEXT NOT NULL,
    moves       TEXT NOT NULL,           -- the moves compared, sorted UCI, space-separated
    data        TEXT NOT NULL,           -- JSON list of {uci, cp, mate, pv} (White POV)
    nodes       INTEGER,
    created_at  TEXT DEFAULT (datetime('now')),
    PRIMARY KEY (epd, moves)
);
-- Looser move orders I played in repertoire drills: accepted (they come back to the line), but noted.
CREATE TABLE IF NOT EXISTS rep_order_notes (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    rep_id      INTEGER NOT NULL,
    ply         INTEGER NOT NULL,
    uci         TEXT NOT NULL,
    loss        INTEGER,                 -- centipawns against the line's move (NULL: not checked yet)
    opening     INTEGER NOT NULL DEFAULT 0,   -- another order for my first two moves
    ts          TEXT DEFAULT (datetime('now'))
);
CREATE TABLE IF NOT EXISTS repertoire_activity (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    kind        TEXT NOT NULL,           -- drill (a due line) | practice (on demand) | study
    ref         TEXT,
    ts          TEXT DEFAULT (datetime('now'))
);
-- Generated endgame positions (analysis/endgame_drills.py): quiz questions and playable variants ("gen-…").
CREATE TABLE IF NOT EXISTS endgame_generated (
    id          TEXT PRIMARY KEY,
    family      TEXT NOT NULL,
    kind        TEXT NOT NULL,           -- quiz | play
    fen         TEXT NOT NULL,
    goal        TEXT NOT NULL,           -- play: mate | win | draw; quiz: the correct answer
    meta        TEXT,
    created_at  TEXT DEFAULT (datetime('now'))
);
CREATE TABLE IF NOT EXISTS endgame_quiz_attempts (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    quiz_id     TEXT NOT NULL,
    family      TEXT NOT NULL,
    answer      TEXT,
    correct     INTEGER NOT NULL,
    ts          TEXT DEFAULT (datetime('now'))
);
-- Teaching toolkit: lessons (JSON body: sections with notes, questions and positions) and what I did with them.
CREATE TABLE IF NOT EXISTS lessons (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    title       TEXT NOT NULL,
    concept     TEXT,
    format      TEXT NOT NULL,           -- ten | full
    body        TEXT NOT NULL,
    n_items     INTEGER DEFAULT 0,
    created_at  TEXT DEFAULT (datetime('now')),
    updated_at  TEXT DEFAULT (datetime('now'))
);
CREATE TABLE IF NOT EXISTS teaching_log (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    lesson_id   INTEGER,                 -- NULL for a mini-game played on its own
    kind        TEXT NOT NULL,           -- practiced | minigame
    detail      TEXT,
    ts          TEXT DEFAULT (datetime('now'))
);
-- History track: my answer per unit to "what changed in chess thinking?"
CREATE TABLE IF NOT EXISTS history_notes (
    unit        TEXT PRIMARY KEY,
    text        TEXT NOT NULL,
    updated_at  TEXT DEFAULT (datetime('now'))
);
-- Analysis boards' variation trees (web/src/lib/lines.ts), e.g. "openings-white", "review-<game id>".
CREATE TABLE IF NOT EXISTS analysis_lines (
    key        TEXT PRIMARY KEY,
    tree       TEXT NOT NULL,          -- JSON {children: [{uci, san, children, locked?}]}
    line       TEXT,                   -- JSON UCI list: the line I was on
    updated_at TEXT DEFAULT (datetime('now'))
);
CREATE TABLE IF NOT EXISTS puzzle_review (
    puzzle_id     TEXT PRIMARY KEY,
    streak        INTEGER NOT NULL DEFAULT 0,
    interval_days REAL NOT NULL DEFAULT 0,
    due           TEXT NOT NULL,
    last_result   TEXT,
    last_ts       TEXT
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
        _migrate(con)
        _migrate_reviews(con)
        _migrate_repertoire(con)
        # practice sets, mastery, the puzzle library, imported opening studies, book work
        from analysis import books, opening_studies, practice, puzzle_library, rep_conflicts, safety
        con.executescript(practice.SCHEMA + puzzle_library.SCHEMA + opening_studies.SCHEMA + safety.SCHEMA
                          + rep_conflicts.SCHEMA + books.SCHEMA)
        safety.migrate(con)
    return con


# Games in the order they were played: UTC start (a game imported without a time sorts by its day)
GAME_ORDER = "COALESCE(utc_date, date), utc_time"
GAME_ORDER_DESC = "COALESCE(utc_date, date) DESC, utc_time DESC"


def local_day(utc_date: str, utc_time: str | None) -> str:
    """The local calendar day of a game that started at `utc_date` `utc_time` (PGN UTCDate/UTCTime), in this computer's
    time zone: an evening game in the Americas starts on the next UTC day. Without a time, the date is all there is."""
    if not utc_date or not utc_time:
        return utc_date
    try:
        return datetime.fromisoformat(f"{utc_date}T{utc_time}+00:00").astimezone().date().isoformat()
    except ValueError:
        return utc_date


def _migrate_local_days(con: sqlite3.Connection) -> None:
    """Games stored with their UTC date (before 2026-12-09, or by an older copy of the app still running) get their
    local day; the UTC date moves to utc_date."""
    rows = con.execute("SELECT id, date, utc_time FROM games WHERE utc_date IS NULL AND date IS NOT NULL").fetchall()
    for gid, d, t in rows:
        con.execute("UPDATE games SET utc_date=?, date=? WHERE id=?", (d, local_day(d, t), gid))
    if rows:
        con.commit()


def _migrate(con: sqlite3.Connection) -> None:
    """Additive column changes for databases created by older versions."""
    cols = {r[1] for r in con.execute("PRAGMA table_info(games)")}
    if cols and "utc_date" not in cols:
        con.execute("ALTER TABLE games ADD COLUMN utc_date TEXT")
        cols.add("utc_date")
    if cols:
        _migrate_local_days(con)
    if "my_rating_diff" not in cols:
        con.execute("ALTER TABLE games ADD COLUMN my_rating_diff INTEGER")
        import re
        for gid, color, pgn in con.execute("SELECT id, my_color, pgn FROM games").fetchall():
            m = re.search(rf'\[{"White" if color == "white" else "Black"}RatingDiff "([+-]?\d+)"\]', pgn or "")
            if m:
                con.execute("UPDATE games SET my_rating_diff=? WHERE id=?", (int(m.group(1)), gid))
        con.commit()


def _migrate_repertoire(con: sqlite3.Connection) -> None:
    # chapters: lines grouped for study (filled in by analysis.repertoire.assign_missing)
    cols = {r[1] for r in con.execute("PRAGMA table_info(repertoire)")}
    if cols and "chapter" not in cols:
        con.execute("ALTER TABLE repertoire ADD COLUMN chapter TEXT")
        con.commit()


def _migrate_reviews(con: sqlite3.Connection) -> None:
    # review mode: "full" (engine hidden until my own first pass) or "quick" (engine whenever I want)
    cols = {r[1] for r in con.execute("PRAGMA table_info(game_reviews)")}
    if cols and "mode" not in cols:
        con.execute("ALTER TABLE game_reviews ADD COLUMN mode TEXT NOT NULL DEFAULT 'full'")
        con.commit()


def is_serious(base: int, inc: int) -> bool:
    """'Serious' game: any rapid or classical game (estimated duration base + 40*inc ≥ 480s, Lichess's rapid line).
    Was 15+10 or longer until 2026-12-05; every rapid game now counts, since rapid rating is the goal."""
    return base + 40 * inc >= SERIOUS_MIN_SECONDS


SERIOUS_MIN_SECONDS = 480
SERIOUS_SQL = f"(g.base_seconds + 40 * g.increment) >= {SERIOUS_MIN_SECONDS}"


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
