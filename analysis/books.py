"""Book work: study away from the app (a chess book, workbook or course), logged by hand so it counts.

An entry is a local day, a book, what kind of work it was, how long it took and, optionally, how much got done and
where I got to. The kind decides what it counts for, by the same rules as the app's own work:
  tactics   the day's new puzzles; the minutes and puzzles join the day's slow tactics (15 minutes or 10 puzzles earn
            the day's session)
  endgame   an endgame session (every five minutes, or each position, is one of the positions a session needs)
  calc      a calculation session, once the day's book calculation reaches 15 minutes or 3 positions
  games     annotated master games (an entry with no number is one game)
  opening   a repertoire review, and the week's opening study
  strategy  anything else: the study day and the book time
Every entry makes its day a study day (streak, calendar). Plan settings can also ask for a number of book sessions a week:
days with SESSION_MINUTES of book work of any kind.
"""
from __future__ import annotations

from datetime import date, timedelta

SCHEMA = """
CREATE TABLE IF NOT EXISTS book_log (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    day        TEXT NOT NULL,            -- the local day I did it, YYYY-MM-DD
    book       TEXT NOT NULL,
    kind       TEXT NOT NULL,            -- KINDS
    minutes    INTEGER NOT NULL,
    amount     INTEGER,                  -- puzzles, positions or games (NULL: not counted)
    note       TEXT,                     -- where I got to
    created_at TEXT DEFAULT (datetime('now'))
);
CREATE INDEX IF NOT EXISTS idx_book_log_day ON book_log(day);
"""

# kind -> label, what the optional number counts, and the weekly target it goes to
KINDS = {
    "tactics": {"label": "Tactics puzzles", "unit": "puzzles", "target": "tactics"},
    "endgame": {"label": "Endgames", "unit": "positions", "target": "endgame"},
    "calc": {"label": "Calculation", "unit": "positions", "target": "calc"},
    "games": {"label": "Annotated games", "unit": "games", "target": "master_game"},
    "opening": {"label": "Openings", "unit": None, "target": "repertoire"},
    "strategy": {"label": "Strategy or other", "unit": None, "target": None},
}
COUNTS = {
    "tactics": "Counts toward today's new puzzles, and as a slow tactics session at 15 minutes or 10 puzzles.",
    "endgame": "Counts as an endgame session: 15 minutes or 3 positions finishes the day's step.",
    "calc": "Counts as a calculation session at 15 minutes or 3 positions.",
    "games": "Each game counts as an annotated master game.",
    "opening": "Counts as a repertoire review, and as Saturday's opening study.",
    "strategy": "Counts as a study day and toward your book time.",
}
SESSION_MINUTES = 15
CALC_POSITIONS = 3
MINUTES_PER_ENDGAME = 5
MAX_MINUTES = 600
MAX_AMOUNT = 500
BACK_DAYS = 60                # how far back an entry can be dated


def _q(con, sql: str, args=()) -> list:
    """Rows, or none in a database that has no book log yet."""
    if not con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='book_log'").fetchone():
        return []
    return con.execute(sql, args).fetchall()


# ---------------------------------------------------------------------------------------- what it counts for
def tactics_by_day(con, a: str, b: str) -> dict[str, dict]:
    """Book tactics per local day in [a, b]: {day: {"seconds", "puzzles"}}."""
    return {d: {"seconds": 60 * m, "puzzles": n} for d, m, n in _q(
        con, "SELECT day, SUM(minutes), SUM(COALESCE(amount, 0)) FROM book_log WHERE kind='tactics' AND day BETWEEN ? AND ? "
             "GROUP BY day", (a, b))}


def tactics_on(con, day: str) -> dict:
    return tactics_by_day(con, day, day).get(day, {"seconds": 0, "puzzles": 0})


def endgame_items(con, a: str, b: str) -> dict[str, int]:
    """Book endgame work per local day in [a, b], in positions (see schedule.endgame_items_by_day)."""
    return dict((d, n) for d, n in _q(
        con, f"SELECT day, SUM(MAX(1, COALESCE(amount, 0), minutes / {MINUTES_PER_ENDGAME})) FROM book_log "
             "WHERE kind='endgame' AND day BETWEEN ? AND ? GROUP BY day", (a, b)))


def calc_days(con, a: str, b: str) -> set[str]:
    """Local days in [a, b] with enough book calculation for a session."""
    return {r[0] for r in _q(
        con, "SELECT day FROM book_log WHERE kind='calc' AND day BETWEEN ? AND ? GROUP BY day "
             "HAVING SUM(minutes) >= ? OR SUM(COALESCE(amount, 0)) >= ?", (a, b, SESSION_MINUTES, CALC_POSITIONS))}


def games(con, a: str, b: str) -> int:
    """Annotated games from books in [a, b]."""
    return sum(r[0] for r in _q(
        con, "SELECT MAX(1, COALESCE(amount, 1)) FROM book_log WHERE kind='games' AND day BETWEEN ? AND ?", (a, b)))


def opening_days(con, a: str, b: str) -> set[str]:
    return {r[0] for r in _q(con, "SELECT DISTINCT day FROM book_log WHERE kind='opening' AND day BETWEEN ? AND ?", (a, b))}


def session_days(con, a: str, b: str) -> set[str]:
    """Local days in [a, b] with a book session: SESSION_MINUTES of any book work."""
    return {r[0] for r in _q(con, "SELECT day FROM book_log WHERE day BETWEEN ? AND ? GROUP BY day HAVING SUM(minutes) >= ?",
                             (a, b, SESSION_MINUTES))}


