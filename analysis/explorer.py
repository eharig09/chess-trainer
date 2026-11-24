"""Lichess Opening Explorer client (needs a free personal API token; no scopes required).

Create one at https://lichess.org/account/oauth/token, then put it in a `.env` file in the
project root:   LICHESS_TOKEN=lip_xxxxxxxx
Without a token every call returns None and the app falls back to engine + my own games.

Responses are cached in SQLite forever (opening stats barely move), so each position is fetched once.
"""
from __future__ import annotations

import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request

import chess

from analysis.common import ROOT

SPEEDS = ("blitz", "rapid")
RATINGS = (1200, 1400, 1600)       # rating buckets around my level (~1250–1300)
_cooldown_until = 0.0


def token() -> str | None:
    if os.environ.get("LICHESS_TOKEN"):
        return os.environ["LICHESS_TOKEN"].strip()
    env = ROOT / ".env"
    if env.exists():
        for line in env.read_text(encoding="utf-8").splitlines():
            k, _, v = line.partition("=")
            if k.strip() == "LICHESS_TOKEN" and v.strip():
                return v.strip()
    return None


def lookup(con, board: chess.Board, speeds=SPEEDS, ratings=RATINGS) -> dict | None:
    """Explorer stats for a position, from the cache or the API. None if unavailable."""
    global _cooldown_until
    key = f"lichess|{','.join(speeds)}|{','.join(map(str, ratings))}|{board.epd()}"
    row = con.execute("SELECT json FROM explorer_cache WHERE key=?", (key,)).fetchone()
    if row:
        return json.loads(row[0])
    tok = token()
    if not tok or time.time() < _cooldown_until:
        return None
    q = urllib.parse.urlencode({
        "variant": "standard", "fen": board.fen(), "speeds": ",".join(speeds),
        "ratings": ",".join(map(str, ratings)), "moves": 12, "topGames": 0, "recentGames": 0,
    })
    req = urllib.request.Request(f"https://explorer.lichess.ovh/lichess?{q}",
                                 headers={"Authorization": f"Bearer {tok}", "User-Agent": "chess-trainer-local"})
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            data = json.loads(r.read())
    except urllib.error.HTTPError as e:
        if e.code == 429:
            _cooldown_until = time.time() + 60   # Lichess asks clients to wait a minute
        return None
    except (urllib.error.URLError, TimeoutError):
        return None
    con.execute("INSERT OR REPLACE INTO explorer_cache (key, json) VALUES (?,?)", (key, json.dumps(data)))
    con.commit()
    return data
