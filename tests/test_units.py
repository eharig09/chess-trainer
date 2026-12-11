"""Fast checks of the analysis code (no server, no network, no engine)."""
import random
import sqlite3

import chess
import pytest

from analysis import activity, backup, endgame_drills, history, teaching
from analysis.themes import move_notes


def test_history_games_are_legal_and_notes_sit_on_the_right_moves():
    assert history.validate() == []


def test_history_has_seven_units_with_games():
    assert [u["n"] for u in history.UNITS] == list(range(1, 8))
    assert all(u["games"] for u in history.UNITS)


def test_backup_and_restore_round_trip(tmp_path):
    db = tmp_path / "trainer.db"
    con = sqlite3.connect(db)
    con.execute("CREATE TABLE t (x)")
    con.execute("INSERT INTO t VALUES (1)")
    con.commit()
    con.close()
    out = backup.backup(db, tmp_path / "b", tag="test")
    assert out.exists()
    con = sqlite3.connect(db)
    con.execute("INSERT INTO t VALUES (2)")
    con.commit()
    con.close()
    safety = backup.restore(out, db, safety_dir=tmp_path / "safety")
    assert safety.exists() and safety.parent == tmp_path / "safety"
    assert sqlite3.connect(db).execute("SELECT COUNT(*) FROM t").fetchone()[0] == 1


def test_backup_keeps_only_the_newest(tmp_path, monkeypatch):
    monkeypatch.setenv("BACKUP_DIR", str(tmp_path / "second"))
    db = tmp_path / "trainer.db"
    sqlite3.connect(db).close()
    for i in range(5):
        backup.backup(db, tmp_path / "b", tag=f"d{i}", keep=3)
    assert len(list((tmp_path / "b").glob("trainer-*.db"))) == 3
    # a backup to a folder of its own never copies to (or prunes) the second backup folder
    assert not (tmp_path / "second").exists()


def test_backups_leave_out_the_puzzle_library_and_a_restore_brings_it_back(tmp_path):
    db = tmp_path / "trainer.db"
    con = sqlite3.connect(db)
    con.execute("CREATE TABLE lib_puzzles (id TEXT PRIMARY KEY, fen TEXT)")
    con.execute("CREATE TABLE lib_puzzle_themes (theme TEXT, puzzle_id TEXT)")
    con.execute("CREATE TABLE lib_rating (key TEXT PRIMARY KEY, rating REAL)")
    con.execute("CREATE TABLE notes (x)")
    con.executemany("INSERT INTO lib_puzzles VALUES (?, 'f')", [(str(i),) for i in range(50)])
    con.execute("INSERT INTO lib_puzzle_themes VALUES ('fork', '1')")
    con.execute("INSERT INTO lib_rating VALUES ('library', 1900)")
    con.execute("INSERT INTO notes VALUES ('mine')")
    con.commit()
    con.close()
    out = backup.backup(db, tmp_path / "b", tag="t")
    b = sqlite3.connect(out)
    assert b.execute("SELECT COUNT(*) FROM lib_puzzles").fetchone()[0] == 0
    assert b.execute("SELECT COUNT(*) FROM lib_puzzle_themes").fetchone()[0] == 0
    assert b.execute("SELECT rating FROM lib_rating").fetchone()[0] == 1900        # my rating is kept
    assert b.execute("SELECT x FROM notes").fetchone()[0] == "mine"
    b.close()
    backup.restore(out, db, safety_dir=tmp_path / "safety")
    r = sqlite3.connect(db)
    assert r.execute("SELECT COUNT(*) FROM lib_puzzles").fetchone()[0] == 50
    assert r.execute("SELECT COUNT(*) FROM lib_puzzle_themes").fetchone()[0] == 1
    r.close()


def test_generated_endgame_positions_are_legal():
    rng = random.Random(1)
    for fam in ["square", "kp", "rookpawn", "qp", "mate_kq", "mate_kr", "lucena", "philidor", "race", "qpawns"]:
        made = [b for b in (endgame_drills.gen_board(fam, rng) for _ in range(60)) if b is not None]
        assert made, fam
        assert all(b.is_valid() for b in made), fam


def test_undefended_pieces():
    # white rook a1 with nothing defending it; black knight c6 defended by the b7 pawn
    b = chess.Board("4k3/1p6/2n5/8/8/8/8/R3K3 w - - 0 1")
    loose, hanging = teaching.undefended(b)
    assert "a1" in loose and "c6" not in loose
    assert hanging == []


def test_pawn_weakness_is_credited_to_the_move_that_makes_it():
    # Opera game: 3.d4 must not be blamed for the doubled e-pawns that 4.dxe5 creates
    moves = "e4 e5 Nf3 d6 d4 Bg4 dxe5 Bxf3 Qxf3 dxe5".split()
    b, ucis = chess.Board(), []
    for s in moves:
        ucis.append(b.push_san(s).uci())
    b = chess.Board()
    for i, u in enumerate(ucis):
        later, c = [], b.copy()
        for k, nx in enumerate(ucis[i:i + 5]):
            c.push_uci(nx)
            if k in (2, 4):
                later.append(c.copy())
        notes = [x for _, x in move_notes(b, chess.Move.from_uci(u), i + 1, None, later or None)]
        if i + 1 == 5:          # 3.d4
            assert not any("doubled" in x for x in notes), notes
        b.push_uci(u)


def test_activity_streaks():
    from datetime import date
    t = date(2026, 12, 10)
    days = {"2026-12-01", "2026-12-02", "2026-12-03", "2026-12-08", "2026-12-09"}
    assert activity.streaks(days, t) == (2, 3)            # today empty, yesterday counts: still alive
    assert activity.streaks(days | {"2026-12-10"}, t) == (3, 3)
    assert activity.streaks({"2026-12-07"}, t) == (0, 1)   # two days ago: broken
    assert activity.streaks(set(), t) == (0, 0)


def test_activity_counts_by_local_day():
    con = sqlite3.connect(":memory:")
    con.execute("CREATE TABLE puzzle_attempts (id INTEGER PRIMARY KEY, ts TEXT)")
    con.execute("CREATE TABLE journal_attempts (id INTEGER PRIMARY KEY, ts TEXT)")
    con.executemany("INSERT INTO puzzle_attempts (ts) VALUES (datetime('now', ?))", [("+0 seconds",), ("+0 seconds",)])
    con.execute("INSERT INTO journal_attempts (ts) VALUES (datetime('now'))")
    days = activity.by_day(con)
    today = con.execute("SELECT date('now', 'localtime')").fetchone()[0]
    assert days[today] == {"puzzles": 2, "journal": 1}


def test_slow_sittings_add_up_across_the_day_and_practice_stays_apart():
    from analysis import tactics
    con = sqlite3.connect(":memory:")
    con.execute("""CREATE TABLE puzzle_sessions (id INTEGER PRIMARY KEY, mode TEXT, started_at TEXT, last_at TEXT,
                   seconds REAL DEFAULT 0, attempted INTEGER DEFAULT 0, solved INTEGER DEFAULT 0)""")
    rows = [("slow", 400, 3, 2), ("slow", 300, 2, 1), ("slow", 250, 2, 2),      # 15:50 together: one session
            ("due", 2000, 20, 15), ("game", 100, 2, 1)]                        # practice: never a slow session
    con.executemany("INSERT INTO puzzle_sessions (mode, started_at, seconds, attempted, solved) VALUES (?, datetime('now'), ?, ?, ?)", rows)
    today = con.execute("SELECT date('now', 'localtime')").fetchone()[0]
    assert tactics.day_totals(con) == {"sittings": 3, "seconds": 950, "attempted": 7, "solved": 5, "credit": 1,
                                       "lichess": {"puzzles": 0, "solved": 0, "seconds": 0, "sittings": 0},
                                       "book": {"seconds": 0, "puzzles": 0}}
    assert tactics.day_totals(con, slow=False)["attempted"] == 22
    assert tactics.week_sessions(con, today, today) == 1
    # a day counts once, however long it runs
    assert [tactics.credit(*a) for a in ((899, 9), (900, 0), (1799, 9), (1800, 0), (10, 25))] == [0, 1, 1, 1, 1]
    con.execute("INSERT INTO puzzle_sessions (mode, started_at, seconds, attempted) VALUES ('slow', datetime('now'), 3600, 30)")
    assert tactics.week_sessions(con, today, today) == 1
    (d,) = tactics.recent_days(con)
    assert d["day"] == today and d["slow"]["credit"] == 1 and d["practice"]["modes"] == ["due", "game"]


def _lichess_db():
    con = sqlite3.connect(":memory:")
    con.execute("""CREATE TABLE puzzle_sessions (id INTEGER PRIMARY KEY, mode TEXT, started_at TEXT, last_at TEXT,
                   seconds REAL DEFAULT 0, attempted INTEGER DEFAULT 0, solved INTEGER DEFAULT 0)""")
    con.execute("""CREATE TABLE puzzle_review (puzzle_id TEXT PRIMARY KEY, streak INTEGER NOT NULL DEFAULT 0,
                   interval_days REAL NOT NULL DEFAULT 0, due TEXT NOT NULL, last_result TEXT, last_ts TEXT)""")
    return con


def _activity(when, pid, win):
    from datetime import timezone
    return {"date": int(when.replace(tzinfo=timezone.utc).timestamp() * 1000), "win": win,
            "puzzle": {"id": pid, "rating": 1800, "fen": "6k1/5ppp/8/8/8/8/5PPP/R5K1 w - - 0 1", "lastMove": "g7g8",
                       "solution": ["a1a8"], "themes": ["backRankMate", "mateIn1"]}}


def test_lichess_puzzles_are_imported_timed_and_the_misses_come_back_for_review():
    from datetime import datetime, timedelta
    from analysis import lichess_puzzles as lp, tactics
    con = _lichess_db()
    noon = datetime(2026, 12, 2, 12, 0, 0)
    # newest first, as Lichess sends them: a sitting of three (90 s and 150 s apart), then one alone an hour later;
    # and one from before the plan, which is never imported
    rows = [_activity(noon + timedelta(hours=1), "d", True), _activity(noon + timedelta(seconds=240), "c", True),
            _activity(noon + timedelta(seconds=90), "b", False), _activity(noon, "a", True),
            _activity(datetime(2026, 11, 1, 12), "old", False)]
    calls = []

    def fake_get(url, token):
        calls.append(url)
        return rows
    assert lp.fetch(con, "2026-11-24", None) == {"added": 0, "error": "no Lichess token"}
    assert lp.fetch(con, "2026-11-24", "tok", get=fake_get) == {"added": 4, "error": None}
    assert lp.fetch(con, "2026-11-24", "tok", get=fake_get)["added"] == 0      # already there: stops at once
    timed = lp.timed(con)
    assert [(r["puzzle_id"], r["seconds"], r["sitting"]) for r in timed] == [
        ("a", 120, 0), ("b", 90, 0), ("c", 150, 0), ("d", 60, 1)]     # first of a sitting: its median gap
    day = timed[0]["day"]
    assert lp.day_totals(con, day) == {"puzzles": 4, "solved": 3, "seconds": 420, "sittings": 2}
    # the miss is due for review the next day, under its own id
    assert con.execute("SELECT puzzle_id, due, streak FROM puzzle_review").fetchall() == [("li:b", "2026-12-03", 0)]
    # Lichess time counts toward the day's slow session (15 minutes); the puzzle count doesn't
    con.execute("INSERT INTO puzzle_sessions (mode, started_at, seconds, attempted, solved) VALUES ('slow', ?, 500, 2, 2)",
                (f"{day} 12:00:00",))
    assert tactics.day_totals(con, day)["credit"] == 1                       # 500 + 420 seconds
    assert tactics.week_sessions(con, day, day) == 1
    assert lp.latest(con, "b")["solution"] == "a1a8"


def test_puzzle_rating_is_live_with_todays_change_and_survives_a_lost_connection(monkeypatch):
    import urllib.error
    from datetime import date, timedelta
    from analysis import lichess_puzzles as lp
    from analysis import profile
    con = _lichess_db()
    monkeypatch.setattr(lp, "_rating", {"at": 0.0, "data": None})
    monkeypatch.setattr(profile, "username", lambda con=None: "tester")
    y = date.today() - timedelta(days=1)
    state = {"rating": 1990, "down": False}
    calls = []

    def get(url, token):
        calls.append(url)
        if state["down"]:
            raise urllib.error.URLError("offline")
        if url.endswith("rating-history"):
            return [{"name": "blitz", "points": [[2020, 0, 1, 1200]]},
                    {"name": "puzzle", "points": [[2026, 10, 29, 1951], [y.year, y.month - 1, y.day, 1990]]}]
        return {"perfs": {"puzzle": {"games": 1628, "rating": state["rating"], "rd": 63}}}

    r = lp.puzzle_rating(con, "tok", get=get)
    assert r["rating"] == 1990 and r["today_change"] == 0 and len(calls) == 2
    assert lp.rating_history(con)[-1]["day"] == y.isoformat()          # nothing played today yet: no point for today
    state["rating"] = 2004
    assert lp.puzzle_rating(con, "tok", get=get)["rating"] == 1990 and len(calls) == 2      # reused for a minute
    r = lp.puzzle_rating(con, "tok", force=True, get=get)
    assert r["rating"] == 2004 and r["today_change"] == 14
    assert [h["day"] for h in lp.rating_history(con)][-2:] == [y.isoformat(), date.today().isoformat()]
    state["down"] = True
    r = lp.puzzle_rating(con, "tok", force=True, get=get)
    assert r["rating"] == 2004 and r["error"] == "<urlopen error offline>"
    # without the token: the rating only, no history request
    state["down"] = False
    lp.puzzle_rating(con, None, force=True, get=get)
    assert not calls[-1].endswith("rating-history")


