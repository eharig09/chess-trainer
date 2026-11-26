"""Annotated opening studies: built-in ones for my repertoire, and Lichess studies or PGN I import."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from analysis import explorer
from analysis import opening_studies as studies
from server.deps import db

router = APIRouter(prefix="/api/studies")


class ImportIn(BaseModel):
    url: str | None = None
    pgn: str | None = None
    title: str | None = None


@router.get("")
def list_studies(con=Depends(db)):
    return studies.study_list(con)


@router.get("/at")
def notes_at(fen: str, con=Depends(db)):
    """Study notes for a position (the explorer shows them)."""
    try:
        return studies.notes_at(con, fen)
    except ValueError:
        raise HTTPException(400, "bad FEN")


@router.post("/import")
def import_study(body: ImportIn, con=Depends(db)):
    try:
        if body.url and body.url.strip():
            pgn = studies.fetch_lichess(body.url.strip(), explorer.token())
            return studies.add(con, pgn, body.title, "lichess", body.url.strip())
        if body.pgn and body.pgn.strip():
            return studies.add(con, body.pgn, body.title, "pgn", None)
    except ValueError as e:
        raise HTTPException(400, str(e))
    raise HTTPException(400, "Paste a Lichess study link or a PGN.")


@router.get("/{sid}")
def get_study(sid: str, con=Depends(db)):
    s = studies.get(con, sid)
    if not s:
        raise HTTPException(404, "no such study")
    return s


@router.get("/{sid}/repertoire")
def study_repertoire(sid: str, chapter: int | None = None, con=Depends(db)):
    """The study's lines as repertoire lines (one chapter, or all), each marked if it's in my repertoire."""
    s = studies.repertoire_status(con, sid, chapter)
    if s is None:
        raise HTTPException(404, "no such study or chapter")
    return s


@router.post("/{sid}/repertoire")
def study_to_repertoire(sid: str, chapter: int | None = None, con=Depends(db)):
    """Add the study's lines (one chapter, or all) to my repertoire; lines already there stay as they are."""
    r = studies.add_to_repertoire(con, sid, chapter)
    if r is None:
        raise HTTPException(404, "no such study or chapter")
    return r


class QuizIn(BaseModel):
    chapter: int
    lines: int
    clean: int


@router.post("/{sid}/quiz")
def quiz_done(sid: str, body: QuizIn, con=Depends(db)):
    """A chapter played from memory: logged as repertoire work (the plan's weekly repertoire review counts it)."""
    st = studies.get(con, sid)
    if not st or not 0 <= body.chapter < len(st["chapters"]):
        raise HTTPException(404, "no such study or chapter")
    con.execute("INSERT INTO repertoire_activity (kind, ref) VALUES ('study', ?)",
                (f"{sid}:{body.chapter}:{max(0, body.clean)}/{max(0, body.lines)}",))
    con.commit()
    return {"ok": True}


@router.delete("/{sid}")
def delete_study(sid: str, con=Depends(db)):
    if not studies.remove(con, sid):
        raise HTTPException(404, "only imported studies can be deleted")
    return {"ok": True}
