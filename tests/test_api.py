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
    "/api/endgames/books", "/api/endgames/quiz/families", "/api/endgames/studies/kp-key", "/api/themes",
    "/api/teach", "/api/teach/library?kind=puzzle&concept=fork", "/api/history", "/api/squares/stats", "/api/timeuse", "/api/timeuse?speed=rapid", "/api/endgames/conversion", "/api/plan/week/1/suggest", "/api/tactics/warmup",
]


@pytest.mark.parametrize("path", GETS)
def test_get_endpoints_answer(path):
    t = time.time()
    r = client.get(path)
    assert r.status_code == 200, (path, r.text[:200])
    assert time.time() - t < 5, path


def test_today_lists_the_steps_in_order():
    d = client.get("/api/today").json()
    assert [s["key"] for s in d["steps"]] == ["puzzles", "journal", "repertoire", "endgames", "themes", "slow", "review"]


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
