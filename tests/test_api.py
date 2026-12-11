"""Every read endpoint answers, against the real database (in-process; no server needed, nothing written
except history games being stored on first use)."""
import time

import pytest
from fastapi.testclient import TestClient

from server.main import app

client = TestClient(app)        # not used as a context manager: no startup warm-up or backup thread

GETS = [
    "/api/meta", "/api/plan", "/api/plan/week/1", "/api/plan/tracker", "/api/plan/measures", "/api/plan/queue",
    "/api/today", "/api/activity", "/api/practice/endgames", "/api/practice/library", "/api/practice/library?group=endgame",
    "/api/practice/library/fork/next", "/api/practice/endgames/kp/tutorial", "/api/games?limit=20", "/api/games/summary", "/api/games/ratings?speed=rapid", "/api/backup",
    "/api/openings/summary", "/api/openings/leaks", "/api/openings/tree?color=black&path=e2e4",
    "/api/openings/suggestions?color=black&path=e2e4", "/api/repertoire", "/api/repertoire/games?limit=5",
    "/api/repertoire/notes?color=black", "/api/tactics/overview", "/api/journal", "/api/drills/summary",
    "/api/endgames/books", "/api/endgames/studies/kp-sixth", "/api/practice/library/mix/next",
    "/api/practice/library/mix/next?themes=fork,pin", "/api/practice/library/mix/next?group=endgame", "/api/themes",
    "/api/teach", "/api/teach/library?kind=puzzle&concept=fork", "/api/history", "/api/squares/stats", "/api/timeuse", "/api/timeuse?speed=rapid", "/api/endgames/conversion", "/api/plan/week/1/suggest", "/api/tactics/warmup",
    "/api/studies", "/api/studies/b-caro-kann", "/api/studies/b-slav", "/api/studies/b-london",
    "/api/studies/b-london/repertoire", "/api/studies/b-caro-kann/repertoire?chapter=0",
    "/api/safety/summary", "/api/safety/position", "/api/safety/scan/position", "/api/books",
    "/api/book?source=mine&color=white&fen=rnbqkbnr/pppppppp/8/8/4P3/8/PPPP1PPP/RNBQKBNR%20b%20KQkq%20-%200%201&path=e2e4",
]


@pytest.mark.parametrize("path", GETS)
def test_get_endpoints_answer(path):
    t = time.time()
    r = client.get(path)
    assert r.status_code == 200, (path, r.text[:200])
    assert time.time() - t < 5, path


def test_today_lists_the_steps_in_order():
    d = client.get("/api/today").json()
    scheduled = {"weekly", "endgame_session", "opening", "calc", "master", "game"}    # only on their days
    keys = [s["key"] for s in d["steps"] if s["key"] not in scheduled]
    middle = ["safety", "puzzles", "slow", "journal", "repertoire", "endgames", "themes"]
    review = next(s for s in d["steps"] if s["key"] == "review")
    # the scan warm-up opens the day; a game from the last two days comes next, with what earlier reviews found
    # right after it; otherwise the review comes last
    assert keys == (["scan", "review", "followups", *middle, "book"] if review["fresh"]
                    else ["scan", "followups", *middle, "review", "book"])
    # every step says what kind of work it is; review and new tactics every day, and a week of seven days
    assert all(s["kind"] in ("review", "new", "play", "plan") for s in d["steps"])
    kinds = {s["key"]: s["kind"] for s in d["steps"]}
    assert kinds["puzzles"] == "review" and kinds["slow"] == "new"
    days = d["week"]["days"]
    assert len(days) == 7 and sum(x["today"] for x in days) == 1
    assert all(x["blocks"][0]["key"] == "tactics" for x in days)
    assert sum(any(b["key"] == "endgame" for b in x["blocks"]) for x in days) == 3


