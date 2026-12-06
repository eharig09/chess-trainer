"""Repertoire workflow: position notes, where games left my lines, line drills."""
from __future__ import annotations

import chess
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field

from analysis import rep_chapters, rep_prep
from analysis import repertoire as rp
from server.deps import db

router = APIRouter(prefix="/api/repertoire")


def _epd(path: list[str]) -> str:
    b = chess.Board()
    for u in path:
        mv = chess.Move.from_uci(u)
        if mv not in b.legal_moves:
            raise HTTPException(400, f"illegal move {u}")
        b.push(mv)
    return b.epd()


@router.get("/notes")
def notes(color: str = Query(pattern="^(white|black)$"), con=Depends(db)):
    rows = [dict(r) for r in con.execute(
        """SELECT n.*, g.date game_date, g.opponent FROM repertoire_notes n LEFT JOIN games g ON g.id = n.game_id
           WHERE n.color=? ORDER BY n.created_at""", (color,))]
    return {"notes": rows, "fields": rp.FIELDS}


class NoteIn(BaseModel):
    color: str = Field(pattern="^(white|black)$")
    path: list[str] = Field(max_length=80)
    field: str
    text: str = Field(min_length=1, max_length=2000)
    game_id: str | None = None
    ply: int | None = None


@router.post("/notes")
def add_note(n: NoteIn, con=Depends(db)):
    if n.field not in rp.FIELDS:
        raise HTTPException(400, "unknown field")
    cur = con.execute("""INSERT INTO repertoire_notes (color, path, epd, field, text, game_id, ply) VALUES (?,?,?,?,?,?,?)""",
                      (n.color, " ".join(n.path), _epd(n.path), n.field, n.text.strip(), n.game_id, n.ply))
    con.commit()
    return {"id": cur.lastrowid}


@router.delete("/notes/{nid}")
def delete_note(nid: int, con=Depends(db)):
    con.execute("DELETE FROM repertoire_notes WHERE id=?", (nid,))
    con.commit()
    return {"ok": True}


@router.get("/exit/{game_id}")
def game_exit(game_id: str, con=Depends(db)):
    e = rp.game_exit(con, game_id)
    e["noted"] = bool(con.execute("SELECT 1 FROM repertoire_notes WHERE game_id=?", (game_id,)).fetchone())
    e["default_field"] = rp.DEFAULT_FIELD.get(e["kind"])
    e["fields"] = rp.FIELDS
    return e


@router.get("/games")
def recent_games(limit: int = Query(15, le=60), con=Depends(db)):
    out, indexes = [], {}
    for g in con.execute("""SELECT id, date, opponent, my_color, result, time_control FROM games
                            ORDER BY date DESC, utc_time DESC LIMIT ?""", (limit,)):
        e = rp.game_exit(con, g["id"], indexes)
        e["noted"] = bool(con.execute("SELECT 1 FROM repertoire_notes WHERE game_id=?", (g["id"],)).fetchone())
        out.append({**dict(g), "exit": e})
    return out


@router.get("/moments")
def moments(color: str = Query(pattern="^(white|black)$"), con=Depends(db)):
    """The engine check of each line: flexible move orders and key moves. `pending`: lines not checked yet."""
    return {"lines": rep_prep.stored_moments(con, color),
            "pending": sum(1 for c, _ in rep_prep.missing_lines(con) if c == color)}


@router.get("/gaps")
def gaps(color: str = Query(pattern="^(white|black)$"), con=Depends(db)):
    """Opponent replies that leave my lines, most frequent first (my games and club players)."""
    return rep_prep.gaps(con, color)


class EditIn(BaseModel):
    op: str = Field(pattern="^(remove|replace)$")
    color: str = Field(pattern="^(white|black)$")
    path: list[str] = Field(min_length=1, max_length=80)          # remove: up to the move to take out; replace: up to my old move
    new_path: list[str] | None = Field(default=None, max_length=80)


