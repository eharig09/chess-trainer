"""Lichess endgame tablebase client (positions with ≤7 pieces; no token needed).

Gives perfect-play results: category (win/draw/loss for the side to move), DTZ, and DTM where known.
Responses are cached in SQLite, so each position is fetched once.
"""
from __future__ import annotations

import json
import time
import urllib.error
import urllib.parse
import urllib.request

import chess

MAX_PIECES = 7
_cooldown_until = 0.0


def applicable(board: chess.Board) -> bool:
    return chess.popcount(board.occupied) <= MAX_PIECES and not board.castling_rights


def probe(con, board: chess.Board) -> dict | None:
    """Tablebase entry for the side to move, or None (too many pieces / offline / rate limited)."""
    global _cooldown_until
    if not applicable(board):
        return None
    epd = board.epd()
    row = con.execute("SELECT json FROM tb_cache WHERE epd=?", (epd,)).fetchone()
    if row:
        return json.loads(row[0])
    if time.time() < _cooldown_until:
        return None
    url = "https://tablebase.lichess.ovh/standard?" + urllib.parse.urlencode({"fen": board.fen()})
    req = urllib.request.Request(url, headers={"User-Agent": "chess-trainer-local"})
    for attempt in range(2):
        try:
            with urllib.request.urlopen(req, timeout=10) as r:
                data = json.loads(r.read())
            break
        except urllib.error.HTTPError as e:
            if e.code == 429:
                _cooldown_until = time.time() + 60
                return None
            if attempt:
                return None
        except (urllib.error.URLError, TimeoutError):
            if attempt:
                return None
        time.sleep(0.5)
    # keep only what we use, so the cache stays small
    slim = {k: data.get(k) for k in ("category", "dtz", "dtm", "checkmate", "stalemate", "insufficient_material")}
    slim["moves"] = [{k: m.get(k) for k in ("uci", "san", "category", "dtz", "dtm", "checkmate", "stalemate", "zeroing")}
                     for m in data.get("moves", [])]
    con.execute("INSERT OR REPLACE INTO tb_cache (epd, json) VALUES (?,?)", (epd, json.dumps(slim)))
    con.commit()
    return slim


# Category for the side to move → simple outcome. Cursed/blessed results are draws under the 50-move rule.
_SIMPLE = {"win": "win", "cursed-win": "draw", "maybe-win": "win", "draw": "draw",
           "blessed-loss": "draw", "maybe-loss": "loss", "loss": "loss", "unknown": None}


def outcome_for(entry: dict, board: chess.Board, color: chess.Color) -> str | None:
    """win/draw/loss for `color` in the probed position."""
    o = _SIMPLE.get(entry.get("category") or "unknown")
    if o is None:
        return None
    if board.turn == color:
        return o
    return {"win": "loss", "loss": "win", "draw": "draw"}[o]
