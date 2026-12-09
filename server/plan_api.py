"""Study-plan hub: today's task, weekly targets with progress from my games, review sheet, measures, Lichess sync."""
from __future__ import annotations

from datetime import date, timedelta

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from analysis import engine, plan
from analysis.common import GAME_ORDER_DESC, SERIOUS_SQL
from analysis.sync import sync as lichess_sync
from server.cache import cached
from server.deps import db

router = APIRouter(prefix="/api")


def _start(s: dict) -> date:
    return date.fromisoformat(s["start_date"])


@router.get("/plan")
def plan_overview(con=Depends(db)):
    s = plan.ensure_initialized(con)
    today = date.today()
    info = plan.week_info(_start(s), today)
    last_sync = con.execute("SELECT ts, added, error FROM sync_log ORDER BY id DESC LIMIT 1").fetchone()
    day_n = info["day"]
    first7 = plan.FIRST_SEVEN_DAYS[day_n - 1] if 1 <= day_n <= 7 else None
    return {
        "settings": s,
        "today": {"date": today.isoformat(), **info, "weekday": plan.WEEKDAY[today.weekday()],
                  "first7": first7, "first7_index": day_n if first7 else None},
        "phases": plan.PHASES,
        "weekday_plan": plan.WEEKDAY,
        "first_seven_days": plan.FIRST_SEVEN_DAYS,
        "thinking_routine": plan.THINKING_ROUTINE,
        "analysis_questions": plan.ANALYSIS_QUESTIONS,
        "slow_puzzle": plan.SLOW_PUZZLE,
        "error_types": plan.ERROR_TYPES,
        "review_fields": plan.REVIEW_FIELDS,
        "history_units": plan.HISTORY_UNITS,
        "target_labels": plan.TARGET_LABELS,
        "phase_targets": {str(p["n"]): {"default": plan.default_targets(p), "current": plan.phase_targets(p, s.get("target_overrides"))}
                          for p in plan.PHASES},
        "ratings": {"baseline": s.get("baseline", {}), "current": plan.current_ratings(con),
                    "puzzle_start": s.get("puzzle_rating_start")},
        "checks": {k: v["done"] for k, v in plan.checks(con, "").items()},
        "last_sync": dict(last_sync) if last_sync else None,
        "engine_running": engine.job_running(),
    }


@router.get("/plan/puzzle-rating")
def puzzle_rating(force: bool = False, con=Depends(db)):
    """My Lichess puzzle rating right now (Lichess is asked at most once a minute unless `force`)."""
    from analysis import explorer, lichess_puzzles
    s = plan.get_settings(con)
    r = lichess_puzzles.puzzle_rating(con, explorer.token(), force=force)
    if s.get("puzzle_rating_start") is None and r.get("rating") and not r.get("error"):
        plan.set_setting(con, "puzzle_rating_start", r["rating"])        # a new install: its first reading is the start
        s["puzzle_rating_start"] = r["rating"]
    return {**r, "start": s.get("puzzle_rating_start")}


@router.get("/plan/week/{week}")
def plan_week(week: int, con=Depends(db)):
    if not 1 <= week <= plan.WEEKS:
        raise HTTPException(404, "week out of range")
    s = plan.ensure_initialized(con)
    return plan.week_progress(con, _start(s), week)


@router.get("/plan/tracker")
def plan_tracker(con=Depends(db)):
    s = plan.ensure_initialized(con)
    current = plan.week_info(_start(s), date.today())["week"]
    rows = []
    for w in range(1, plan.WEEKS + 1):
        ph = plan.phase_of(w)
        default_theme = ph.get("themes", {}).get(w, (ph["title"],))[0]
        if w > current:
            rows.append({"week": w, "future": True, "theme": default_theme,
                         **dict(zip(("start", "end"), plan.week_range(_start(s), w)))})
            continue
        p = plan.week_progress(con, _start(s), w)
        rows.append({"week": w, "start": p["start"], "end": p["end"], "counts": p["counts"], "targets": p["targets"],
                     "theme": p["review"].get("opening_topic") or default_theme,
                     "completed": bool(plan.checks(con, f"week-{w}-done").get(f"week-{w}-done", {}).get("done"))})
    return rows


