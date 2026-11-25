"""Practice sets and mastery: endgame drill topics and puzzle-library themes share one log and one rule.

A set is mastered when NEED of the last WINDOW attempts were clean (judged right and played out, or solved).
A mastered set comes back for a short review after 7, 21, 60 and 120 days: REVIEW_SIZE attempts with at least
REVIEW_PASS clean keep it mastered (and push the next review out); fewer, and it goes back to practising.
"""
from __future__ import annotations

from datetime import date, timedelta

WINDOW = 10
NEED = 8
REVIEW_DAYS = [7, 21, 60, 120]
REVIEW_SIZE = 3
REVIEW_PASS = 2

SCHEMA = """
CREATE TABLE IF NOT EXISTS practice_log (
    id        INTEGER PRIMARY KEY AUTOINCREMENT,
    set_key   TEXT NOT NULL,          -- "eg:square", "lib:fork", "lib:rookEndgame"
    item_id   TEXT,
    judged    INTEGER,                -- 1/0, NULL when there was no judging step
    played    INTEGER,                -- 1/0, NULL when there was nothing to play
    clean     INTEGER NOT NULL,
    seconds   REAL,
    rating    INTEGER,                -- puzzle rating, for library puzzles
    ts        TEXT DEFAULT (datetime('now'))
);
CREATE INDEX IF NOT EXISTS practice_log_set ON practice_log(set_key, id);
CREATE TABLE IF NOT EXISTS practice_tutorial (
    topic        TEXT PRIMARY KEY,
    completed_at TEXT DEFAULT (datetime('now'))
);
CREATE TABLE IF NOT EXISTS practice_mastery (
    set_key      TEXT PRIMARY KEY,
    mastered_at  TEXT,
    step         INTEGER DEFAULT 0,
    due          TEXT,
    review_from  INTEGER              -- first log id of a review in progress
);
"""


def ensure(con) -> None:
    con.executescript(SCHEMA)


def _row(con, key: str) -> dict:
    r = con.execute("SELECT mastered_at, step, due, review_from FROM practice_mastery WHERE set_key=?", (key,)).fetchone()
    return dict(zip(("mastered_at", "step", "due", "review_from"), r)) if r else \
        {"mastered_at": None, "step": 0, "due": None, "review_from": None}


def status(con, key: str, today: date | None = None) -> dict:
    today = today or date.today()
    recent = [r[0] for r in con.execute(
        "SELECT clean FROM practice_log WHERE set_key=? ORDER BY id DESC LIMIT ?", (key, WINDOW))]
    total = con.execute("SELECT COUNT(*) FROM practice_log WHERE set_key=?", (key,)).fetchone()[0]
    m = _row(con, key)
    mastered = m["mastered_at"] is not None
    due = mastered and m["due"] is not None and m["due"] <= today.isoformat()
    review_done = 0
    if due and m["review_from"]:
        review_done = con.execute("SELECT COUNT(*) FROM practice_log WHERE set_key=? AND id>=?",
                                  (key, m["review_from"])).fetchone()[0]
    clean = sum(recent)
    return {"key": key, "attempts": total, "recent": len(recent), "clean": clean, "need": NEED, "window": WINDOW,
            "progress": round(min(1.0, clean / NEED), 3), "mastered": mastered, "mastered_at": m["mastered_at"],
            "review_due": bool(due), "next_review": m["due"] if mastered else None,
            "review": {"done": review_done, "size": REVIEW_SIZE, "pass": REVIEW_PASS} if due else None,
            "state": "review" if due else "mastered" if mastered else "practising" if total else "new",
            "streak": next((i for i, c in enumerate(recent) if not c), len(recent)),
            "recent_list": list(reversed(recent))}


def record(con, key: str, item_id: str | None, clean: bool, judged: bool | None = None, played: bool | None = None,
           seconds: float | None = None, rating: int | None = None, today: date | None = None) -> dict:
    """Log one attempt and update mastery. Returns the new status plus what changed ("mastered", "kept", "lost")."""
    today = today or date.today()
    cur = con.execute(
        "INSERT INTO practice_log (set_key, item_id, judged, played, clean, seconds, rating) VALUES (?,?,?,?,?,?,?)",
        (key, item_id, None if judged is None else int(judged), None if played is None else int(played), int(clean),
         seconds, rating))
    log_id = cur.lastrowid
    m = _row(con, key)
    event = None
    if m["mastered_at"] is None:
        st = status(con, key, today)
        if st["recent"] >= WINDOW and st["clean"] >= NEED:
            con.execute("""INSERT INTO practice_mastery (set_key, mastered_at, step, due, review_from) VALUES (?,?,0,?,NULL)
                           ON CONFLICT(set_key) DO UPDATE SET mastered_at=excluded.mastered_at, step=0, due=excluded.due,
                           review_from=NULL""",
                        (key, today.isoformat(), (today + timedelta(days=REVIEW_DAYS[0])).isoformat()))
            event = "mastered"
    elif m["due"] and m["due"] <= today.isoformat():
        start = m["review_from"] or log_id
        if not m["review_from"]:
            con.execute("UPDATE practice_mastery SET review_from=? WHERE set_key=?", (log_id, key))
        rows = [r[0] for r in con.execute("SELECT clean FROM practice_log WHERE set_key=? AND id>=? ORDER BY id",
                                          (key, start))]
        if len(rows) >= REVIEW_SIZE:
            if sum(rows[:REVIEW_SIZE]) >= REVIEW_PASS:
                step = min((m["step"] or 0) + 1, len(REVIEW_DAYS) - 1)
                con.execute("UPDATE practice_mastery SET step=?, due=?, review_from=NULL WHERE set_key=?",
                            (step, (today + timedelta(days=REVIEW_DAYS[step])).isoformat(), key))
                event = "kept"
            else:
                con.execute("UPDATE practice_mastery SET mastered_at=NULL, step=0, due=NULL, review_from=NULL WHERE set_key=?",
                            (key,))
                event = "lost"
    con.commit()
    return {**status(con, key, today), "event": event}


def due_keys(con, prefix: str = "", today: date | None = None) -> list[str]:
    today = today or date.today()
    return [r[0] for r in con.execute(
        "SELECT set_key FROM practice_mastery WHERE mastered_at IS NOT NULL AND due <= ? AND set_key LIKE ?",
        (today.isoformat(), prefix + "%"))]