def test_plan_weeks_run_monday_to_sunday_with_a_short_first_week():
    from datetime import date
    from analysis import plan, schedule
    start = date(2026, 11, 24)                   # a Tuesday
    assert plan.week_range(start, 1) == ("2026-11-24", "2026-11-29")
    assert plan.week_range(start, 2) == ("2026-11-30", "2026-12-06")
    sun, mon = plan.week_info(start, date(2026, 11, 29)), plan.week_info(start, date(2026, 11, 30))
    assert (sun["week"], mon["week"], mon["week_start"], mon["week_end"], mon["day"]) == (1, 2, "2026-11-30", "2026-12-06", 7)
    assert plan.plan_end(start) == date(2027, 3, 14)
    assert not plan.week_info(start, date(2027, 3, 14))["finished"] and plan.week_info(start, date(2027, 3, 15))["finished"]
    assert plan.week_info(start, date(2026, 11, 23))["not_started"]
    assert plan.week_range(date(2026, 11, 30), 1) == ("2026-11-30", "2026-12-06")    # a Monday start: full weeks
    con = sqlite3.connect(":memory:")
    for t in ("endgame_attempts (study_id TEXT, mode TEXT, ts TEXT)", "practice_tutorial (topic TEXT, completed_at TEXT)",
              "games (id TEXT, date TEXT, speed TEXT, time_control TEXT, base_seconds INT, increment INT)"):
        con.execute(f"CREATE TABLE {t}")
    days = schedule.rhythm(con, start, date(2026, 11, 26), {})
    assert [d["date"] for d in (days[0], days[-1])] == ["2026-11-24", "2026-11-29"] and len(days) == 6


def test_repertoire_backlog_spreads_over_days_with_slipped_lines_first():
    from analysis import repertoire as rp
    con = sqlite3.connect(":memory:")
    con.row_factory = sqlite3.Row
    con.execute("CREATE TABLE repertoire (id INTEGER PRIMARY KEY, color TEXT, path TEXT)")
    con.execute("CREATE TABLE repertoire_drill (rep_id INTEGER PRIMARY KEY, streak INTEGER, due TEXT, last_result TEXT, last_ts TEXT)")
    con.execute("CREATE TABLE repertoire_activity (id INTEGER PRIMARY KEY, kind TEXT, ref TEXT, ts TEXT DEFAULT (datetime('now')))")
    for i in range(1, 21):           # 20 lines due at once: 1-5 slipped, 6-20 known (streak 2), 16-20 overdue longer
        con.execute("INSERT INTO repertoire VALUES (?, ?, ?)", (i, "black" if i % 2 else "white", f"e2e4 c7c6 x{i}"))
        con.execute("INSERT INTO repertoire_drill (rep_id, streak, due) VALUES (?, ?, date('now', 'localtime', ?))",
                    (i, 0 if i <= 5 else 2, "-3 days" if i > 15 else "+0 days"))
    con.execute("INSERT INTO repertoire_drill (rep_id, streak, due) VALUES (99, 3, '2999-01-01')")   # not due
    share = rp.todays_share(con)
    assert len(share) == rp.LINES_PER_DAY == 12
    assert [r["id"] for r in share[:10]] == [1, 2, 3, 4, 5, 16, 17, 18, 19, 20]     # slips, then the longest overdue
    b, w = rp.drill_counts(con, "black"), rp.drill_counts(con, "white")
    assert b["due"] + w["due"] == 12 and b["waiting"] + w["waiting"] == 8
    ids = {r["id"] for r in share}
    assert all(rp.drill_next(con, "black")["id"] in ids for _ in range(20))
    for r in share:                  # the day's twelve drilled: nothing more today, unless I keep going
        rp.drill_result(con, r["id"], True)
    assert rp.todays_share(con) == [] and rp.drill_next(con, "white") is None
    assert rp.drill_next(con, "white", extra=True)["id"] not in ids
    assert rp.drill_counts(con, "white")["waiting"] + rp.drill_counts(con, "black")["waiting"] == 8


def test_endgame_sessions_carry_over_and_count_by_local_day():
    from datetime import date
    from analysis import schedule
    con = sqlite3.connect(":memory:")
    con.execute("CREATE TABLE endgame_attempts (id INTEGER PRIMARY KEY, study_id TEXT, mode TEXT, ts TEXT)")
    con.execute("CREATE TABLE practice_tutorial (topic TEXT PRIMARY KEY, completed_at TEXT)")
    week = date(2026, 12, 1)                     # a plan week starting on a Tuesday
    wed, thu, sat = date(2026, 12, 2), date(2026, 12, 3), date(2026, 12, 5)
    assert schedule.endgame_session(con, week, week) is None              # Tuesday: no endgame day yet
    s = schedule.endgame_session(con, wed, week)
    assert (s["focus"], s["carried"], s["done"], s["complete"]) == ("test", False, 0, False)
    s = schedule.endgame_session(con, thu, week)                          # Wednesday was missed: it carries over
    assert (s["focus"], s["carried"]) == ("test", True)
    con.executemany("INSERT INTO endgame_attempts (study_id, mode, ts) VALUES ('x', 'test', ?)",
                    [("2026-12-03 12:00:00",)] * 3)
    s = schedule.endgame_session(con, thu, week)
    assert s["complete"] and s["done"] == 3
    assert schedule.endgame_session(con, date(2026, 12, 4), week) is None  # caught up on Thursday: nothing Friday
    s = schedule.endgame_session(con, sat, week)
    assert s["focus"] == "puzzles" and not s["carried"]
    con.execute("INSERT INTO practice_tutorial VALUES ('kp', '2026-12-05 12:00:00')")    # a tutorial is a session
    assert schedule.endgame_session(con, sat, week)["complete"]
    assert schedule.endgame_days(con, "2026-12-01", "2026-12-07") == {"2026-12-03", "2026-12-05"}


def test_repertoire_drill_comes_in_mixed_order_and_changes_branch():
    from analysis import repertoire
    con = sqlite3.connect(":memory:")
    con.row_factory = sqlite3.Row
    con.execute("CREATE TABLE repertoire (id INTEGER PRIMARY KEY, color TEXT, path TEXT)")
    con.execute("CREATE TABLE repertoire_drill (rep_id INTEGER PRIMARY KEY, streak INTEGER, due TEXT)")
    caro = "e2e4 c7c6 d2d4 d7d5"
    lines = [f"{caro} b1c3 d5e4", f"{caro} e4e5 c8f5", f"{caro} e4d5 c6d5", "d2d4 d7d5 c2c4 c7c6", "c2c4 c7c6 e2e4 d7d5"]
    con.executemany("INSERT INTO repertoire (color, path) VALUES ('black', ?)", [(x,) for x in lines])
    con.execute("INSERT INTO repertoire_drill VALUES (5, 3, '2999-01-01')")            # not due: never picked
    firsts = {repertoire.drill_next(con, "black")["id"] for _ in range(60)}
    assert firsts == {1, 2, 3, 4} and repertoire.drill_counts(con, "black")["due"] == 4        # random, not the order added
    for _ in range(20):                                                                 # after a Caro-Kann line, a different branch
        assert repertoire.drill_next(con, "black", after=1)["id"] == 4
    assert repertoire.drill_next(con, "black", after=4)["id"] in (1, 2, 3)


def test_random_repertoire_practice_reaches_lines_not_due_without_pushing_them_out():
    from datetime import date, timedelta
    from analysis import repertoire
    con = sqlite3.connect(":memory:")
    con.row_factory = sqlite3.Row
    con.execute("CREATE TABLE repertoire (id INTEGER PRIMARY KEY, color TEXT, path TEXT)")
    con.execute("CREATE TABLE repertoire_drill (rep_id INTEGER PRIMARY KEY, streak INTEGER, due TEXT, last_result TEXT, last_ts TEXT)")
    con.execute("CREATE TABLE repertoire_activity (id INTEGER PRIMARY KEY, kind TEXT, ref TEXT, ts TEXT DEFAULT (datetime('now')))")
    con.executemany("INSERT INTO repertoire (color, path) VALUES ('white', ?)",
                    [("d2d4 d7d5 c1f4",), ("d2d4 g8f6 c1f4",), ("d2d4 e7e6 c1f4",)])
    con.executemany("INSERT INTO repertoire_drill (rep_id, streak, due) VALUES (?, 3, '2999-01-01')", [(1,), (2,), (3,)])
    assert repertoire.drill_next(con, "white") is None                                 # nothing due
    assert {repertoire.drill_next(con, "white", any_line=True)["id"] for _ in range(40)} == {1, 2, 3}
    assert repertoire.drill_result(con, 1, True, practice=True)["due"] == "2999-01-01"  # clean practice: schedule untouched
    tomorrow = (date.today() + timedelta(days=1)).isoformat()
    r = repertoire.drill_result(con, 2, False, practice=True)                           # a slip: back tomorrow
    assert (r["streak"], r["due"]) == (0, tomorrow) and repertoire.drill_counts(con, "white")["due"] == 0
    kinds = [k for (k,) in con.execute("SELECT kind FROM repertoire_activity ORDER BY id")]
    assert kinds == ["practice", "practice"]                                            # not counted as due drills


def test_engine_judged_endgame_moves_use_centipawns_not_win_chances():
    """At +6 every reasonable move keeps a ~99% win chance; the verdict must still tell them apart."""
    from analysis import coach
    M = coach.MoveInfo
    best = M("a1a2", "Ra2", "win", win=99.6, score=620)
    a = coach.Assessment("engine", "win", win=99.6, score=620, moves={"a1a2": best}, best_uci="a1a2")
    kind = lambda score, uci="b1b2": coach._engine_verdict(M(uci, "x", "win", win=99.0, score=score), best, a, "Ra2")[0]
    assert kind(620, "a1a2") == "best"
    assert kind(610) == "best"                    # within 15 cp
    assert kind(570) == "good"                    # 50 cp, within 10% of +6.2
    assert kind(450) == "inaccuracy"              # still winning, 1.7 pawns worse
    mate = M("c1c2", "Rc2#", "win", score=coach.MATE_SCORE - 2)
    am = coach.Assessment("engine", "win", score=mate.score, moves={"c1c2": mate}, best_uci="c1c2")
    mk = lambda score: coach._engine_verdict(M("d1d2", "x", "win", score=score), mate, am, "Rc2")[0]
    assert (mk(coach.MATE_SCORE - 2), mk(coach.MATE_SCORE - 4), mk(coach.MATE_SCORE - 7), mk(900)) == \
        ("best", "good", "inaccuracy", "inaccuracy")


def test_target_overrides_replace_or_turn_off_targets():
    from analysis import plan
    ph = plan.PHASES[0]
    base = plan.default_targets(ph)
    assert base["analyzed"] == base["serious_games"] and base["teaching"] == 1
    t = plan.phase_targets(ph, {"1": {"tactics": 2, "blitz_max": 0, "made_up": 5}, "2": {"tactics": 9}})
    assert t["tactics"] == 2 and "blitz_max" not in t and "made_up" not in t
    assert plan.phase_targets(ph, None) == base


def _ev(*lines):
    """An evals row with these (uci, cp) lines, best first."""
    import json as _json
    return {"cp": lines[0][1], "mate": None, "best_uci": lines[0][0],
            "multipv": _json.dumps([{"uci": u, "cp": cp, "mate": None, "pv": [u]} for u, cp in lines])}


def test_move_glyphs():
    import chess
    from analysis import review as rv
    b = chess.Board()
    # the only good move: best, and the next best is far worse
    g, _ = rv.move_glyph(b, chess.Move.from_uci("e2e4"), _ev(("e2e4", 30), ("d2d4", -300)), _ev(("e7e5", 30)), None)
    assert g == "!"
    # a normal good move (others nearly as good): no symbol
    g, _ = rv.move_glyph(b, chess.Move.from_uci("e2e4"), _ev(("e2e4", 30), ("d2d4", 25)), _ev(("e7e5", 30)), None)
    assert g is None
    # losses (evals are from White's side): ?! ? ??
    for after_cp, want in ((-100, "?!"), (-250, "?"), (-600, "??")):
        g, loss = rv.move_glyph(b, chess.Move.from_uci("g2g4"), _ev(("e2e4", 30)), _ev(("e7e5", after_cp)), None)
        assert g == want, (after_cp, g, loss)


def test_sacrifices_and_trades():
    import json as _json
    import chess
    from analysis import review as rv
    start = chess.Board("rnbqkbnr/ppp1pppp/8/3p4/4P3/8/PPPP1PPP/RNBQKBNR w KQkq - 0 2")   # 1.e4 d5
    line = lambda *pv: {"multipv": _json.dumps([{"uci": pv[0], "pv": list(pv)}])}
    # 2.exd5 Qxd5 3.Nc3 Qa5: a pawn taken and taken back, nothing given up
    assert not rv._gave_material(start, chess.Move.from_uci("e4d5"), line("d8d5", "b1c3", "d5a5", "d2d4"))
    # 2.Qg4 Bxg4 3.Nf3 Bxf3: the queen is simply gone
    assert rv._gave_material(start, chess.Move.from_uci("d1g4"), line("c8g4", "g1f3", "g4f3", "g2f3"))
    # too short a line to judge: not called a sacrifice
    assert not rv._gave_material(start, chess.Move.from_uci("d1g4"), line("c8g4", "g1f3"))


def test_practice_mastery_and_reviews():
    from datetime import date, timedelta
    from analysis import practice
    con = sqlite3.connect(":memory:")
    practice.ensure(con)
    d0 = date(2026, 12, 1)
    # 7 clean of 9: not yet (needs 10 attempts and 8 clean)
    for ok in [1, 1, 0, 1, 1, 1, 0, 1, 1]:
        st = practice.record(con, "eg:square", None, bool(ok), today=d0)
    assert not st["mastered"] and st["clean"] == 7
    st = practice.record(con, "eg:square", None, True, today=d0)
    assert st["event"] == "mastered" and st["mastered"] and st["next_review"] == (d0 + timedelta(days=7)).isoformat()
    # review due a week later: 2 of 3 clean keeps it, and the next review is further out
    d1 = d0 + timedelta(days=7)
    assert practice.status(con, "eg:square", d1)["review_due"]
    assert practice.due_keys(con, "eg:", d1) == ["eg:square"]
    for ok in (True, False):
        practice.record(con, "eg:square", None, ok, today=d1)
    st = practice.record(con, "eg:square", None, True, today=d1)
    assert st["event"] == "kept" and st["mastered"] and st["next_review"] == (d1 + timedelta(days=21)).isoformat()
    # next review missed (1 of 3): back to practising
    d2 = d1 + timedelta(days=21)
    for ok in (False, True):
        practice.record(con, "eg:square", None, ok, today=d2)
    st = practice.record(con, "eg:square", None, False, today=d2)
    assert st["event"] == "lost" and not st["mastered"] and st["state"] == "practising"


