"""My 16-week Chess Improvement and Tutoring Study Plan, as data, plus progress computed from my games.

Source: Chess_Improvement_and_Tutoring_Study_Plan.pdf (repo root).
Choices made with the plan (2026-11-24): start today, serious = 15+10 or longer (2026-12-05: any rapid game), baseline = most
recent ratings, repertoire = 1...c6 against both 1.e4 (Caro-Kann) and 1.d4 (Slav). White (2026-11-26): the
London System (1.d4, 2.Bf4), which I already play, rather than the plan's suggested 1.e4.
2026-11-29: three endgame sessions a week instead of the PDF's one (learn, test, endgame puzzles: see
analysis/schedule.py, which also sets which day holds what), and every day's tactics mix review with new puzzles.
"""
from __future__ import annotations

import json
from datetime import date, timedelta

import chess

from analysis import books, schedule
from analysis.common import GAME_ORDER_DESC, SERIOUS_SQL, win_pct
from analysis.drills import week_calc_sessions
from analysis.tactics import week_sessions
from analysis.themes import week_master_games
from analysis.repertoire import week_repertoire
from analysis.teaching import week_teaching

WEEKS = 16

# Settings not chosen yet. A new install starts its plan the day it's set up (stored then), takes its rapid goal from
# the baseline rating at the first sync and its puzzle start from Lichess the first time it's read.
DEFAULTS = {
    "target_rapid": [1500, 1600],
    "puzzle_rating_start": None,
    "repertoire": {"white": None, "black_vs_e4": None, "black_vs_d4": None},
}
# The defaults until 2026-12-06, which were my own choices: a database set up before then keeps them as its settings.
LEGACY = {"start_date": "2026-11-24", "target_rapid": [1550, 1650], "puzzle_rating_start": 1931}

PHASES = [
    {"n": 1, "title": "Rebuild good habits", "weeks": [1, 4],
     "targets": {"serious_games": 3, "tactics": 4, "endgame": 3, "blitz_max": 1},
     "bullets": ["Play three serious rapid games each week (any rapid or slower time control).",
                 "Limit blitz to one optional recreational session per week.",
                 "Analyze every serious game before using an engine.",
                 "Four slow tactics sessions of 15–20 minutes.",
                 "One 30-minute basic endgame session (the app holds three shorter ones: learn, test, puzzles)."],
     "endgame_topics": ["King and pawn versus king", "Opposition and key squares", "Basic pawn races",
                        "Queen versus king", "Rook versus king", "Active king and rook principles",
                        "Converting a simple extra pawn"]},
    {"n": 2, "title": "Calculation and positional understanding", "weeks": [5, 8],
     "targets": {"serious_games": 3, "calc": 2, "tactics": 2, "endgame": 3, "master_game": 2},
     "bullets": ["Three serious games with full post-game analysis.",
                 "Two 20–25 minute calculation sessions without moving the pieces.",
                 "Write down candidates, calculated lines, final evaluation and chosen move.",
                 "One positional theme per week using two annotated master games."],
     "themes": {5: ("Piece activity", "Improve the worst piece; active vs. passive rooks; development"),
                6: ("Pawn structure", "Isolated, backward, and passed pawns; pawn breaks; weaknesses"),
                7: ("Exchanges", "Trade when ahead; exchange attackers or defenders; minor-piece quality"),
                8: ("Plans", "Identify weaknesses; choose a side; prophylaxis; convert advantages")}},
    {"n": 3, "title": "Practical opening repertoire", "weeks": [9, 12],
     "targets": {"serious_games": 3, "tactics": 2, "endgame": 3, "repertoire": 1},
     "bullets": ["Choose one main first move as White.",
                 "One main response to 1.e4 and one to 1.d4 (chosen: 1...c6 against both).",
                 "Record piece placement, pawn breaks, recurring tactics, favorable exchanges, sidelines.",
                 "After each game, review only until the position became unfamiliar and add one useful note."]},
    {"n": 4, "title": "Integration and competitive practice", "weeks": [13, 16],
     "targets": {"serious_games": 3, "calc": 2, "tactics": 3, "endgame": 3, "master_game": 1, "repertoire": 1},
     "bullets": ["Three serious rapid games and full analysis each week.",
                 "Two calculation sessions and three or four short tactics sessions.",
                 "One endgame session, one annotated master game, and one repertoire review.",
                 "Play one online rapid event, one over-the-board session, and one game of 30+ minutes per player."]},
]

