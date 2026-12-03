"""Positional themes: examples from my games, master games as guess-the-move."""
from __future__ import annotations

import random
from datetime import date

import chess
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from analysis import master_notes as mn
from analysis import masters as ms
from analysis import themes as th
from analysis.common import win_pct
from analysis.engine import ensure_evals
from analysis.explorer import token
from analysis.plan import PHASES, ensure_initialized, week_info
from server.deps import db

router = APIRouter(prefix="/api")
SAME_AS_MASTER = 3.0        # a guess within this many win-% of the master's move scores a point
EXAMPLE_OK = 5.0


def _label(ply: int, san: str) -> str:
    return f"{(ply + 1) // 2}{'.' if ply % 2 else '...'}{san}"


def _win_after(con, board: chess.Board, mv: chess.Move, pov: chess.Color) -> float | None:
    after = board.copy()
    after.push(mv)
    if after.is_checkmate():
        return 100.0
    ensure_evals(con, [after.epd()], nodes=300_000, multipv=1)
    r = con.execute("SELECT cp, mate FROM evals WHERE epd=?", (after.epd(),)).fetchone()
    if not r or (r["cp"] is None and r["mate"] is None):
        return None
    w = win_pct(r["cp"], r["mate"])
    return w if pov == chess.WHITE else 100 - w


@router.get("/themes")
def overview(con=Depends(db)):
    phase = next(p for p in PHASES if p["n"] == 2)
    s = ensure_initialized(con)
    week = week_info(date.fromisoformat(s["start_date"]), date.today())["week"]
    counts = {(r[0], r[1]): r[2] for r in con.execute("SELECT theme, kind, COUNT(*) FROM theme_examples GROUP BY theme, kind")}
    tried = {(r[0], r[1]): (r[2], r[3]) for r in con.execute(
        """SELECT e.theme, e.kind, COUNT(*), SUM(a.correct) FROM theme_attempts a
           JOIN theme_examples e ON e.id = a.example_id GROUP BY e.theme, e.kind""")}
    games = {}
    for r in con.execute("""SELECT g.id, g.theme, g.start_name, g.white, g.black, g.white_elo, g.black_elo, g.year, g.winner,
                                   (SELECT MAX(points * 100 / max_points) FROM master_attempts a WHERE a.game_id = g.id AND max_points > 0) best,
                                   (SELECT MAX(finished) FROM master_attempts a WHERE a.game_id = g.id) finished
                            FROM master_games g ORDER BY g.year DESC"""):
        games.setdefault(r["theme"], []).append(dict(r))
    out = []
    for tid, t in th.THEMES.items():
        title, focus = phase["themes"][t["week"]]
        out.append({
            "id": tid, "week": t["week"], "title": title, "focus": focus,
            "kinds": [{"kind": k, "label": lbl, "n": counts.get((tid, k), 0),
                       "tried": tried.get((tid, k), (0, 0))[0], "correct": tried.get((tid, k), (0, 0))[1] or 0}
                      for k, lbl in t["kinds"].items()],
            "starts": [{"name": n, "line": line} for n, line in th.MASTER_STARTS[tid]],
            "masters": games.get(tid, []),
        })
    return {"themes": out, "week": week, "has_token": bool(token())}


# ---------------------------------------------------------------- examples from my games
@router.get("/themes/example")
def example(theme: str, kind: str | None = None, con=Depends(db)):
    sql, params = "SELECT * FROM theme_examples WHERE theme=?", [theme]
    if kind:
        sql += " AND kind=?"
        params.append(kind)
    rows = con.execute(sql, params).fetchall()
    if not rows:
        raise HTTPException(404, "no examples")
    seen = {r[0] for r in con.execute("SELECT DISTINCT example_id FROM theme_attempts")}
    fresh = [r for r in rows if r["id"] not in seen] or rows
    r = dict(random.choice(fresh))
    g = con.execute("SELECT date, opponent, opp_elo, time_control, my_color FROM games WHERE id=?", (r["game_id"],)).fetchone()
    prev = con.execute("SELECT san, uci FROM moves WHERE game_id=? AND ply=?", (r["game_id"], r["ply"] - 1)).fetchone()
    return {"id": r["id"], "theme": r["theme"], "kind": r["kind"], "label": th.THEMES[r["theme"]]["kinds"][r["kind"]],
            "fen": r["fen"], "color": g["my_color"], "game_id": r["game_id"], "ply": r["ply"], "game": dict(g),
            "last_move": {"uci": prev["uci"], "label": _label(r["ply"] - 1, prev["san"])} if prev else None}


class GuessIn(BaseModel):
    uci: str