@router.get("/plan/measures")
def plan_measures(con=Depends(db)):
    s = plan.ensure_initialized(con)
    return cached(con, "plan.measures", s["start_date"], lambda: _measures(con, s["start_date"]))


def _measures(con, start: str) -> dict:
    before_ids = [r[0] for r in con.execute(
        f"SELECT id FROM games WHERE date < ? ORDER BY {GAME_ORDER_DESC} LIMIT 50", (start,))]
    baseline = plan.measures(con, f"g.id IN ({','.join('?' * len(before_ids))})", before_ids) if before_ids else {"games": 0}
    return {
        "baseline": {"label": "Last 50 games before the plan", **baseline},
        "since_all": {"label": "All games since the plan started", **plan.measures(con, "g.date >= ?", [start])},
        "since_serious": {"label": "Serious games since the plan started",
                          **plan.measures(con, f"g.date >= ? AND {SERIOUS_SQL}", [start])},
    }


class CheckIn(BaseModel):
    key: str = Field(min_length=1, max_length=80, pattern=r"^[a-zA-Z0-9_\-]+$")
    done: bool
    note: str | None = None


@router.post("/plan/check")
def plan_check(c: CheckIn, con=Depends(db)):
    con.execute("INSERT INTO plan_checks (key, done, note) VALUES (?,?,?) ON CONFLICT(key) DO UPDATE SET "
                "done=excluded.done, note=COALESCE(excluded.note, plan_checks.note), updated_at=datetime('now')",
                (c.key, int(c.done), c.note))
    con.commit()
    return {"ok": True}


class WeeklyIn(BaseModel):
    week: int = Field(ge=1, le=plan.WEEKS)
    field: str = Field(max_length=40)
    value: str = Field(max_length=4000)


@router.post("/plan/weekly")
def plan_weekly(w: WeeklyIn, con=Depends(db)):
    if w.field not in {f for f, _, _ in plan.REVIEW_FIELDS}:
        raise HTTPException(400, "unknown field")
    con.execute("INSERT INTO plan_weekly (week, field, value) VALUES (?,?,?) ON CONFLICT(week, field) DO UPDATE SET "
                "value=excluded.value, updated_at=datetime('now')", (w.week, w.field, w.value))
    con.commit()
    return {"ok": True}


@router.get("/plan/week/{week}/suggest")
def plan_week_suggest(week: int, con=Depends(db)):
    """Suggested answers for the weekly review sheet, the week's targets, and a focus for next week."""
    from analysis import weekly
    if not 1 <= week <= plan.WEEKS:
        raise HTTPException(404, "no such week")
    return weekly.suggestions(con, week)


class SettingIn(BaseModel):
    key: str = Field(pattern="^(repertoire|target_rapid|puzzle_rating_start|start_date|target_overrides|opening_puzzles)$")
    value: object