def test_new_puzzle_session_mixes_my_games_with_the_library():
    from analysis import puzzle_library as lib
    from analysis.common import connect
    seen = set()
    for _ in range(40):
        p = client.get("/api/tactics/next?mode=slow").json()["puzzle"]
        seen.add(p["source"])
        if p["source"] == "library":
            assert p["id"].startswith("lib:") and p["game_id"] is None and p["is_tactic"] and p["line"]
            assert p["ext"]["origin"] == "library" and p["prev_uci"] and p["prev_fen"]
            again = client.get(f"/api/tactics/puzzle/{p['id']}").json()
            assert again["fen"] == p["fen"] and again["line"] == p["line"]
    con = connect()
    lib.ensure(con)
    if con.execute("SELECT 1 FROM lib_puzzles LIMIT 1").fetchone():
        assert "library" in seen
    assert seen & {"mine", "opponent", "quiet"}


def test_followups_from_reviewed_games():
    import sqlite3
    from analysis.common import DB_PATH
    con = sqlite3.connect(DB_PATH)
    revealed = con.execute("SELECT game_id FROM game_reviews WHERE status IN ('revealed', 'done') LIMIT 1").fetchone()
    fresh = con.execute("""SELECT g.id FROM games g LEFT JOIN game_reviews r ON r.game_id = g.id
                           WHERE r.game_id IS NULL OR r.status = 'notes' LIMIT 1""").fetchone()
    if fresh:   # before the engine is shown there is nothing to train yet (and the engine isn't given away)
        assert client.get(f"/api/review/{fresh[0]}/followups").json()["locked"] is True
    if revealed:
        f = client.get(f"/api/review/{revealed[0]}/followups").json()
        assert f["game"]["id"] == revealed[0]
        for it in f["items"]:
            assert it["kind"] in ("puzzles", "repertoire", "endgame", "convert")
            assert it["href"].startswith(("#/tactics/game/", "#/openings/", "#/endgames/study/"))
            assert it["source"].startswith("vs ") and 0 <= it["left"] <= it["total"] and it["done"] == (it["left"] == 0)
        if any(it["kind"] == "puzzles" for it in f["items"]):
            assert client.get("/api/tactics/next?mode=game").status_code == 400
            p = client.get(f"/api/tactics/next?mode=game&game={revealed[0]}").json()["puzzle"]
            assert p and p["id"].startswith(revealed[0] + "-")
    step = next(s for s in client.get("/api/today").json()["steps"] if s["key"] == "followups")
    assert step["due"] == len(step["items"]) and all(i["source"] for i in step["items"])


def test_random_puzzle_mix():
    from analysis import puzzle_library as lib
    if not client.get("/api/practice/library").json()["total"]:
        pytest.skip("puzzle library not imported")
    for _ in range(4):
        p = client.get("/api/practice/library/mix/next?themes=fork,pin").json()
        assert p["set"] in ("fork", "pin") and p["set"] in p["themes"] and p["mix"] == 2
    p = client.get("/api/practice/library/mix/next?group=endgame").json()
    assert p["set"] in dict(lib.ENDGAME_SETS) and p["mix"] == len(lib.ENDGAME_SETS)
    assert client.get("/api/practice/library/mix/next?themes=fork,nope").status_code == 404


def test_slow_mode_serves_positions_for_slow_thinking():
    """Slow sessions draw deep combinations and quiet positions; due reviews stay in their own mode (reads only)."""
    for _ in range(12):
        p = client.get("/api/tactics/next?mode=slow").json()["puzzle"]
        if p is None:
            pytest.skip("no puzzles generated")
        assert p["source"] == "quiet" or len(p["line"]) >= 3 or (p["mate_in"] or 0) >= 2, p["id"]
    ov = client.get("/api/tactics/overview").json()
    assert "sessions" not in ov
    for d in ov["days"]:
        assert d["slow"]["credit"] >= 0 and set(d["practice"]["modes"]) <= {"missed", "allowed", "motif", "due", "game"}


def test_old_endgame_pieces_are_retired():
    from server.endgames_api import RETIRED
    assert client.get("/api/endgames/quiz/families").status_code == 404
    assert client.get("/api/endgames/studies/kp-square").json()["retired_to"] == "square"
    listed = {s["id"] for b in client.get("/api/endgames/books").json() for s in b["studies"]}
    assert listed and not listed & set(RETIRED)
    assert client.get("/api/endgames/studies/kp-sixth").json()["retired_to"] is None


def test_history_game_loads_with_side_and_key_moments():
    g = client.get("/api/masters/hist-morphy-opera-1858").json()
    assert g["guess"] == "white" and g["history"]["unit"] == "romantic"
    assert any(n["theme"] == "history" for m in g["moves"] for n in m["notes"])


