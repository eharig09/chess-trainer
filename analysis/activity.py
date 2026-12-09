"""Study activity per local day: what was trained, the current streak of study days, and the best streak.

Every training table records a UTC timestamp; days are counted in local time so a late-evening session lands
on the right day. Activity is anything done in the app's training tools, and book work I logged (not games played: those
are in the plan).
"""
from __future__ import annotations

from datetime import date, timedelta

from analysis import books

# (key, label, table, timestamp column)
SOURCES = [
    ("puzzles", "Puzzles", "puzzle_attempts", "ts"),
    ("journal", "Journal cards", "journal_attempts", "ts"),
    ("repertoire", "Repertoire", "repertoire_activity", "ts"),
    ("endgames", "Endgame studies", "endgame_attempts", "ts"),
    ("quizzes", "Endgame quizzes", "endgame_quiz_attempts", "ts"),
    ("think", "Calculation", "drill_attempts", "ts"),
    ("themes", "Positional themes", "theme_attempts", "ts"),
    ("masters", "Master games", "master_attempts", "ts"),
    ("squares", "Square drills", "square_attempts", "ts"),
    ("reviews", "Game reviews", "game_reviews", "created_at"),
    ("teaching", "Teaching", "teaching_log", "ts"),
    ("practice", "Drills and library puzzles", "practice_log", "ts"),
]
LABELS = {k: label for k, label, _, _ in SOURCES} | {"books": "Book minutes"}


def by_day(con) -> dict[str, dict[str, int]]:
    """{'2026-11-25': {'puzzles': 12, 'journal': 2}, ...} for every day with any activity."""
    days: dict[str, dict[str, int]] = {}
    tables = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    for key, _, table, col in SOURCES:
        if table not in tables:
            continue
        for d, n in con.execute(
                f"SELECT date({col}, 'localtime') AS d, COUNT(*) FROM {table} WHERE {col} IS NOT NULL GROUP BY d"):
            if d:
                days.setdefault(d, {})[key] = n
    for d, minutes in books.minutes_by_day(con).items():      # already local days
        days.setdefault(d, {})["books"] = minutes
    return days


def streaks(active: set[str], today: date) -> tuple[int, int]:
    """(current, best). The current streak still counts if today is empty but yesterday was a study day."""
    cur = 0
    d = today if today.isoformat() in active else today - timedelta(days=1)
    while d.isoformat() in active:
        cur += 1
        d -= timedelta(days=1)
    best = run = 0
    prev: date | None = None
    for s in sorted(active):
        x = date.fromisoformat(s)
        run = run + 1 if prev is not None and (x - prev).days == 1 else 1
        best = max(best, run)
        prev = x
    return cur, max(best, cur)


def summary(con, days_back: int = 112, today: date | None = None) -> dict:
    today = today or date.today()
    all_days = by_day(con)
    cur, best = streaks(set(all_days), today)
    since = (today - timedelta(days=days_back - 1)).isoformat()
    window = [{"date": d, "kinds": k, "total": sum(k.values())} for d, k in sorted(all_days.items()) if d >= since]
    return {
        "today": today.isoformat(), "since": since, "days": window, "labels": LABELS,
        "streak": cur, "best_streak": best, "active_today": today.isoformat() in all_days,
        "study_days": len(all_days),
    }
