"""The week's rhythm: every day mixes review with new material, and the plan's other work has its own days.

Every day
  tactics   review: positions due again (my games' positions, and library or Lichess puzzles I missed), at most
            REVIEW_PUZZLES_PER_DAY so the new work always gets its turn;
            new: NEW_PUZZLES_PER_DAY puzzles I haven't tried (a slow session: new positions from my games and
            library puzzles aimed at the motifs I miss). Puzzles played on Lichess or worked from a book
            (analysis/books.py) that day count toward it.
            On the opening puzzle day (a setting, Tuesday at first) the new puzzles come from my openings instead
            (analysis/opening_puzzles.py):
            library puzzles Lichess tagged with an opening of my repertoire, and tactics from my games in them.
  also due  error-journal cards, repertoire lines, mastered endgame topics and puzzle themes (spaced reviews).

On set days (weekday numbers, Monday = 0)
  endgames  ENDGAME_DAYS: Monday learn (the next topic on the endgame path), Wednesday test (topics already
            learned and endings from my games, without hints), Saturday endgame puzzles (library sets). A session
            missed earlier in the plan week carries over to the next day.
  openings  Saturday: prepare a reply to the biggest gap in my repertoire (alternating colours by plan week).
            Carries over to the rest of the plan week.
  games     GAME_DAYS: a serious game (rapid or slower) while the week's target isn't met.
  calc      CALC_DAYS, when the phase has a calculation target; master game on MASTER_DAY when it has one.

Each step says whether it is review, new material, or play. Plan weeks are calendar weeks, Monday to Sunday;
week 1 starts on the plan's start date, so it can be short (see plan.week_info).
"""
from __future__ import annotations

from datetime import date, timedelta

from analysis import books

ENDGAME_DAYS = {0: "learn", 2: "test", 5: "puzzles"}
GAME_DAYS = (1, 4, 6)
OPENING_DAY = 5
CALC_DAYS = (0, 3)
MASTER_DAY = 3
NEW_PUZZLES_PER_DAY = 10
REVIEW_PUZZLES_PER_DAY = 15
ENDGAME_SESSION_ITEMS = 3      # positions, quiz answers or puzzles that make an endgame session (a tutorial is one)
WEEKDAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
FOCUS = {"learn": "Endgame: learn a new topic", "test": "Endgame: test earlier topics", "puzzles": "Endgame puzzles"}
ENDGAME_LIB = ("pawnEndgame", "rookEndgame", "bishopEndgame", "knightEndgame", "queenEndgame", "queenRookEndgame")

LOCAL = "date({col}, 'localtime')"


def _tables(con) -> set[str]:
    return {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}


# ---------------------------------------------------------------------------------------- what was done when
def endgame_items_by_day(con, a: str, b: str) -> dict[str, int]:
    """Endgame work per local day in [a, b]: studies and path positions, judging answers, endgame puzzles; a
    finished tutorial counts as a whole session. Endgame work logged from a book counts too."""
    t = _tables(con)
    sets = ",".join(f"'lib:{k}'" for k in ENDGAME_LIB)
    parts = []
    if "endgame_attempts" in t:
        parts.append("SELECT date(ts, 'localtime') d, 1 n FROM endgame_attempts")
    if "endgame_quiz_attempts" in t:
        parts.append("SELECT date(ts, 'localtime') d, 1 n FROM endgame_quiz_attempts")
    if "practice_log" in t:
        parts.append(f"SELECT date(ts, 'localtime') d, 1 n FROM practice_log WHERE set_key LIKE 'eg:%' OR set_key IN ({sets})")
    if "practice_tutorial" in t:
        parts.append(f"SELECT date(completed_at, 'localtime') d, {ENDGAME_SESSION_ITEMS} n FROM practice_tutorial")
    out = books.endgame_items(con, a, b)
    if parts:
        for d, n in con.execute(
                f"SELECT d, SUM(n) FROM ({' UNION ALL '.join(parts)}) WHERE d BETWEEN ? AND ? GROUP BY d", (a, b)):
            out[d] = out.get(d, 0) + n
    return out


def endgame_days(con, a: str, b: str) -> set[str]:
    """Local days in [a, b] with an endgame session: any endgame work counts for the plan's weekly target."""
    return set(endgame_items_by_day(con, a, b))