TARGET_LABELS = {
    "serious_games": "Serious games (rapid or slower)", "analyzed": "Serious games analyzed (before engine)",
    "tactics": "Slow tactics sessions", "calc": "Calculation sessions", "endgame": "Endgame sessions",
    "master_game": "Annotated master games", "repertoire": "Repertoire review", "blitz_max": "Blitz sessions (max)",
    "teaching": "Ten-minute lesson prepared", "book": "Book sessions (15+ minutes)",     # off until set in Settings
}

# Weekly framework by weekday (Mon=0). "link" points to the app section that supports the task. Every day also has
# tactics (review + new puzzles) and whatever reviews are due; analysis/schedule.py turns this into Today's steps.
WEEKDAY = [
    {"day": "Monday", "task": "Tactics and calculation; endgame: learn a new topic", "time": "45–55 min", "link": "#/today"},
    {"day": "Tuesday", "task": "Serious rapid game and initial notes", "time": "45–60 min", "link": None},
    {"day": "Wednesday", "task": "Analyze Tuesday's game; endgame: test earlier topics", "time": "45–60 min", "link": "#/today"},
    {"day": "Thursday", "task": "Tactics and annotated master game", "time": "45 min", "link": "#/today"},
    {"day": "Friday", "task": "Serious rapid game", "time": "45–60 min", "link": None},
    {"day": "Saturday", "task": "Analyze game; opening study (a gap in your repertoire); endgame puzzles", "time": "60–70 min",
     "link": "#/today"},
    {"day": "Sunday", "task": "Serious game, weekly review, or rest", "time": "45–75 min", "link": None},
]

FIRST_SEVEN_DAYS = [
    {"text": "Play one rapid game and analyze it without an engine.", "link": None},
    {"text": "Use the engine to compare with your analysis; begin the error journal.", "link": None},
    {"text": "Solve ten slow puzzles; write the full line for at least three.", "link": "#/tactics/slow"},
    {"text": "Study opposition and king-and-pawn endings.", "link": "#/endgames/learn/kp"},
    {"text": "Play another rapid game.", "link": None},
    {"text": "Analyze the game and replay one annotated Morphy game.", "link": None},
    {"text": "Review both games; identify the main error; prepare a ten-minute lesson on undefended pieces.", "link": "#/teach"},
]

THINKING_ROUTINE = [
    ("Opponent", "What did the last move change?"),
    ("Tactics", "Do either side have checks, captures, or direct threats?"),
    ("Candidates", "What are two or three reasonable moves?"),
    ("Check", "Before moving, is anything hanging or tactically vulnerable?"),
]
ANALYSIS_QUESTIONS = [
    "Where did I first feel confused?", "Which moves did I seriously consider?",
    "What did I expect my opponent to play?", "What is the first move I now distrust?",
    "Was the deciding error tactical, strategic, opening-related, or time-related?",
]
SLOW_PUZZLE = ["Identify all forcing moves.", "Calculate the opponent's strongest defense.",
               "Do not move until the full line is clear.", "After solving, name the tactical motif.",
               "Save missed or instructive positions from your own games."]
ERROR_TYPES = ["Hanging pieces", "Missed opponent threats", "Calculation errors", "Poor trades", "King safety",
               "Endgames", "Opening misunderstandings", "Time trouble"]