def test_library_rating_moves_with_results():
    from analysis import puzzle_library as lib
    con = sqlite3.connect(":memory:")
    lib.ensure(con)
    start = lib.rating(con, 1500)["rating"]
    up = lib.update_rating(con, 1500, True, 1500)
    assert up["rating"] > start and up["change"] > 0
    down = lib.update_rating(con, 1200, False, 1500)
    assert down["change"] < 0


def test_followup_endings_map_to_path_lessons():
    from analysis.followups import move_label, related_topic
    assert related_topic("8/8/8/4k3/8/4P3/4K3/8 w - - 0 1", "win") == "kp"
    assert related_topic("8/8/8/4k3/8/P7/4K3/8 w - - 0 1", "win") == "rookpawn"
    assert related_topic("8/5p2/8/4k3/8/P7/4K3/8 w - - 0 1", "win") == "race"
    assert related_topic("1r6/8/8/4k3/4P3/8/4K3/R7 w - - 0 1", "win") == "lucena"
    assert related_topic("1r6/8/8/4k3/4P3/8/4K3/R7 b - - 0 1", "draw") == "philidor"
    assert related_topic("8/8/8/4k3/8/8/1p2K3/Q7 w - - 0 1", "win") == "qp"
    assert related_topic("r7/8/8/4k3/8/2B5/4K3/R7 w - - 0 1", "win") is None
    assert move_label(83, "Nf3") == "42.Nf3" and move_label(108, "Rxa4") == "54...Rxa4" and move_label(55) == "move 28"


def test_retired_and_generated_studies_keep_no_review():
    from server.endgames_api import due_studies, reviewed
    con = sqlite3.connect(":memory:")
    con.execute("CREATE TABLE endgame_review (study_id TEXT, due TEXT)")
    con.executemany("INSERT INTO endgame_review VALUES (?, ?)", [
        ("kp-square", "2026-01-01"), ("gen-abc", "2026-01-01"), ("mine-g-40", "2026-01-01"),
        ("study-reti", "2026-01-02"), ("conv-g-30", "2099-01-01")])
    assert due_studies(con, "2026-06-01") == ["mine-g-40", "study-reti"]
    assert reviewed("conv-g-30") and not reviewed("mate-kq") and not reviewed("gen-x")


def test_endgame_tutorials_are_consistent():
    """Every tutorial position is legal; every task's textbook move is accepted, and every accepted move is legal
    (claims and accepted moves were checked with the tablebase when tutorials.json was built)."""
    import chess
    from analysis import endgame_drills, endgame_tutorials
    data = endgame_tutorials.load()
    assert set(data) == {t["id"] for t in endgame_drills.TOPICS}
    for topic, steps in data.items():
        assert steps, topic
        for st in steps:
            b = chess.Board(st["fen"])
            assert b.is_valid(), (topic, st["title"])
            task = st.get("task")
            if task:
                assert task["move"] in task["accept"], (topic, st["title"])
                for u in task["accept"]:
                    assert chess.Move.from_uci(u) in b.legal_moves, (topic, st["title"], u)
                if task.get("mate"):
                    b.push_uci(task["move"])
                    assert b.is_checkmate()
            for u in st.get("line", []):
                m = chess.Move.from_uci(u)
                assert m in b.legal_moves, (topic, st["title"], u)
                b.push(m)


def test_lichess_sweep_checks_the_whole_history(tmp_path, monkeypatch):
    """A quick sync asks for games after my newest; a full sweep asks for everything and imports what's missing,
    and restarts the engine when positions are still unanalysed (not for single-move positions it can't improve)."""
    import io
    import json
    from datetime import datetime, timezone
    from analysis import common, engine, profile, sync as sync_mod

    monkeypatch.setattr(profile, "PROFILE", tmp_path / "profile.json")
    (tmp_path / "profile.json").write_text('{"username": "Tester"}')
    con = common.connect(tmp_path / "t.db")
    pgn = lambda gid, t, moves, day="2026.11.25", tc="900+10", ev="rated rapid game": (
        f'[Event "{ev}"]\n[Site "https://lichess.org/{gid}"]\n[GameId "{gid}"]\n[White "tester"]\n'
        f'[Black "opp"]\n[Result "1-0"]\n[UTCDate "{day}"]\n[UTCTime "{t}"]\n'
        f'[WhiteElo "1300"]\n[BlackElo "1300"]\n[TimeControl "{tc}"]\n\n{moves} 1-0\n\n')
    early, late = pgn("aaaaaaaa", "10:00:00", "1. e4 f5 2. Qh5+ g6 3. Qe2"), pgn("bbbbbbbb", "12:00:00", "1. d4 d5")
    # correspondence (and AI) games and bullet from before the plan started stay out, as in my original export
    old_bullet = pgn("cccccccc", "09:00:00", "1. e4 e5", day="2016.01.01", tc="60+0", ev="rated bullet game")
    vs_ai = pgn("dddddddd", "08:00:00", "1. e4 e5", day="2016.01.01", tc="-", ev="casual correspondence game")
    on_lichess, urls = [vs_ai, old_bullet, late], []

    class Resp(io.BytesIO):
        def __enter__(self): return self
        def __exit__(self, *a): self.close()

    def fake_open(req, timeout):       # like Lichess: `since` filters by when the game started
        urls.append(req.full_url)
        since = int(req.full_url.split("since=")[1]) if "since=" in req.full_url else 0
        cut = datetime.fromtimestamp(since / 1000, timezone.utc).strftime("%H:%M:%S") if since else ""
        return Resp("".join(g for g in on_lichess if g.split('UTCTime "')[1][:8] >= cut).encode())
    monkeypatch.setattr(sync_mod.urllib.request, "urlopen", fake_open)
    monkeypatch.setattr(sync_mod, "RAW_DIR", tmp_path)
    monkeypatch.setattr(sync_mod.lichess_puzzles, "fetch", lambda *a, **k: {"added": 0, "error": None})   # its own test
    monkeypatch.setattr(sync_mod.lichess_puzzles, "puzzle_rating", lambda *a, **k: {"rating": None})
    started = []
    monkeypatch.setattr(engine, "start_job", lambda: started.append(1) or True)

    assert sync_mod.sync(con)["added"] == 1 and "since=" not in urls[-1]
    on_lichess.insert(0, early)        # a game that started before my newest one but finished after it
    assert sync_mod.sync(con)["added"] == 0 and "since=" in urls[-1]     # a quick sync can't see it
    r = sync_mod.sync(con, full=True)
    assert "since=" not in urls[-1] and r["full"] and r["checked"] == 4 and r["added"] == 1
    assert [g["id"] for g in r["games"]] == ["aaaaaaaa"]

    # nothing missing, but no evals yet: the sweep restarts the engine
    started.clear()
    r = sync_mod.sync(con, full=True)
    assert r["added"] == 0 and r["engine_started"] and started
    # quick single-line evals count as done where there's only one legal move (after 2.Qh5+ only ...g6)
    for epd in engine.pending_positions(con):
        con.execute("INSERT INTO evals (epd, cp, best_uci, multipv, nodes, depth, engine) VALUES (?,0,'e2e4',?,1,1,'t')",
                    (epd, json.dumps([{"uci": "e2e4"}])))
    left = engine.pending_positions(con)
    only = [e for e in left if chess.Board.from_epd(e)[0].legal_moves.count() == 1]
    assert left and not only
    con.execute("UPDATE evals SET multipv=? WHERE epd IN (%s)" % ",".join("?" * len(left)),
                (json.dumps([{"uci": "a"}, {"uci": "b"}]), *left))
    started.clear()
    assert not sync_mod.sync(con, full=True)["engine_started"] and not started


def test_builtin_opening_studies_are_legal_and_annotated():
    from analysis import opening_studies as o
    for b in o.BUILTIN:
        chapters = o.parse(b["pgn"])          # raises on any illegal move
        assert chapters and all(c["color"] == b["color"] and c["intro"] and c["title"] for c in chapters)
        for c in chapters:
            board, node, n = chess.Board(c["start_fen"]), c["tree"], 0
            while node["children"]:            # the main line is mostly commented, and long enough to teach
                node = node["children"][0]
                board.push_uci(node["uci"])
                n += bool(node.get("comment"))
            assert n >= 1 and board.ply() >= 6, c["title"]
            for k, shapes in c["tree"].get("shapes", {}).items():
                assert all(s["color"] in ("green", "red", "blue", "yellow") for s in shapes), k


def test_study_lines_become_repertoire_lines_without_the_traps():
    from analysis import opening_studies as o
    pgn = ('[Orientation "white"]\n\n1. d4 e5 (1... d5 2. Bf4 c5 3. e3 Qb6?! 4. Nc3) 2. dxe5 Nc6 3. Nf3 Qe7 4. Bf4 '
           'Qb4+ 5. Bd2 Qxb2 6. Nc3 (6. Bc3? Bb4 7. Qd2?? Bxc3 8. Qxc3 Qc1#) 6... Bb4 7. Rb1 *')
    lines = [ln["san_line"] for ln in o.repertoire_lines(o.parse(pgn)[0])]
    # my lines end on my move; 6.Bc3? is a warning, not my repertoire, and adds nothing beyond 5.Bd2 (already covered)
    assert lines == ["d4 e5 dxe5 Nc6 Nf3 Qe7 Bf4 Qb4+ Bd2 Qxb2 Nc3 Bb4 Rb1", "d4 d5 Bf4 c5 e3 Qb6 Nc3"]
    # an opponent's dubious move (3...Qb6?!) stays: punishing it is part of the repertoire
    london = [ln["san_line"] for c in o.parse(next(b for b in o.BUILTIN if b["id"] == "london")["pgn"])
              for ln in o.repertoire_lines(c)]
    assert london and all(len(s.split()) % 2 == 1 for s in london) and not any(" Bc3 " in s for s in london)
    assert o.repertoire_lines({**o.parse(pgn)[0], "color": None}) == []        # no side: nothing to add


def test_reply_to_a_sideline_counts_by_position():
    """'Prepare a reply' is done once my repertoire has a move in the position after the opponent's move, whatever
    move order my line takes to reach it (1.e4 c6 2.Nc3 d5 3.d4 or 1.d4 c6 2.e4 d5 3.Nc3)."""
    from analysis import followups
    con = sqlite3.connect(":memory:")
    con.row_factory = sqlite3.Row
    con.execute("CREATE TABLE repertoire (color TEXT, path TEXT, name TEXT, created_at TEXT)")
    after_e4_c6 = "rnbqkbnr/pp1ppppp/2p5/8/4P3/8/PPPP1PPP/RNBQKBNR w KQkq - 0 2"
    con.execute("INSERT INTO repertoire VALUES ('black', 'd2d4 c7c6 b1c3 d7d5', NULL, '2026-01-01')")
    assert not followups.reply_added(con, "black", after_e4_c6, "b1c3")   # 1.d4 c6 2.Nc3 is another position
    con.execute("INSERT INTO repertoire VALUES ('black', 'e2e4 c7c6 b1c3 d7d5', NULL, '2026-01-01')")
    assert followups.reply_added(con, "black", after_e4_c6, "b1c3")


def test_lichess_study_links():
    from analysis import opening_studies as o
    assert o.STUDY_URL.search("https://lichess.org/study/AbCdEfGh").groups() == ("AbCdEfGh", None)
    assert o.STUDY_URL.search("lichess.org/study/AbCdEfGh/12345678#3").groups() == ("AbCdEfGh", "12345678")
    import pytest
    with pytest.raises(ValueError):
        o.fetch_lichess("https://lichess.org/@/someone")


def _after(moves):
    import chess
    b = chess.Board()
    for u in moves:
        b.push_uci(u)
    return b


def _london_compare(line):
    """A stand-in for the engine's comparison: Nf3 before e3 allows Ne4 (2 pawns), c3 before e3 costs a pawn."""
    bad = _after(line[:4] + ["g1f3"]).epd()
    at_e3 = _after(line[:4]).epd()

    def cmp(board, ucis):
        out = []
        for u in ucis:
            b = board.copy(stack=False)
            b.push_uci(u)
            cp = -200 if b.epd() == bad else -100 if u == "c2c3" and board.epd() == at_e3 else 0
            out.append({"uci": u, "cp": cp, "mate": None, "pv": [u, "f6e4"] if b.epd() == bad else [u]})
        return out
    return cmp


def test_move_orders_in_a_line_are_graded():
    """My next moves in any order that comes back to the line; one engine comparison grades each choice."""
    from analysis import rep_prep
    line = "d2d4 d7d5 c1f4 g8f6 e2e3 e7e6 g1f3 c7c5 c2c3".split()
    states = rep_prep.order_states(line, "white")
    g = rep_prep.grade(states, line, "white", _london_compare(line))
    k = lambda moves: rep_prep.state_key(len(moves), _after(moves))
    at_e3 = g[k(line[:4])]
    assert at_e3["on_line"] and at_e3["prefer"] == "e2e3" and at_e3["moves"]["e2e3"]["tier"] == "line"
    nf3 = at_e3["moves"]["g1f3"]
    assert (nf3["tier"], nf3["loss"], nf3["reply"], nf3["reply_uci"]) == ("slip", 200, "Ne4", "f6e4")
    assert (at_e3["moves"]["c2c3"]["tier"], at_e3["moves"]["c2c3"]["loss"]) == ("loose", 100)
    # c3 first, then either of e3 and Nf3: both come back to the line (two reorderings in a row)
    off = g[k(line[:4] + ["c2c3", "e7e6"])]
    assert not off["on_line"] and set(off["moves"]) == {"e2e3", "g1f3"} and off["prefer"] == "e2e3"
    # another order for my first two moves is noted (1.Nf3 d5 2.d4 Nf6 3.Bf4 comes back)
    first = g[k([])]["moves"]
    assert first["g1f3"]["opening"] and not first["d2d4"]["opening"]
    # not compared by the engine yet: accepted as unchecked; a position with one way on needs no comparison
    g0 = rep_prep.grade(states, line, "white", lambda board, ucis: None)
    assert g0[k(line[:4])]["moves"]["g1f3"]["tier"] == "unchecked"
    assert all(m["loss"] == 0 for s in g0.values() if len(s["moves"]) == 1 for m in s["moves"].values() if m["tier"] != "line")