def test_bad_input_is_rejected():
    assert client.get("/api/openings/tree?color=green").status_code == 400
    assert client.put("/api/history/nope/note", json={"text": "x"}).status_code == 404


def test_journal_cards_and_puzzles_carry_the_previous_move():
    """Step one of the thinking routine is 'what did the last move change?': cards and puzzles must show it."""
    for e in client.get("/api/journal").json()["entries"]:
        assert {"prev_san", "prev_uci", "prev_fen"} <= set(e)
        if e["ply"] > 1:
            assert e["prev_uci"] and e["prev_fen"] and "." in e["prev_san"]
    import sqlite3
    from analysis.common import DB_PATH
    con = sqlite3.connect(DB_PATH)
    pid = con.execute("SELECT id FROM puzzles WHERE prev_uci IS NOT NULL LIMIT 1").fetchone()
    if pid:
        pz = client.get(f"/api/tactics/puzzle/{pid[0]}").json()
        assert pz["prev_uci"] and pz["prev_fen"] and pz["prev_san"]


@pytest.mark.parametrize("key,value", [
    ("start_date", "next tuesday"), ("start_date", "1999-01-01"),
    ("target_rapid", [1650, 1550]), ("target_rapid", [1550]), ("target_rapid", ["a", "b"]),
    ("puzzle_rating_start", 99999), ("puzzle_rating_start", "1900"),
    ("repertoire", {"white": "x" * 200}), ("repertoire", {"black": "Sicilian"}),
    ("baseline", {}),
    ("target_overrides", {"9": {"tactics": 2}}), ("target_overrides", {"1": {"tactics": 99}}),
    ("target_overrides", {"1": {"nonsense": 2}}), ("target_overrides", {"1": {"tactics": True}}),
])
def test_bad_plan_settings_are_rejected(key, value):
    # every case fails validation before anything is written
    assert client.post("/api/plan/settings", json={"key": key, "value": value}).status_code == 422


def test_review_mode_must_be_full_or_quick():
    gid = client.get("/api/games?limit=1").json()[0]["id"] if isinstance(client.get("/api/games?limit=1").json(), list) \
        else client.get("/api/games?limit=1").json()["games"][0]["id"]
    assert client.put(f"/api/review/{gid}", json={"mode": "engine-first"}).status_code == 422


def test_opening_studies_import_read_and_delete():
    """Built-in studies are listed; a pasted PGN becomes a study (the test deletes only the one it made)."""
    ids = {s["id"] for s in client.get("/api/studies").json()}
    assert {"b-caro-kann", "b-slav"} <= ids
    ck = client.get("/api/studies/b-caro-kann").json()
    assert ck["chapters"][0]["title"].startswith("Classical") and ck["chapters"][0]["color"] == "black"
    # the explorer finds study notes by position, transpositions included (1.d4 c6 2.e4 d5 is a Caro-Kann)
    import chess
    b = chess.Board()
    for san in ["d4", "c6", "e4", "d5", "Nc3", "dxe4", "Nxe4", "Bf5"]:
        b.push_san(san)
    notes = client.get("/api/studies/at", params={"fen": b.fen()}).json()
    assert any(n["study_id"] == "b-caro-kann" and n["comment"] for n in notes)

    pgn = ('[Event "Test study: First"]\n[Orientation "white"]\n\n'
           '1. e4 $1 { Centre. [%cal Gd2d4] } (1. d4 { Also. }) 1... e5 *')
    r = client.post("/api/studies/import", json={"pgn": pgn})
    assert r.status_code == 200, r.text
    sid = r.json()["id"]
    try:
        st = client.get(f"/api/studies/{sid}").json()
        assert st["title"] == "Test study"
        ch = st["chapters"][0]
        e4 = ch["tree"]["children"][0]
        assert (ch["title"], ch["color"], e4["glyph"], e4["comment"]) == ("First", "white", "!", "Centre.")
        assert ch["tree"]["shapes"]["e2e4"] == [{"from": "d2", "to": "d4", "color": "green"}]
        assert [c["san"] for c in ch["tree"]["children"]] == ["e4", "d4"]
    finally:
        assert client.delete(f"/api/studies/{sid}").status_code == 200
    assert client.get(f"/api/studies/{sid}").status_code == 404
    assert client.delete("/api/studies/b-caro-kann").status_code == 404      # built-ins stay
    assert client.post("/api/studies/import", json={"url": "https://example.com/x"}).status_code == 400


