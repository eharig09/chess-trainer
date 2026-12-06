"""My puzzle activity on Lichess: imported on every sync, timed, and counted with the app's own tactics.

Lichess's puzzle activity export (OAuth scope puzzle:read, newest first) gives each puzzle I played with when I
finished it and whether I solved it, but not how long it took. The time is worked out from the finishing times:
within a sitting (puzzles less than BREAK_SECONDS apart) a puzzle took the gap since the previous one; the first
puzzle of a sitting is given the sitting's median gap (DEFAULT_SECONDS when the sitting has only one puzzle).

How it counts:
  * every Lichess puzzle is a new puzzle for the day (Today's "new puzzles" step);
  * the time adds to the day's slow tactics time, so 15 minutes of Lichess puzzles earns a plan session. The
    count of Lichess puzzles doesn't (the app's "10 puzzles" rule is for slow, written-out puzzles);
  * a puzzle I failed on Lichess comes back for review here, the day after (id "li:<puzzle id>").

Only activity since the plan started is imported.

My puzzle rating itself comes from my Lichess profile (puzzle_rating): fetched live, at most once a minute, with
the daily rating history (needs the token) kept in lichess_puzzle_rating for the chart and today's change.
"""
from __future__ import annotations

import json
import statistics
import threading
import time
import urllib.error
import urllib.request
from datetime import date, datetime, timedelta, timezone


SCHEMA = """
CREATE TABLE IF NOT EXISTS lichess_puzzles (
    puzzle_id  TEXT NOT NULL,
    ts         TEXT NOT NULL,          -- when I finished it, UTC 'YYYY-MM-DD HH:MM:SS'
    win        INTEGER NOT NULL,
    rating     INTEGER,                -- the puzzle's rating
    fen        TEXT NOT NULL,          -- the position to solve (after the opponent's move)
    last_move  TEXT,                   -- that opponent's move (uci)
    solution   TEXT NOT NULL,          -- uci, space separated, starting with my move
    themes     TEXT,                   -- space separated Lichess theme keys
    PRIMARY KEY (puzzle_id, ts)
);
CREATE INDEX IF NOT EXISTS lichess_puzzles_ts ON lichess_puzzles(ts);
CREATE TABLE IF NOT EXISTS lichess_puzzle_rating (
    day     TEXT PRIMARY KEY,          -- YYYY-MM-DD, as Lichess's rating history dates it
    rating  INTEGER NOT NULL           -- my puzzle rating at the end of that day (today: right now)
);
"""
API = "https://lichess.org/api/puzzle/activity"
PAGE = 200
MAX_PAGES = 10
BREAK_SECONDS = 10 * 60        # a longer gap starts a new sitting
DEFAULT_SECONDS = 60.0         # a sitting of one puzzle


def ensure(con) -> None:
    con.executescript(SCHEMA)


