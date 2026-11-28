"""How well my repertoire is prepared: which moves in a line are flexible and which are key, and which replies
I face but haven't prepared.

Key moments (per line, engine-checked once and cached in rep_moments):
  For each of my moves after the first two (those pick the opening), my next few moves in the same line are the natural alternatives: playing one of them
  first is "a different move order". When the line's opponent moves still fit and the position comes back to
  the line, the order is a candidate. The engine then says whether it is
    flexible  every such order loses less than FLEX_CP: drills accept them, since they transpose back
    key       some order loses KEY_CP or more (the opponent gets something), or the line move is the only good
              move (the engine's second choice is ONLY_GAP_CP worse): play this one exactly
  Recaptures are never "only moves": everyone sees those.

Gaps: positions in my lines where the opponent is to move, and their replies (from my games and from club
players on Lichess) that lead out of my lines, ranked by how often they come up when my repertoire is played.
"""
from __future__ import annotations

import json
import threading
import time
from typing import Callable

import chess

from analysis.coach import _score_for

FLEX_CP = 60          # a different order this close to the line's move is fine
KEY_CP = 80           # one that loses this much makes the move a key moment
ONLY_GAP_CP = 150     # the line's move is the engine's choice and the next best is this much worse
LOOKAHEAD = 3         # how many of my next moves in the line count as natural alternatives
VERSION = 2           # bump to recompute every line's moments

# evaluate(board) -> {"cp": int|None, "mate": int|None, "best": uci|None, "lines": [{"uci", "cp", "mate"}]}
# (White's point of view, as in the evals table). `lines` only needs to be filled for positions before my move.
Evaluate = Callable[[chess.Board, bool], dict]


def _san_path(path: list[str]) -> list[str]:
    b, out = chess.Board(), []
    for u in path:
        mv = chess.Move.from_uci(u)
        out.append(b.san(mv))
        b.push(mv)
    return out


def _reorder(path: list[str], k: int, j: int) -> list[str] | None:
    """My move at ply j played first, at ply k; my moves k, k+2 … j-2 each shift two plies later; the opponent's
    moves stay put. The new plies k..j, if they are all legal and reach the same position as the line; else None."""
    mine = [path[i] for i in range(k, j + 1, 2)]
    theirs = [path[i] for i in range(k + 1, j, 2)]
    order = [mine[-1]] + mine[:-1]
    seq = []
    for n, u in enumerate(order):
        seq.append(u)
        if n < len(theirs):
            seq.append(theirs[n])
    b = chess.Board()
    for u in path[:k] + seq:
        mv = chess.Move.from_uci(u)
        if mv not in b.legal_moves:
            return None
        b.push(mv)
    ref = chess.Board()
    for u in path[:j + 1]:
        ref.push_uci(u)
    return seq if b.epd() == ref.epd() else None


def _recapture(b: chess.Board, mv: chess.Move) -> bool:
    return bool(b.move_stack) and b.is_capture(mv) and mv.to_square == b.peek().to_square


def line_moments(path: list[str], color: str, evaluate: Evaluate) -> list[dict]:
    """One entry per my move in the line: {ply, uci, san, epd, kind: key|flexible|plain, why, alts: [...]}.
    alts: the other orders, {uci, san, loss (cp), seq (plies k..j to splice in), reply (their best answer)}."""
    me = chess.WHITE if color == "white" else chess.BLACK
    sans = _san_path(path)
    b = chess.Board()
    out = []
    for k, u in enumerate(path):
        if b.turn == me:
            mv = chess.Move.from_uci(u)
            after = b.copy()
            after.push(mv)
            line_score = _score_for(*_cm(evaluate(after, False)), me)
            alts = []
            # not for my first two moves: they pick the opening (2.c4 may come back to a London line, but it's
            # a Queen's Gambit and gives the opponent other choices)
            for j in range(k + 2, min(len(path), k + 2 * LOOKAHEAD + 1), 2) if k >= 4 else ():
                seq = _reorder(path, k, j)
                if not seq or seq[0] == u:
                    continue
                alt = b.copy()
                alt.push_uci(seq[0])
                e = evaluate(alt, False)
                reply = None
                if e.get("best"):
                    try:
                        reply = alt.san(chess.Move.from_uci(e["best"]))
                    except (ValueError, AssertionError):
                        reply = None
                alts.append({"uci": seq[0], "san": b.san(chess.Move.from_uci(seq[0])),
                             "loss": line_score - _score_for(*_cm(e), me), "seq": seq, "reply": reply})
            kind, why = "plain", None
            bad = [a for a in alts if a["loss"] >= KEY_CP]
            if bad:
                a = bad[0]
                kind = "key"
                why = (f"{a['san']} first (before {sans[k]}) " + (f"allows {a['reply']}" if a["reply"] else "is worse")
                       + f": about {_pawns(a['loss'])} worse.")
            elif alts and all(a["loss"] < FLEX_CP for a in alts):
                kind = "flexible"
                names = [a["san"] for a in alts]
                either = names[0] if len(names) == 1 else ", ".join(names[:-1]) + " or " + names[-1]
                why = f"The order is flexible here: {either} first also comes back to the line."
            if kind != "key" and not _recapture(b, mv) and b.legal_moves.count() > 1:
                lines = evaluate(b, True).get("lines") or []
                if len(lines) >= 2 and lines[0]["uci"] == u:
                    first, second = (_score_for(l["cp"], l["mate"], me) for l in lines[:2])
                    if first - second >= ONLY_GAP_CP:
                        second_san = b.san(chess.Move.from_uci(lines[1]["uci"]))
                        kind = "key"
                        why = f"{sans[k]} is the only good move here: the next best ({second_san}) is about {_pawns(first - second)} worse."
            out.append({"ply": k, "uci": u, "san": sans[k], "epd": b.epd(), "kind": kind, "why": why,
                        # only orders that are fine get accepted by the drill
                        "alts": [a for a in alts if a["loss"] < FLEX_CP],
                        "bad": [{"uci": a["uci"], "san": a["san"], "loss": a["loss"], "reply": a["reply"]} for a in bad]})
        b.push_uci(u)
    return out


