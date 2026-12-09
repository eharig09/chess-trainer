"""Sunday review: the plan's weekly review sheet filled in from what I actually did, plus a suggested focus.

The sheet's count fields already fill in (analysis/plan.week_progress). This adds suggestions for the written
fields, each with where it came from, so the review takes two minutes instead of ten:
  endgame topic      studies, quizzes and winning-position drills attempted this week
  opening/positional themes practised, repertoire drills and notes
  annotated game     master and history games finished (guess-the-move)
                     (books I logged for any of these are named too)
  teaching           lessons built or taught
  most common error  the most frequent error-journal category (this week, else the last four weeks)
  focus next week    targets missed this week, the common error, rushed critical moments and time losses
"""
from __future__ import annotations

from collections import Counter
from datetime import date, timedelta

from analysis import books, plan
from analysis.endgame_books import STUDIES
from analysis.endgame_drills import FAMILIES
from analysis.themes import THEMES

LOCAL = "date({col}, 'localtime') BETWEEN ? AND ?"

ERROR_FOCUS = {
    "Hanging pieces": "Blunder check before every move: is anything of mine undefended or attacked? (Teaching → Capture the undefended pieces)",
    "Missed opponent threats": "First question every move: what did the opponent's last move change? (Think & calculate → thinking routine)",
    "Calculation errors": "Two calculation worksheets: write the line down before moving (Think & calculate)",
    "Poor trades": "Before trading, ask which pieces stay and who benefits (Positional themes → Exchanges)",
    "King safety": "Count attackers and defenders near both kings before every capture or pawn move",
    "Endgames": "Two endgame sessions, including a winning-position drill (Endgames, Train → Winning positions)",
    "Opening misunderstandings": "Repertoire drill plus one note on the line where your game left your preparation",
    "Time trouble": "Use the clock evenly: aim for about half your time left at move 20 (Stats → Time use)",
}


def _studies_this_week(con, a: str, b: str) -> list[str]:
    names = []
    for (sid,) in con.execute(f"SELECT DISTINCT study_id FROM endgame_attempts WHERE {LOCAL.format(col='ts')}", (a, b)):
        if sid in STUDIES:
            names.append(STUDIES[sid].title)
        elif sid.startswith("conv-"):
            names.append("winning positions")
        elif sid.startswith("mine-"):
            names.append("endings from my games")
        elif sid.startswith("gen-"):
            r = con.execute("SELECT family FROM endgame_generated WHERE id=?", (sid,)).fetchone()
            names.append(FAMILIES.get(r["family"], {}).get("title", "generated positions") if r else "generated positions")
    for (fam,) in con.execute(f"SELECT DISTINCT family FROM endgame_quiz_attempts WHERE {LOCAL.format(col='ts')}", (a, b)):
        names.append(f"{FAMILIES.get(fam, {}).get('title', fam)} quiz")
    return list(dict.fromkeys(names))