def test_every_accepted_order_keeps_a_way_back():
    """From any state, any of its moves and the line's next opponent move lead to another state or the line's end."""
    import chess
    from analysis import rep_prep
    for line, color in (("d2d4 d7d5 c1f4 g8f6 e2e3 e7e6 g1f3 c7c5 c2c3 b8c6 b1d2 f8d6".split(), "white"),
                        ("d2d4 c7c6 c2c4 d7d5 g1f3 g8f6 e2e3 c8f5 b1c3 e7e6 f3h4 f5g6".split(), "black")):
        states = rep_prep.order_states(line, color)
        end = _after(line).epd()
        for s in states.values():
            for u in s["moves"]:
                b = chess.Board()
                b.set_epd(s["epd"])
                b.push_uci(u)
                p = s["ply"] + 1
                if p < len(line):
                    mv = chess.Move.from_uci(line[p])
                    assert mv in b.legal_moves, (s, u)
                    b.push(mv)
                    p += 1
                assert rep_prep.state_key(p, b) in states or (p == len(line) and b.epd() == end), (s, u)


def test_key_and_flexible_moves_in_a_line():
    """Costly orders make a key move, fine ones a flexible one; my first two moves are neither."""
    from analysis import rep_prep
    line = "d2d4 d7d5 c1f4 g8f6 e2e3 e7e6 g1f3 c7c5 c2c3".split()
    ev = lambda board, multi: {"cp": 0, "mate": None, "best": None, "lines": []}
    m = {x["san"]: x for x in rep_prep.line_moments(line, "white", ev, _london_compare(line))}
    assert m["d4"]["kind"] == m["Bf4"]["kind"] == "plain" and m["d4"]["alts"] == []   # they pick the opening
    assert m["e3"]["kind"] == "key" and "Nf3 first (before e3) allows Ne4" in m["e3"]["why"]
    assert [a["san"] for a in m["e3"]["alts"]] == ["c3"] and [b["san"] for b in m["e3"]["bad"]] == ["Nf3"]
    assert m["Nf3"]["kind"] == "flexible" and [a["san"] for a in m["Nf3"]["alts"]] == ["c3"]
    assert m["c3"]["kind"] == "plain"                           # last move: nothing to reorder
    none = lambda board, ucis: None
    # the only good move: the engine's second choice is far worse (but recaptures never count)
    def ev2(board, multi):
        lines = [{"uci": "d2d4", "cp": 30, "mate": None}, {"uci": "a2a3", "cp": -200, "mate": None}] if multi else []
        return {"cp": 0, "mate": None, "best": None, "lines": lines}
    assert rep_prep.line_moments(["d2d4"], "white", ev2, none)[0]["kind"] == "key"
    rec = "e2e4 d7d5 e4d5 d8d5".split()
    def ev3(board, multi):
        lines = [{"uci": "d8d5", "cp": 0, "mate": None}, {"uci": "g8f6", "cp": 300, "mate": None}] if multi else []
        return {"cp": 0, "mate": None, "best": None, "lines": lines}
    assert [x["kind"] for x in rep_prep.line_moments(rec, "black", ev3, none)] == ["plain", "plain"]


def test_gaps_rank_unprepared_replies_and_skip_transpositions():
    import chess
    from analysis import rep_prep
    con = sqlite3.connect(":memory:")
    con.row_factory = sqlite3.Row
    con.execute("CREATE TABLE repertoire (id INTEGER PRIMARY KEY, color TEXT, path TEXT, name TEXT, created_at TEXT)")
    con.execute("CREATE TABLE games (id TEXT, my_color TEXT)")
    con.execute("CREATE TABLE moves (game_id TEXT, epd_before TEXT, uci TEXT, is_mine INT)")
    con.executemany("INSERT INTO repertoire (color, path) VALUES ('black', ?)", [("e2e4 c7c6 d2d4 d7d5",), ("d2d4 c7c6",)])
    start = chess.Board().epd()
    con.executemany("INSERT INTO games VALUES (?, 'black')", [("g1",), ("g2",), ("g3",), ("g4",)])
    con.execute("INSERT INTO moves VALUES ('g1', ?, 'c2c4', 0)", (start,))
    def at(moves):
        b = chess.Board()
        for u in moves.split():
            b.push_uci(u)
        return b.epd()
    mv = lambda **k: {"moves": [{"uci": u, "white": n, "draws": 0, "black": 0} for u, n in k.items()]}
    club = {start: mv(e2e4=50, d2d4=40, c2c4=10), at("d2d4 c7c6"): mv(e2e4=30, c2c4=70),
            at("e2e4 c7c6"): mv(d2d4=60, b1c3=40)}
    g = rep_prep.gaps(con, "black", club=lambda b: club.get(b.epd()))
    found = {x["label"]: x for x in g["gaps"]}
    assert "2.e4" not in found                                   # 1.d4 c6 2.e4 is my Caro-Kann
    assert found["2.Nc3"]["club_pct"] == 20.0 and found["2.Nc3"]["kind"] == "hole"   # 50% reach x 40%
    assert found["2.c4"]["club_pct"] == 28.0                     # 40% x 70%
    assert found["1.c4"]["mine"] == 1 and found["1.c4"]["club_pct"] == 10.0
    assert [x["label"] for x in g["gaps"]] == ["1.c4", "2.c4", "2.Nc3"]     # 1.c4: 1 of my 4 games and 10% of club games


# ---------------------------------------------------------------- endgame drills: K+P v K solver and the square
def test_kpk_solver_knows_the_textbook_results():
    from analysis import kpk
    cases = {
        "8/8/8/7k/2P5/8/8/7K b - - 0 1": ("draw", chess.BLACK),     # steps into the square
        "8/8/8/7k/2P5/8/8/7K w - - 0 1": ("win", chess.WHITE),      # the pawn runs first
        "8/4k3/8/4K3/4P3/8/8/8 b - - 0 1": ("win", chess.WHITE),    # opposition, Black to move
        "8/4k3/8/4K3/4P3/8/8/8 w - - 0 1": ("draw", chess.WHITE),
        "7k/8/6K1/7P/8/8/8/8 b - - 0 1": ("draw", chess.BLACK),     # rook's pawn, the corner
        "8/8/8/8/8/6k1/1P6/K7 b - - 0 1": ("loss", chess.BLACK),    # the white king escorts it
        "3K4/8/4k3/8/1P6/8/8/8 w - - 0 1": ("win", chess.WHITE),    # Kc7 shoulders the black king
        "8/8/8/8/8/2k5/1p6/1K6 w - - 0 1": ("loss", chess.WHITE),   # a black pawn (solved mirrored)
    }
    for fen, (want, color) in cases.items():
        assert kpk.outcome(chess.Board(fen), color) == want, fen
    assert kpk.outcome(chess.Board("8/8/8/8/8/2k5/1q6/1K6 w - - 0 1"), chess.WHITE) is None


def test_square_count_is_turn_aware():
    b = chess.Board("8/8/8/7k/2P5/8/8/7K b - - 0 1")
    pawn = chess.parse_square("c4")
    assert endgame_drills.square_margin(b, pawn, chess.BLACK) == 0      # Black to move: just in time (Kg5)
    b.turn = chess.WHITE
    assert endgame_drills.square_margin(b, pawn, chess.BLACK) == 1      # White to move: a move short
    assert endgame_drills.queening_moves(chess.parse_square("b2"), chess.WHITE) == 5
    assert endgame_drills.queening_moves(chess.parse_square("b3"), chess.WHITE) == 5
    assert endgame_drills.queening_moves(chess.parse_square("g7"), chess.BLACK) == 5


def test_square_scenarios_build_the_positions_they_promise():
    from analysis import kpk
    rng = random.Random(3)
    seen = {s: 0 for s in endgame_drills.SQUARE_SCENARIOS}
    for _ in range(600):
        scenario = rng.choice(list(endgame_drills.SQUARE_SCENARIOS))
        made = endgame_drills.square_board(rng, scenario, rng.choice([True, False]))
        if made is None:
            continue
        b, defender = made
        assert b.is_valid() and not b.is_game_over(), b.fen()
        atk = not defender
        pawn = next(iter(b.pieces(chess.PAWN, atk)))
        margin = endgame_drills.square_margin(b, pawn, defender)
        ak = b.king(atk)
        if scenario == "count":
            assert -1 <= margin <= 2 and chess.square_distance(ak, pawn) >= 4
        elif scenario in ("shoulder", "escort"):
            assert margin <= 0                       # in time by the count; the other king is what's in question
            assert kpk.is_kpk(b)
        else:
            assert margin >= 1 and len(b.pieces(chess.PAWN, defender)) == 1
        seen[scenario] += 1
    assert all(n > 20 for n in seen.values()), seen


def test_square_explanation_only_mentions_the_double_step_from_the_start():
    b = chess.Board("8/8/8/8/8/1P6/8/K5k1 w - - 0 1")       # b3: 5 moves, but no jump
    d = endgame_drills.describe_square(b, chess.BLACK, "count", "loss")
    assert "jump" not in d["explanation"] and "5 moves" in d["explanation"]
    b = chess.Board("8/8/8/8/8/8/1P6/K5k1 w - - 0 1")
    assert "jump two" in endgame_drills.describe_square(b, chess.BLACK, "count", "loss")["explanation"]


def _drill_db():
    from analysis.common import SCHEMA
    con = sqlite3.connect(":memory:")
    con.row_factory = sqlite3.Row
    con.executescript(SCHEMA)
    return con


def test_king_and_pawn_drills_work_without_the_tablebase(monkeypatch):
    from analysis import tablebase
    monkeypatch.setattr(tablebase, "probe", lambda con, b: None)      # offline: everything comes from the solver
    con = _drill_db()
    critical = 0
    for seed in range(12):
        for topic in ("kp", "rookpawn"):
            item = endgame_drills.drill_item(con, topic, seed=seed)
            assert item and item["kind"] == "judge", (topic, seed)
            meta = con.execute("SELECT meta FROM endgame_generated WHERE id=?", (item["id"],)).fetchone()[0]
            critical += "Who moves decides it" in meta
    assert critical >= 8          # most of them are positions where the move decides the result
    for seed in range(8):         # the square too (a Réti question needs the tablebase, so it falls back offline)
        item = endgame_drills.drill_item(con, "square", seed=seed)
        assert item and item["side"] in ("white", "black"), seed


def test_square_weights_favour_the_kinds_i_get_wrong():
    import json
    con = _drill_db()
    for i, (scenario, ok) in enumerate([("reti", 0), ("reti", 0), ("count", 1), ("count", 1)]):
        con.execute("INSERT INTO endgame_generated (id, family, kind, fen, goal, meta) VALUES (?,?,?,?,?,?)",
                    (f"q{i}", "square", "quiz", "8/8/8/8/8/8/8/8 w - - 0 1", "yes", json.dumps({"scenario": scenario})))
        con.execute("INSERT INTO endgame_quiz_attempts (quiz_id, family, answer, correct) VALUES (?,?,?,?)",
                    (f"q{i}", "square", "Yes", ok))
    w = endgame_drills.square_weights(con)
    base = endgame_drills.SQUARE_SCENARIOS
    assert w["reti"] == 3 * base["reti"] and w["count"] == base["count"] and w["shoulder"] == base["shoulder"]


def test_other_endgame_generators_vary_what_decides_the_result():
    rng = random.Random(5)
    races, rook_files, behind, philidor_ranks = [], set(), 0, set()
    for _ in range(3000):
        b = endgame_drills.gen_board("race", rng)
        if b:
            nw = min(endgame_drills.queening_moves(p, chess.WHITE) for p in b.pieces(chess.PAWN, chess.WHITE))
            nb = min(endgame_drills.queening_moves(p, chess.BLACK) for p in b.pieces(chess.PAWN, chess.BLACK))
            races.append(abs(nw - nb) <= 1)
        b = endgame_drills.gen_board("lucena", rng)
        if b:
            assert b.is_valid() and not b.is_check()
            pawn, pc = endgame_drills._pawn_of(b)
            rook = next(iter(b.pieces(chess.ROOK, not pc)))
            rook_files.add(abs(chess.square_file(rook) - chess.square_file(pawn)))
            behind += chess.square_file(rook) == chess.square_file(pawn)
        b = endgame_drills.gen_board("philidor", rng)
        if b:
            pawn, pc = endgame_drills._pawn_of(b)
            rook = next(iter(b.pieces(chess.ROOK, not pc)))
            philidor_ranks.add(endgame_drills._rel_rank(rook, not pc))
            assert endgame_drills._rel_rank(pawn, pc) in (4, 5, 6)
    assert sum(races) / len(races) > 0.85                 # close races
    assert {0, 1, 2, 3, 4} <= rook_files and behind        # short side, long side and behind
    assert {1, 3} <= philidor_ranks                        # passive and the Philidor rank


def test_opposition_and_race_count_texts():
    b = chess.Board("8/4k3/8/4K3/4P3/8/8/8 w - - 0 1")
    assert "direct opposition" in endgame_drills.opposition(b) and "White has to give way" in endgame_drills.opposition(b)
    assert endgame_drills.opposition(chess.Board("4k3/8/8/8/4K3/4P3/8/8 b - - 0 1")).startswith("The kings stand in distant")
    assert endgame_drills.opposition(chess.Board("8/3k4/8/4K3/4P3/8/8/8 w - - 0 1")) is None
    race = chess.Board("8/8/7k/6p1/8/8/2PK4/8 w - - 0 1")
    text = endgame_drills.describe_race(race, None)
    assert "(c2) needs 5 moves" in text and "(g5) needs 4 moves" in text and "Black queens first, just" in text


def test_queen_against_pawn_is_judged_for_the_queens_side():
    b = chess.Board("8/8/5Q2/6K1/8/8/7p/6k1 w - - 0 1")
    d = endgame_drills.describe("qp", b, "win")
    assert d["answer"] == "Win" and d["task_color"] == chess.WHITE and "White's king is 3 moves from the pawn" in d["explanation"]
    assert endgame_drills.describe("qp", b, "draw")["task_color"] == chess.BLACK


