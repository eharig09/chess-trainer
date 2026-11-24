"""Fetch new games from Lichess, import them, and queue engine analysis.

Usage:  python -m analysis.sync
Uses LICHESS_TOKEN from .env when present (higher rate limits); works without it too.
The raw PGN of each sync is kept in data/raw/ so the database can always be rebuilt.
"""
from __future__ import annotations

import io
import urllib.error
import urllib.request
from datetime import datetime, timezone

from analysis import engine, explorer
from analysis.common import RAW_DIR, USERNAME, connect
from analysis.ingest import import_pgn
from analysis.names import label_games


def _since_ms(con) -> int | None:
    row = con.execute("SELECT date, utc_time FROM games ORDER BY date DESC, utc_time DESC LIMIT 1").fetchone()
    if not row or not row["utc_time"]:
        return None
    dt = datetime.fromisoformat(f"{row['date']}T{row['utc_time']}+00:00")
    return int(dt.timestamp() * 1000) + 1000


def sync(con, start_engine: bool = True) -> dict:
    since = _since_ms(con)
    url = f"https://lichess.org/api/games/user/{USERNAME}?clocks=true&opening=false"
    if since:
        url += f"&since={since}"
    headers = {"Accept": "application/x-chess-pgn", "User-Agent": "chess-trainer-local"}
    if tok := explorer.token():
        headers["Authorization"] = f"Bearer {tok}"
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=60) as r:
            text = r.read().decode("utf-8")
    except (urllib.error.URLError, TimeoutError) as e:
        con.execute("INSERT INTO sync_log (added, error) VALUES (0, ?)", (str(e),))
        con.commit()
        return {"added": 0, "error": str(e), "games": [], "engine_started": False}

    added, new_ids = 0, []
    if text.strip():
        stamp = datetime.now(timezone.utc).strftime("%Y-%m-%d_%H%M%S")
        (RAW_DIR / f"lichess_sync_{stamp}.pgn").write_text(text, encoding="utf-8")
        added, _, new_ids = import_pgn(con, io.StringIO(text))
        label_games(con)
    con.execute("INSERT INTO sync_log (added) VALUES (?)", (added,))
    con.commit()
    started = engine.start_job() if (added and start_engine) else False
    games = [dict(r) for r in con.execute(
        f"SELECT id, date, speed, time_control, my_color, opponent, result, my_elo, my_rating_diff FROM games "
        f"WHERE id IN ({','.join('?' * len(new_ids))}) ORDER BY date, utc_time", new_ids)] if new_ids else []
    return {"added": added, "error": None, "games": games, "engine_started": started}


if __name__ == "__main__":
    res = sync(connect())
    print(f"{res['added']} new games" + (f" (error: {res['error']})" if res["error"] else ""))
    for g in res["games"]:
        print(f"  {g['date']} {g['speed']} {g['time_control']} vs {g['opponent']}: {g['result']}")
    if res["engine_started"]:
        print("Engine analysis started in the background.")