def _has_table(con) -> bool:
    return bool(con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='lichess_puzzles'").fetchone())


def _ts(ms: int) -> str:
    return datetime.fromtimestamp(ms / 1000, tz=timezone.utc).strftime("%Y-%m-%d %H:%M:%S")


def _get(url: str, token: str) -> list[dict]:
    req = urllib.request.Request(url, headers={"Authorization": f"Bearer {token}", "Accept": "application/x-ndjson",
                                               "User-Agent": "chess-lab-local"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return [json.loads(line) for line in r.read().decode("utf-8").splitlines() if line.strip()]


def store(con, rows: list[dict], since: str) -> tuple[int, bool]:
    """Insert activity rows (newest first, as Lichess sends them). Returns (added, reached_known_or_old)."""
    added = 0
    for r in rows:
        ts = _ts(r["date"])
        if ts[:10] < since:
            return added, True
        p = r.get("puzzle") or {}
        if not p.get("id") or not p.get("fen") or not p.get("solution"):
            continue
        cur = con.execute(
            """INSERT OR IGNORE INTO lichess_puzzles (puzzle_id, ts, win, rating, fen, last_move, solution, themes)
               VALUES (?,?,?,?,?,?,?,?)""",
            (p["id"], ts, int(bool(r.get("win"))), p.get("rating"), p["fen"], p.get("lastMove"),
             " ".join(p["solution"]), " ".join(p.get("themes") or [])))
        if not cur.rowcount:
            return added, True          # newest first: everything after this is already here
        added += 1
        if not r.get("win"):            # missed on Lichess: review it here tomorrow (unless it's already in review)
            due = (date.fromisoformat(ts[:10]) + timedelta(days=1)).isoformat()
            con.execute("""INSERT OR IGNORE INTO puzzle_review (puzzle_id, streak, interval_days, due, last_result, last_ts)
                           VALUES (?, 0, 1, ?, 'failed', ?)""", (f"li:{p['id']}", due, ts))
    return added, False


def fetch(con, since: str, token: str | None, get=_get) -> dict:
    """Import my new puzzle activity (back to `since`, YYYY-MM-DD). Never raises: errors come back in the result."""
    ensure(con)
    if not token:
        return {"added": 0, "error": "no Lichess token"}
    added, before = 0, None
    try:
        for _ in range(MAX_PAGES):
            rows = get(f"{API}?max={PAGE}" + (f"&before={before}" if before else ""), token)
            n, stop = store(con, rows, since)
            added += n
            if stop or len(rows) < PAGE:
                break
            before = min(r["date"] for r in rows)
    except (urllib.error.URLError, TimeoutError, ValueError, KeyError) as e:
        con.commit()
        return {"added": added, "error": str(e)}
    con.commit()
    return {"added": added, "error": None}


# ---------------------------------------------------------------------------------------- timing
def timed(con, a: str | None = None, b: str | None = None) -> list[dict]:
    """My Lichess puzzles finished on local days [a, b] (all when omitted), oldest first, each with its estimated
    `seconds`, its local `day` and the `sitting` it belongs to (a running number)."""
    if not _has_table(con):
        return []
    # take a day either side so the sittings at the edges are timed from their neighbours
    lo = (date.fromisoformat(a) - timedelta(days=1)).isoformat() if a else "0000"
    hi = (date.fromisoformat(b) + timedelta(days=1)).isoformat() if b else "9999"
    rows = [dict(zip(("puzzle_id", "ts", "win", "rating", "day"), r)) for r in con.execute(
        """SELECT puzzle_id, ts, win, rating, date(ts, 'localtime') FROM lichess_puzzles
           WHERE substr(ts, 1, 10) BETWEEN ? AND ? ORDER BY ts""", (lo, hi))]
    sittings: list[list[dict]] = []
    prev = None
    for r in rows:
        t = datetime.fromisoformat(r["ts"])
        gap = (t - prev).total_seconds() if prev else None
        if gap is None or gap > BREAK_SECONDS:
            sittings.append([])
            r["seconds"] = None
        else:
            r["seconds"] = gap
        sittings[-1].append(r)
        prev = t
    for i, s in enumerate(sittings):
        gaps = [r["seconds"] for r in s if r["seconds"] is not None]
        first = statistics.median(gaps) if gaps else DEFAULT_SECONDS
        for r in s:
            r["sitting"] = i
            if r["seconds"] is None:
                r["seconds"] = first
    out = [r for s in sittings for r in s]
    return [r for r in out if (not a or r["day"] >= a) and (not b or r["day"] <= b)]


def day_totals(con, day: str | None = None) -> dict:
    """One local day's Lichess puzzles: how many, solved, the estimated time, and in how many sittings."""
    d = day or con.execute("SELECT date('now', 'localtime')").fetchone()[0]
    rows = timed(con, d, d)
    return {"puzzles": len(rows), "solved": sum(r["win"] for r in rows), "seconds": round(sum(r["seconds"] for r in rows), 1),
            "sittings": len({r["sitting"] for r in rows})}


def seconds_by_day(con, a: str, b: str) -> dict[str, float]:
    out: dict[str, float] = {}
    for r in timed(con, a, b):
        out[r["day"]] = out.get(r["day"], 0.0) + r["seconds"]
    return out


# ---------------------------------------------------------------------------------------- my puzzle rating
USER_API = "https://lichess.org/api/user/{user}"
HISTORY_API = "https://lichess.org/api/user/{user}/rating-history"     # private for this account: needs the token
RATING_MAX_AGE = 60.0          # seconds a fetched rating is reused before asking Lichess again
_rating: dict = {"at": 0.0, "data": None}
_rating_lock = threading.Lock()


def _get_json(url: str, token: str | None):
    headers = {"Accept": "application/json", "User-Agent": "chess-lab-local"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    with urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=15) as r:
        return json.loads(r.read().decode("utf-8"))


def store_rating(con, perf: dict, history: list | None, today: str) -> None:
    """Keep the daily history (points are [year, month 0-11, day, rating]) and today's rating as of now."""
    ensure(con)
    for s in history or []:
        if s.get("name") in ("puzzle", "Puzzles"):
            con.executemany("INSERT INTO lichess_puzzle_rating (day, rating) VALUES (?, ?) "
                            "ON CONFLICT(day) DO UPDATE SET rating=excluded.rating",
                            [(f"{y:04d}-{m + 1:02d}-{d:02d}", r) for y, m, d, r in s.get("points") or []])
    last = con.execute("SELECT day, rating FROM lichess_puzzle_rating ORDER BY day DESC LIMIT 1").fetchone()
    moved = not last or last[0] == today or last[1] != perf.get("rating")      # no puzzles today: no point for today
    if perf.get("rating") and perf.get("games") and moved:
        con.execute("INSERT INTO lichess_puzzle_rating (day, rating) VALUES (?, ?) "
                    "ON CONFLICT(day) DO UPDATE SET rating=excluded.rating", (today, perf["rating"]))
    con.commit()


def rating_history(con) -> list[dict]:
    """My puzzle rating at the end of each day I played puzzles, oldest first."""
    ensure(con)
    return [{"day": r[0], "rating": r[1]} for r in con.execute("SELECT day, rating FROM lichess_puzzle_rating ORDER BY day")]


def puzzle_rating(con, token: str | None, force: bool = False, get=_get_json) -> dict:
    """My Lichess puzzle rating right now (asked at most once every RATING_MAX_AGE seconds), its change today and
    since the start of the stored history. If Lichess can't be reached, the last stored rating, marked stale."""
    today = date.today().isoformat()
    with _rating_lock:
        fresh = _rating["data"] is not None and time.monotonic() - _rating["at"] < RATING_MAX_AGE
        if not (fresh and not force):
            try:
                from analysis import profile
                user = profile.username(con)
                if not user:
                    raise ValueError("no Lichess account yet")
                perf = (get(USER_API.format(user=user), token).get("perfs") or {}).get("puzzle") or {}
                history = None
                if token:
                    try:
                        history = get(HISTORY_API.format(user=user), token)
                    except (urllib.error.URLError, TimeoutError, ValueError):
                        pass        # the rating alone still counts
                store_rating(con, perf, history, today)
                _rating["data"] = {"rating": perf.get("rating"), "rd": perf.get("rd"), "provisional": bool(perf.get("prov")),
                                   "games": perf.get("games", 0), "fetched_at": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S"),
                                   "error": None}
                _rating["at"] = time.monotonic()
            except (urllib.error.URLError, TimeoutError, ValueError, KeyError, AttributeError) as e:
                if _rating["data"] is None:
                    hist = rating_history(con)
                    _rating["data"] = {"rating": hist[-1]["rating"] if hist else None, "rd": None, "provisional": False,
                                       "games": None, "fetched_at": None}
                _rating["data"] = {**_rating["data"], "error": str(e)}
                _rating["at"] = time.monotonic() - RATING_MAX_AGE + 15      # try again in 15 seconds
        data = dict(_rating["data"])
    hist = rating_history(con)
    before = [h for h in hist if h["day"] < today]
    now = data["rating"]
    data["today_change"] = now - before[-1]["rating"] if now is not None and before else None
    data["history_days"] = len(hist)
    return data


def latest(con, pid: str) -> dict | None:
    """The puzzle as I last played it on Lichess."""
    if not _has_table(con):
        return None
    r = con.execute("SELECT * FROM lichess_puzzles WHERE puzzle_id=? ORDER BY ts DESC LIMIT 1", (pid,)).fetchone()
    return dict(zip([c[0] for c in con.execute("SELECT * FROM lichess_puzzles LIMIT 0").description], r)) if r else None