def test_study_to_repertoire_and_quiz():
    """An imported study's lines go into my repertoire and a finished quiz is logged; the test removes exactly the
    rows it made (a line already in my repertoire is never touched)."""
    import sqlite3
    from analysis.common import DB_PATH
    pgn = '[Event "Test rep: One"]\n[Orientation "black"]\n\n1. a3 h6 2. h3 (2. b3 a5) 2... a6 *'
    sid = client.post("/api/studies/import", json={"pgn": pgn}).json()["id"]
    con = sqlite3.connect(DB_PATH)
    try:
        st = client.get(f"/api/studies/{sid}/repertoire?chapter=0").json()
        assert [ln["san_line"] for ln in st["lines"]] == ["a3 h6 h3 a6", "a3 h6 b3 a5"] and st["missing"] == 2
        assert client.post(f"/api/studies/{sid}/repertoire?chapter=0").json() == {"added": 2, "lines": 2}
        assert client.get(f"/api/studies/{sid}/repertoire").json()["missing"] == 0
        assert client.post(f"/api/studies/{sid}/repertoire").json()["added"] == 0              # nothing twice
        assert client.post(f"/api/studies/{sid}/quiz", json={"chapter": 0, "lines": 2, "clean": 1}).json()["ok"]
        assert con.execute("SELECT 1 FROM repertoire_activity WHERE kind='study' AND ref=?", (f"{sid}:0:1/2",)).fetchone()
        assert client.post(f"/api/studies/{sid}/quiz", json={"chapter": 5, "lines": 1, "clean": 1}).status_code == 404
        assert client.get(f"/api/studies/{sid}/repertoire?chapter=9").status_code == 404
    finally:
        con.execute("DELETE FROM repertoire WHERE color='black' AND path IN ('a2a3 h7h6 h2h3 a7a6', 'a2a3 h7h6 b2b3 a7a5')")
        con.execute("DELETE FROM repertoire_activity WHERE kind='study' AND ref LIKE ?", (f"{sid}:%",))
        con.commit()
        client.delete(f"/api/studies/{sid}")


def test_repertoire_moments_and_gaps_answer_for_both_colours():
    for color in ("white", "black"):
        m = client.get(f"/api/repertoire/moments?color={color}").json()
        assert set(m) == {"lines", "pending"} and m["pending"] >= 0
        for moments in m["lines"].values():
            assert all(x["kind"] in ("key", "flexible", "plain") for x in moments)
        g = client.get(f"/api/repertoire/gaps?color={color}").json()
        assert g["my_games"] >= 0 and all(x["kind"] in ("hole", "line_end") for x in g["gaps"])
        o = client.get(f"/api/repertoire/orders?color={color}").json()["lines"]
        for states in o.values():
            for s in states.values():
                assert s["prefer"] in s["moves"]
                assert all(x["tier"] in ("line", "fine", "loose", "slip", "unchecked") for x in s["moves"].values())
    assert client.get("/api/repertoire/gaps?color=red").status_code == 422
    # order notes from a drill are checked before anything is recorded
    bad_note = {"ok": True, "notes": [{"ply": 4, "uci": "not-a-move"}]}
    assert client.post("/api/repertoire/drill/999999999", json=bad_note).status_code == 422
    note = {"ok": True, "notes": [{"ply": 4, "uci": "g1f3", "loss": 70}]}
    assert client.post("/api/repertoire/drill/999999999", json=note).status_code == 404


def test_the_opening_book_answers_with_moves():
    # (a saved-lines route once caught /api/lines/book and answered null with a 200)
    start = "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1"
    d = client.get("/api/book", params={"fen": start, "source": "mine", "color": "white"}).json()
    assert d["source"] == "mine" and isinstance(d["moves"], list) and d["moves"]
    assert client.get("/api/book", params={"fen": start, "source": "all", "color": "white"}).status_code == 422