REVIEW_FIELDS = [   # weekly review sheet: (field, label, auto?)
    ("serious_games", "Serious games played", True), ("analyzed", "Games fully analyzed", True),
    ("tactics", "Tactics sessions completed", True), ("calc", "Calculation sessions completed", True),
    ("endgame_topic", "Endgame topic studied", False), ("opening_topic", "Opening or positional topic", False),
    ("annotated_game", "Annotated game studied", False), ("teaching", "Teaching lesson practiced", False),
    ("common_error", "Most common error", False), ("next_focus", "Focus for next week", False),
]
HISTORY_UNITS = [
    ("Origins and development", "Chaturanga, Persia, medieval Europe, modern rules"),
    ("Romantic chess", "Anderssen, Morphy, development, open centers, sacrifices"),
    ("Classical chess", "Steinitz, Lasker, Capablanca, defense and small advantages"),
    ("Hypermodernism", "Nimzowitsch, Réti, blockade, prophylaxis, distant control"),
    ("Soviet chess", "Botvinnik, Tal, Petrosian, Spassky, structured training"),
    ("Fischer, Karpov, Kasparov", "Preparation, match strategy, professionalization"),
    ("Modern era", "Engines, neural networks, online chess, modern preparation"),
]


# ---------------------------------------------------------------------------------------- settings
def _stored(con) -> dict:
    return {k: json.loads(v) for k, v in con.execute("SELECT key, value FROM plan_settings")}


def get_settings(con) -> dict:
    s = _stored(con)
    if "start_date" not in s:
        # set up before the defaults were made general (it has a baseline): keep the old defaults; else day one is today
        fill = LEGACY if "baseline" in s else {"start_date": date.today().isoformat()}
        for k, v in fill.items():
            if k not in s:
                set_setting(con, k, v)
                s[k] = v
    return {**DEFAULTS, **s}


def default_targets(phase: dict) -> dict:
    """The plan's weekly targets for a phase (every week also has its games analyzed and a short lesson)."""
    t = dict(phase["targets"])
    t.setdefault("analyzed", t.get("serious_games", 3))
    t.setdefault("teaching", 1)
    return t


def phase_targets(phase: dict, overrides: dict | None) -> dict:
    """Targets after my own adjustments (Settings): a number replaces the plan's, 0 turns a target off."""
    t = default_targets(phase)
    for k, v in ((overrides or {}).get(str(phase["n"])) or {}).items():
        if k in TARGET_LABELS and isinstance(v, int):
            if v <= 0:
                t.pop(k, None)
            else:
                t[k] = v
    return t


