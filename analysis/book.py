"""The opening book beside any analysis board, like Lichess's explorer: the moves played from the position shown, how
often, and how they scored (White wins / draws / Black wins), from one of three sources:
  masters  the Lichess masters database (over-the-board games, 2200+), needs the Lichess token
  club     Lichess players around my level, blitz and rapid (analysis/explorer.lookup, the opening pages' source)
  mine     my own games, any time control, found by position, so transpositions count
My repertoire moves from the position (either side's, from the lines of the colour I'm playing) are tagged in every
source, and listed even when no game has them. Lichess answers are cached forever, like the explorer's.
"""
from __future__ import annotations

import json
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

import chess

from analysis import explorer

SOURCES = ("masters", "club", "mine")
MASTERS_API = "https://explorer.lichess.ovh/masters"
_cooldown_until = 0.0
_rep_lock = threading.Lock()
_rep_cache: dict[tuple, dict] = {}


def _move(board: chess.Board, san: str | None, uci: str) -> chess.Move | None:
    """A move from the explorer (castling comes as king-takes-rook, e1h1), checked against the position."""
    try:
        mv = board.parse_san(san) if san else chess.Move.from_uci(uci)
    except ValueError:
        return None
    return mv if mv in board.legal_moves else None


def _rows(board: chess.Board, moves: list[dict]) -> list[dict]:
    out = []
    for m in moves:
        mv = _move(board, m.get("san"), m.get("uci", ""))
        if mv is None:
            continue
        out.append({"uci": mv.uci(), "san": board.san(mv), "white": m.get("white", 0), "draws": m.get("draws", 0),
                    "black": m.get("black", 0), "rating": m.get("averageRating")})
    return out


def _masters(con, board: chess.Board) -> dict:
    global _cooldown_until
    key = f"masters|{board.epd()}"
    row = con.execute("SELECT json FROM explorer_cache WHERE key=?", (key,)).fetchone()
    if row:
        data = json.loads(row[0])
    else:
        tok = explorer.token()
        if not tok:
            return {"error": "Connect your Lichess account (Settings) to see master games."}
        if time.time() < _cooldown_until:
            return {"error": "Lichess asked us to slow down: try again in a minute."}
        q = urllib.parse.urlencode({"fen": board.fen(), "moves": 15, "topGames": 0})
        req = urllib.request.Request(f"{MASTERS_API}?{q}",
                                     headers={"Authorization": f"Bearer {tok}", "User-Agent": "chess-lab-local"})
        try:
            with urllib.request.urlopen(req, timeout=10) as r:
                data = json.loads(r.read())
        except urllib.error.HTTPError as e:
            if e.code == 429:
                _cooldown_until = time.time() + 60
            return {"error": "Lichess didn't answer: try again in a minute."}
        except (urllib.error.URLError, TimeoutError):
            return {"error": "Lichess can't be reached (offline?)."}
        con.execute("INSERT OR REPLACE INTO explorer_cache (key, json) VALUES (?,?)", (key, json.dumps(data)))
        con.commit()
    return {"moves": _rows(board, data.get("moves", []))}


def _club(con, board: chess.Board) -> dict:
    data = explorer.lookup(con, board)
    if data is None:
        return {"error": "Connect your Lichess account (Settings) to see club players' games." if not explorer.token()
                else "Lichess can't be reached right now."}
    return {"moves": _rows(board, data.get("moves", []))}


def _mine(con, board: chess.Board) -> dict:
    """My games from this position (by EPD): each move's count and results, White's / Black's way."""
    agg: dict[str, dict] = {}
    for uci, san, my_color, result in con.execute(
            """SELECT m.uci, m.san, g.my_color, g.result FROM moves m JOIN games g ON g.id = m.game_id
               WHERE m.epd_before = ?""", (board.epd(),)):
        a = agg.setdefault(uci, {"uci": uci, "san": san, "white": 0, "draws": 0, "black": 0, "rating": None})
        if result == "draw":
            a["draws"] += 1
        elif result in ("win", "loss"):
            white_won = (result == "win") == (my_color == "white")
            a["white" if white_won else "black"] += 1
    return {"moves": list(agg.values())}


def _rep_index(con, color: str) -> dict[str, set[str]]:
    """Position (EPD) -> the moves my `color` repertoire plays there (mine and the replies it expects). Rebuilt when
    the repertoire changes."""
    stamp = (color, *con.execute("SELECT COUNT(*), COALESCE(SUM(id), 0), COALESCE(SUM(length(path)), 0) FROM repertoire "
                                 "WHERE color=?", (color,)).fetchone())
    with _rep_lock:
        if stamp in _rep_cache:
            return _rep_cache[stamp]
    idx: dict[str, set[str]] = {}
    for (path,) in con.execute("SELECT path FROM repertoire WHERE color=?", (color,)):
        b = chess.Board()
        for u in path.split():
            try:
                mv = chess.Move.from_uci(u)
            except ValueError:
                break
            if mv not in b.legal_moves:
                break
            idx.setdefault(b.epd(), set()).add(u)
            b.push(mv)
    with _rep_lock:
        _rep_cache.clear()
        _rep_cache[stamp] = idx
    return idx


def book(con, fen: str, source: str, color: str, path: list[str] | None = None) -> dict:
    """The book for a position: the source's moves (most played first), my repertoire moves, and the opening's name
    (the last named position along `path`, the moves from the start, when it's known; else this position's own)."""
    if source not in SOURCES:
        raise ValueError("source")
    board = chess.Board(fen)
    got = {"masters": _masters, "club": _club, "mine": _mine}[source](con, board)
    rep = sorted(_rep_index(con, color).get(board.epd(), set()))
    moves = got.get("moves")
    if moves is not None:
        moves.sort(key=lambda m: -(m["white"] + m["draws"] + m["black"]))
        have = {m["uci"] for m in moves}
        for u in rep:                       # a repertoire move nobody has played still belongs in the list
            if u not in have:
                mv = chess.Move.from_uci(u)
                moves.append({"uci": u, "san": board.san(mv), "white": 0, "draws": 0, "black": 0, "rating": None})
    opening = None
    if path:
        from analysis.openings import opening_name
        try:
            opening = opening_name(con, path)
        except ValueError:            # not a legal line from the start
            opening = None
    if opening is None:
        name = con.execute("SELECT eco, name FROM opening_names WHERE epd=?", (board.epd(),)).fetchone()
        opening = {"eco": name[0], "name": name[1]} if name else None
    return {"source": source, "fen": fen, "rep": rep, "opening": opening,
            "moves": moves, "error": got.get("error")}