def opening_days(con, a: str, b: str) -> set[str]:
    """Local days in [a, b] with opening study: a line added, a note written, an opening study quiz, or an opening book."""
    t = _tables(con)
    q = []
    if "repertoire" in t:
        q.append("SELECT date(created_at, 'localtime') d FROM repertoire")
    if "repertoire_notes" in t:
        q.append("SELECT date(created_at, 'localtime') d FROM repertoire_notes")
    if "repertoire_activity" in t:
        q.append("SELECT date(ts, 'localtime') d FROM repertoire_activity WHERE kind = 'study'")
    out = books.opening_days(con, a, b)
    if q:
        out |= {r[0] for r in con.execute(f"SELECT DISTINCT d FROM ({' UNION ALL '.join(q)}) WHERE d BETWEEN ? AND ?", (a, b))}
    return out


def new_puzzles(con, day: str) -> dict:
    """New puzzles on a local day: first tries here (outside the review sessions) plus puzzles played on Lichess
    and puzzles logged from a book."""
    from analysis import lichess_puzzles
    here = con.execute(
        """SELECT COUNT(*) FROM (SELECT a.puzzle_id, MIN(a.ts) t FROM puzzle_attempts a GROUP BY a.puzzle_id) f
           JOIN puzzle_attempts a ON a.puzzle_id = f.puzzle_id AND a.ts = f.t
           LEFT JOIN puzzle_sessions s ON s.id = a.session_id
           WHERE date(f.t, 'localtime') = ? AND COALESCE(s.mode, '') != 'due'""", (day,)).fetchone()[0]
    li = lichess_puzzles.day_totals(con, day)
    return {"here": here, "lichess": li["puzzles"], "lichess_seconds": li["seconds"], "book": (bk := books.tactics_on(con, day)["puzzles"]),
            "total": here + li["puzzles"] + bk}


def reviews_done(con, day: str) -> int:
    return con.execute(
        """SELECT COUNT(*) FROM puzzle_attempts a JOIN puzzle_sessions s ON s.id = a.session_id
           WHERE s.mode = 'due' AND date(a.ts, 'localtime') = ?""", (day,)).fetchone()[0]


# ---------------------------------------------------------------------------------------- the endgame session
def _days(a: date, b: date):
    d = a
    while d <= b:
        yield d
        d += timedelta(days=1)


def endgame_session(con, today: date, week_start: date) -> dict | None:
    """Today's endgame session, if one is due: on its own day, or carried over from a missed day earlier in the plan
    week. Returns the focus, today's items so far, and whether it's done."""
    a = week_start.isoformat()
    items = endgame_items_by_day(con, a, today.isoformat())
    done_today = items.get(today.isoformat(), 0)
    before = [d for d in _days(week_start, today - timedelta(days=1)) if d.weekday() in ENDGAME_DAYS]
    held_before = len([d for d in items if d < today.isoformat()])
    behind = max(0, len(before) - held_before)
    if today.weekday() in ENDGAME_DAYS:
        focus, carried = ENDGAME_DAYS[today.weekday()], False
    elif behind:
        focus, carried = ENDGAME_DAYS[before[-1].weekday()], True
    elif done_today:
        focus, carried = None, False
    else:
        return None
    return {"focus": focus, "carried": carried, "done": done_today, "need": ENDGAME_SESSION_ITEMS,
            "complete": done_today >= ENDGAME_SESSION_ITEMS}


def endgame_items(con, focus: str | None, phase: dict | None = None) -> list[dict]:
    """What to do in an endgame session of this focus, as links (the first is where the step opens)."""
    from analysis import endgame_drills as drills
    from analysis import practice
    from analysis import puzzle_library as lib
    practice.ensure(con)
    tut = {r[0] for r in con.execute("SELECT topic FROM practice_tutorial")}
    last = {k: ts for k, ts in con.execute("SELECT set_key, MAX(ts) FROM practice_log GROUP BY set_key")}
    out: list[dict] = []
    if focus in ("learn", None):
        for t in drills.TOPICS:
            st = practice.status(con, f"eg:{t['id']}")
            if st["mastered"]:
                continue
            learn = t["id"] not in tut
            out.append({"title": f"{'Learn' if learn else 'Practise'}: {t['title']}", "kind": "new",
                        "href": f"#/endgames/{'learn' if learn else 'drill'}/{t['id']}"})
            if len(out) == (1 if learn else 2):
                break
        if not out:
            out.append({"title": "A classic position you haven't tried", "href": "#/endgames", "kind": "new"})
    if focus == "test":
        learned = [t for t in drills.TOPICS if t["id"] in tut or f"eg:{t['id']}" in last]
        learned.sort(key=lambda t: last.get(f"eg:{t['id']}", ""))
        for t in learned[:2]:
            out.append({"title": f"Test: {t['title']}", "href": f"#/endgames/drill/{t['id']}", "kind": "review"})
        from server.endgames_api import get_study, reviewed
        for (sid,) in con.execute("SELECT study_id FROM endgame_review ORDER BY due"):
            if not reviewed(sid):
                continue
            try:
                title = get_study(con, sid).title
            except Exception:   # a study that no longer exists
                continue
            out.append({"title": f"Test: {title}", "href": f"#/endgames/study/{sid}?mode=test", "kind": "review"})
            break
        if not out:
            first = drills.TOPICS[0]
            out.append({"title": f"Learn: {first['title']}", "href": f"#/endgames/learn/{first['id']}", "kind": "new"})
    if focus == "puzzles":
        sets = sorted(lib.ENDGAME_SETS, key=lambda kv: (practice.status(con, f"lib:{kv[0]}")["mastered"],
                                                       last.get(f"lib:{kv[0]}", "")))
        k, title = sets[0]
        out.append({"title": title, "href": f"#/endgames/puzzles/{k}", "kind": "new"})
        out.append({"title": "Mixed endgame puzzles", "href": "#/endgames/puzzles/mix", "kind": "new"})
    return out