def suggestions(con, week: int) -> dict:
    s = plan.ensure_initialized(con)
    start = date.fromisoformat(s["start_date"])
    a, b = plan.week_range(start, week)
    prog = plan.week_progress(con, start, week)
    out: dict[str, dict] = {}

    eg = books.topics(con, ("endgame",), a, b) + _studies_this_week(con, a, b)
    if eg:
        out["endgame_topic"] = {"value": "; ".join(eg[:4]), "why": "endgame work you did this week"}

    parts = []
    themes = Counter(r[0] for r in con.execute(
        f"""SELECT e.theme FROM theme_attempts t JOIN theme_examples e ON e.id = t.example_id
            WHERE {LOCAL.format(col='t.ts')}""", (a, b)))
    for t, n in themes.most_common(2):
        parts.append(f"{THEMES.get(t, {}).get('title', t)} ({n} position{'s' if n != 1 else ''})")
    drills = con.execute(f"SELECT COUNT(*) FROM repertoire_activity WHERE kind='drill' AND {LOCAL.format(col='ts')}", (a, b)).fetchone()[0]
    notes = con.execute(f"SELECT COUNT(*) FROM repertoire_notes WHERE {LOCAL.format(col='created_at')}", (a, b)).fetchone()[0]
    if drills:
        parts.append(f"repertoire drill ({drills} lines)")
    if notes:
        parts.append(f"{notes} repertoire note{'s' if notes != 1 else ''}")
    parts += books.topics(con, ("opening", "strategy"), a, b)
    if parts:
        out["opening_topic"] = {"value": "; ".join(parts), "why": "themes, repertoire work and books this week"}

    games = [f"{r['white']} – {r['black']}{', ' + str(r['year']) if r['year'] else ''}" for r in con.execute(
        f"""SELECT DISTINCT g.white, g.black, g.year FROM master_attempts m JOIN master_games g ON g.id = m.game_id
            WHERE m.finished = 1 AND {LOCAL.format(col='m.ts')}""", (a, b))]
    games = books.topics(con, ("games",), a, b) + games
    if games:
        out["annotated_game"] = {"value": "; ".join(games[:3]), "why": "master and history games you finished this week"}

    lessons = [r[0] for r in con.execute(
        f"""SELECT DISTINCT l.title FROM lessons l LEFT JOIN teaching_log t ON t.lesson_id = l.id AND t.kind = 'practiced'
            WHERE {LOCAL.format(col='l.created_at')} OR {LOCAL.format(col='t.ts')}""", (a, b, a, b))]
    if lessons:
        out["teaching"] = {"value": "; ".join(lessons[:3]), "why": "lessons you built or taught this week"}

    cats = Counter({k: v for k, v in (prog.get("journal_week") or {}).items() if k})
    why = "the most frequent type in your error journal this week"
    if not cats:
        month = (date.fromisoformat(b) - timedelta(days=27)).isoformat()
        cats = Counter(dict(con.execute(
            f"SELECT category, COUNT(*) FROM journal WHERE category IS NOT NULL AND {LOCAL.format(col='created_at')} GROUP BY category",
            (month, b)).fetchall()))
        why = "the most frequent type in your error journal over the last four weeks"
    common = cats.most_common(1)[0][0] if cats else None
    if common:
        out["common_error"] = {"value": common, "why": why}

    out["next_focus"] = _focus(con, prog, common, a, b)
    targets = [{"field": k, "label": plan.TARGET_LABELS.get(k, k), "count": prog["counts"].get(k, 0), "target": t,
                "met": (prog["counts"].get(k, 0) <= t) if k == "blitz_max" else prog["counts"].get(k, 0) >= t}
               for k, t in prog["targets"].items()]
    return {"week": week, "from": a, "to": b, "suggestions": out, "targets": targets,
            "review_day": date.today().weekday() == 6 or date.today().isoformat() == b}


def _focus(con, prog: dict, common: str | None, a: str, b: str) -> dict:
    c, t = prog["counts"], prog["targets"]
    ideas, reasons = [], []
    if c.get("serious_games", 0) < t.get("serious_games", 3):
        ideas.append(f"Play {t['serious_games']} serious games (rapid or slower)")
        reasons.append(f"{c.get('serious_games', 0)} of {t['serious_games']} serious games this week")
    if c.get("serious_games", 0) and c.get("analyzed", 0) < c.get("serious_games", 0):
        ideas.append("Review every serious game before turning on the engine")
        reasons.append(f"{c.get('analyzed', 0)} of {c['serious_games']} serious games analysed")
    if common and common in ERROR_FOCUS:
        ideas.append(ERROR_FOCUS[common])
        reasons.append(f"most common error: {common.lower()}")
    if c.get("tactics", 0) < t.get("tactics", 0):
        ideas.append(f"{t['tactics']} slow tactics sessions (15 minutes or 10 puzzles each)")
        reasons.append(f"{c.get('tactics', 0)} of {t['tactics']} tactics sessions")
    if prog.get("lost_on_time"):
        ideas.append(ERROR_FOCUS["Time trouble"])
        reasons.append(f"{prog['lost_on_time']} game{'s' if prog['lost_on_time'] != 1 else ''} lost on time")
    if not ideas:
        ideas.append("Keep the routine: three serious games, analysis before the engine, and slow tactics")
        reasons.append("all of this week's targets met")
    return {"value": ". ".join(ideas[:2]) + ".", "why": "; ".join(reasons[:2])}