@router.post("/themes/example/{eid}/attempt")
def example_attempt(eid: str, a: GuessIn, con=Depends(db)):
    r = con.execute("SELECT * FROM theme_examples WHERE id=?", (eid,)).fetchone()
    if not r:
        raise HTTPException(404, "no example")
    b = chess.Board(r["fen"])
    mv = chess.Move.from_uci(a.uci)
    if mv not in b.legal_moves:
        raise HTTPException(400, "illegal move")
    best, played = chess.Move.from_uci(r["best_uci"]), chess.Move.from_uci(r["played_uci"])
    if mv == best:
        correct, loss = True, 0.0
    else:
        wb, wg = _win_after(con, b, best, b.turn), _win_after(con, b, mv, b.turn)
        loss = max(0.0, (wb or 0) - (wg or 0))
        correct = wb is not None and wg is not None and loss <= EXAMPLE_OK
    con.execute("INSERT INTO theme_attempts (example_id, uci, correct) VALUES (?,?,?)", (eid, a.uci, int(correct)))
    con.commit()
    return {"correct": correct, "exact": mv == best, "san": b.san(mv), "best_san": b.san(best), "best_uci": r["best_uci"],
            "played_san": _label(r["ply"], b.san(played)), "played_uci": r["played_uci"], "game_loss": r["loss"],
            "loss": round(loss, 1), "note": r["note"]}


# ---------------------------------------------------------------- master games
@router.post("/themes/{theme}/masters/fetch")
def fetch_masters(theme: str, con=Depends(db)):
    if theme not in th.THEMES:
        raise HTTPException(404, "unknown theme")
    if not token():
        raise HTTPException(400, "Add LICHESS_TOKEN to .env to load master games.")
    return {"added": ms.fetch_theme(con, theme)}


@router.get("/masters/{gid}")
def master_game(gid: str, con=Depends(db)):
    g = ms.game(con, gid)
    if not g:
        raise HTTPException(404, "game not available (check the Lichess token / connection)")
    return g


@router.post("/masters/{gid}/analyse")
def master_analyse(gid: str, con=Depends(db)):
    """Start the engine pass over the game (background); poll /notes for what's ready."""
    g = ms.game(con, gid)
    if not g:
        raise HTTPException(404, "game not available")
    return mn.start(gid, g["moves"], g["start_ply"])


@router.get("/masters/{gid}/notes")
def master_notes(gid: str, con=Depends(db)):
    g = ms.game(con, gid)
    if not g:
        raise HTTPException(404, "game not available")
    return {"progress": mn.progress(gid), **mn.annotate(con, g["moves"], g["start_ply"])}


class MasterGuessIn(BaseModel):
    ply: int
    uci: str


@router.post("/masters/{gid}/guess")
def master_guess(gid: str, gi: MasterGuessIn, con=Depends(db)):
    g = ms.game(con, gid)
    if not g or not 1 <= gi.ply <= len(g["moves"]):
        raise HTTPException(404, "no such move")
    m = g["moves"][gi.ply - 1]
    b = chess.Board(m["fen_before"])
    mv, master = chess.Move.from_uci(gi.uci), chess.Move.from_uci(m["uci"])
    if mv not in b.legal_moves:
        raise HTTPException(400, "illegal move")
    if mv == master:
        return {"exact": True, "points": 2, "guess_san": b.san(mv), "master_san": m["san"], "diff": 0}
    wm, wg = _win_after(con, b, master, b.turn), _win_after(con, b, mv, b.turn)
    diff = None if wm is None or wg is None else round(wm - wg, 1)
    pts = 1 if diff is not None and diff <= SAME_AS_MASTER else 0
    fb = mn.guess_feedback(con, b, mv)
    # where the master went wrong, matching the engine's best (within the same margin) is worth full points
    better = (diff is not None and diff <= -5 and fb.get("best_win") is not None
              and wg is not None and fb["best_win"] - wg <= SAME_AS_MASTER)
    if better:
        pts = 2
    return {"exact": False, "points": pts, "guess_san": b.san(mv), "master_san": m["san"], "diff": diff, "better": better,
            "master_win": None if wm is None else round(wm, 1), "guess_win": None if wg is None else round(wg, 1),
            "best_san": fb.get("best_san"), "refutation": fb.get("refutation") if diff is not None and diff >= 10 else None}


class FinishIn(BaseModel):
    side: str = Field(pattern="^(white|black)$")
    guessed: int
    exact: int
    points: int
    max_points: int
    finished: bool


@router.post("/masters/{gid}/finish")
def master_finish(gid: str, f: FinishIn, con=Depends(db)):
    con.execute("""INSERT INTO master_attempts (game_id, side, guessed, exact, points, max_points, finished)
                   VALUES (?,?,?,?,?,?,?)""",
                (gid, f.side, f.guessed, f.exact, f.points, f.max_points, int(f.finished or f.guessed >= th.MASTER_GAME_MIN_GUESSES)))
    con.commit()
    return {"ok": True, "counted": f.finished or f.guessed >= th.MASTER_GAME_MIN_GUESSES}