# ---------------------------------------------------------------------------------------- opening study
def opening_session(con, today: date, week_start: date, week: int) -> dict | None:
    """Saturday's opening study, carried over to the rest of the plan week until it's done."""
    a, t = week_start.isoformat(), today.isoformat()
    sunday = week_start + timedelta(days=6 - week_start.weekday())
    study_day = next((d for d in _days(week_start, sunday) if d.weekday() == OPENING_DAY), None)
    if not study_day or today < study_day:
        return None
    done_days = opening_days(con, study_day.isoformat(), t)
    if done_days - {t}:
        return None                 # done earlier this week
    color = "black" if week % 2 else "white"
    from analysis import rep_prep
    try:
        g = rep_prep.gaps(con, color, club=rep_prep.club_cached(con), limit=1)["gaps"]
    except Exception:    # no repertoire for that colour yet, say
        g = []
    gap = g[0] if g else None
    href = f"#/openings/repertoire?color={color}" + (f"&path={','.join([*gap['path'], gap['uci']])}" if gap else "")
    return {"color": color, "gap": gap, "href": href, "done": t in done_days, "carried": today != study_day}


# ---------------------------------------------------------------------------------------- the week at a glance
def rhythm(con, week_start: date, today: date, targets: dict) -> list[dict]:
    """The days of this plan week, Monday to Sunday (week 1 starts on the plan's start date): what each one holds,
    and for days gone by, whether it happened."""
    sunday = week_start + timedelta(days=6 - week_start.weekday())
    a, b = week_start.isoformat(), sunday.isoformat()
    eg = endgame_days(con, a, b)
    op = opening_days(con, a, b)
    from analysis.common import SERIOUS_SQL
    games = {r[0] for r in con.execute(f"SELECT DISTINCT g.date FROM games g WHERE g.date BETWEEN ? AND ? AND {SERIOUS_SQL}", (a, b))}
    from analysis import opening_puzzles
    op_day = opening_puzzles.day(con)
    out = []
    for d in _days(week_start, sunday):
        ds, wd = d.isoformat(), d.weekday()
        blocks = [{"key": "tactics", "label": "Tactics: review + new from your openings" if wd == op_day
                   else "Tactics: review + new", "kind": "mix", "done": None}]
        if wd in ENDGAME_DAYS:
            blocks.append({"key": "endgame", "label": FOCUS[ENDGAME_DAYS[wd]], "kind": "review" if ENDGAME_DAYS[wd] == "test" else "new",
                           "done": ds in eg if d <= today else None})
        if wd == OPENING_DAY:
            blocks.append({"key": "opening", "label": "Opening: prepare a gap", "kind": "new", "done": ds in op if d <= today else None})
        if wd in GAME_DAYS and targets.get("serious_games"):
            blocks.append({"key": "game", "label": "Serious game", "kind": "play", "done": ds in games if d <= today else None})
        if wd in CALC_DAYS and targets.get("calc"):
            blocks.append({"key": "calc", "label": "Calculation", "kind": "new", "done": None})
        if wd == MASTER_DAY and targets.get("master_game"):
            blocks.append({"key": "master", "label": "Master game", "kind": "new", "done": None})
        if wd == 6:
            blocks.append({"key": "weekly", "label": "Weekly review", "kind": "plan", "done": None})
        out.append({"date": ds, "weekday": WEEKDAYS[wd], "today": d == today, "past": d < today, "blocks": blocks})
    return out
