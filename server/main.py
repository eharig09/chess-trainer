"""FastAPI app: serves analysis results and records training progress.

Dev:  .venv/Scripts/python -m uvicorn server.main:app --reload --port 8000
"""
from __future__ import annotations

from contextlib import asynccontextmanager, closing

from fastapi import Depends, FastAPI, HTTPException
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from analysis import explorer, profile
from analysis.common import APP_NAME, BUNDLE, GAME_ORDER, ROOT
from analysis.engine import close_live_engine, status as engine_status
from server.cache import cached
from server.deps import db
from server.filters import GameFilter, game_filter
from server.endgames_api import router as endgames_router
from server.openings_api import router as openings_router
from server.plan_api import router as plan_router
from server.review_api import router as review_router
from server.tactics_api import router as tactics_router
from server.lines_api import router as lines_router
from server.drills_api import router as drills_router
from server.themes_api import router as themes_router
from server.repertoire_api import router as repertoire_router
from server.teaching_api import router as teaching_router
from server.history_api import router as history_router
from server.practice_api import router as practice_router
from server.studies_api import router as studies_router
from server.safety_api import router as safety_router
from server.books_api import router as books_router
from analysis.teaching import close_play_engine

@asynccontextmanager
async def lifespan(_app: FastAPI):
    from server.cache import warm
    from analysis.backup import start_daily
    warm()
    start_daily()        # today's backup of data/trainer.db if missing, then hourly checks
    from analysis.rep_prep import start_worker
    start_worker()       # engine-checks new repertoire lines, fetches club stats for my positions
    import threading
    from analysis import kpk
    threading.Thread(target=kpk.warm, name="kpk", daemon=True).start()   # solves K+P v K for the endgame drills
    from analysis import motifs
    from analysis.common import connect
    with closing(connect()) as con:
        motifs.retag_stored(con)   # puzzles tagged by an older motif tagger get today's tags
        from analysis import repertoire
        repertoire.drop_covered(con)   # short lines a longer one has replaced
    from analysis import engine
    engine.resume_job()  # the engine pass the desktop app stopped when it last closed carries on
    yield
    close_play_engine()
    close_live_engine()   # otherwise the Stockfish subprocess keeps the worker alive and --reload hangs


app = FastAPI(title=APP_NAME, lifespan=lifespan)
app.include_router(repertoire_router)
app.include_router(openings_router)
app.include_router(endgames_router)
app.include_router(plan_router)
app.include_router(review_router)
app.include_router(tactics_router)
app.include_router(lines_router)
app.include_router(drills_router)
app.include_router(themes_router)
app.include_router(teaching_router)
app.include_router(history_router)
app.include_router(practice_router)
app.include_router(studies_router)
app.include_router(safety_router)
app.include_router(books_router)


# ---------------------------------------------------------------- meta / filters
@app.get("/api/meta")
def meta(con=Depends(db)):
    """Everything the UI needs to build filter controls, plus engine progress. Polled every 15 s, so cached
    until games or evals change."""
    return cached(con, "meta", None, lambda: _meta(con))


def _meta(con) -> dict:
    dr = con.execute("SELECT MIN(date), MAX(date), COUNT(*) FROM games").fetchone()
    speeds = con.execute("SELECT speed, COUNT(*) n FROM games GROUP BY speed ORDER BY n DESC").fetchall()
    tcs = con.execute(
        "SELECT time_control, speed, COUNT(*) n FROM games GROUP BY time_control ORDER BY n DESC"
    ).fetchall()
    years = con.execute("SELECT substr(date,1,4) y, COUNT(*) n FROM games GROUP BY y ORDER BY y").fetchall()
    return {
        "games": dr[2],
        "date_min": dr[0],
        "date_max": dr[1],
        "years": [dict(r) for r in years],
        "speeds": [dict(r) for r in speeds],
        "time_controls": [dict(r) for r in tcs],
        "engine": engine_status(con),
        "explorer": explorer.token() is not None,
        "username": profile.username(con),
    }


# ---------------------------------------------------------------- the player (analysis/profile.py)
@app.get("/api/profile")
def get_profile(con=Depends(db)):
    """Whose games these are, and where the Lichess token comes from (environment, app, .env or none)."""
    return profile.status(con)


class TokenIn(BaseModel):
    token: str = Field(min_length=1, max_length=200)


@app.post("/api/profile/token")
def connect_token(t: TokenIn, con=Depends(db)):
    """Check a Lichess token with Lichess and keep it, with its account."""
    try:
        r = profile.connect_token(con, t.token)
    except ValueError as e:
        raise HTTPException(400, str(e))
    from server.cache import clear
    clear()
    return {**r, **profile.status(con)}


@app.delete("/api/profile/token")
def forget_token(con=Depends(db)):
    profile.forget_token()
    return profile.status(con)


@app.get("/api/backup")
def backup_status():
    from analysis import backup
    return backup.status()


@app.post("/api/backup")
def backup_now():
    from analysis import backup
    path = backup.backup()
    return {"ok": True, "file": path.name, **backup.status()}


@app.get("/api/timeuse")
def time_use(f: GameFilter = Depends(game_filter), con=Depends(db)):
    from analysis import timeuse
    where, params = f.where()
    return cached(con, "timeuse", vars(f), lambda: timeuse.report(con, where, params))


