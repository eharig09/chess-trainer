"""Teaching toolkit: lessons (build, edit, present, log), the library of positions, and the mini-games."""
from __future__ import annotations

import json
import random

import chess
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field

from analysis import endgame_drills
from analysis import teaching as tg
from server.deps import db

router = APIRouter(prefix="/api/teach")


@router.get("")
def overview(con=Depends(db)):
    lessons = [dict(r) for r in con.execute(
        """SELECT l.id, l.title, l.concept, l.format, l.n_items, l.created_at, l.updated_at,
                  (SELECT MAX(ts) FROM teaching_log t WHERE t.lesson_id = l.id AND t.kind='practiced') last_practiced,
                  (SELECT COUNT(*) FROM teaching_log t WHERE t.lesson_id = l.id AND t.kind='practiced') times
           FROM lessons l ORDER BY l.updated_at DESC""")]
    plays = {r[0]: r[1] for r in con.execute(
        "SELECT json_extract(detail,'$.game'), COUNT(*) FROM teaching_log WHERE kind='minigame' GROUP BY 1")}
    return {
        "lessons": lessons,
        "formats": tg.FORMATS,
        "concepts": {k: {"title": v["title"], "idea": v["idea"], "game": v["game"]} for k, v in tg.CONCEPTS.items()},
        "minigames": {k: {**v, "plays": plays.get(k, 0)} for k, v in tg.MINIGAMES.items()},
        "questions": tg.COACHING_QUESTIONS,
    }


@router.get("/library")
def library(kind: str = Query(pattern="^(puzzle|journal|endgame)$"), concept: str | None = None,
            limit: int = Query(24, le=60), con=Depends(db)):
    return tg.library(con, kind, concept, limit, seed=random.randint(0, 10**9))


# ---------------------------------------------------------------- lessons
class NewLesson(BaseModel):
    format: str = Field(pattern="^(ten|full)$")
    concept: str | None = None
    title: str | None = Field(default=None, max_length=200)


def _save(con, lid: int | None, body: dict) -> int:
    n = tg.count_items(body)
    if lid is None:
        cur = con.execute("INSERT INTO lessons (title, concept, format, body, n_items) VALUES (?,?,?,?,?)",
                          (body["title"], body.get("concept"), body["format"], json.dumps(body), n))
        lid = cur.lastrowid
    else:
        con.execute("""UPDATE lessons SET title=?, concept=?, format=?, body=?, n_items=?, updated_at=datetime('now')
                       WHERE id=?""", (body["title"], body.get("concept"), body["format"], json.dumps(body), n, lid))
    con.commit()
    return lid


@router.post("/lessons")
def new_lesson(n: NewLesson, con=Depends(db)):
    if n.concept and n.concept not in tg.CONCEPTS:
        raise HTTPException(400, "unknown concept")
    body = tg.build(con, n.concept, n.format, seed=random.randint(0, 10**9)) if n.concept else tg.blank(n.format)
    if n.title:
        body["title"] = n.title
    return {"id": _save(con, None, body)}


def _get(con, lid: int) -> dict:
    r = con.execute("SELECT * FROM lessons WHERE id=?", (lid,)).fetchone()
    if not r:
        raise HTTPException(404, "no such lesson")
    return {"id": r["id"], "created_at": r["created_at"], "updated_at": r["updated_at"], **json.loads(r["body"])}


@router.get("/lessons/{lid}")
def get_lesson(lid: int, con=Depends(db)):
    d = _get(con, lid)
    d["log"] = [dict(x) | {"detail": json.loads(x["detail"] or "{}")} for x in con.execute(
        "SELECT kind, detail, ts FROM teaching_log WHERE lesson_id=? ORDER BY ts DESC LIMIT 20", (lid,))]
    return d


class LessonBody(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    concept: str | None = None
    format: str = Field(pattern="^(ten|full)$")
    audience: str = Field(default="", max_length=500)
    sections: list[dict] = Field(max_length=12)


@router.put("/lessons/{lid}")
def put_lesson(lid: int, b: LessonBody, con=Depends(db)):
    _get(con, lid)
    body = b.model_dump()
    if len(json.dumps(body)) > 400_000:
        raise HTTPException(413, "lesson too large")
    for s in body["sections"]:
        for it in s.get("items", []):
            if it.get("type") == "position":
                try:
                    chess.Board(it["fen"])
                except (ValueError, KeyError):
                    raise HTTPException(400, "bad position in lesson")
    _save(con, lid, body)
    return {"ok": True}


@router.delete("/lessons/{lid}")
def delete_lesson(lid: int, con=Depends(db)):
    con.execute("DELETE FROM lessons WHERE id=?", (lid,))
    con.execute("DELETE FROM teaching_log WHERE lesson_id=?", (lid,))
    con.commit()
    return {"ok": True}


@router.post("/lessons/{lid}/copy")
def copy_lesson(lid: int, con=Depends(db)):
    d = _get(con, lid)
    body = {k: d[k] for k in ("title", "concept", "format", "audience", "sections")}
    body["title"] = f"{body['title']} (copy)"
    return {"id": _save(con, None, body)}


class Practiced(BaseModel):
    success: str = Field(default="", max_length=500)
    takeaway: str = Field(default="", max_length=500)
    student: str = Field(default="", max_length=120)
    minutes: int | None = None


@router.post("/lessons/{lid}/practiced")
def practiced(lid: int, p: Practiced, con=Depends(db)):
    _get(con, lid)
    con.execute("INSERT INTO teaching_log (lesson_id, kind, detail) VALUES (?, 'practiced', ?)", (lid, json.dumps(p.model_dump())))
    con.commit()
    return {"ok": True}


# ---------------------------------------------------------------- mini-games
@router.post("/minigame/{key}")
def minigame(key: str, con=Depends(db)):
    g = tg.MINIGAMES.get(key)
    if not g:
        raise HTTPException(404, "unknown mini-game")
    out: dict | None
    if g["how"] == "endgame":
        sid = endgame_drills.variant(con, g["family"], seed=random.randint(0, 10**9))
        if not sid:
            raise HTTPException(503, "Couldn't build a tablebase-checked position right now; try again.")
        out = {"study_id": sid}
    elif g["how"] == "checks":
        out = tg.checks_position(con, seed=random.randint(0, 10**9))
    elif g["how"] == "undefended":
        out = tg.undefended_position(con, seed=random.randint(0, 10**9))
    elif key == "opening":
        starts = tg.opening_starts(con)
        out = {"starts": starts, "start": random.choice(starts)} if starts else None
    else:
        out = {"start": {"name": "Without queens", "fen": tg.NO_QUEENS, "moves": ""}}
    if not out:
        raise HTTPException(503, "No suitable position found; try again.")
    con.execute("INSERT INTO teaching_log (lesson_id, kind, detail) VALUES (NULL, 'minigame', ?)", (json.dumps({"game": key}),))
    con.commit()
    return {"game": key, "how": g["how"], **out}


class EngineIn(BaseModel):
    fen: str
    level: int = Field(default=2, ge=1, le=5)


@router.post("/engine-move")
def engine_move(e: EngineIn):
    try:
        board = chess.Board(e.fen)
    except ValueError:
        raise HTTPException(400, "bad position")
    if not board.is_valid():
        raise HTTPException(400, "illegal position")
    mv = tg.engine_move(e.fen, e.level)
    if mv is None:
        return {"uci": None}
    return {"uci": mv.uci(), "san": board.san(mv)}
