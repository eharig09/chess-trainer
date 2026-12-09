"""Positions where my repertoire plays more than one move.

Lines are stored as move orders, but a position can be reached by more than one: 1.d4 g6 2.Bf4 Nf6 and 1.d4 Nf6 2.Bf4
g6 are the same position. If my lines play 3.c4 after one order and 3.e3 after the other, the drill teaches both,
and in a game I'm playing whichever order I happened to see last. Or I changed my mind (9.Qe2 became 9.e4) and the old
move was never taken out, so it still comes up in drills. Either is a conflict: a position, on my move, with two or more of
my moves. Adding a second move on purpose ("Keep both: add as another line") is recorded as kept (`keep_along`).

Resolving one means choosing the move: every order then plays it. An order that played another move has its lines
through that move removed and gets the chosen move instead (a line that stops there, since from that move on it
transposes into the order that already had it; `repertoire.replace_move`). Or I keep both on purpose: the position
is remembered with its moves, and comes back if the moves there change. Both can be undone.
"""
from __future__ import annotations

import json
from collections import Counter, defaultdict

import chess

from analysis import repertoire as rp

SCHEMA = """
CREATE TABLE IF NOT EXISTS rep_conflict_ok (
    color TEXT NOT NULL,
    epd   TEXT NOT NULL,
    moves TEXT NOT NULL,          -- the moves my lines played there when I kept them (json, sorted)
    PRIMARY KEY (color, epd)
);
"""


def ensure(con) -> None:
    con.executescript(SCHEMA)


def _positions(con, color: str) -> dict[str, dict]:
    """epd -> {fen, ply, orders: {prefix (tuple of uci): Counter(my move -> lines through it)}, chapters} for every
    position on my move along my lines."""
    at: dict[str, dict] = {}
    for r in con.execute("SELECT path, chapter FROM repertoire WHERE color=?", (color,)):
        b, pre = chess.Board(), []
        for u in r["path"].split():
            mv = chess.Move.from_uci(u)
            if mv not in b.legal_moves:
                break
            if (b.turn == chess.WHITE) == (color == "white"):
                e = at.setdefault(b.epd(), {"fen": b.fen(), "ply": len(pre), "orders": defaultdict(Counter),
                                            "chapters": defaultdict(Counter)})
                e["orders"][tuple(pre)][u] += 1
                if r["chapter"]:
                    e["chapters"][tuple(pre)][r["chapter"]] += 1
            b.push(mv)
            pre.append(u)
    return at


def _kept(con, color: str) -> dict[str, list[str]]:
    ensure(con)
    return {r["epd"]: json.loads(r["moves"]) for r in con.execute("SELECT epd, moves FROM rep_conflict_ok WHERE color=?", (color,))}


def _all_moves(e: dict) -> list[str]:
    return sorted({u for c in e["orders"].values() for u in c})


def _win(con, fen: str, uci: str, color: str, engine: bool) -> float | None:
    """Win chance for me after the move, from the engine cache (analysed now if `engine` and it isn't there)."""
    from analysis.common import win_pct
    b = chess.Board(fen)
    b.push_uci(uci)
    r = con.execute("SELECT cp, mate FROM evals WHERE epd=?", (b.epd(),)).fetchone()
    if not r and engine:
        try:
            from analysis.engine import ensure_evals
            ensure_evals(con, [b.epd()], nodes=300_000, multipv=1)
            r = con.execute("SELECT cp, mate FROM evals WHERE epd=?", (b.epd(),)).fetchone()
        except Exception:      # no engine here: show the moves without its view
            r = None
    if not r or (r["cp"] is None and r["mate"] is None):
        return None
    w = win_pct(r["cp"], r["mate"])
    return round(w if color == "white" else 100 - w, 1)