def test_mate_limit_and_stored_details_stay_current():
    assert endgame_drills.mate_limit(8) == 12 and endgame_drills.mate_limit(14) == 21
    con = _drill_db()
    a = endgame_drills._store(con, "mate_kq", "play", "8/8/8/3k4/8/8/8/KQ6 w - - 0 1", "mate", {})
    b = endgame_drills._store(con, "mate_kq", "play", "8/8/8/3k4/8/8/8/KQ6 w - - 0 1", "mate", {"max_moves": 13})
    assert a == b and con.execute("SELECT meta FROM endgame_generated WHERE id=?", (a,)).fetchone()[0] == '{"max_moves": 13}'


def test_a_test_play_out_proves_my_answer_not_the_right_one(monkeypatch):
    from analysis import tablebase
    W, B = chess.WHITE, chess.BLACK
    ct = endgame_drills.claim_task
    assert ct("square", "Yes", B, "draw", "No") == (W, "win")       # said the pawn queens: play the pawn's side
    assert ct("square", "No", W, "win", "Yes") == (B, "draw")       # said it holds: defend
    assert ct("kp", "Draw", B, "draw", "Win") == (W, "win")
    assert ct("kp", "Win", W, "win", "Draw") == (B, "draw")
    assert ct("race", "White wins", W, "win", "Draw") == (B, "draw")
    assert ct("race", "Draw", B, "draw", "White wins") == (W, "win")
    assert ct("kp", "Win", W, "win", "Win") == (W, "win")

    monkeypatch.setattr(tablebase, "probe", lambda con, b: None)
    con = _drill_db()
    item = endgame_drills.drill_item(con, "kp", seed=4)
    row = con.execute("SELECT * FROM endgame_generated WHERE id=?", (item["id"],)).fetchone()
    import json
    meta = json.loads(row["meta"])
    wrong = "Draw" if meta["answer"] == "Win" else "Win"
    sid, color, goal = endgame_drills.proof_play(con, row, wrong)
    assert sid != meta["play_id"] and goal == ("draw" if wrong == "Draw" else "win")
    play = con.execute("SELECT * FROM endgame_generated WHERE id=?", (sid,)).fetchone()
    assert chess.Board(play["fen"]).turn == color
    if goal == "win":                 # a win that isn't there ends after a few moves, not 40
        assert json.loads(play["meta"])["max_moves"] == endgame_drills.PROOF_MOVES
    assert endgame_drills.proof_play(con, row, meta["answer"])[0] == meta["play_id"]


def test_trapped_piece_includes_a_piece_taken_on_its_only_escape_square():
    from analysis import motifs
    # 8...c4: the d3 bishop's only move is Bxc4, and dxc4 wins it
    assert "trappedPiece" in motifs.tag("r1bqk2r/pp3ppp/2n1pn2/2pp4/3PP3/P1PB1P2/2P1N1PP/R1BQK2R b KQkq - 2 8",
                                        ["c5c4", "d3c4", "d5c4"])
    # 4.c3: the d4 knight has no safe square, Nc6 dxc6
    assert "trappedPiece" in motifs.tag("r1bqkbnr/pppp1ppp/8/3Pp3/3nP3/8/PPP2PPP/RNBQKBNR w KQkq - 1 4",
                                        ["c2c3", "d4c6", "d5c6"])
    # not trapped: a piece that blocks a check, and a fork
    assert "trappedPiece" not in motifs.tag("5r1k/p1p3pp/Q7/3p3q/3P4/2B5/PP4RP/6K1 b - - 0 27",
                                            ["h5d1", "c3e1", "d1e1", "a6f1", "f8f1"])
    assert "trappedPiece" not in motifs.tag("r2qkbnr/ppp1pppp/6b1/8/1npP2P1/2N1P3/PP3PBP/R1BQK1NR w KQkq - 3 7",
                                            ["d1a4", "c7c6", "a4b4"])


def test_stored_puzzles_are_retagged_once_per_tagger_version():
    import json
    from analysis import motifs
    con = sqlite3.connect(":memory:")
    con.execute("CREATE TABLE plan_settings (key TEXT PRIMARY KEY, value TEXT NOT NULL)")
    con.execute("CREATE TABLE puzzles (id TEXT PRIMARY KEY, fen TEXT, line TEXT, motifs TEXT)")
    con.execute("INSERT INTO puzzles VALUES ('p', 'r1bqk2r/pp3ppp/2n1pn2/2pp4/3PP3/P1PB1P2/2P1N1PP/R1BQK2R b KQkq - 2 8', "
                "'[\"c5c4\", \"d3c4\", \"d5c4\"]', '[\"quietMove\"]')")
    assert motifs.retag_stored(con) == 1
    assert "trappedPiece" in json.loads(con.execute("SELECT motifs FROM puzzles").fetchone()[0])
    con.execute("UPDATE puzzles SET motifs='[]'")
    assert motifs.retag_stored(con) == 0      # already at this version


def _safety_db(tmp_path):
    """A game where my 21.Qh5?? hangs the queen to ...Nxh5, with cached evals so no engine is needed."""
    import json
    from analysis.common import connect
    con = connect(tmp_path / "t.db")
    before = chess.Board("6k1/8/5n2/8/8/8/5PPP/3Q2K1 w - - 0 21")
    mine, theirs = chess.Move.from_uci("d1h5"), chess.Move.from_uci("f6h5")
    after = before.copy(); after.push(mine)
    final = after.copy(); final.push(theirs)
    con.execute("INSERT INTO games (id, date, my_color, opponent, time_control) VALUES ('g', '2026-12-01', 'white', 'x', '600+0')")
    for ply, b, mv, is_mine in ((41, before, mine, 1), (42, after, theirs, 0)):
        nb = b.copy(); nb.push(mv)
        con.execute("INSERT INTO moves (game_id, ply, san, uci, fen_before, epd_before, epd_after, is_mine) VALUES (?,?,?,?,?,?,?,?)",
                    ("g", ply, b.san(mv), mv.uci(), b.fen(), b.epd(), nb.epd(), is_mine))
    con.execute("""INSERT INTO puzzles (id, game_id, ply, source, found, fen, solver, line, prev_uci, motifs)
                   VALUES ('g-42', 'g', 42, 'opponent', 1, ?, 'black', '["f6h5"]', 'd1h5', '["hangingPiece"]')""", (after.fen(),))
    ev = lambda epd, cp, best, pv: con.execute(
        "INSERT INTO evals (epd, cp, best_uci, multipv, nodes) VALUES (?,?,?,?,1)",
        (epd, cp, best, json.dumps([{"uci": best, "cp": cp, "mate": None, "pv": pv}])))
    ev(before.epd(), 500, "d1d8", ["d1d8", "g8g7"])
    ev(after.epd(), -400, "f6h5", ["f6h5", "g2g3"])
    ev(final.epd(), -400, "g2g3", ["g2g3"])
    con.commit()
    return con


def test_blunder_check_grades_the_punishing_reply(tmp_path):
    from analysis import safety
    con = _safety_db(tmp_path)
    assert ("g", 41) in safety.unsafe_keys(con)
    item = safety.safety_position(con)
    assert item["move"]["san"] == "Qh5" and item["fen"].startswith("6k1/8/5n2")
    r = safety.safety_answer(con, "g", 41, True, "f6h5", 4.0)
    assert r["unsafe"] and r["correct"] and r["reply"]["ok"]
    assert r["reply"]["answer"] == "g3"                               # what I'd play against the reply
    assert r["line_san"] == ["Nxh5"] and r["better"]["san"] == "Qd8+" and r["opponent_found"]
    r = safety.safety_answer(con, "g", 41, False, None, 2.0)          # called it safe: wrong
    assert r["unsafe"] and not r["correct"]
    assert safety.summary(con)["safety"]["missed_blunders"] == 1


def test_scan_counts_pieces_not_pawns(tmp_path):
    from analysis import safety
    # the e5 knight is attacked by the d4 pawn and the d3 bishop by the knight; the h7 pawn hangs to the bishop but
    # pawns don't count
    b = chess.Board("4k3/7p/8/4n3/3P4/3B4/8/4K3 w - - 0 1")
    assert sorted(chess.square_name(s) for s in safety.hanging_pieces(b)) == ["d3", "e5"]


def test_drill_positions_dont_repeat_in_a_session(tmp_path, monkeypatch):
    from analysis import safety
    from analysis.common import connect
    con = connect(tmp_path / "t.db")
    full = "r1bqkbnr/pppp1ppp/2n5/4p3/4P3/5N2/PPPP1PPP/RNBQKB1R w KQkq - 0 1"
    pawns = "4k3/pppp4/8/8/8/8/4PPPP/4K3 w - - 0 1"
    con.execute("INSERT INTO games (id, date, my_color) VALUES ('a', '2026.01.01', 'white')")
    cols = {r[1] for r in con.execute("PRAGMA table_info(moves)")}
    for ply, fen in ((20, full), (22, full), (40, full), (60, pawns), (61, pawns)):
        row = {"game_id": "a", "ply": ply, "fen_before": fen, "uci": "e2e3", "san": "e3", "is_mine": 1,
               "epd_before": f"b{ply}", "epd_after": f"a{ply}", "color": "white"}
        row = {k: v for k, v in row.items() if k in cols}
        con.execute(f"INSERT INTO moves ({','.join(row)}) VALUES ({','.join('?' * len(row))})", list(row.values()))
    # a miss from yesterday, and one in a pawn ending
    for ply in (20, 60):
        con.execute("""INSERT INTO scan_attempts (game_id, ply, hanging, picked, missed_mine, missed_theirs, extra, correct, ts)
                       VALUES ('a', ?, '[]', '[]', 0, 0, 1, 0, datetime('now', '-2 days'))""", (ply,))
    con.commit()
    for _ in range(20):
        assert safety.scan_position(con)["ply"] == 20                      # the due miss first, never the pawn ending
        # the next one is fetched before the first is answered: not the same again, nor two plies later
        assert safety.scan_position(con, {("a", 20)})["ply"] == 40
    assert safety.scan_position(con, {("a", 20), ("a", 40)})["ply"] == 20  # all shown: start over

    # the blunder check: two misses due, never the one already on the board
    monkeypatch.setattr(safety, "unsafe_keys", lambda con: {("a", 20): {}, ("a", 40): {}})
    monkeypatch.setattr(safety, "_safety_item", lambda con, gid, ply: {"ply": ply})
    for _ in range(20):
        assert safety.safety_position(con, {("a", 20)})["ply"] == 40


def test_master_notes_mark_a_slip_and_the_better_move(tmp_path):
    import json
    from analysis import master_notes as mn
    from analysis.common import connect
    con = connect(tmp_path / "m.db")
    b = chess.Board("6k1/8/5n2/8/8/8/5PPP/3Q2K1 w - - 0 1")
    moves = []
    for u in ("d1h5", "f6h5"):
        mv = chess.Move.from_uci(u)
        moves.append({"ply": len(moves) + 1, "san": b.san(mv), "uci": u, "fen_before": b.fen(), "notes": []})
        b.push(mv)
    lines = {moves[0]["fen_before"]: [("d1d8", 500, ["d1d8", "g8g7"]), ("d1d4", 450, ["d1d4"])],
             moves[1]["fen_before"]: [("f6h5", -400, ["f6h5", "g2g3"]), ("g8f8", 900, ["g8f8"])],
             b.fen(): [("g2g3", -400, ["g2g3"])]}
    for fen, ls in lines.items():
        con.execute("INSERT INTO evals (epd, cp, best_uci, multipv) VALUES (?,?,?,?)",
                    (chess.Board(fen).epd(), ls[0][1], ls[0][0],
                     json.dumps([{"uci": u, "cp": cp, "mate": None, "pv": pv} for u, cp, pv in ls])))
    a = mn.annotate(con, moves, 0)
    slip, punish = a["moves"][1], a["moves"][2]
    assert slip["symbol"] == "??" and slip["kind"] == "mistake" and "Qd8+" in slip["notes"][-1]
    # taking the queen is the reply that punishes it (a recapture on h5, so not an "only move" though)
    assert punish["key"] and punish["kind"] == "tactic" and "Punishes the previous move." in punish["notes"]
    assert len(a["curve"]) == 2 and a["curve"][0] < 20


