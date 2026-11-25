"""Fast checks of the analysis code (no server, no network, no engine)."""
import random
import sqlite3

import chess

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


def test_backup_keeps_only_the_newest(tmp_path):
    db = tmp_path / "trainer.db"
    sqlite3.connect(db).close()
    for i in range(5):
        backup.backup(db, tmp_path / "b", tag=f"d{i}", keep=3)
    assert len(list((tmp_path / "b").glob("trainer-*.db"))) == 3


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
