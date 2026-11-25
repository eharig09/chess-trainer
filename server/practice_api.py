"""Practice sets with mastery: the endgame drill path (judge, then play it out) and the puzzle library by theme."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from analysis import endgame_drills as drills
from analysis import endgame_tutorials as tutorials
from analysis import plan, practice
from analysis import puzzle_library as lib
from server.deps import db

router = APIRouter(prefix="/api/practice")
_ready = False


def _ensure(con) -> None:
    global _ready
    if not _ready:
        practice.ensure(con)
        lib.ensure(con)
        _ready = True


def _start_rating(con) -> int:
    return int(plan.get_settings(con).get("puzzle_rating_start") or 1500)


# ---------------------------------------------------------------- endgame drills
@router.get("/endgames")
def endgame_topics(con=Depends(db)):
    _ensure(con)
    done = {r[0] for r in con.execute("SELECT topic FROM practice_tutorial")}
    tut = tutorials.load()
    topics = [{**t, "status": practice.status(con, f"eg:{t['id']}"), "tutorial_done": t["id"] in done,
               "tutorial_steps": len(tut.get(t["id"], []))} for t in drills.TOPICS]
    counts = lib.counts(con)
    puzzles = [{"id": k, "title": title, "count": counts.get(k, 0), "status": practice.status(con, f"lib:{k}")}
               for k, title in lib.ENDGAME_SETS]
    return {"topics": topics, "puzzles": puzzles, "rating": lib.rating(con, _start_rating(con)),
            "rule": {"window": practice.WINDOW, "need": practice.NEED}}


@router.get("/endgames/{topic}/tutorial")
def endgame_tutorial(topic: str, con=Depends(db)):
    _ensure(con)
    if topic not in drills.TOPIC:
        raise HTTPException(404, "unknown topic")
    steps = tutorials.load().get(topic, [])
    done = con.execute("SELECT completed_at FROM practice_tutorial WHERE topic=?", (topic,)).fetchone()
    return {"topic": topic, "title": drills.TOPIC[topic]["title"], "about": drills.TOPIC[topic]["about"], "steps": steps,
            "done": bool(done), "status": practice.status(con, f"eg:{topic}")}


@router.post("/endgames/{topic}/tutorial/done")
def endgame_tutorial_done(topic: str, con=Depends(db)):
    _ensure(con)
    if topic not in drills.TOPIC:
        raise HTTPException(404, "unknown topic")
    con.execute("INSERT OR IGNORE INTO practice_tutorial (topic) VALUES (?)", (topic,))
    con.commit()
    return {"ok": True}


@router.get("/endgames/{topic}/next")
def endgame_next(topic: str, con=Depends(db)):
    _ensure(con)
    if topic not in drills.TOPIC:
        raise HTTPException(404, "unknown topic")
    item = drills.drill_item(con, topic)
    if not item:
        raise HTTPException(503, "Couldn't set up a checked position (the tablebase may be busy); try again.")
    return {**item, "status": practice.status(con, f"eg:{topic}")}


class DrillResult(BaseModel):
    item_id: str | None = Field(default=None, max_length=80)
    judged: bool | None = None
    played: bool | None = None
    seconds: float | None = Field(default=None, ge=0, le=7200)


@router.post("/endgames/{topic}/result")
def endgame_result(topic: str, r: DrillResult, con=Depends(db)):
    _ensure(con)
    if topic not in drills.TOPIC:
        raise HTTPException(404, "unknown topic")
    if r.judged is None and r.played is None:
        raise HTTPException(422, "nothing to record")
    clean = r.judged is not False and r.played is not False
    return practice.record(con, f"eg:{topic}", r.item_id, clean, r.judged, r.played, r.seconds)


# ---------------------------------------------------------------- puzzle library
@router.get("/library")
def library_sets(group: str = "tactics", con=Depends(db)):
    _ensure(con)
    sets = lib.ENDGAME_SETS if group == "endgame" else lib.TACTIC_SETS
    counts = lib.counts(con)
    return {"sets": [{"id": k, "title": t, "count": counts.get(k, 0), "status": practice.status(con, f"lib:{k}")}
                     for k, t in sets],
            "rating": lib.rating(con, _start_rating(con)), "total": sum(counts.values()),
            "rule": {"window": practice.WINDOW, "need": practice.NEED}}


@router.get("/library/mix/next")
def library_mix_next(themes: str = "", group: str = "tactics", con=Depends(db)):
    """A random puzzle from a mix of themes (comma-separated ids), or from every theme of the group when empty.
    The theme stays hidden until it's solved; the result counts toward that theme's mastery."""
    _ensure(con)
    pool = [t for t in themes.split(",") if t] or [k for k, _ in (lib.ENDGAME_SETS if group == "endgame" else lib.TACTIC_SETS)]
    bad = [t for t in pool if t not in lib.SETS]
    if bad:
        raise HTTPException(404, f"unknown set {bad[0]}")
    me = lib.rating(con, _start_rating(con))
    got = lib.next_mixed(con, pool, me["rating"])
    if not got:
        raise HTTPException(404, "No puzzles for these themes yet: import the library first.")
    theme, p = got
    return {"id": p["id"], "fen": p["fen"], "moves": p["moves"].split(), "rating": p["rating"], "themes": p["themes"].split(),
            "game_url": p["game_url"], "opening": p["opening"], "set": theme, "set_title": lib.SETS[theme],
            "my_rating": me["rating"], "status": practice.status(con, f"lib:{theme}"), "mix": len(pool)}


@router.get("/library/{theme}/next")
def library_next(theme: str, con=Depends(db)):
    _ensure(con)
    if theme not in lib.SETS:
        raise HTTPException(404, "unknown set")
    me = lib.rating(con, _start_rating(con))
    p = lib.next_puzzle(con, theme, me["rating"])
    if not p:
        raise HTTPException(404, "No puzzles for this set yet: import the library first.")
    return {"id": p["id"], "fen": p["fen"], "moves": p["moves"].split(), "rating": p["rating"], "themes": p["themes"].split(),
            "game_url": p["game_url"], "opening": p["opening"], "set": theme, "set_title": lib.SETS[theme],
            "my_rating": me["rating"], "status": practice.status(con, f"lib:{theme}")}


class LibResult(BaseModel):
    theme: str
    solved: bool
    seconds: float | None = Field(default=None, ge=0, le=7200)


@router.post("/library/{pid}/result")
def library_result(pid: str, r: LibResult, con=Depends(db)):
    _ensure(con)
    if r.theme not in lib.SETS:
        raise HTTPException(404, "unknown set")
    row = con.execute("SELECT rating FROM lib_puzzles WHERE id=?", (pid,)).fetchone()
    if not row:
        raise HTTPException(404, "no such puzzle")
    rt = lib.update_rating(con, row[0], r.solved, _start_rating(con))
    st = practice.record(con, f"lib:{r.theme}", pid, r.solved, played=r.solved, seconds=r.seconds, rating=row[0])
    return {**st, "my_rating": rt["rating"], "rating_change": rt["change"]}