def _clean_setting(con, key: str, value):
    """Check a plan setting and return the value to store (422 if it doesn't make sense)."""
    bad = lambda msg: HTTPException(422, msg)
    if key == "start_date":
        try:
            d = date.fromisoformat(str(value))
        except ValueError:
            raise bad("start_date must be a date (YYYY-MM-DD)")
        if not date(2015, 1, 1) <= d <= date.today() + timedelta(days=366):
            raise bad("start_date is out of range")
        return d.isoformat()
    if key == "target_rapid":
        if not (isinstance(value, list) and len(value) == 2 and all(isinstance(x, int) for x in value)):
            raise bad("target_rapid must be two whole numbers")
        lo, hi = value
        if not 400 <= lo < hi <= 3200:
            raise bad("target_rapid must be a low and a higher rating between 400 and 3200")
        return [lo, hi]
    if key == "puzzle_rating_start":
        if not isinstance(value, int) or not 400 <= value <= 3500:
            raise bad("puzzle_rating_start must be a rating between 400 and 3500")
        return value
    if key == "repertoire":
        if not isinstance(value, dict) or not set(value) <= {"white", "black_vs_e4", "black_vs_d4"}:
            raise bad("repertoire takes white, black_vs_e4 and black_vs_d4")
        out = dict(plan.get_settings(con)["repertoire"])
        for k, v in value.items():
            if v is not None and (not isinstance(v, str) or len(v) > 80):
                raise bad(f"{k} must be a short name")
            out[k] = (v or "").strip() or None
        return out
    if key == "target_overrides":
        if not isinstance(value, dict):
            raise bad("target_overrides must map phases to targets")
        out = {}
        for ph, targets in value.items():
            if ph not in {str(p["n"]) for p in plan.PHASES} or not isinstance(targets, dict):
                raise bad(f"unknown phase {ph}")
            clean = {}
            for k, v in targets.items():
                if k not in plan.TARGET_LABELS or not isinstance(v, int) or isinstance(v, bool) or not 0 <= v <= 14:
                    raise bad(f"{k} must be a whole number from 0 to 14")
                clean[k] = v
            if clean:
                out[ph] = clean
        return out
    if key == "opening_puzzles":
        from analysis import opening_puzzles
        try:
            return opening_puzzles.clean(value)
        except ValueError as e:
            raise bad(str(e))
    raise bad("unknown setting")


@router.post("/plan/settings")
def plan_setting(si: SettingIn, con=Depends(db)):
    value = _clean_setting(con, si.key, si.value)
    plan.set_setting(con, si.key, value)
    if si.key == "start_date":   # the baseline is the rating just before the plan began
        plan.set_setting(con, "baseline", plan.current_ratings(con, before=value))
    return {"ok": True, "value": value}


@router.post("/sync")
def sync_now(full: bool = False, con=Depends(db)):
    """Import new games from Lichess. `full=true` sweeps my whole history for any game that's missing."""
    return lichess_sync(con, full=full)


@router.get("/plan/queue")
def plan_queue(con=Depends(db)):
    """Everything waiting for me today, across the app (for the 'Due today' card)."""
    today = date.today().isoformat()
    one = lambda sql, *a: con.execute(sql, a).fetchone()[0] or 0
    from analysis import repertoire as rp
    rep_counts = {c: rp.drill_counts(con, c) for c in ("white", "black")}     # today's share; the rest waits
    rep_due = {c: v["due"] for c, v in rep_counts.items()}
    since = (date.today() - timedelta(days=14)).isoformat()
    unreviewed = [dict(r) for r in con.execute(
        f"""SELECT g.id, g.date, g.opponent, g.my_color, g.result FROM games g LEFT JOIN game_reviews r ON r.game_id = g.id
            WHERE {SERIOUS_SQL} AND g.date >= ? AND (r.status IS NULL OR r.status != 'done') ORDER BY g.date DESC""", (since,))]
    # practice sets (endgame drill topics, puzzle-library themes) whose mastery review is due
    from analysis import practice
    from analysis.puzzle_library import ENDGAME_SETS
    practice.ensure(con)
    due_sets = practice.due_keys(con)
    eg_lib = {f"lib:{k}" for k, _ in ENDGAME_SETS}
    eg_due = [k for k in due_sets if k.startswith("eg:") or k in eg_lib]
    tac_due = [k for k in due_sets if k.startswith("lib:") and k not in eg_lib]
    from server.endgames_api import due_studies
    return {
        "tactics": one("SELECT COUNT(*) FROM puzzle_review WHERE due <= ?", today),
        "library": len(tac_due),
        "endgames": len(due_studies(con, today)) + len(eg_due),
        "practice_due": due_sets,
        "journal": one("SELECT COUNT(*) FROM journal WHERE due IS NOT NULL AND due <= ?", today),
        "repertoire": rep_due,
        "repertoire_waiting": sum(v["waiting"] for v in rep_counts.values()),
        "unreviewed": unreviewed,
        "history": _history_due(con, today),
    }