def test_repertoire_edits_extend_remove_replace_and_undo():
    from analysis import repertoire as rp
    from datetime import date
    import pytest
    con = _drill_db()
    L = lambda s: s.split()
    ids = lambda: {r["path"]: r["id"] for r in con.execute("SELECT id, path FROM repertoire WHERE color='black'")}
    a = rp.save_line(con, "black", L("e2e4 c7c6"))
    rp.drill_result(con, a["id"], True)                                       # a drill record, due in a few days
    # a longer line grows the shorter one in place, keeping its drill record, due again today
    b = rp.save_line(con, "black", L("e2e4 c7c6 d2d4 d7d5"))
    assert b["id"] == a["id"] and b["extended"] == "e4 c6" and list(ids()) == ["e2e4 c7c6 d2d4 d7d5"]
    d = con.execute("SELECT streak, due FROM repertoire_drill WHERE rep_id=?", (a["id"],)).fetchone()
    assert d["streak"] == 1 and d["due"] == date.today().isoformat()
    rp.undo_edit(con, b["undo"])
    assert list(ids()) == ["e2e4 c7c6"] and con.execute("SELECT due FROM repertoire_drill").fetchone()["due"] > date.today().isoformat()
    rp.save_line(con, "black", L("e2e4 c7c6 d2d4 d7d5"))
    rp.save_line(con, "black", L("e2e4 c7c6 g1f3 d7d5"))
    rp.save_line(con, "black", L("d2d4 c7c6"))
    with pytest.raises(ValueError):
        rp.save_line(con, "black", L("e2e4 c7c6 d2d4"))                       # ends on their move
    # removing their move 3.Nf3 keeps the rest; removing 3.d4 too leaves 1.e4 c6 as a line
    r = rp.remove_through(con, "black", L("e2e4 c7c6 g1f3"))
    assert r["removed"] == ["e4 c6 Nf3 d5"] and r["kept"] is None
    r = rp.remove_through(con, "black", L("e2e4 c7c6 d2d4"))
    assert r["kept"] == "e4 c6" and sorted(ids()) == ["d2d4 c7c6", "e2e4 c7c6"]
    rp.undo_edit(con, r["undo"])
    assert sorted(ids()) == ["d2d4 c7c6", "e2e4 c7c6 d2d4 d7d5"]
    with pytest.raises(LookupError):
        rp.remove_through(con, "black", L("e2e4 e7e5"))
    # changing my move: 3...d5 becomes 3...e6, the lines through d5 go
    rp.save_line(con, "black", L("e2e4 c7c6 d2d4 d7d5 b1c3 d5e4"))          # grows the d5 line
    rp.save_line(con, "black", L("e2e4 c7c6 d2d4 d7d5 e4e5 c8f5"))
    r = rp.replace_move(con, "black", L("e2e4 c7c6 d2d4 d7d5"), L("e2e4 c7c6 d2d4 e7e6"))
    assert sorted(r["removed"]) == ["e4 c6 d4 d5 Nc3 dxe4", "e4 c6 d4 d5 e5 Bf5"] and r["added"] == "e4 c6 d4 e6"
    assert sorted(ids()) == ["d2d4 c7c6", "e2e4 c7c6 d2d4 e7e6"]
    with pytest.raises(ValueError):
        rp.replace_move(con, "black", L("e2e4 c7c6 d2d4 e7e6"), L("e2e4 c7c6 g1f3 e7e6"))   # not at the same move
    rp.undo_edit(con, r["undo"])
    assert sorted(ids()) == ["d2d4 c7c6", "e2e4 c7c6 d2d4 d7d5 b1c3 d5e4", "e2e4 c7c6 d2d4 d7d5 e4e5 c8f5"]



def _san_path(sans: str) -> list[str]:
    b, out = chess.Board(), []
    for san in sans.split():
        mv = b.parse_san(san)
        out.append(mv.uci())
        b.push(mv)
    return out


def test_repertoire_chapters_split_at_their_choices_follow_transpositions_and_gather_small_ones(monkeypatch):
    from analysis import rep_chapters as rc
    from analysis import repertoire as rp
    monkeypatch.setattr(rc, "MAX_LINES", 3)
    con = _drill_db()
    for sans in ["e4 c6 d4 d5 Nc3 dxe4", "e4 c6 d4 d5 e5 Bf5", "e4 c6 d4 d5 exd5 cxd5",      # Caro-Kann, 2.d4
                 "e4 c6 Nf3 d5 exd5 cxd5", "e4 c6 Nf3 d5 Nc3 Bg4",                           # Caro-Kann, 2.Nf3
                 "d4 c6 e4 d5 Nc3 dxe4",                                                     # 2.d4 by another order
                 "d4 c6 c4 d5", "d4 c6 Bf4 d5", "d4 c6 e3 d5"]:                              # small ones after 1.d4 c6
        rp.save_line(con, "black", _san_path(sans), chapter="x")                             # no automatic chapter yet
    con.execute("UPDATE repertoire SET chapter=NULL")
    san = {r["id"]: r["san_line"] for r in con.execute("SELECT id, san_line FROM repertoire")}
    groups = {g["title"]: sorted(san[i] for i in g["ids"]) for g in rc.auto_groups(con, "black")}
    assert groups["2.d4"] == ["d4 c6 e4 d5 Nc3 dxe4", "e4 c6 d4 d5 Nc3 dxe4", "e4 c6 d4 d5 e5 Bf5", "e4 c6 d4 d5 exd5 cxd5"]
    assert groups["2.Nf3"] == ["e4 c6 Nf3 d5 Nc3 Bg4", "e4 c6 Nf3 d5 exd5 cxd5"]
    assert groups["Other replies · 2.Bf4, 2.c4, 2.e3"] == ["d4 c6 Bf4 d5", "d4 c6 c4 d5", "d4 c6 e3 d5"]
    # every line gets a chapter; the listing keeps a line before its continuations and marks what's new in each
    assert rc.assign_missing(con, "black") == 9
    chs = {c["name"]: c for c in rc.chapters(con, "black")}
    first = chs["2.d4"]["lines"]
    assert [ln["san_line"] for ln in first] == ["e4 c6 d4 d5 Nc3 dxe4", "e4 c6 d4 d5 exd5 cxd5", "e4 c6 d4 d5 e5 Bf5",
                                                "d4 c6 e4 d5 Nc3 dxe4"]
    assert [ln["shared"] for ln in first][:3] == [0, 4, 4] and all(ln["status"] == "new" and ln["is_due"] for ln in first)
    assert chs["2.d4"]["start_san"] == "e4 c6 d4 d5" and chs["2.d4"]["new"] == 4


def test_repertoire_chapters_keep_names_through_edits_and_every_change_can_be_undone():
    from analysis import rep_chapters as rc
    from analysis import repertoire as rp
    con = _drill_db()
    a = rp.save_line(con, "black", _san_path("e4 c6 d4 d5"))
    b = rp.save_line(con, "black", _san_path("e4 c6 Nf3 d5"))
    chapter = lambda i: con.execute("SELECT chapter FROM repertoire WHERE id=?", (i,)).fetchone()[0]
    assert chapter(a["id"]) and chapter(a["id"]) == chapter(b["id"])                   # one small group: one chapter
    r = rc.rename(con, "black", chapter(a["id"]), "Caro-Kann")
    assert chapter(a["id"]) == chapter(b["id"]) == "Caro-Kann"
    # a new line joins the chapter its neighbours are in; a longer line keeps its chapter; so does a changed move
    c = rp.save_line(con, "black", _san_path("e4 c6 Nc3 d5"))
    assert chapter(c["id"]) == "Caro-Kann"
    m = rc.move_lines(con, [b["id"]], "Two Knights")
    rp.save_line(con, "black", _san_path("e4 c6 Nf3 d5 exd5 cxd5"))
    assert chapter(b["id"]) == "Two Knights"
    x = rp.replace_move(con, "black", _san_path("e4 c6 Nf3 d5"), _san_path("e4 c6 Nf3 e6"))
    assert chapter(x["id"]) == "Two Knights"
    rp.undo_edit(con, x["undo"])
    assert chapter(b["id"]) == "Two Knights"
    rp.undo_edit(con, m["undo"])
    assert chapter(b["id"]) == "Caro-Kann"
    g = rc.regroup(con, "black")
    assert chapter(a["id"]) != "Caro-Kann"
    rp.undo_edit(con, g["undo"])
    assert chapter(a["id"]) == "Caro-Kann"
    rp.undo_edit(con, r["undo"])
    assert chapter(a["id"]) not in ("Caro-Kann", None)
    import pytest
    with pytest.raises(ValueError):
        rc.move_lines(con, [a["id"]], "  ")

def test_style_counts_trades_castling_and_forcing_moves_for_each_side():
    from analysis import style
    b, moves = chess.Board(), []
    for ply, san in enumerate("e4 e5 Nf3 Nc6 Bb5 a6 Bxc6 dxc6 O-O Bg4 h3 Bxf3 Qxf3".split(), 1):
        mv = b.parse_san(san)
        before = b.copy()
        b.push(mv)
        moves.append({"ply": ply, "uci": mv.uci(), "fen_before": before.fen(), "epd_before": before.epd(), "epd_after": b.epd()})
    f = style.game_features(moves, {}, chess.WHITE, "win")
    me, opp = f["me"], f["opp"]
    assert me["trades"] == 1 and me["b_for_n"] == 1          # Bxc6 dxc6: a bishop for a knight, started by me
    assert opp["trades"] == 1 and opp["b_for_n"] == 1        # ...Bxf3 Qxf3: a bishop for a knight, started by them
    assert me["castled_move"] == 5 and opp["castled_move"] is None
    assert me["forcing"] == 2 and opp["forcing"] == 2 and me["moves"] == 7 and opp["moves"] == 6
    assert me["score"] == 1.0 and opp["score"] == 0.0 and me["sacrifices"] == 0


def test_profile_finds_the_player_and_checks_a_token_before_keeping_it(tmp_path, monkeypatch):
    import urllib.error
    import pytest
    from analysis import common, profile
    monkeypatch.setattr(profile, "PROFILE", tmp_path / "profile.json")
    monkeypatch.delenv("LICHESS_TOKEN", raising=False)
    monkeypatch.setattr(profile, "ROOT", tmp_path)                     # no .env
    con = common.connect(tmp_path / "t.db")
    assert profile.username(con) is None and profile.token() is None
    # an install from before profiles: the player is the one in every game, saved once found
    for i, (w, b) in enumerate([("Alice", "bob"), ("carol", "alice"), ("ALICE", "dave")]):
        pgn = f'[White "{w}"]' + chr(10) + f'[Black "{b}"]' + chr(10) * 2 + "1. e4 *"
        con.execute("INSERT INTO games (id, date, pgn) VALUES (?, '2026-12-01', ?)", (f"g{i}", pgn))
    assert profile.username(con) == "Alice" and profile._load()["from"] == "games"
    # a token is checked with Lichess first; one of another account is refused while these are Alice's games
    accounts = {"lip_alicealicealice": {"username": "Alice", "id": "alice"}, "lip_bobbobbobbobbob": {"username": "Bob", "id": "bob"}}
    def get(tok):
        if tok not in accounts:
            raise urllib.error.HTTPError("u", 401, "no", {}, None)
        return accounts[tok]
    with pytest.raises(ValueError, match="start with lip_"):
        profile.connect_token(con, "nonsense", get)
    with pytest.raises(ValueError, match="didn't accept"):
        profile.connect_token(con, "lip_unknownunknown", get)
    with pytest.raises(ValueError, match="Bob's, but these are Alice's"):
        profile.connect_token(con, "lip_bobbobbobbobbob", get)
    assert profile.token() is None
    assert profile.connect_token(con, " lip_alicealicealice ", get) == {"username": "Alice"}
    assert profile.token() == "lip_alicealicealice" and profile.token_source() == "app"
    monkeypatch.setenv("LICHESS_TOKEN", "lip_fromtheenvironment")       # the environment wins
    assert profile.token() == "lip_fromtheenvironment" and profile.token_source() == "environment"
    monkeypatch.delenv("LICHESS_TOKEN")
    profile.forget_token()
    assert profile.token() is None and profile.username(con) == "Alice"


def _game_with_moves(con, gid: str, my_color: str, sans: str, opponent: str = "Rival") -> list[str]:
    """A game of mine with its moves (plies count from 1); returns the moves in uci."""
    con.execute("INSERT INTO games (id, date, my_color, opponent, speed, result) VALUES (?, '2026-12-01', ?, ?, 'rapid', 'loss')",
                (gid, my_color, opponent))
    b, out = chess.Board(), []
    for i, san in enumerate(sans.split(), start=1):
        mv = b.parse_san(san)
        fen = b.fen()
        epd = b.epd()
        mine = (b.turn == chess.WHITE) == (my_color == "white")
        b.push(mv)
        con.execute("INSERT INTO moves (game_id, ply, san, uci, fen_before, epd_before, epd_after, is_mine) VALUES (?,?,?,?,?,?,?,?)",
                    (gid, i, san, mv.uci(), fen, epd, b.epd(), int(mine)))
        out.append(mv.uci())
    return out