def set_setting(con, key: str, value) -> None:
    con.execute("INSERT INTO plan_settings (key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                (key, json.dumps(value)))
    con.commit()


def current_ratings(con, before: str | None = None) -> dict:
    """Latest rating per speed (rating before the last game + its rating change)."""
    out = {}
    for speed in ("rapid", "blitz", "classical", "bullet"):
        sql = "SELECT date, my_elo, my_rating_diff FROM games WHERE speed=? AND rated=1 AND my_elo IS NOT NULL"
        params: list = [speed]
        if before:
            sql += " AND date <= ?"
            params.append(before)
        r = con.execute(sql + f" ORDER BY {GAME_ORDER_DESC} LIMIT 1", params).fetchone()
        if r:
            out[speed] = {"rating": r["my_elo"] + (r["my_rating_diff"] or 0), "date": r["date"]}
    return out


def ensure_initialized(con) -> dict:
    """Once there are games: freeze the baseline ratings (the latest before the start) and, unless one was chosen, set
    the rapid goal from the baseline (300–400 above it, like my plan's)."""
    s = get_settings(con)
    if "baseline" not in s and con.execute("SELECT 1 FROM games LIMIT 1").fetchone():
        base = current_ratings(con, before=s["start_date"]) or current_ratings(con)
        set_setting(con, "baseline", base)
        rapid = (base.get("rapid") or {}).get("rating")
        if rapid and "target_rapid" not in _stored(con):
            lo = int(round((rapid + 300) / 50.0) * 50)
            set_setting(con, "target_rapid", [lo, lo + 100])
        s = get_settings(con)
    return s


# ---------------------------------------------------------------------------------------- calendar
# Plan weeks are calendar weeks, Monday to Sunday: Sunday's weekly review closes a week and Monday opens the next.
# Week 1 runs from the start date to the first Sunday (a short week when the plan starts mid-week).
def _anchor(start: date) -> date:
    return start - timedelta(days=start.weekday())     # the Monday of the start date's week


def plan_end(start: date) -> date:
    return _anchor(start) + timedelta(days=WEEKS * 7 - 1)


def week_of(start: date, day: date) -> int:
    """The plan week containing `day`, clamped to 1..WEEKS."""
    return max(1, min(WEEKS, (day - _anchor(start)).days // 7 + 1))


def week_info(start: date, today: date) -> dict:
    days = (today - start).days
    week = week_of(start, today) if days >= 0 else 0
    a, b = week_range(start, week or 1)
    phase = next((p for p in PHASES if p["weeks"][0] <= week <= p["weeks"][1]), PHASES[0])
    return {"week": week, "day": days + 1, "week_start": a, "week_end": b,
            "phase": phase["n"], "finished": today > plan_end(start), "not_started": days < 0}


def week_range(start: date, week: int) -> tuple[str, str]:
    monday = _anchor(start) + timedelta(days=(week - 1) * 7)
    return max(monday, start).isoformat(), (monday + timedelta(days=6)).isoformat()


def phase_of(week: int) -> dict:
    return next(p for p in PHASES if p["weeks"][0] <= week <= p["weeks"][1])


# ---------------------------------------------------------------------------------------- weekly progress
def checks(con, prefix: str) -> dict[str, dict]:
    return {r["key"]: dict(r) for r in con.execute("SELECT * FROM plan_checks WHERE key LIKE ?", (prefix + "%",))}


def week_progress(con, start: date, week: int) -> dict:
    a, b = week_range(start, week)
    phase = phase_of(week)
    games = [dict(r) for r in con.execute(
        f"""SELECT g.id, g.date, g.utc_time, g.speed, g.time_control, g.my_color, g.opponent, g.result, g.termination,
                   g.my_elo, g.my_rating_diff, o.name opening, {SERIOUS_SQL} AS serious
            FROM games g LEFT JOIN game_openings o ON o.game_id = g.id
            WHERE g.date BETWEEN ? AND ? ORDER BY COALESCE(g.utc_date, g.date), g.utc_time""", (a, b))]
    ck = checks(con, "")
    statuses = {r[0]: r[1] for r in con.execute(
        "SELECT game_id, status FROM game_reviews WHERE game_id IN (SELECT id FROM games WHERE date BETWEEN ? AND ?)", (a, b))}
    for g in games:
        g["analyzed"] = bool(ck.get(f"analyzed-{g['id']}", {}).get("done"))
        g["review_status"] = statuses.get(g["id"])
    serious = [g for g in games if g["serious"]]
    blitz_days = {g["date"] for g in games if g["speed"] in ("blitz", "bullet")}
    endgame_days = schedule.endgame_days(con, a, b)     # local days with any endgame work (a tutorial too)
    manual = lambda item: sum(1 for k, v in ck.items() if k.startswith(f"w{week}-{item}-") and v["done"])
    auto = {"tactics": week_sessions(con, a, b), "endgame": len(endgame_days),   # counted by the app itself
            "calc": week_calc_sessions(con, a, b), "master_game": week_master_games(con, a, b),
            "repertoire": week_repertoire(con, a, b), "teaching": week_teaching(con, a, b),
            "book": len(books.session_days(con, a, b))}
    counts = {
        "serious_games": len(serious),
        "analyzed": sum(1 for g in serious if g["analyzed"]),
        "tactics": manual("tactics") + auto["tactics"],
        "calc": manual("calc") + auto["calc"],
        "endgame": auto["endgame"] + manual("endgame"),
        "master_game": manual("master_game") + auto["master_game"],
        "repertoire": manual("repertoire") + auto["repertoire"],
        "blitz_max": len(blitz_days),
        "teaching": manual("teaching") + auto["teaching"],
        "book": auto["book"],
    }
    targets = phase_targets(phase, get_settings(con).get("target_overrides"))
    review = {r["field"]: r["value"] for r in con.execute("SELECT field, value FROM plan_weekly WHERE week=?", (week,))}
    journal_week = {r[0]: r[1] for r in con.execute(
        "SELECT category, COUNT(*) FROM journal WHERE substr(created_at,1,10) BETWEEN ? AND ? GROUP BY category "
        "ORDER BY COUNT(*) DESC", (a, b))}
    theme = phase.get("themes", {}).get(week)
    return {"week": week, "start": a, "end": b, "phase": phase["n"], "theme": theme, "targets": targets,
            "counts": counts, "auto": auto, "games": games, "review": review, "journal_week": journal_week,
            "lost_on_time": sum(1 for g in games if g["result"] == "loss" and g["termination"] == "Time forfeit")}


# ---------------------------------------------------------------------------------------- end-of-cycle measures
PIECE = {chess.QUEEN: 9, chess.ROOK: 5, chess.BISHOP: 3, chess.KNIGHT: 3, chess.PAWN: 1}


def _material(board: chess.Board, color: chess.Color) -> int:
    return sum(len(board.pieces(pt, color)) * v for pt, v in PIECE.items())


def measures(con, where: str, params: list) -> dict:
    """Plan's end-of-cycle comparison metrics over a set of games (SQL WHERE on alias g)."""
    games = con.execute(f"SELECT g.id, g.my_color, g.result, g.termination, g.date FROM games g WHERE {where}",
                        params).fetchall()
    n = len(games)
    if not n:
        return {"games": 0}
    lost_time = lost_ahead = endgames = 0
    blunders = analysed_games = 0
    for g in games:
        me = chess.WHITE if g["my_color"] == "white" else chess.BLACK
        rows = con.execute(
            """SELECT m.epd_after, m.is_mine, eb.cp bcp, eb.mate bmate, ea.cp acp, ea.mate amate
               FROM moves m LEFT JOIN evals eb ON eb.epd = m.epd_before LEFT JOIN evals ea ON ea.epd = m.epd_after
               WHERE m.game_id=? ORDER BY m.ply""", (g["id"],)).fetchall()
        ahead = reached_endgame = False
        streak = 0      # consecutive positions after the opponent's move with me ≥3 points up
        g_blunders, complete = 0, True
        for r in rows:
            b = chess.Board()
            b.set_epd(r["epd_after"])
            if not r["is_mine"]:   # lead must survive the opponent's replies, not just exist mid-trade
                streak = streak + 1 if _material(b, me) - _material(b, not me) >= 3 else 0
                if streak >= 2:
                    ahead = True
            if sum(_material(b, c) - len(b.pieces(chess.PAWN, c)) for c in (chess.WHITE, chess.BLACK)) <= 16:
                reached_endgame = True
            if r["is_mine"]:
                if (r["bcp"] is None and r["bmate"] is None) or (r["acp"] is None and r["amate"] is None):
                    complete = False
                else:
                    w0, w1 = win_pct(r["bcp"], r["bmate"]), win_pct(r["acp"], r["amate"])
                    if me == chess.BLACK:
                        w0, w1 = 100 - w0, 100 - w1
                    if w0 - w1 >= 30:
                        g_blunders += 1
        lost_time += g["result"] == "loss" and g["termination"] == "Time forfeit"
        lost_ahead += g["result"] == "loss" and ahead
        endgames += reached_endgame
        if complete and rows:
            analysed_games += 1
            blunders += g_blunders
    wins = sum(1 for g in games if g["result"] == "win")
    draws = sum(1 for g in games if g["result"] == "draw")
    ids = [g["id"] for g in games]
    tac = con.execute(f"""SELECT COUNT(*), SUM(found=0) FROM puzzles WHERE source='mine'
                          AND game_id IN ({','.join('?' * len(ids))})""", ids).fetchone()
    return {
        "games": n, "from": min(g["date"] for g in games), "to": max(g["date"] for g in games),
        "score": round(100 * (wins + draws / 2) / n, 1),
        "lost_on_time_pct": round(100 * lost_time / n, 1),
        "lost_after_material_lead_pct": round(100 * lost_ahead / n, 1),
        "endgames_reached_pct": round(100 * endgames / n, 1),
        "blunders_per_game": round(blunders / analysed_games, 2) if analysed_games else None,
        "games_with_full_eval": analysed_games,
        "missed_tactics_per_game": round((tac[1] or 0) / n, 2),    # short tactics I had and didn't play
        "missed_tactics_pct": round(100 * (tac[1] or 0) / tac[0], 1) if tac[0] else None,
    }


def current_week(con) -> int:
    """The plan week that contains today (1..WEEKS)."""
    start = date.fromisoformat(ensure_initialized(con)["start_date"])
    return week_of(start, date.today())