def _cm(e: dict) -> tuple:
    return e.get("cp"), e.get("mate")


def _pawns(cp: int) -> str:
    p = round(cp / 100, 1)
    return f"{p:g} pawn" + ("" if p == 1 else "s")


# ------------------------------------------------------------------------------------------- with the real engine
def engine_evaluate(con) -> Evaluate:
    """Evaluate through the evals cache, running the live engine for what's missing."""
    from analysis.engine import ensure_evals

    def ev(board: chess.Board, multi: bool) -> dict:
        if board.is_checkmate():
            return {"cp": None, "mate": -1 if board.turn == chess.WHITE else 1, "best": None, "lines": []}
        epd = board.epd()
        ensure_evals(con, [epd], nodes=600_000, multipv=3 if multi else 1)
        r = con.execute("SELECT cp, mate, best_uci, multipv FROM evals WHERE epd=?", (epd,)).fetchone()
        if not r:
            return {"cp": 0, "mate": None, "best": None, "lines": []}
        return {"cp": r["cp"], "mate": r["mate"], "best": r["best_uci"], "lines": json.loads(r["multipv"] or "[]")}
    return ev


def stored_moments(con, color: str) -> dict[str, list[dict]]:
    """path -> moments, for the lines of that colour that have been checked."""
    return {r["path"]: json.loads(r["data"]) for r in con.execute(
        "SELECT path, data FROM rep_moments WHERE color=? AND version=?", (color, VERSION))}


def missing_lines(con) -> list[tuple[str, str]]:
    return [(r["color"], r["path"]) for r in con.execute(
        """SELECT DISTINCT r.color, r.path FROM repertoire r
           LEFT JOIN rep_moments m ON m.color = r.color AND m.path = r.path AND m.version = ?
           WHERE m.path IS NULL ORDER BY r.id""", (VERSION,))]


def check_line(con, color: str, path: str, evaluate: Evaluate | None = None) -> list[dict]:
    data = line_moments(path.split(), color, evaluate or engine_evaluate(con))
    con.execute("INSERT OR REPLACE INTO rep_moments (color, path, version, data) VALUES (?,?,?,?)",
                (color, path, VERSION, json.dumps(data)))
    con.commit()
    return data


# ------------------------------------------------------------------------------------------------------- gaps
def club_cached(con) -> Callable[[chess.Board], dict | None]:
    """Lichess club stats from the cache only (the background worker fetches what's missing)."""
    from analysis import explorer
    prefix = f"lichess|{','.join(explorer.SPEEDS)}|{','.join(map(str, explorer.RATINGS))}|"

    def get(board: chess.Board) -> dict | None:
        r = con.execute("SELECT json FROM explorer_cache WHERE key=?", (prefix + board.epd(),)).fetchone()
        return json.loads(r[0]) if r else None
    return get


