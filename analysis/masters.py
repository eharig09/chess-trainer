"""Master games for guess-the-move, from the Lichess masters database (needs LICHESS_TOKEN, like the explorer).

For each theme (analysis/themes.py MASTER_STARTS) the top games from a few positions in my repertoire are
listed and cached; a game's PGN is fetched the first time it's opened. Moves are annotated with the
positional notes from analysis/themes.move_notes, so each game reads as an example of its theme.
"""
from __future__ import annotations

import io
import json
import urllib.error
import urllib.parse
import urllib.request

import chess
import chess.pgn

from analysis.explorer import token
from analysis.themes import MASTER_STARTS, move_notes

API = "https://explorer.lichess.ovh/masters"


def _get(url: str) -> bytes | None:
    tok = token()
    if not tok:
        return None
    req = urllib.request.Request(url, headers={"Authorization": f"Bearer {tok}", "User-Agent": "chess-lab-local"})
    try:
        with urllib.request.urlopen(req, timeout=15) as r:
            return r.read()
    except (urllib.error.URLError, TimeoutError):
        return None


def board_after(line: str) -> chess.Board:
    b = chess.Board()
    for san in line.split():
        b.push_san(san)
    return b


def fetch_theme(con, theme: str, per_start: int = 6) -> int:
    """List top master games for a theme's starting positions. Returns how many new games were added."""
    added = 0
    for name, line in MASTER_STARTS[theme]:
        q = urllib.parse.urlencode({"fen": board_after(line).fen(), "moves": 0, "topGames": 15})
        raw = _get(f"{API}?{q}")
        if raw is None:
            continue
        games = json.loads(raw).get("topGames", [])
        # prefer wins for my side (Black, the c6 side), then the rest; recent and strong games come first anyway
        games.sort(key=lambda g: (g.get("winner") != "black", g.get("winner") is None))
        for g in games[:per_start]:
            cur = con.execute(
                """INSERT OR IGNORE INTO master_games (id, theme, start_name, start_line, white, black, white_elo,
                                                       black_elo, year, winner) VALUES (?,?,?,?,?,?,?,?,?,?)""",
                (g["id"], theme, name, line, g["white"]["name"], g["black"]["name"], g["white"].get("rating"),
                 g["black"].get("rating"), g.get("year"), g.get("winner")))
            added += cur.rowcount
    con.commit()
    return added


_games: dict[str, dict] = {}       # parsed and annotated games (a game's moves never change)


def game(con, gid: str) -> dict | None:
    if gid in _games:
        return dict(_games[gid])
    g = _game(con, gid)
    if g is not None:
        _games[gid] = g
    return None if g is None else dict(g)


def _game(con, gid: str) -> dict | None:
    r = con.execute("SELECT * FROM master_games WHERE id=?", (gid,)).fetchone()
    if not r and gid.startswith("hist-"):     # history games are stored on first use
        from analysis import history
        history.seed(con)
        r = con.execute("SELECT * FROM master_games WHERE id=?", (gid,)).fetchone()
    if not r:
        return None
    r = dict(r)
    if not r["pgn"]:
        raw = _get(f"{API}/pgn/{gid}")
        if raw is None:
            return None
        r["pgn"] = raw.decode("utf-8", "replace")
        con.execute("UPDATE master_games SET pgn=? WHERE id=?", (r["pgn"], gid))
        con.commit()
    pg = chess.pgn.read_game(io.StringIO(r["pgn"]))
    b = pg.board()
    moves, prev = [], None
    mainline = list(pg.mainline_moves())
    seen_struct: set[str] = set()       # say each structural change once
    for i, mv in enumerate(mainline):
        ply = i + 1
        later, cur = [], b.copy()
        for k, nx in enumerate(mainline[i:i + 5]):
            cur.push(nx)
            if k in (2, 4):
                later.append(cur.copy())
        later = later or None
        notes = []
        for t, x in ([] if gid.startswith("hist-") else move_notes(b, mv, ply, prev, later)):
            if t == "structure" and ("isolated" in x or "doubled" in x):
                if x in seen_struct:
                    continue
                seen_struct.add(x)
            notes.append((t, x))
        moves.append({"ply": ply, "san": b.san(mv), "uci": mv.uci(), "fen_before": b.fen(),
                      "notes": [{"theme": t, "text": x} for t, x in notes]})
        b.push(mv)
        prev = mv
    if gid.startswith("hist-"):             # history games: key moments, which side to guess, the era
        from analysis import history
        for ply, text in history.notes_for(gid).items():
            if 1 <= ply <= len(moves):
                moves[ply - 1]["notes"].insert(0, {"theme": "history", "text": text})
        unit, g = history.GAME_BY_ID[gid]
        r["guess"] = g["guess"]
        r["history"] = {"unit": unit["key"], "unit_title": unit["title"], "why": g["why"]}
    start_ply = len(r["start_line"].split()) if r["start_line"] else 0
    r.update(moves=moves, start_ply=start_ply, result=pg.headers.get("Result"), event=pg.headers.get("Event"),
             date=pg.headers.get("Date"))
    del r["pgn"]
    return r