def _practice_items(con, due_studies: list[str], due_sets: list[str]) -> tuple[list[dict], list[dict], dict | None]:
    """What's due for the endgame step (path topics, endgame puzzle sets, study tests) and the puzzle-theme step,
    each with a link; plus the next topic on the endgame path."""
    from analysis import endgame_drills as drills, practice
    from analysis import puzzle_library as lib
    from server.endgames_api import get_study
    eg_sets = dict(lib.ENDGAME_SETS)
    endgame, themes = [], []
    for k in due_sets:
        kind, sid = k.split(":", 1)
        if kind == "eg" and sid in drills.TOPIC:
            endgame.append({"title": drills.TOPIC[sid]["title"], "href": f"#/endgames/drill/{sid}", "kind": "path"})
        elif kind == "lib" and sid in eg_sets:
            endgame.append({"title": eg_sets[sid], "href": f"#/endgames/puzzles/{sid}", "kind": "puzzles"})
        elif kind == "lib" and sid in lib.SETS:
            themes.append({"title": lib.SETS[sid], "href": f"#/tactics/library/{sid}", "kind": "puzzles"})
    for sid in due_studies:
        try:
            title = get_study(con, sid).title
        except Exception:   # a study that no longer exists
            continue
        endgame.append({"title": title, "href": f"#/endgames/study/{sid}?mode=test", "kind": "study"})
    next_topic = None
    done_tut = {r[0] for r in con.execute("SELECT topic FROM practice_tutorial")}
    for t in drills.TOPICS:
        st = practice.status(con, f"eg:{t['id']}")
        if not st["mastered"]:
            learn = t["id"] not in done_tut
            next_topic = {"title": t["title"], "href": f"#/endgames/{'learn' if learn else 'drill'}/{t['id']}",
                          "action": "Learn" if learn else "Practise", "clean": st["clean"], "need": st["need"],
                          "recent": st["recent"], "window": st["window"]}
            break
    return endgame, themes, next_topic


def _history_due(con, today: str) -> int:
    """1 when the every-other-week history session is due."""
    from analysis import history
    days = history.sessions_by_day(con)
    if not days:
        return 1
    from datetime import date as _d
    return int((_d.fromisoformat(today) - _d.fromisoformat(max(days))).days >= history.SESSION_EVERY_DAYS)


