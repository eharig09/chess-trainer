"""Fetch new games from Lichess, import them, and queue engine analysis.

Usage:  python -m analysis.sync [--full]
A normal sync asks only for games started after my newest one. A full sweep (--full, or "Full sweep" in the app)
asks for my whole Lichess history and imports any game that's missing, e.g. one that started before my newest game
but finished after it, and restarts engine analysis if any position still has no eval.

Both cover the games the app trains on, as my original export did: blitz, rapid and classical, plus bullet from the
plan's start (it counts toward the weekly blitz limit). Correspondence and unlimited games (which is where my games
against the Lichess AI are) and old bullet games stay out. The speed is worked out here from the time control:
Lichess's perfType filter is ignored by the user-games export (it sends everything).
Uses LICHESS_TOKEN from .env when present (higher rate limits); works without it too.
Each sync also imports my Lichess puzzle activity since the plan started (analysis/lichess_puzzles.py; needs the
token, with the puzzle:read scope). A failure there never stops the game sync.
The raw PGN of each sync is kept in data/raw/ so the database can always be rebuilt.
"""
from __future__ import annotations

import io
import urllib.error
import urllib.request
from datetime import datetime, timezone

from analysis import engine, explorer, lichess_puzzles
from analysis.common import GAME_ORDER, GAME_ORDER_DESC, RAW_DIR, connect, local_day, speed_of
from analysis.ingest import import_pgn
from analysis.names import label_games

def wanted(h, plan_start: str) -> bool:
    """Whether to import a game, from its PGN headers. `plan_start` is YYYY-MM-DD."""
    tc = h.get("TimeControl", "-")
    if "+" not in tc:                      # correspondence / unlimited
        return False
    speed = speed_of(*(int(x) for x in tc.split("+")))
    if speed in ("blitz", "rapid", "classical"):
        return True
    return speed == "bullet" and local_day(h.get("UTCDate", "").replace(".", "-"), h.get("UTCTime")) >= plan_start


def _since_ms(con) -> int | None:
    row = con.execute(f"SELECT COALESCE(utc_date, date) d, utc_time FROM games ORDER BY {GAME_ORDER_DESC} LIMIT 1").fetchone()
    if not row or not row["utc_time"]:
        return None
    dt = datetime.fromisoformat(f"{row['d']}T{row['utc_time']}+00:00")
    return int(dt.timestamp() * 1000) + 1000


def sync(con, start_engine: bool = True, full: bool = False) -> dict:
    since = None if full else _since_ms(con)
    from analysis import profile
    user = profile.username(con)
    if not user:
        return {"added": 0, "error": "No Lichess account yet: connect your token in Settings.", "games": [],
                "engine_started": False, "full": full, "checked": 0, "puzzles": {"added": 0, "error": None}}
    url = f"https://lichess.org/api/games/user/{user}?clocks=true&opening=false"
    if since:
        url += f"&since={since}"
    headers = {"Accept": "application/x-chess-pgn", "User-Agent": "chess-lab-local"}
    if tok := explorer.token():
        headers["Authorization"] = f"Bearer {tok}"
    try:
        # a full export streams at 20-60 games a second, so give it time
        with urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=300 if full else 60) as r:
            text = r.read().decode("utf-8")
    except (urllib.error.URLError, TimeoutError) as e:
        con.execute("INSERT INTO sync_log (added, error) VALUES (0, ?)", (str(e),))
        con.commit()
        return {"added": 0, "error": str(e), "games": [], "engine_started": False, "full": full, "checked": 0,
                "puzzles": {"added": 0, "error": None}}

    added, skipped, new_ids = 0, 0, []
    if text.strip():
        from analysis.plan import get_settings
        start = get_settings(con)["start_date"]
        added, skipped, new_ids = import_pgn(con, io.StringIO(text), lambda h: wanted(h, start))
        if added:       # keep the raw PGN of the imported games so the database can be rebuilt
            stamp = datetime.now(timezone.utc).strftime("%Y-%m-%d_%H%M%S")
            pgns = [r[0] for r in con.execute(f"SELECT pgn FROM games WHERE id IN ({','.join('?' * len(new_ids))})", new_ids)]
            (RAW_DIR / f"lichess_sync_{stamp}{'_full' if full else ''}.pgn").write_text("\n\n".join(pgns) + "\n", encoding="utf-8")
            label_games(con)
    con.execute("INSERT INTO sync_log (added) VALUES (?)", (added,))
    con.commit()
    from analysis.plan import get_settings
    puzzles = lichess_puzzles.fetch(con, get_settings(con)["start_date"], explorer.token())
    puzzles["rating"] = lichess_puzzles.puzzle_rating(con, explorer.token(), force=True)
    behind = bool(full and engine.pending_positions(con))
    started = engine.start_job() if ((added or behind) and start_engine) else False
    games = [dict(r) for r in con.execute(
        f"SELECT id, date, speed, time_control, my_color, opponent, result, my_elo, my_rating_diff FROM games "
        f"WHERE id IN ({','.join('?' * len(new_ids))}) ORDER BY {GAME_ORDER}", new_ids)] if new_ids else []
    return {"added": added, "error": None, "games": games, "engine_started": started, "full": full,
            "checked": added + skipped, "puzzles": puzzles}


if __name__ == "__main__":
    import sys
    res = sync(connect(), full="--full" in sys.argv[1:])
    if res["full"] and not res["error"]:
        print(f"Checked {res['checked']} games on Lichess.")
    print(f"{res['added']} new games" + (f" (error: {res['error']})" if res["error"] else ""))
    print(f"{res['puzzles']['added']} new Lichess puzzles" + (f" ({res['puzzles']['error']})" if res["puzzles"]["error"] else ""))
    for g in res["games"]:
        print(f"  {g['date']} {g['speed']} {g['time_control']} vs {g['opponent']}: {g['result']}")
    if res["engine_started"]:
        print("Engine analysis started in the background.")
