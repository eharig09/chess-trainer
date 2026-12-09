"""Opening report, explorer tree, repeated mistakes, suggestions and repertoire endpoints."""
from __future__ import annotations

import chess
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field

from analysis import explorer, openings
from analysis.engine import ensure_evals
from server.cache import cached
from server.deps import db
from server.filters import GameFilter, game_filter

router = APIRouter(prefix="/api")


def _games(con, f: GameFilter, color: str | None = None):
    where, params = f.where()
    if color:
        where += " AND g.my_color = ?"
        params = [*params, color]
    # the same games are loaded by every openings request (the report page fires six at once): reuse them until
    # the data changes. The list is only read after it's built.
    return cached(con, "openings.games", [where, params], lambda: openings.load_games(con, where, params))


def _path(path: str) -> list[str]:
    return [p for p in path.replace(" ", ",").split(",") if p]


def _color(color: str) -> str:
    if color not in ("white", "black"):
        raise HTTPException(400, "color must be white or black")
    return color


@router.get("/openings/summary")
def opening_summary(f: GameFilter = Depends(game_filter), con=Depends(db)):
    return cached(con, "openings.summary", vars(f), lambda: openings.summary(_games(con, f)))


@router.get("/openings/tree")
def opening_tree(color: str, path: str = "", f: GameFilter = Depends(game_filter), con=Depends(db)):
    try:
        node = dict(cached(con, "openings.tree", [vars(f), color, path],
                           lambda: openings.tree(con, _games(con, f, _color(color)), color, _path(path))))
    except ValueError as e:
        raise HTTPException(400, str(e))
    board = chess.Board(node["fen"])
    exp = explorer.lookup(con, board)
    if exp:
        node["explorer"] = {
            "total": exp.get("white", 0) + exp.get("draws", 0) + exp.get("black", 0),
            "moves": [{"uci": m["uci"], "san": m["san"], "white": m["white"], "draws": m["draws"], "black": m["black"]}
                      for m in exp.get("moves", [])[:10]],
        }
    return node


@router.get("/openings/leaks")
def opening_leaks(color: str | None = None, f: GameFilter = Depends(game_filter), con=Depends(db)):
    return cached(con, "openings.leaks", [vars(f), color],
                  lambda: openings.leaks(_games(con, f, _color(color) if color else None)))


@router.get("/openings/suggestions")
def opening_suggestions(color: str, path: str = "", f: GameFilter = Depends(game_filter), con=Depends(db)):
    adopted = {r["path"] for r in con.execute("SELECT path FROM repertoire WHERE color=?", (color,))}
    try:
        return cached(con, "openings.suggestions", [vars(f), color, path], lambda: openings.suggestions(
            con, _games(con, f, _color(color)), color, _path(path),
            analyse=lambda epds, multipv: ensure_evals(con, epds, nodes=openings.ON_DEMAND_NODES, multipv=multipv),
            explore=lambda board: explorer.lookup(con, board),
            adopted=adopted,
        ))
    except ValueError as e:
        raise HTTPException(400, str(e))


# ---------------------------------------------------------------- repertoire
class RepertoireIn(BaseModel):
    color: str = Field(pattern="^(white|black)$")
    path: list[str] = Field(min_length=1, max_length=60)
    name: str | None = None
    source: str = Field(default="adopted", pattern="^(adopted|current)$")
    note: str | None = None
    keep_both: bool = False          # it adds a second move of mine somewhere on purpose: don't flag that


@router.get("/repertoire")
def repertoire_list(color: str | None = Query(default=None), con=Depends(db)):
    from analysis import rep_chapters
    if sum(rep_chapters.assign_missing(con, c) for c in ((color,) if color else ("white", "black"))):
        con.commit()
    sql, params = "SELECT * FROM repertoire", []
    if color:
        sql += " WHERE color=?"
        params.append(color)
    return [dict(r) for r in con.execute(sql + " ORDER BY color, path", params)]


@router.post("/repertoire")
def repertoire_add(item: RepertoireIn, con=Depends(db)):
    """Add a line; a shorter line of mine that it continues grows in place (see repertoire.save_line)."""
    from analysis import repertoire as rp
    try:
        r = rp.save_line(con, item.color, item.path, item.name, item.source, item.note)
    except ValueError as e:
        raise HTTPException(400, f"illegal move: {e}" if "your own move" not in str(e)
                            else "the path must end with a move by the repertoire's side")
    if item.keep_both:
        from analysis import rep_conflicts
        rep_conflicts.keep_along(con, item.color, item.path)
    return {"ok": True, **r}


@router.delete("/repertoire/{item_id}")
def repertoire_delete(item_id: int, con=Depends(db)):
    n = con.execute("DELETE FROM repertoire WHERE id=?", (item_id,)).rowcount
    con.commit()
    if not n:
        raise HTTPException(404, "not found")
    return {"deleted": item_id}


@router.get("/book")
def opening_book(fen: str, source: str = "masters", color: str = "white", path: str = "", con=Depends(db)):
    """The opening book for any position (analysis/book.py): masters, club players or my games, with my repertoire."""
    from analysis import book
    if color not in ("white", "black"):
        raise HTTPException(422, "color is white or black")
    try:
        return book.book(con, fen, source, color, path.split(",") if path else None)
    except ValueError:
        raise HTTPException(422, "unknown source or position")