def gaps(con, color: str, club: Callable[[chess.Board], dict | None] | None = None, limit: int = 20) -> dict:
    """Opponent replies that leave my lines, ranked by how often they'd come up.
    Each: {path (to the position before their move), uci, san, label, kind: hole|line_end, mine (my games),
    club_pct (share of my club games reaching it, as my repertoire is played), score}."""
    from analysis.repertoire import rep_index
    club = club or club_cached(con)
    me = chess.WHITE if color == "white" else chess.BLACK
    pos = rep_index(con, color)["pos"]
    my_games = con.execute("SELECT COUNT(*) FROM games WHERE my_color=?", (color,)).fetchone()[0] or 0
    faced: dict[str, dict[str, int]] = {}
    for r in con.execute("""SELECT m.epd_before, m.uci, COUNT(DISTINCT m.game_id) n FROM moves m
                            JOIN games g ON g.id = m.game_id WHERE g.my_color=? AND m.is_mine=0
                            GROUP BY m.epd_before, m.uci""", (color,)):
        if r["epd_before"] in pos:
            faced.setdefault(r["epd_before"], {})[r["uci"]] = r["n"]

    reach_cache: dict[str, float | None] = {}

    def reach(path: list[str]) -> float | None:
        """Share of club games, with my repertoire played, that reach the position after `path`."""
        key = " ".join(path)
        if key in reach_cache:
            return reach_cache[key]
        b, p = chess.Board(), 1.0
        for u in path:
            if b.turn != me:
                d = club(b)
                if not d:
                    reach_cache[key] = None
                    return None
                total = sum(m["white"] + m["draws"] + m["black"] for m in d.get("moves", [])) or 0
                n = next((m["white"] + m["draws"] + m["black"] for m in d.get("moves", []) if m["uci"] == u), 0)
                p *= (n / total) if total else 0.0
            b.push_uci(u)
        reach_cache[key] = p
        return p

    out = []
    for epd, e in pos.items():
        b = chess.Board(epd + " 0 1")
        if b.turn == me:
            continue
        prepared = {u for u, _ in _replies_in_lines(b, pos)}
        d = club(b)
        moves: dict[str, dict] = {}
        total = sum(m["white"] + m["draws"] + m["black"] for m in (d or {}).get("moves", [])) or 0
        for m in (d or {}).get("moves", []):
            moves.setdefault(m["uci"], {})["club"] = (m["white"] + m["draws"] + m["black"]) / total if total else 0
        for u, n in faced.get(epd, {}).items():
            moves.setdefault(u, {})["mine"] = n
        r = reach(e["path"]) if d else None
        for u, v in moves.items():
            if u in prepared:
                continue
            mv = chess.Move.from_uci(u)
            if mv not in b.legal_moves:
                continue
            nb = b.copy()
            nb.push(mv)
            if pos.get(nb.epd(), {}).get("moves"):
                continue                      # transposes into my lines
            club_pct = round(100 * r * v["club"], 2) if r is not None and "club" in v else None
            mine = v.get("mine", 0)
            mine_pct = 100 * mine / my_games if my_games else 0
            score = (mine_pct + club_pct) / 2 if club_pct is not None else mine_pct
            ply = len(e["path"])
            out.append({"path": e["path"], "uci": u, "san": b.san(mv), "label": f"{ply // 2 + 1}{'.' if ply % 2 == 0 else '...'}{b.san(mv)}",
                        "line": " ".join(_san_path(e["path"])), "names": sorted(e["names"]),
                        "kind": "hole" if prepared else "line_end", "mine": mine, "club_pct": club_pct,
                        "score": round(score, 3)})
    out.sort(key=lambda g: (-g["score"], -g["mine"], len(g["path"])))
    kept = [g for g in out if g["mine"] or (g["club_pct"] or 0) >= 0.5][:limit]
    missing = sum(1 for epd in pos if chess.Board(epd + " 0 1").turn != me and club(chess.Board(epd + " 0 1")) is None)
    return {"gaps": kept, "my_games": my_games, "club_missing": missing}


def _replies_in_lines(b: chess.Board, pos: dict) -> list[tuple[str, str]]:
    e = pos.get(b.epd())
    return list(e["moves"].items()) if e else []


# --------------------------------------------------------------------------------------- background worker
_started = False


def start_worker(interval_s: int = 60) -> None:
    """Server background thread: engine-check new repertoire lines, then fetch missing club stats for my lines."""
    global _started
    if _started:
        return
    _started = True

    def run():
        from analysis import explorer
        from analysis.common import DB_PATH, connect
        from analysis.repertoire import rep_index
        while True:
            try:
                con = connect(DB_PATH, schema=False)
                try:
                    for color, path in missing_lines(con):
                        check_line(con, color, path)
                    for color in ("white", "black"):
                        me = chess.WHITE if color == "white" else chess.BLACK
                        cached = club_cached(con)
                        for epd in rep_index(con, color)["pos"]:
                            b = chess.Board(epd + " 0 1")
                            if b.turn != me and cached(b) is None:
                                if explorer.lookup(con, b) is None:
                                    break           # no token, offline, or asked to wait: try again later
                                time.sleep(1)
                finally:
                    con.close()
            except Exception:
                pass
            time.sleep(interval_s)
    threading.Thread(target=run, name="repertoire-prep", daemon=True).start()