def _journal(con, gid: str, ply: int, played: str, best: str, category: str = "Opening misunderstandings",
             created_at: str = "2026-12-01 10:00:00") -> int:
    b = chess.Board()
    for u in [r[0] for r in con.execute("SELECT uci FROM moves WHERE game_id=? AND ply<? ORDER BY ply", (gid, ply))]:
        b.push_uci(u)
    p, q = b.parse_san(played), b.parse_san(best)
    cur = con.execute("""INSERT INTO journal (game_id, ply, fen, color, played_san, played_uci, best_san, best_uci, loss, category,
                         created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
                      (gid, ply, b.fen(), "white" if b.turn else "black", played, p.uci(), best, q.uci(), 15.0, category,
                       created_at))
    return cur.lastrowid


def test_opening_mistakes_are_fixed_in_the_repertoire_extend_replace_or_drill(tmp_path):
    from datetime import date
    from analysis import followups, rep_fixes as rf
    from analysis import repertoire as rp
    from analysis.common import connect
    con = connect(tmp_path / "t.db")
    line = rp.save_line(con, "black", _san_path("e4 c6 d4 d5"))
    rp.drill_result(con, line["id"], True)
    rp.drill_result(con, line["id"], True)
    chapter = con.execute("SELECT chapter FROM repertoire WHERE id=?", (line["id"],)).fetchone()[0]

    # extend: my line ended, and my mistake came later: the game's moves with the engine's move go into my lines
    _game_with_moves(con, "g1", "black", "e4 c6 d4 d5 e5 Bf5 Nf3 e6 Be2 Nd7")
    j1 = _journal(con, "g1", 10, "Nd7", "c5")
    _journal(con, "g1", 8, "e6", "e6", category="Hanging pieces")        # other categories aren't opening fixes
    f = rf.fix(con, j1)
    assert f["kind"] == "extend" and not f["fixed"] and f["chapter"] == chapter
    assert f["played"] == "5...Nd7" and f["best"] == "5...c5" and f["path"] == _san_path("e4 c6 d4 d5 e5 Bf5 Nf3 e6 Be2 c5")
    assert f["exit"]["kind"] == "line_end"
    items = followups.for_game(con, "g1")["items"]
    assert any(it["title"] == "Add 5...c5 to your repertoire" and not it["done"] and f"fix={j1}" in it["href"] for it in items)
    r = rf.apply(con, j1)
    assert r["id"] == line["id"] and r["extended"]                                   # my shorter line grew in place
    d = con.execute("SELECT streak, due FROM repertoire_drill WHERE rep_id=?", (line["id"],)).fetchone()
    assert (d["streak"], d["due"]) == (0, date.today().isoformat())                 # first in the next drill
    assert rp.todays_share(con)[0]["id"] == line["id"]
    assert rf.fix(con, j1)["fixed"] and rf.fix(con, j1)["line_id"] == line["id"]
    assert not any(it["title"].startswith("Add") and not it["done"] for it in followups.for_game(con, "g1")["items"])
    import pytest
    with pytest.raises(ValueError):
        rf.apply(con, j1)                                                            # nothing left to add
    rp.undo_edit(con, r["undo"])
    assert con.execute("SELECT path FROM repertoire WHERE id=?", (line["id"],)).fetchone()[0] == " ".join(_san_path("e4 c6 d4 d5"))
    assert con.execute("SELECT streak FROM repertoire_drill WHERE rep_id=?", (line["id"],)).fetchone()[0] == 2
    assert not rf.fix(con, j1)["fixed"]

    # replace: my repertoire's own move was the mistake
    bad = rp.save_line(con, "black", _san_path("e4 c6 d4 d5 e5 Bf5 Nf3 e6 Be2 Nd7"))
    f = rf.fix(con, j1)
    assert f["kind"] == "replace" and f["old"] == _san_path("e4 c6 d4 d5 e5 Bf5 Nf3 e6 Be2 Nd7")
    r = rf.apply(con, j1, chapter="Advance")
    paths = [x[0] for x in con.execute("SELECT path FROM repertoire WHERE color='black'")]
    assert " ".join(_san_path("e4 c6 d4 d5 e5 Bf5 Nf3 e6 Be2 c5")) in paths and " ".join(f["old"]) not in paths
    assert con.execute("SELECT chapter FROM repertoire WHERE id=?", (r["id"],)).fetchone()[0] == "Advance"
    rp.undo_edit(con, r["undo"])
    assert con.execute("SELECT 1 FROM repertoire WHERE id=?", (bad["id"],)).fetchone()

    # drill: I had left my lines before the mistake (with a move my repertoire doesn't play): know the line
    _game_with_moves(con, "g2", "black", "e4 c6 d4 e6 Nf3 d5 e5 c5 c3 Qb6", opponent="Other")
    j2 = _journal(con, "g2", 10, "Qb6", "Nc6", created_at="9999-01-01")     # made after every drill so far
    f = rf.fix(con, j2)
    assert f["kind"] == "drill" and f["line_id"] == line["id"] and not f["fixed"] and f["exit"]["played"] == "2...e6"
    with pytest.raises(ValueError):
        rf.apply(con, j2)
    assert not any("Nc6" in it["title"] for it in followups.for_game(con, "g2")["items"])
    con.execute("UPDATE journal SET created_at='2000-01-01' WHERE id=?", (j2,))       # a drill since the entry was made
    assert rf.fix(con, j2)["fixed"]
    assert [x["journal_id"] for x in rf.fixes(con, "black", open_only=True)] == [j1]
    assert rf.fixes(con, "white") == []

    # a game that reached my line by another move order: the fix follows my order, then the game's moves
    _game_with_moves(con, "g3", "black", "d4 c6 e4 d5 e5 Bf5 Nf3 e6 Be2 Nd7", opponent="Third")
    j3 = _journal(con, "g3", 10, "Nd7", "c5")
    assert rf.fix(con, j3)["path"] == _san_path("e4 c6 d4 d5 e5 Bf5 Nf3 e6 Be2 c5")


def test_puzzles_from_my_openings_follow_lichess_opening_tags(tmp_path):
    import random
    from analysis import opening_puzzles as op
    from analysis import repertoire as rp
    from analysis.common import connect
    assert op.tags_of("Caro-Kann Defense: Advance Variation, Short Variation") == ("Caro-Kann_Defense", "Caro-Kann_Defense_Advance_Variation")
    assert op.tags_of("Queen's Pawn Game") == ("Queens_Pawn_Game", "Queens_Pawn_Game_Other_variations")
    con = connect(tmp_path / "t.db")
    op._cache["pool"] = None
    op._names.clear()

    def name(sans: str, n: str):
        b = chess.Board()
        for s in sans.split():
            b.push_san(s)
        con.execute("INSERT INTO opening_names (epd, eco, name, ply) VALUES (?, 'X', ?, ?)", (b.epd(), n, len(sans.split())))
    name("e4 c6", "Caro-Kann Defense")
    name("e4 c6 d4 d5 e5", "Caro-Kann Defense: Advance Variation")
    name("d4", "Queen's Pawn Game")
    name("d4 d5 Bf4", "Queen's Pawn Game: Accelerated London System")
    name("d4 Nf6", "Indian Defense")
    rp.save_line(con, "black", _san_path("e4 c6 d4 d5 e5 Bf5"))
    rp.save_line(con, "black", _san_path("e4 c6 Nf3 d5"))
    rp.save_line(con, "white", _san_path("d4 d5 Bf4"))
    rp.save_line(con, "white", _san_path("d4 Nf6 Bf4"))           # "Indian Defense" alone says nothing about the position
    tags = op.my_tags(con)
    assert tags["Caro-Kann_Defense"]["colors"] == {"black"}         # two lines end in the family: all of it counts
    assert tags["Caro-Kann_Defense_Advance_Variation"]["group"] == "Caro-Kann_Defense"
    assert tags["Queens_Pawn_Game_Accelerated_London_System"]["group"] == "Queens_Pawn_Game_Accelerated_London_System"
    assert op.tags_of("London System, with Be2") == ("London_System", "London_System_Other_variations")
    assert "Caro-Kann_Defense_Advance_Variation" in tags and "Queens_Pawn_Game_Accelerated_London_System" in tags
    assert not any(t.startswith(("Indian_Defense", "Queens_Pawn_Game_Other")) for t in tags)

    white_to_move = "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1"     # the solver is Black
    black_to_move = "rnbqkbnr/pppppppp/8/8/4P3/8/PPPP1PPP/RNBQKBNR b KQkq - 0 1"   # the solver is White
    rows = [("ck1", 1500, white_to_move, "fork middlegame", "Caro-Kann_Defense Caro-Kann_Defense_Karpov_Variation"),
            ("ck2", 1500, black_to_move, "fork middlegame", "Caro-Kann_Defense Caro-Kann_Defense_Other_variations"),
            ("lon", 1520, black_to_move, "pin opening", "Queens_Pawn_Game Queens_Pawn_Game_Accelerated_London_System"),
            ("ind", 1500, white_to_move, "fork", "Indian_Defense Indian_Defense_Other_variations"),
            ("one", 1500, white_to_move, "oneMove fork", "Caro-Kann_Defense Caro-Kann_Defense_Other_variations"),
            ("none", 1500, white_to_move, "fork", None)]
    con.executemany("INSERT INTO lib_puzzles (id, fen, moves, rating, popularity, plays, themes, game_url, opening) "
                    "VALUES (?, ?, 'e2e4', ?, 90, 1000, ?, NULL, ?)", [(r[0], r[2], r[1], r[3], r[4]) for r in rows])
    c = op.counts(con, 1500)
    assert c["total"] == 3 and c["mine"] == 2                         # ck1 from Black's side, lon from White's: mine
    got = {op.next_library(con, 1500, set(), random.Random(s))["id"] for s in range(40)}
    assert got == {"ck1", "ck2", "lon"}
    p = op.next_library(con, 1500, {"ck1", "ck2"})
    assert p == {"id": "lon", "opening": "Queen's Pawn Game: Accelerated London System", "my_side": True, "solver": "white"}
    assert op.next_library(con, 1500, {"ck1", "ck2", "lon"}) is None
    assert op.label(con, "Caro-Kann_Defense Caro-Kann_Defense_Other_variations") == "Caro-Kann Defense"

    # the settings: groups left out, only my side, the day
    from analysis import plan
    import pytest
    g = {x["key"]: x for x in op.groups(con, 1500)}
    assert g["Caro-Kann_Defense"]["total"] == 2 and g["Caro-Kann_Defense"]["mine"] == 1 and g["Caro-Kann_Defense"]["on"]
    plan.set_setting(con, "opening_puzzles", op.clean({"exclude": ["Caro-Kann_Defense"]}))
    assert {op.next_library(con, 1500, set(), random.Random(s))["id"] for s in range(20)} == {"lon"}
    assert not {x["key"]: x for x in op.groups(con, 1500)}["Caro-Kann_Defense"]["on"]
    plan.set_setting(con, "opening_puzzles", op.clean({"my_side": 1.0}))
    assert {op.next_library(con, 1500, set(), random.Random(s))["id"] for s in range(30)} == {"ck1", "lon"}
    assert op.day(con) == 1 and op.game_share(con) > 0
    plan.set_setting(con, "opening_puzzles", op.clean({"day": None, "own_games": False}))
    assert op.day(con) is None and op.game_share(con) == 0
    for bad in ({"day": 7}, {"my_side": 0.3}, {"exclude": "x"}, {"colour": 1}, {"own_games": "yes"}):
        with pytest.raises(ValueError):
            op.clean(bad)


def test_repertoire_conflicts_find_one_position_answered_two_ways_and_resolve_it(tmp_path):
    from analysis import rep_conflicts as rc
    from analysis import repertoire as rp
    from analysis.common import connect
    con = connect(tmp_path / "t.db")
    rp.save_line(con, "white", _san_path("d4 g6 Bf4 Nf6 c4 Bg7 Nc3"))                   # 1.d4 g6 2.Bf4 Nf6 3.c4
    rp.save_line(con, "white", _san_path("d4 g6 Bf4 Nf6 c4 d6 Nc3"))
    rp.save_line(con, "white", _san_path("d4 Nf6 Bf4 g6 e3 Bg7 Nf3"))
    rp.save_line(con, "white", _san_path("d4 d5 Bf4 Nf6 e3 e6 Nf3"))
    rp.save_line(con, "white", _san_path("d4 d5 Bf4 Nf6 e3 e6 Nd2"))                     # two moves, one order
    assert [c["one_order"] for c in rc.find(con, "white", engine=False)] == [False, True]
    rc.keep_along(con, "white", _san_path("d4 d5 Bf4 Nf6 e3 e6 Nd2"))                    # ... added on purpose
    found = rc.find(con, "white", engine=False)
    assert len(found) == 1
    c = found[0]
    assert c["ply"] == 5 and {m["label"] for m in c["moves"]} == {"3.c4", "3.e3"}
    assert {o["san"] for o in c["orders"]} == {"d4 g6 Bf4 Nf6", "d4 Nf6 Bf4 g6"}
    assert next(m for m in c["moves"] if m["label"] == "3.c4")["lines"] == 2

    # choose 3.e3: the 1...g6 order loses its 3.c4 lines and plays 3.e3, which transposes into the other order
    r = rc.resolve(con, "white", c["epd"], _san_path("d4 Nf6 Bf4 g6 e3")[-1])
    paths = {x[0] for x in con.execute("SELECT path FROM repertoire WHERE color='white'")}
    assert " ".join(_san_path("d4 g6 Bf4 Nf6 e3")) in paths
    assert not any(p.startswith(" ".join(_san_path("d4 g6 Bf4 Nf6 c4"))) for p in paths)
    assert r["kept"] == "3.e3" and len(r["removed"]) == 2 and rc.find(con, "white", engine=False) == []
    rp.undo_edit(con, r["undo"])
    assert len(rc.find(con, "white", engine=False)) == 1

    # keep both on purpose: not flagged again until the moves there change
    rc.keep_both(con, "white", c["epd"])
    assert rc.find(con, "white", engine=False) == []
    rp.save_line(con, "white", _san_path("d4 Nf6 Bf4 g6 Nf3"))                         # a third move there
    assert len(rc.find(con, "white", engine=False)) == 1
    rc.keep_both(con, "white", c["epd"])
    rc.keep_both(con, "white", c["epd"], ok=False)
    assert len(rc.find(con, "white", engine=False)) == 1
    import pytest
    with pytest.raises(ValueError):
        rc.resolve(con, "white", c["epd"], "a2a3")
    with pytest.raises(LookupError):
        rc.resolve(con, "black", c["epd"], "e2e3")


def test_old_moves_stay_out_of_the_drill(tmp_path):
    from analysis import rep_conflicts as rc
    from analysis import repertoire as rp
    from analysis.common import connect
    con = connect(tmp_path / "t.db")
    paths = lambda: sorted(r[0] for r in con.execute("SELECT san_line FROM repertoire"))
    # a line a longer one plays in full isn't added again, and one left from before is dropped
    rp.save_line(con, "white", _san_path("d4 d5 Bf4 Nf6 e3"))
    r = rp.save_line(con, "white", _san_path("d4 d5 Bf4"))
    assert paths() == ["d4 d5 Bf4 Nf6 e3"] and r["undo"] == {"drop": [], "rows": [], "drill": []}
    for p, note in (("d4 d5 Bf4", None), ("d4", "mine")):
        con.execute("INSERT INTO repertoire (color, path, san_line, source, note) VALUES ('white', ?, ?, 'current', ?)",
                    (" ".join(_san_path(p)), p, note))
    con.execute("INSERT INTO repertoire (color, path, san_line, source) VALUES ('black', ?, 'd4 d5', 'current')",
                (" ".join(_san_path("d4 d5")),))
    assert rp.drop_covered(con) == ["d4 d5 Bf4"] and paths() == ["d4", "d4 d5", "d4 d5 Bf4 Nf6 e3"]
    # a move I've changed my mind about: flagged, and choosing the new one drops the old one's lines
    rp.save_line(con, "white", _san_path("d4 d5 Bf4 Nf6 Nc3"))
    c, = rc.find(con, "white", engine=False)
    assert c["one_order"] and {m["label"] for m in c["moves"]} == {"3.e3", "3.Nc3"}
    r = rc.resolve(con, "white", c["epd"], _san_path("d4 d5 Bf4 Nf6 Nc3")[-1])
    assert "d4 d5 Bf4 Nf6 Nc3" in paths() and "d4 d5 Bf4 Nf6 e3" not in paths() and "order" not in r["text"]


def test_an_opening_fix_doesnt_put_an_earlier_slip_in_the_repertoire(tmp_path):
    from analysis import rep_fixes as rf
    from analysis import repertoire as rp
    from analysis.common import connect
    con = connect(tmp_path / "t.db")
    con.execute("INSERT INTO games (id, date, my_color, opponent) VALUES ('g', '2026-12-01', 'black', 'x')")
    sans = "d4 d5 Bf4 Nf6 e3 e6 Nf3 c5 c3 Nc6 Nbd2 Be7 h3 O-O Bd3 b6 O-O Bb7 Qe2 a6"
    path = _san_path(sans)
    b = chess.Board()
    for ply, (u, s) in enumerate(zip(path, sans.split()), 1):
        fen, epd = b.fen(), b.epd()
        b.push_uci(u)
        con.execute("INSERT INTO moves (game_id, ply, san, uci, fen_before, epd_before, epd_after, is_mine) VALUES ('g',?,?,?,?,?,?,?)",
                    (ply, s, u, fen, epd, b.epd(), int(ply % 2 == 0)))
    def ev(ply, cp, best):           # the position before this ply
        b = chess.Board()
        for u in path[:ply - 1]:
            b.push_uci(u)
        con.execute("INSERT INTO evals (epd, cp, best_uci, nodes) VALUES (?,?,?,1)", (b.epd(), cp, b.parse_san(best).uci()))
    ev(4, 0, "c5"); ev(5, 150, "e3")             # 2...Nf6 "cost" a lot, but that early it's my choice of opening
    ev(16, 20, "cxd4"); ev(17, 150, "O-O")       # 8...b6: a slip on the way
    rp.save_line(con, "black", path[:4])
    con.execute("""INSERT INTO journal (game_id, ply, color, played_san, played_uci, best_san, best_uci, category, fen)
                   VALUES ('g', 20, 'black', 'a6', ?, 'cxd4', 'c5d4', 'Opening misunderstandings', '')""", (path[19],))
    f, = rf.fixes(con)
    assert f["kind"] == "extend" and f["best"] == "8...cxd4" and f["later"] == "10...a6" and f["path"] == [*path[:15], "c5d4"]
    rf.apply(con, f["journal_id"])
    f, = rf.fixes(con)
    assert f["fixed"] and [r[0] for r in con.execute("SELECT path FROM repertoire")] == [" ".join([*path[:15], "c5d4"])]


def test_closing_the_app_stops_its_engine_pass_and_the_next_start_resumes_it(tmp_path, monkeypatch):
    import subprocess
    import sys
    from analysis import engine
    monkeypatch.setattr(engine, "APP_JOB", tmp_path / "engine.app")
    monkeypatch.setattr(engine, "RESUME", tmp_path / "engine.resume")
    monkeypatch.setattr(engine, "LOCK", tmp_path / "engine.lock")
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    # a pass the app started (same executable as the app), with a child process of its own like Stockfish
    job = subprocess.Popen([sys.executable, "-c", "import subprocess, sys, time; "
                            "subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)']); time.sleep(60)"],
                           creationflags=flags)
    engine.APP_JOB.write_text(str(job.pid))
    assert engine.stop_job(resume=True)
    assert job.wait(timeout=10) is not None and not engine.APP_JOB.exists() and engine.RESUME.exists()
    started = []
    monkeypatch.setattr(engine, "start_job", lambda workers=3: started.append(workers) or True)
    assert engine.resume_job() and started == [3] and not engine.RESUME.exists()
    assert not engine.resume_job()                                      # only once
    assert not engine.stop_job()                                        # nothing left to stop
    # an id that now belongs to another program is left alone
    if sys.platform == "win32":
        other = subprocess.Popen(["ping", "-n", "30", "127.0.0.1"], stdout=subprocess.DEVNULL, creationflags=flags)
        try:
            engine.APP_JOB.write_text(str(other.pid))
            assert not engine.stop_job() and other.poll() is None and not engine.RESUME.exists()
        finally:
            other.kill()


def test_book_work_counts_for_the_day_and_the_week(tmp_path):
    from datetime import date, timedelta
    from analysis import books, plan, schedule, tactics, weekly
    from analysis.common import connect
    con = connect(tmp_path / "t.db")
    today = date.today()
    t = today.isoformat()
    start = today - timedelta(days=today.weekday())          # week 1 begins this Monday
    plan.set_setting(con, "start_date", start.isoformat())
    count = lambda: plan.week_progress(con, start, 1)["counts"]
    before = count()
    log = lambda kind, minutes, **kw: books.add(con, {"book": "The Book", "kind": kind, "minutes": minutes, **kw})

    # tactics: ten minutes isn't a session; five more is (the day adds up). Puzzles are the day's new puzzles
    log("tactics", 10, amount=4)
    assert count()["tactics"] == before["tactics"] and schedule.new_puzzles(con, t)["total"] == 4
    log("tactics", 5)
    assert count()["tactics"] == before["tactics"] + 1 and tactics.day_totals(con)["credit"] == 1
    assert tactics.recent_days(con)[0]["slow"]["book"] == {"seconds": 900, "puzzles": 4}
    # endgames: five minutes is one position of the session's three
    log("endgame", 10, note="ch. 3")
    assert schedule.endgame_items_by_day(con, t, t) == {t: 2} and count()["endgame"] == 1
    log("endgame", 5)
    assert schedule.endgame_items_by_day(con, t, t) == {t: 3} and count()["endgame"] == 1        # a day counts once
    log("calc", 10)
    assert count()["calc"] == 0
    log("calc", 2, amount=3)
    assert count()["calc"] == 1
    log("games", 30, amount=2)
    log("games", 20)
    assert count()["master_game"] == 3
    log("opening", 20)
    assert count()["repertoire"] == 1 and schedule.opening_days(con, t, t) == {t}
    log("strategy", 20)
    # every kind together makes one study day, and one book session
    assert activity.by_day(con)[t] == {"books": 132} and activity.summary(con)["streak"] == 1
    assert count()["book"] == 1 and "book" not in plan.week_progress(con, start, 1)["targets"]
    plan.set_setting(con, "target_overrides", {"1": {"book": 3}})
    assert plan.week_progress(con, start, 1)["targets"]["book"] == 3
    s = weekly.suggestions(con, 1)["suggestions"]
    assert s["endgame_topic"]["value"].startswith("The Book (ch. 3)") and s["annotated_game"]["value"] == "The Book"


def test_book_entries_are_checked_and_can_be_changed(tmp_path):
    from datetime import date, timedelta
    import pytest
    from analysis import books
    from analysis.common import connect
    con = connect(tmp_path / "t.db")
    today = date.today()
    ok = {"book": "  My  System ", "kind": "strategy", "minutes": 25, "amount": 9, "note": " p. 40 "}
    e = books.add(con, ok)
    # tidied; strategy has nothing to count; the day is today unless said otherwise
    assert (e["book"], e["amount"], e["note"], e["day"]) == ("My System", None, "p. 40", today.isoformat())
    assert books.add(con, {**ok, "book": "my system"})["book"] == "My System"                  # the same book
    for bad in ({"book": " "}, {"kind": "nap"}, {"minutes": 0}, {"minutes": 601}, {"day": "soon"},
                {"day": (today + timedelta(days=1)).isoformat()}, {"day": (today - timedelta(days=61)).isoformat()},
                {"kind": "tactics", "amount": -1}):
        with pytest.raises(ValueError):
            books.add(con, {**ok, **bad})
    yesterday = (today - timedelta(days=1)).isoformat()
    assert books.update(con, e["id"], {**ok, "kind": "tactics", "day": yesterday})["amount"] == 9
    assert books.tactics_on(con, yesterday) == {"seconds": 1500, "puzzles": 9}
    assert books.remove(con, e["id"]) and not books.remove(con, e["id"]) and books.update(con, e["id"], ok) is None
    assert [b["title"] for b in books.overview(con, yesterday, {})["books"]] == ["My System"]


def test_games_are_dated_by_my_local_day(tmp_path):
    # Lichess dates games in UTC: an evening game in the Americas starts on the next UTC day. The plan counts local days
    from datetime import datetime
    from analysis import common
    from analysis.common import connect, local_day
    local = datetime.fromisoformat("2026-12-09T01:20:19+00:00").astimezone().date().isoformat()
    assert local_day("2026-12-09", "01:20:19") == local and local_day("2026-12-09", None) == "2026-12-09"
    con = connect(tmp_path / "t.db")
    # a game stored the old way (UTC date, no utc_date), as an older copy of the app still running would
    con.execute("INSERT INTO games (id, date, utc_time, my_color) VALUES ('old', '2026-12-09', '01:20:19', 'white')")
    con.execute("INSERT INTO games (id, date, utc_time, my_color) VALUES ('otb', '2026-12-05', NULL, 'white')")
    con.commit()
    common._migrate(con)
    rows = {r["id"]: (r["date"], r["utc_date"]) for r in con.execute("SELECT id, date, utc_date FROM games")}
    assert rows == {"old": (local, "2026-12-09"), "otb": ("2026-12-05", "2026-12-05")}
    common._migrate(con)                                                    # once only
    assert con.execute("SELECT date FROM games WHERE id='old'").fetchone()[0] == local
    from analysis import sync
    assert sync._since_ms(con) == int(datetime.fromisoformat("2026-12-09T01:20:19+00:00").timestamp() * 1000) + 1000


def test_scan_marks_loose_and_hanging_pieces(tmp_path):
    from analysis import safety
    from analysis.common import connect
    # White (me): Bd3 attacked by the e5 knight and undefended (hanging); Rh1 nothing defends or attacks (loose);
    # Nc3 defended by the b2 pawn (neither). Black: Ne5 attacked by the d4 pawn (hanging), Ra8 loose
    fen = "r3k3/8/8/4n3/3P4/2NB4/1P6/4K2R w - - 0 1"
    b = chess.Board(fen)
    assert sorted(chess.square_name(s) for s in safety.loose_pieces(b)) == ["a8", "h1"]
    assert sorted(chess.square_name(s) for s in safety.hanging_pieces(b)) == ["d3", "e5"]
    con = connect(tmp_path / "t.db")
    con.execute("INSERT INTO games (id, date, my_color, opponent) VALUES ('g', '2026-12-09', 'white', 'x')")
    con.execute("INSERT INTO moves (game_id, ply, san, uci, fen_before, epd_before, epd_after, is_mine) "
                "VALUES ('g', 30, 'Kf1', 'e1f1', ?, 'x', 'y', 1)", (fen,))
    con.commit()
    r = safety.scan_answer(con, "g", 30, {"d3": "hanging", "e5": "hanging", "h1": "loose", "a8": "loose"}, 9.0)
    assert r["correct"] and len(r["found"]) == 4 and len(r["details"]) == 2
    # a hanging piece marked loose is the wrong mark; a defended piece marked is extra; a loose piece left out is missed
    r = safety.scan_answer(con, "g", 30, {"d3": "loose", "e5": "hanging", "h1": "loose", "c3": "loose"}, 9.0)
    assert not r["correct"] and (r["wrong"], r["missed"], r["extra"]) == (["d3"], ["a8"], ["c3"])
    assert {p["square"]: (p["kind"], p["mine"]) for p in r["pieces"]}["a8"] == ("loose", False)
    row = con.execute("SELECT * FROM scan_attempts ORDER BY id DESC").fetchone()
    assert (row["missed_mine"], row["missed_theirs"], row["missed_loose"], row["wrong_kind"], row["extra"]) == (0, 0, 1, 1, 1)
    s = safety.summary(con)["scan"]
    assert (s["n"], s["ok"], s["loose"], s["wrong_kind"]) == (2, 1, 4, 1)
    with pytest.raises(ValueError):
        safety.scan_answer(con, "g", 30, {"d3": "maybe"}, 1.0)


def test_opening_book_from_masters_my_games_and_repertoire(tmp_path, monkeypatch):
    import json
    from analysis import book, explorer
    from analysis.common import connect
    con = connect(tmp_path / "t.db")
    b = chess.Board()
    for san in ("e4", "e5", "Nf3", "Nc6", "Bc4", "Bc5"):
        b.push_san(san)
    # Lichess writes castling as king-takes-rook; the book uses the king's square like the rest of the app
    masters = {"moves": [{"uci": "e2e3", "san": "Nonsense", "white": 9, "draws": 0, "black": 0},
                         {"uci": "c2c3", "san": "c3", "white": 50, "draws": 30, "black": 20, "averageRating": 2450},
                         {"uci": "e1h1", "san": "O-O", "white": 60, "draws": 50, "black": 40, "averageRating": 2400}]}
    con.execute("INSERT INTO explorer_cache (key, json) VALUES (?, ?)", (f"masters|{b.epd()}", json.dumps(masters)))
    # my repertoire as White plays 4.d3 here, which no master has played
    path = "e2e4 e7e5 g1f3 b8c6 f1c4 f8c5 d2d3"
    con.execute("INSERT INTO repertoire (color, path, san_line, source) VALUES ('white', ?, '', 'manual')", (path,))
    con.commit()
    r = book.book(con, b.fen(), "masters", "white", path.split()[:6])
    assert [(m["uci"], m["san"]) for m in r["moves"]] == [("e1g1", "O-O"), ("c2c3", "c3"), ("d2d3", "d3")]
    assert r["rep"] == ["d2d3"] and r["moves"][2]["white"] == 0 and r["error"] is None
    assert book.book(con, b.fen(), "masters", "black")["rep"] == []          # Black's repertoire has nothing here
    monkeypatch.setattr(explorer, "token", lambda: None)
    assert "Connect" in book.book(con, chess.Board().fen(), "masters", "white")["error"]   # not cached, no token

    # my games, by position: a win as White and a loss as Black after 4.O-O, from White's and Black's side
    after = b.copy()
    after.push_san("O-O")
    for gid, color, result in (("g1", "white", "win"), ("g2", "black", "loss"), ("g3", "white", "draw")):
        con.execute("INSERT INTO games (id, date, my_color, result) VALUES (?, '2026-12-01', ?, ?)", (gid, color, result))
        con.execute("INSERT INTO moves (game_id, ply, san, uci, fen_before, epd_before, epd_after, is_mine) "
                    "VALUES (?, 7, 'O-O', 'e1g1', ?, ?, ?, 1)", (gid, b.fen(), b.epd(), after.epd()))
    con.commit()
    mine = book.book(con, b.fen(), "mine", "white")["moves"]
    assert mine[0] == {"uci": "e1g1", "san": "O-O", "white": 2, "draws": 1, "black": 0, "rating": None}
    with pytest.raises(ValueError):
        book.book(con, b.fen(), "everyone", "white")
