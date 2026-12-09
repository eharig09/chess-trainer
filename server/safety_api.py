"""Blunder check ("Is my move safe?") and the hanging-piece scan, on positions from my games (analysis/safety.py)."""
from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field

from analysis import safety
from server.deps import db

router = APIRouter(prefix="/api/safety")


def shown(skip: list[str] = Query(default=[])) -> set[tuple[str, int]]:
    """The positions already shown this session, as "game:ply"."""
    keys = (s.rpartition(":") for s in skip)
    return {(gid, int(ply)) for gid, _, ply in keys if gid and ply.isdecimal()}


@router.get("/summary")
def summary(con=Depends(db)):
    return {**safety.summary(con), "daily": {"safety": safety.DAILY_SAFETY, "scan": safety.DAILY_SCAN}}


@router.get("/position")
def position(skip=Depends(shown), con=Depends(db)):
    p = safety.safety_position(con, skip)
    if not p:
        raise HTTPException(404, "No positions yet: sync and analyse some games first.")
    return p


class SafetyIn(BaseModel):
    game_id: str
    ply: int
    said_unsafe: bool
    reply_uci: str | None = Field(default=None, pattern="^[a-h][1-8][a-h][1-8][qrbn]?$")
    seconds: float | None = None


@router.post("/answer")
def answer(a: SafetyIn, con=Depends(db)):
    try:
        return safety.safety_answer(con, a.game_id, a.ply, a.said_unsafe, a.reply_uci, a.seconds)
    except ValueError as e:
        raise HTTPException(400, str(e))


@router.get("/scan/position")
def scan_position(skip=Depends(shown), con=Depends(db)):
    p = safety.scan_position(con, skip)
    if not p:
        raise HTTPException(404, "No positions yet: sync some games first.")
    return p


class ScanIn(BaseModel):
    game_id: str
    ply: int
    picked: dict[str, Literal["loose", "hanging"]] = Field(default_factory=dict)   # square -> mark
    seconds: float | None = None


@router.post("/scan/answer")
def scan_answer(a: ScanIn, con=Depends(db)):
    try:
        return safety.scan_answer(con, a.game_id, a.ply, a.picked, a.seconds)
    except ValueError as e:
        raise HTTPException(400, str(e))