@router.get("/today")
def today_session(con=Depends(db)):
    """Today's session: the due work and the day's new material in a sensible order (analysis/schedule.py), with
    what's already been done today (local time). Every step says whether it's review, new or play."""
    from analysis import books, schedule
    from analysis import repertoire as rp
    from analysis.tactics import day_totals
    q = plan_queue(con)
    s = plan.ensure_initialized(con)
    today = date.today()
    t = today.isoformat()
    info = plan.week_info(_start(s), today)
    week = max(1, info["week"])
    ws = date.fromisoformat(info["week_start"])
    targets = plan.phase_targets(plan.phase_of(week), s.get("target_overrides"))
    done = lambda sql, *a: con.execute(sql, a).fetchone()[0] or 0
    local_today = "date(ts, 'localtime') = date('now', 'localtime')"
    slow_today = day_totals(con)    # today's slow sittings added up (Lichess puzzle time included), and the credit
    fresh_puzzles = schedule.new_puzzles(con, t)
    reviewed_today = schedule.reviews_done(con, t)
    review_room = max(0, schedule.REVIEW_PUZZLES_PER_DAY - reviewed_today)
    cards_today = done(f"SELECT COUNT(*) FROM journal_attempts WHERE {local_today}")
    drills_today = done(f"SELECT COUNT(*) FROM repertoire_activity WHERE kind = 'drill' AND {local_today}")
    endgames_today = done(f"SELECT COUNT(*) FROM endgame_attempts WHERE mode = 'test' AND {local_today}") + done(
        f"SELECT COUNT(*) FROM practice_log WHERE set_key LIKE 'eg:%' AND {local_today}")
    themes_today = done(f"SELECT COUNT(*) FROM practice_log WHERE set_key LIKE 'lib:%' AND {local_today}")
    from server.endgames_api import due_studies as _due_studies
    due_studies = _due_studies(con)
    endgame_items, theme_items, next_topic = _practice_items(con, due_studies, q.get("practice_due", []))
    # the training my reviewed games showed I need, named by where it came from
    from analysis import followups
    from server.review_api import conversions_of
    fups = followups.recent(con, conversions_of(con))
    fup_items = [{"title": it["title"], "href": it["href"], "kind": it["kind"], "source": it["source"],
                  "lesson": it.get("lesson")} for f in fups for it in f["items"]]
    fups_today = done(f"""SELECT COUNT(*) FROM (SELECT ts FROM puzzle_attempts a JOIN puzzle_sessions s ON s.id = a.session_id
                          WHERE s.mode = 'game' AND {local_today.replace('ts', 'a.ts')})""") + done(
        f"SELECT COUNT(*) FROM endgame_attempts WHERE (study_id LIKE 'mine-%' OR study_id LIKE 'conv-%') AND {local_today}")
    rep_color = "black" if q["repertoire"]["black"] else "white" if q["repertoire"]["white"] else None
    g = q["unreviewed"][0] if q["unreviewed"] else None
    fresh = bool(g) and g["date"] >= (today - timedelta(days=2)).isoformat()   # played in the last two days
    when = None
    if g:
        days = (today - date.fromisoformat(g["date"])).days
        when = "today" if days <= 0 else "yesterday" if days == 1 else g["date"]
    review_step = {"key": "review", "kind": "review",
                   "title": f"Review your game vs {g['opponent']} ({when})" if g else "Review your serious game",
                   "due": len(q["unreviewed"]), "done": 0, "minutes": 30, "game": g, "fresh": fresh,
                   "why": "Notes before the engine, then one lesson. The heart of the plan: what it finds becomes "
                          "your next training."}
    followup_step = {"key": "followups", "kind": "review", "title": "Train on your reviewed games", "due": len(fup_items),
                     "done": fups_today, "minutes": 3 * len(fup_items), "items": fup_items,
                     "href": fup_items[0]["href"] if fup_items else None,
                     "why": "What your reviews found: the tactics you missed, the line you left, the ending that slipped."}
    from analysis import safety
    sd = safety.today_counts(con)
    scan_step = {"key": "scan", "kind": "new", "title": "Scan: anything loose?",
                 "due": 0 if sd["scan"] >= safety.DAILY_SCAN else 1, "done": sd["scan"], "minutes": 3,
                 "why": "Warm-up: eight positions on a timer. Mark every loose piece, yours and theirs, and which of them "
                        "are already hanging. Loose pieces are where the tactics you miss and hand over start."}
    safety_step = {"key": "safety", "kind": "review", "title": "Is my move safe?",
                   "due": max(0, safety.DAILY_SAFETY - sd["safety"]), "done": sd["safety"], "minutes": 8,
                   "why": "Your own moves: safe, or did it hand them a tactic? Show the punishment. Most of the points "
                          "you lose go this way; misses come back the next day."}
    due_puzzles = min(q["tactics"], review_room)
    from analysis import opening_puzzles
    openings_day = today.weekday() == opening_puzzles.day(con) and bool(
        con.execute("SELECT 1 FROM repertoire LIMIT 1").fetchone())
    new_left = max(0, schedule.NEW_PUZZLES_PER_DAY - fresh_puzzles["total"])
    steps = [
        scan_step,
        *([review_step, followup_step] if fresh else [followup_step]),
        safety_step,
        {"key": "puzzles", "kind": "review", "title": "Tactics review", "due": due_puzzles, "done": reviewed_today,
         "minutes": 2 * min(due_puzzles, 10), "waiting": q["tactics"], "cap": schedule.REVIEW_PUZZLES_PER_DAY,
         "why": "Positions you got wrong before (from your games, the library and Lichess), spaced out so they stick."},
        {"key": "slow", "kind": "new",
         "title": "New puzzles: from your openings" if openings_day else "New puzzles: slow session",
         "due": 0 if (new_left == 0 or slow_today["credit"]) else new_left,
         # book tactics logged by the minute earn the session without a puzzle count
         "done": fresh_puzzles["total"] or slow_today["credit"], "puzzles": fresh_puzzles["total"], "book": slow_today["book"],
         "minutes": 15, "goal": schedule.NEW_PUZZLES_PER_DAY, "lichess": slow_today["lichess"], "credit": slow_today["credit"],
         "focus": "openings" if openings_day else None,
         "why": "Opening day: library puzzles from games played in the openings of your repertoire, some from your "
                "opponents' side, and tactics from your own games in them. No hints; write the line first."
                if openings_day else
                "Positions you haven't seen: new ones from your games and library puzzles aimed at the motifs you "
                "miss. No hints; write the line first. Puzzles from Lichess or a book count too."},
        {"key": "journal", "kind": "review", "title": "Error journal cards", "due": q["journal"], "done": cards_today,
         "minutes": 2 * q["journal"], "why": "Your own mistakes: find the right move this time."},
        {"key": "repertoire", "kind": "review", "title": "Repertoire lines",
         "due": q["repertoire"]["black"] + q["repertoire"]["white"], "done": drills_today,
         "minutes": min(10, q["repertoire"]["black"] + q["repertoire"]["white"]), "color": rep_color,
         "waiting": q["repertoire_waiting"], "cap": rp.LINES_PER_DAY,
         "why": "Play your lines from memory. Lines you slipped on come first."},
    ]
    eg = schedule.endgame_session(con, today, ws)
    if eg:
        items = schedule.endgame_items(con, eg["focus"])
        steps.append({"key": "endgame_session", "kind": "review" if eg["focus"] == "test" else "new",
                      "title": schedule.FOCUS.get(eg["focus"], "Endgame session") + (" (carried over)" if eg["carried"] else ""),
                      "due": 0 if eg["complete"] else eg["need"] - eg["done"], "done": eg["done"], "need": eg["need"],
                      "minutes": 15, "items": items, "href": items[0]["href"] if items else "#/endgames", "focus": eg["focus"],
                      "why": {"learn": "New material: the next topic on the endgame path, then practise it.",
                              "test": "Review: positions from topics you've learned and endings from your games, no hints.",
                              "puzzles": "New positions: endgame puzzles from the library, near your rating.",
                              None: "Extra endgame work today."}[eg["focus"]]})
    op = schedule.opening_session(con, today, ws, week)
    if op:
        gap = op["gap"]
        if gap:
            club = f" (about {gap['club_pct']:.0f}% of club games there)" if gap.get("club_pct") else ""
            why = (f"Your {op['color']} repertoire has no answer to {gap['label']} after {gap['line'] or 'the start'}{club}. "
                   "Add your reply and a note on the plan.")
        else:
            why = f"Look over your {op['color']} repertoire's Gaps tab and add a reply."
        steps.append({"key": "opening", "kind": "new", "title": "Opening study: prepare a gap" + (" (carried over)" if op["carried"] else ""),
                      "due": 0 if op["done"] else 1, "done": int(op["done"]), "minutes": 20, "href": op["href"],
                      "color": op["color"], "gap": gap, "why": why})
    steps += [
        {"key": "endgames", "kind": "review", "title": "Endgame reviews", "due": len(endgame_items), "done": endgames_today,
         "minutes": 4 * len(endgame_items), "study_id": due_studies[0] if due_studies else None,
         "items": endgame_items, "href": endgame_items[0]["href"] if endgame_items else None, "next": None if eg else next_topic,
         "why": "Topics and studies you've mastered come back for a short check at growing intervals."},
        {"key": "themes", "kind": "review", "title": "Puzzle theme reviews", "due": len(theme_items), "done": themes_today,
         "minutes": 3 * len(theme_items), "items": theme_items, "href": theme_items[0]["href"] if theme_items else None,
         "why": "Puzzle themes you've mastered: three puzzles to keep them."},
    ]
    wd = today.weekday()
    if targets.get("calc") and wd in schedule.CALC_DAYS:
        n = done(f"SELECT COUNT(*) FROM drill_sessions WHERE kind = 'calc' AND {local_today.replace('ts', 'started_at')}")
        n += len(books.calc_days(con, t, t))
        steps.append({"key": "calc", "kind": "new", "title": "Calculation session", "due": 0 if n else 1, "done": n,
                      "minutes": 20, "href": "#/think", "why": "Candidates, lines and an evaluation, without moving the pieces."})
    if targets.get("master_game") and wd == schedule.MASTER_DAY:
        n = done(f"SELECT COUNT(*) FROM master_attempts WHERE finished = 1 AND {local_today}") + books.games(con, t, t)
        steps.append({"key": "master", "kind": "new", "title": "Annotated master game", "due": 0 if n else 1, "done": n,
                      "minutes": 25, "href": "#/themes", "why": "This week's positional theme, in a master game."})
    if targets.get("serious_games") and wd in schedule.GAME_DAYS:
        n_week = done(f"SELECT COUNT(*) FROM games g WHERE g.date BETWEEN ? AND ? AND {SERIOUS_SQL}",
                      info["week_start"], info["week_end"])
        n_today = done(f"SELECT COUNT(*) FROM games g WHERE g.date = ? AND {SERIOUS_SQL}", t)
        if n_today or n_week < targets["serious_games"]:
            steps.append({"key": "game", "kind": "play", "title": "Play a serious game", "due": 0 if n_today else 1,
                          "done": n_today, "minutes": 50, "href": "#/warmup", "week_games": n_week,
                          "target": targets["serious_games"],
                          "why": "Rapid or slower, with the thinking routine. Sync afterwards and it comes up for review."})
    if not fresh:
        steps.append(review_step)
    # work from a book: always there to log, and asked for only when Settings sets a number of book sessions a week
    book_today = books.minutes_by_day(con, t, t).get(t, 0)
    book_week = len(books.session_days(con, info["week_start"], t))
    book_due = book_week < targets.get("book", 0) and book_today < books.SESSION_MINUTES
    steps.append({"key": "book", "kind": "new", "title": "Book work", "due": int(book_due), "done": book_today,
                  "minutes": 20, "week_sessions": book_week, "target": targets.get("book"),
                  "why": "Studying from a chess book? Log it here: it counts for today, your streak and the week's targets."})
    from analysis import weekly
    sug = weekly.suggestions(con, week)
    if sug and sug["review_day"]:
        filled = con.execute("SELECT value FROM plan_weekly WHERE week=? AND field='next_focus'", (sug["week"],)).fetchone()
        steps.append({"key": "weekly", "kind": "plan", "title": "Weekly review", "due": 0 if filled and filled[0].strip() else 1,
                      "done": 1 if filled and filled[0].strip() else 0, "minutes": 10, "week": sug["week"],
                      "why": "Sunday: fill in the plan's review sheet (most answers are suggested) and pick next week's focus."})
    pending = [x for x in steps if x["due"]]
    return {"steps": steps, "total_due": len(pending), "minutes": sum(x["minutes"] for x in pending),
            "mix": {k: sum(1 for x in pending if x["kind"] == k) for k in ("review", "new", "play")},
            "week": {"n": week, "start": info["week_start"], "end": info["week_end"],
                     "days": schedule.rhythm(con, ws, today, targets)}}


@router.get("/activity")
def activity(days: int = 112, con=Depends(db)):
    """What was trained on each local day (last `days` days), plus the current and best streak of study days."""
    from analysis import activity as act
    return act.summary(con, max(7, min(days, 400)))