def find(con, color: str, engine: bool = True) -> list[dict]:
    """The conflicts in my lines of this colour, earliest position first (those I kept on purpose are left out while
    their moves stay the same). `one_order`: reached by one move order only, so it's two moves in the same line of play."""
    kept = _kept(con, color)
    out = []
    for epd, e in _positions(con, color).items():
        if len(_all_moves(e)) < 2 or kept.get(epd) == _all_moves(e):
            continue
        b = chess.Board(e["fen"])
        ply = e["ply"] + 1
        label = lambda u: rp.label(ply, b.san(chess.Move.from_uci(u)))
        orders = []
        for pre, moves in sorted(e["orders"].items(), key=lambda kv: (-sum(kv[1].values()), kv[0])):
            ch = e["chapters"].get(pre)
            orders.append({"path": list(pre), "san": rp.san_line(list(pre)),
                           "chapter": ch.most_common(1)[0][0] if ch else None,
                           "moves": [{"uci": u, "label": label(u), "lines": n} for u, n in moves.most_common()]})
        total = Counter()
        for c in e["orders"].values():
            total.update(c)
        out.append({"epd": epd, "fen": e["fen"], "ply": ply, "orders": orders, "one_order": len(orders) == 1,
                    "moves": [{"uci": u, "label": label(u), "lines": n, "win": _win(con, e["fen"], u, color, engine)}
                              for u, n in total.most_common()]})
    return sorted(out, key=lambda c: (c["ply"], c["epd"]))


def resolve(con, color: str, epd: str, keep: str) -> dict:
    """Play `keep` in this position after every move order: an order that played other moves loses its lines through
    them (the first becomes `keep`, a short line that transposes into my other order). Returns a summary and the undo.
    LookupError when the position isn't in my lines, ValueError when `keep` isn't one of the moves there."""
    e = _positions(con, color).get(epd)
    if not e:
        raise LookupError("this position isn't in your lines")
    if keep not in _all_moves(e):
        raise ValueError("that move isn't one your lines play here")
    undo = {"drop": [], "rows": [], "drill": []}
    removed: list[str] = []
    changed = 0
    for pre, moves in e["orders"].items():
        others = [u for u in moves if u != keep]
        if not others:
            continue
        changed += 1
        for i, u in enumerate(others):
            old = [*pre, u]
            if i == 0 and keep not in moves:
                r = rp.replace_move(con, color, old, [*pre, keep])
            else:
                r = rp.remove_through(con, color, old, keep_before=False, commit=False)
            removed += r["removed"]
            rp._merge(undo, r["undo"])
    con.execute("DELETE FROM rep_conflict_ok WHERE color=? AND epd=?", (color, epd))
    con.commit()
    b = chess.Board(e["fen"])
    san = rp.label(e["ply"] + 1, b.san(chess.Move.from_uci(keep)))
    return {"kept": san, "orders_changed": changed, "removed": removed, "undo": undo,
            "text": f"{san} is now your only move here{' after every move order' if len(e['orders']) > 1 else ''}"
                    f" ({len(removed)} line{'s' if len(removed) != 1 else ''} through the other move removed)."}


def keep_along(con, color: str, path: list[str]) -> None:
    """A line added as a second choice on purpose: keep every position on it where I now have more than one move."""
    at, b = _positions(con, color), chess.Board()
    for u in path:
        e = at.get(b.epd())
        if e and u in _all_moves(e) and len(_all_moves(e)) > 1:
            keep_both(con, color, b.epd())
        b.push_uci(u)


def keep_both(con, color: str, epd: str, ok: bool = True) -> None:
    """Mark the position as answered differently on purpose (or, with ok=False, flag it again)."""
    ensure(con)
    if not ok:
        con.execute("DELETE FROM rep_conflict_ok WHERE color=? AND epd=?", (color, epd))
    else:
        e = _positions(con, color).get(epd)
        if not e:
            raise LookupError("this position isn't in your lines")
        con.execute("INSERT INTO rep_conflict_ok (color, epd, moves) VALUES (?,?,?) ON CONFLICT(color, epd) DO UPDATE "
                    "SET moves=excluded.moves", (color, epd, json.dumps(_all_moves(e))))
    con.commit()