@app.get("/api/style")
def play_style(f: GameFilter = Depends(game_filter), con=Depends(db)):
    """How I play compared with my opponents in the same games (analysis/style.py)."""
    from analysis import style
    where, params = f.where()
    return cached(con, "style", vars(f), lambda: style.report(con, where, params))


@app.get("/api/games/ratings")
def game_ratings(speed: str = "rapid", con=Depends(db)):
    """My rating after each game of a speed, oldest first (for the rating-over-time chart). For "puzzle": my
    Lichess puzzle rating at the end of each day I played puzzles."""
    if speed == "puzzle":
        from analysis import explorer, lichess_puzzles
        lichess_puzzles.puzzle_rating(con, explorer.token())       # brings today's point up to date (cached a minute)
        hist = lichess_puzzles.rating_history(con)
        return [{"id": h["day"], "date": h["day"], "rating": h["rating"],
                 "diff": h["rating"] - hist[i - 1]["rating"] if i else None, "result": "", "opponent": ""}
                for i, h in enumerate(hist)]
    return [dict(r) for r in con.execute(
        f"""SELECT id, date, my_elo + COALESCE(my_rating_diff, 0) AS rating, my_rating_diff AS diff, result, opponent
           FROM games WHERE speed = ? AND my_elo IS NOT NULL ORDER BY {GAME_ORDER}""", (speed,))]


@app.get("/api/games/summary")
def games_summary(f: GameFilter = Depends(game_filter), con=Depends(db)):
    where, params = f.where()
    rows = con.execute(
        f"SELECT my_color, result, COUNT(*) n FROM games g WHERE {where} GROUP BY my_color, result", params
    ).fetchall()
    out = {c: {"win": 0, "draw": 0, "loss": 0} for c in ("white", "black")}
    for r in rows:
        if r["result"] in out[r["my_color"]]:
            out[r["my_color"]][r["result"]] = r["n"]
    return out


# ---------------------------------------------------------------- square trainer
class SquareAttempt(BaseModel):
    session_id: str
    mode: str = Field(pattern="^(find|name|color)$")
    orientation: str = Field(pattern="^(white|black)$")
    target: str = Field(pattern="^[a-h][1-8]$")
    answer: str | None = None
    correct: bool
    ms: int = Field(ge=0, le=600_000)


@app.post("/api/squares/attempts")
def add_square_attempts(attempts: list[SquareAttempt], con=Depends(db)):
    con.executemany(
        "INSERT INTO square_attempts (session_id, mode, orientation, target, answer, correct, ms) "
        "VALUES (?,?,?,?,?,?,?)",
        [(a.session_id, a.mode, a.orientation, a.target, a.answer, int(a.correct), a.ms) for a in attempts],
    )
    con.commit()
    return {"saved": len(attempts)}


@app.get("/api/squares/stats")
def square_stats(mode: str | None = None, orientation: str | None = None, days: int | None = None,
                 con=Depends(db)):
    """Per-square accuracy and speed, plus recent session history."""
    cond, params = ["1=1"], []
    if mode:
        cond.append("mode = ?"); params.append(mode)
    if orientation:
        cond.append("orientation = ?"); params.append(orientation)
    if days:
        cond.append("ts >= datetime('now', ?)"); params.append(f"-{days} days")
    where = " AND ".join(cond)
    squares = con.execute(
        f"""SELECT target, COUNT(*) attempts, SUM(correct) correct,
                   CAST(AVG(CASE WHEN correct THEN ms END) AS INTEGER) avg_ms
            FROM square_attempts WHERE {where} GROUP BY target""", params
    ).fetchall()
    sessions = con.execute(
        f"""SELECT session_id, mode, orientation, MIN(ts) started, COUNT(*) attempts, SUM(correct) correct,
                   CAST(AVG(CASE WHEN correct THEN ms END) AS INTEGER) avg_ms
            FROM square_attempts WHERE {where}
            GROUP BY session_id ORDER BY started DESC LIMIT 30""", params
    ).fetchall()
    return {"squares": {r["target"]: dict(r) for r in squares}, "sessions": [dict(r) for r in sessions]}


# ---------------------------------------------------------------- page crashes
class ClientError(BaseModel):
    message: str = Field(max_length=2000)
    stack: str | None = Field(default=None, max_length=8000)
    component: str | None = Field(default=None, max_length=8000)
    url: str = Field(max_length=500)


CLIENT_ERROR_LOG = ROOT / "logs" / "client-errors.log"


@app.post("/api/client-error")
def client_error(e: ClientError):
    """A page that crashed in the browser (the error boundary in App.tsx): appended to logs/client-errors.log, which
    outlives server restarts, so a crash can be looked at later."""
    from datetime import datetime
    CLIENT_ERROR_LOG.parent.mkdir(exist_ok=True)
    with CLIENT_ERROR_LOG.open("a", encoding="utf-8") as f:
        f.write(f"=== {datetime.now().isoformat(timespec='seconds')} {e.url}\n{e.message}\n{e.stack or ''}\n"
                f"{('components:' + e.component) if e.component else ''}\n")
    return {"ok": True}


# ---------------------------------------------------------------- production build of the web app
_dist = BUNDLE / "web" / "dist"
if _dist.exists():
    app.mount("/", StaticFiles(directory=_dist, html=True), name="web")
