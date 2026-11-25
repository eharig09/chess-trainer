"""History track: units, famous games (played with the master-game guess-the-move player), my written answers."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from analysis import history as hi
from server.deps import db

router = APIRouter(prefix="/api/history")
_seeded = False


def ensure_seeded(con) -> None:
    global _seeded
    if not _seeded:
        hi.seed(con)
        _seeded = True


@router.get("")
def overview(con=Depends(db)):
    ensure_seeded(con)
    return hi.overview(con)


class NoteIn(BaseModel):
    text: str = Field(max_length=4000)


@router.put("/{unit}/note")
def save_note(unit: str, n: NoteIn, con=Depends(db)):
    if unit not in hi.UNIT_BY_KEY:
        raise HTTPException(404, "unknown unit")
    con.execute("""INSERT INTO history_notes (unit, text, updated_at) VALUES (?, ?, datetime('now'))
                   ON CONFLICT(unit) DO UPDATE SET text=excluded.text, updated_at=excluded.updated_at""", (unit, n.text.strip()))
    con.commit()
    return {"ok": True}