@router.post("/edit")
def edit(e: EditIn, con=Depends(db)):
    """Take a move and everything after it out of my lines, or change my move at a position (see analysis.repertoire)."""
    try:
        if e.op == "remove":
            return rp.remove_through(con, e.color, e.path)
        if not e.new_path:
            raise HTTPException(400, "new_path is needed")
        return rp.replace_move(con, e.color, e.path, e.new_path)
    except LookupError as x:
        raise HTTPException(404, str(x))
    except ValueError as x:
        raise HTTPException(400, str(x))


class UndoIn(BaseModel):
    drop: list[int] = Field(default_factory=list)
    rows: list[dict] = Field(default_factory=list)
    drill: list[dict] = Field(default_factory=list)


@router.post("/undo")
def undo(u: UndoIn, con=Depends(db)):
    rp.undo_edit(con, u.model_dump())
    return {"ok": True}


class RenameIn(BaseModel):
    name: str = Field(max_length=120)


@router.patch("/line/{rep_id}")
def rename(rep_id: int, r: RenameIn, con=Depends(db)):
    """Name a line (an empty name goes back to the opening's name)."""
    row = con.execute("SELECT color, path FROM repertoire WHERE id=?", (rep_id,)).fetchone()
    if not row:
        raise HTTPException(404, "no such line")
    name = r.name.strip()
    if not name:
        from analysis import openings
        name = (openings.opening_name(con, row["path"].split()) or {}).get("name")
    con.execute("UPDATE repertoire SET name=? WHERE id=?", (name, rep_id))
    con.commit()
    return {"name": name}


@router.get("/chapters")
def chapters(color: str = Query(pattern="^(white|black)$"), con=Depends(db)):
    """My lines by chapter, in book order, with how well I know each (see analysis.rep_chapters)."""
    return {"chapters": rep_chapters.chapters(con, color)}


class MoveIn(BaseModel):
    ids: list[int] = Field(min_length=1, max_length=500)
    chapter: str = Field(min_length=1, max_length=120)


@router.post("/chapters/move")
def move_lines(m: MoveIn, con=Depends(db)):
    """Put lines in another chapter (a new name makes a new chapter)."""
    try:
        return rep_chapters.move_lines(con, m.ids, m.chapter)
    except LookupError as x:
        raise HTTPException(404, str(x))
    except ValueError as x:
        raise HTTPException(400, str(x))


class ChapterRenameIn(BaseModel):
    color: str = Field(pattern="^(white|black)$")
    old: str = Field(max_length=120)
    new: str = Field(min_length=1, max_length=120)


@router.post("/chapters/rename")
def rename_chapter(r: ChapterRenameIn, con=Depends(db)):
    try:
        return rep_chapters.rename(con, r.color, r.old, r.new)
    except LookupError as x:
        raise HTTPException(404, str(x))
    except ValueError as x:
        raise HTTPException(400, str(x))


class RegroupIn(BaseModel):
    color: str = Field(pattern="^(white|black)$")


@router.post("/chapters/regroup")
def regroup(r: RegroupIn, con=Depends(db)):
    """Group every line of a colour into chapters afresh."""
    return rep_chapters.regroup(con, r.color)


@router.get("/drill/next")
def drill_next(color: str = Query(pattern="^(white|black)$"), after: int | None = None, any: bool = False,
               extra: bool = False, con=Depends(db)):
    """The next line to drill. `due` is this colour's part of today's share (rp.LINES_PER_DAY a day); `waiting` is
    what's due but held over for a later day, which `extra` drills anyway."""
    return {"line": rp.drill_next(con, color, after, any_line=any, extra=extra), **rp.drill_counts(con, color)}


class DrillIn(BaseModel):
    ok: bool
    practice: bool = False


@router.post("/drill/{rep_id}")
def drill_done(rep_id: int, d: DrillIn, con=Depends(db)):
    if not con.execute("SELECT 1 FROM repertoire WHERE id=?", (rep_id,)).fetchone():
        raise HTTPException(404, "no such line")
    return rp.drill_result(con, rep_id, d.ok, d.practice)
