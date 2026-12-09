"""Book work logged by hand (analysis/books.py)."""
from __future__ import annotations

from datetime import date

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from analysis import books, plan
from server.deps import db

router = APIRouter(prefix="/api/books")


@router.get("")
def overview(con=Depends(db)):
    s = plan.ensure_initialized(con)
    info = plan.week_info(date.fromisoformat(s["start_date"]), date.today())
    targets = plan.phase_targets(plan.phase_of(max(1, info["week"])), s.get("target_overrides"))
    return books.overview(con, info["week_start"], targets)


class EntryIn(BaseModel):
    book: str
    kind: str
    minutes: int
    amount: int | None = None
    note: str | None = None
    day: str | None = None


@router.post("")
def add(e: EntryIn, con=Depends(db)):
    try:
        return books.add(con, e.model_dump())
    except ValueError as err:
        raise HTTPException(422, str(err))


@router.put("/{entry_id}")
def update(entry_id: int, e: EntryIn, con=Depends(db)):
    try:
        row = books.update(con, entry_id, e.model_dump())
    except ValueError as err:
        raise HTTPException(422, str(err))
    if row is None:
        raise HTTPException(404, "no such entry")
    return row


@router.delete("/{entry_id}")
def remove(entry_id: int, con=Depends(db)):
    if not books.remove(con, entry_id):
        raise HTTPException(404, "no such entry")
    return {"ok": True}
