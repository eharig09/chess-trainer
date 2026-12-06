"""Whose games these are: the Lichess account and its token.

The account comes from the token (Lichess's /api/account says whose it is), so nothing about the player is written into
the code. Stored in data/profile.json beside the database (git-ignored); the token can also come from LICHESS_TOKEN in
the environment or in .env, as before.

An install from before profiles has no profile.json: the player is the one who appears in every game of the database,
and that name is saved on first use.

For now one data folder holds one player: connecting a token of another account is refused while the database holds
someone else's games. Per-player data folders are the next step (see PLAN.md, "Any Lichess player").
"""
from __future__ import annotations

import json
import os
import sqlite3
import urllib.error
import urllib.request
from collections import Counter
from typing import Callable

from analysis.common import DATA_DIR, DB_PATH, ROOT

PROFILE = DATA_DIR / "profile.json"
ACCOUNT_API = "https://lichess.org/api/account"
# what the app asks Lichess for: puzzle activity (puzzle:read) and private studies (study:read); games and the opening
# explorer need no scope, only a token
SCOPES = ("puzzle:read", "study:read")
TOKEN_PAGE = ("https://lichess.org/account/oauth/token/create?" + "&".join(f"scopes[]={s}" for s in SCOPES)
              + "&description=Chess+Lab")


def _load() -> dict:
    try:
        return json.loads(PROFILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _save(d: dict) -> None:
    PROFILE.parent.mkdir(parents=True, exist_ok=True)
    tmp = PROFILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(d, indent=2), encoding="utf-8")
    tmp.replace(PROFILE)


def _env_token() -> tuple[str | None, str | None]:
    if os.environ.get("LICHESS_TOKEN", "").strip():
        return os.environ["LICHESS_TOKEN"].strip(), "environment"
    env = ROOT / ".env"
    if env.exists():
        for line in env.read_text(encoding="utf-8").splitlines():
            k, _, v = line.partition("=")
            if k.strip() == "LICHESS_TOKEN" and v.strip():
                return v.strip(), ".env"
    return None, None


def token() -> str | None:
    """The Lichess token: the environment first, then the one saved in the app, then .env."""
    tok, src = _env_token()
    if src == "environment":
        return tok
    return _load().get("token") or tok


def token_source() -> str | None:
    tok, src = _env_token()
    if src == "environment":
        return src
    return "app" if _load().get("token") else src


def player_in_games(con) -> str | None:
    """The name that appears in every game of the database (as White or Black): whose games these are."""
    seen: Counter = Counter()
    n = 0
    for (pgn,) in con.execute("SELECT pgn FROM games WHERE pgn IS NOT NULL ORDER BY date DESC LIMIT 60"):
        names = set()
        for tag in ("White", "Black"):
            i = pgn.find(f'[{tag} "')
            if i >= 0:
                names.add(pgn[i + len(tag) + 3:pgn.find('"', i + len(tag) + 3)].lower())
        seen.update(names)
        n += 1
    if not n:
        return None
    name, count = seen.most_common(1)[0]
    if count < n:
        return None
    # keep the capitalisation Lichess uses
    for (pgn,) in con.execute("SELECT pgn FROM games WHERE pgn IS NOT NULL LIMIT 1"):
        for tag in ("White", "Black"):
            i = pgn.find(f'[{tag} "')
            if i >= 0:
                v = pgn[i + len(tag) + 3:pgn.find('"', i + len(tag) + 3)]
                if v.lower() == name:
                    return v
    return name


def username(con=None) -> str | None:
    """The player's Lichess username: from the profile, or (an install from before profiles) from the games."""
    p = _load()
    if p.get("username"):
        return p["username"]
    own = con is None
    if own:
        if not DB_PATH.exists():
            return None
        con = sqlite3.connect(DB_PATH)
    try:
        name = player_in_games(con)
    except sqlite3.Error:
        name = None
    finally:
        if own:
            con.close()
    if name:
        _save({**p, "username": name, "from": "games"})
    return name


def _get_account(tok: str) -> dict:
    req = urllib.request.Request(ACCOUNT_API, headers={"Authorization": f"Bearer {tok}", "Accept": "application/json",
                                                       "User-Agent": "chess-lab-local"})
    with urllib.request.urlopen(req, timeout=15) as r:
        return json.loads(r.read().decode("utf-8"))


def account(tok: str, get: Callable[[str], dict] = _get_account) -> dict:
    """{username, id} of the token's account. ValueError for a token Lichess doesn't accept."""
    tok = tok.strip()
    if not tok.startswith("lip_") or len(tok) < 12:
        raise ValueError("That doesn't look like a Lichess token: they start with lip_.")
    try:
        a = get(tok)
    except urllib.error.HTTPError as e:
        if e.code == 401:
            raise ValueError("Lichess didn't accept this token: it may have been revoked or mistyped.") from None
        raise ValueError(f"Lichess answered {e.code}; try again in a moment.") from None
    except (urllib.error.URLError, TimeoutError):
        raise ValueError("Couldn't reach Lichess: check the connection and try again.") from None
    if not a.get("username"):
        raise ValueError("Lichess didn't say whose token this is.")
    return {"username": a["username"], "id": a.get("id") or a["username"].lower()}


def connect_token(con, tok: str, get: Callable[[str], dict] = _get_account) -> dict:
    """Check the token with Lichess and keep it, with its account. Refused when this database holds another player's
    games (one player per data folder, for now)."""
    acc = account(tok, get)
    current = username(con)
    has_games = con.execute("SELECT 1 FROM games LIMIT 1").fetchone() is not None
    if current and has_games and current.lower() != acc["username"].lower():
        raise ValueError(f"This token is {acc['username']}'s, but these are {current}'s games. One player per data "
                         f"folder for now: use a token of {current}'s account.")
    _save({**_load(), "username": acc["username"], "token": tok.strip(), "from": "token"})
    return {"username": acc["username"]}


def forget_token() -> None:
    """Remove the token saved in the app (one in .env or the environment stays)."""
    p = _load()
    p.pop("token", None)
    _save(p)


def status(con) -> dict:
    return {"username": username(con), "token": token_source(), "token_page": TOKEN_PAGE, "scopes": list(SCOPES)}