def minutes_by_day(con, a: str = "0000", b: str = "9999") -> dict[str, int]:
    return dict((d, m) for d, m in _q(
        con, "SELECT day, SUM(minutes) FROM book_log WHERE day BETWEEN ? AND ? GROUP BY day", (a, b)))


def topics(con, kinds: tuple[str, ...], a: str, b: str) -> list[str]:
    """Books worked on in [a, b] with where I got to ("100 Endgames (ch. 3)"), for the weekly review sheet."""
    out: dict[str, str] = {}
    for book, note in _q(con, f"SELECT book, note FROM book_log WHERE kind IN ({','.join('?' * len(kinds))}) "
                              "AND day BETWEEN ? AND ? ORDER BY day, id", (*kinds, a, b)):
        out[book] = f"{book} ({note})" if note else out.get(book, book)
    return list(out.values())


# ---------------------------------------------------------------------------------------- the log
def clean(con, e: dict, today: date | None = None) -> dict:
    """An entry ready to store; ValueError with what's wrong."""
    today = today or date.today()
    book = " ".join((e.get("book") or "").split())
    if not book:
        raise ValueError("Which book was it?")
    if len(book) > 120:
        raise ValueError("That title is too long.")
    # the same book typed in another case is the same book
    same = _q(con, "SELECT book FROM book_log WHERE lower(book) = lower(?) ORDER BY id DESC LIMIT 1", (book,))
    if same:
        book = same[0][0]
    kind = e.get("kind")
    if kind not in KINDS:
        raise ValueError("Pick what you worked on.")
    minutes = e.get("minutes")
    if not isinstance(minutes, int) or not 1 <= minutes <= MAX_MINUTES:
        raise ValueError(f"Minutes should be a whole number from 1 to {MAX_MINUTES}.")
    amount = e.get("amount") if KINDS[kind]["unit"] else None
    if amount is not None and not 0 <= amount <= MAX_AMOUNT:
        raise ValueError(f"The number of {KINDS[kind]['unit']} should be from 0 to {MAX_AMOUNT}.")
    try:
        day = date.fromisoformat(e.get("day") or today.isoformat())
    except ValueError:
        raise ValueError("That isn't a date.") from None
    if day > today:
        raise ValueError("That day hasn't happened yet.")
    if day < today - timedelta(days=BACK_DAYS):
        raise ValueError(f"Entries can go back {BACK_DAYS} days.")
    note = " ".join((e.get("note") or "").split())[:300] or None
    return {"day": day.isoformat(), "book": book, "kind": kind, "minutes": minutes, "amount": amount or None, "note": note}


def add(con, e: dict) -> dict:
    c = clean(con, e)
    cur = con.execute("INSERT INTO book_log (day, book, kind, minutes, amount, note) "
                      "VALUES (:day, :book, :kind, :minutes, :amount, :note)", c)
    con.commit()
    return {"id": cur.lastrowid, **c}


def update(con, entry_id: int, e: dict) -> dict | None:
    old = con.execute("SELECT day FROM book_log WHERE id=?", (entry_id,)).fetchone()
    if not old:
        return None
    # an old entry keeps its day even when that's further back than a new one could be dated
    keep = e.get("day") == old[0]
    c = clean(con, {**e, "day": None} if keep else e)
    if keep:
        c["day"] = old[0]
    con.execute("UPDATE book_log SET day=:day, book=:book, kind=:kind, minutes=:minutes, amount=:amount, note=:note "
                "WHERE id=:id", {**c, "id": entry_id})
    con.commit()
    return {"id": entry_id, **c}


def remove(con, entry_id: int) -> bool:
    n = con.execute("DELETE FROM book_log WHERE id=?", (entry_id,)).rowcount
    con.commit()
    return bool(n)


def entries(con, a: str, b: str) -> list[dict]:
    return [{"id": r[0], "day": r[1], "book": r[2], "kind": r[3], "minutes": r[4], "amount": r[5], "note": r[6]} for r in _q(
        con, "SELECT id, day, book, kind, minutes, amount, note FROM book_log WHERE day BETWEEN ? AND ? "
             "ORDER BY day DESC, id DESC", (a, b))]


def overview(con, week_start: str, targets: dict, today: date | None = None) -> dict:
    """The log for this week and the week before, my books (the latest first, with where I got to), and what each kind counts for."""
    t = (today or date.today()).isoformat()
    books: dict[str, dict] = {}
    for e in entries(con, "0000", "9999"):           # newest first
        b = books.setdefault(e["book"], {"title": e["book"], "kind": e["kind"], "last_day": e["day"], "last_note": None,
                                         "minutes": 0, "_days": set()})
        b["last_note"] = b["last_note"] or e["note"]
        b["minutes"] += e["minutes"]
        b["_days"].add(e["day"])
    for b in books.values():
        b["days"] = len(b.pop("_days"))
    recent = entries(con, (date.fromisoformat(week_start) - timedelta(days=7)).isoformat(), t)
    week = [e for e in recent if e["day"] >= week_start]
    off = " Your plan has no weekly target for it right now, so it adds to your streak and book time."
    kinds = [{"key": k, "label": v["label"], "unit": v["unit"],
              "counts": COUNTS[k] + (off if v["target"] and not targets.get(v["target"]) and k != "opening" else "")}
             for k, v in KINDS.items()]
    return {"kinds": kinds, "books": list(books.values()), "entries": recent, "today": t, "week_start": week_start,
            "earliest": (date.fromisoformat(t) - timedelta(days=BACK_DAYS)).isoformat(),
            "minutes_today": sum(e["minutes"] for e in week if e["day"] == t),
            "minutes_week": sum(e["minutes"] for e in week), "target": targets.get("book"),
            "sessions_week": len(session_days(con, week_start, t))}
