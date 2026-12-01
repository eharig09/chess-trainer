"""Browser checks against the running app (http://127.0.0.1:8000, with the built front end), using the installed
Microsoft Edge through Playwright. Skipped when the server isn't running.

Read-only except the review-navigation test, which backs up and restores the game's saved lines.
"""
import sqlite3
import urllib.request

import chess
import pytest

from analysis.common import DB_PATH

URL = "http://127.0.0.1:8000/"


def _server_up() -> bool:
    try:
        urllib.request.urlopen(URL + "api/meta", timeout=2)
        return True
    except OSError:
        return False


pytestmark = pytest.mark.skipif(not _server_up(), reason="app server not running on 127.0.0.1:8000")

PAGES = {
    "plan": ".due-today", "today": ".today-steps", "games": "table", "journal": ".page-head", "tactics": ".mode-grid",
    "think": ".page-head", "endgames": ".topic-card", "endgames/quiz/square": ".study", "squares": ".page-head",
    "openings/report": ".jump-bar", "openings/explorer?color=black&path=e2e4,c7c6": ".move-tree",
    "openings/repertoire": ".move-tree", "themes": ".page-head", "history": ".timeline", "teach": ".teach-grid",
    "teach/game/checks": ".study", "overview": ".rating-chart svg", "time": ".clock-curve svg", "convert": ".conv-row", "warmup": ".study",
}


@pytest.fixture(scope="module")
def browser():
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        br = p.chromium.launch(channel="msedge", headless=True)
        yield br
        br.close()


def _fake_trainer(page, puzzle, posted=None):
    """Serve one puzzle to the tactics trainer with every write faked (session, check, attempt, crash report)."""
    import json
    day = {"sittings": 0, "seconds": 0, "attempted": 0, "solved": 0, "credit": 0,
           "lichess": {"puzzles": 0, "solved": 0, "seconds": 0, "sittings": 0}}
    served = []
    ok = lambda body: (lambda r: r.fulfill(status=200, content_type="application/json", body=json.dumps(body)))
    page.route("**/api/sync*", ok({"added": 0, "error": None, "games": [], "puzzles": {"added": 0, "error": None}}))
    page.route("**/api/tactics/session", ok({"id": 0, "day": day}))
    page.route("**/api/tactics/next*", lambda r: (served.append(1), r.fulfill(
        status=200, content_type="application/json", body=json.dumps({"puzzle": puzzle if len(served) == 1 else None})))[1])
    page.route("**/api/tactics/puzzle/*/check", ok({"ok": False, "mate": False, "san": "Kf1", "win": 10.0, "expected": 90.0}))
    page.route("**/api/tactics/puzzle/*/attempt", ok({
        "correct": True, "decision_ok": None, "line_match": None, "line_written": [], "line_len": 1, "motif_ok": None,
        "motif_labels": [], "due": None, "streak": 1, "session": None}))
    page.route("**/api/client-error", lambda r: ((posted if posted is not None else []).append(r.request.post_data_json), ok({"ok": True})(r))[1])


EXT_PUZZLE = {   # a Lichess-shaped puzzle: its id has a colon, it has no game and no previous position
    "id": "li:uiTest", "game_id": None, "ply": None, "fen": "6k1/5ppp/8/8/8/8/5PPP/R5K1 w - - 0 1", "solver": "white",
    "source": "lichess", "is_tactic": True, "found": False, "line": ["a1a8"], "line_san": ["Ra8#"], "motifs": [],
    "motif_labels": [], "gain": None, "mate_in": 1, "phase": "endgame", "piece": None, "win_best": None,
    "false_alarm": False, "played_san": None, "played_uci": None, "prev_san": None, "prev_uci": None, "prev_fen": None,
    "best_moves": [], "forcing": ["Ra8#"], "time_trouble": False, "clock": None, "game": None, "review": None,
    "ext": {"origin": "lichess", "rating": 1500, "url": "https://lichess.org/training/uiTest"}}


def test_a_move_on_a_lichess_puzzle_keeps_the_page(browser):
    """Lichess ids ("li:...") once made the board build an invalid selector, and the first move blanked the page."""
    page = browser.new_page(viewport={"width": 1366, "height": 900})
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    _fake_trainer(page, EXT_PUZZLE)
    page.goto(URL + "#/tactics/due")
    page.wait_for_selector(".study-side .prompt", timeout=15000)
    assert page.get_by_role("button", name="Yes, there's a tactic").count() == 0      # a Lichess puzzle is always a tactic
    _drag(page, "a1a8")
    page.wait_for_selector(".study-side .banner", timeout=5000)
    assert "Solved" in page.locator(".study-side .banner").inner_text()
    page.close()
    assert errors == []


def test_a_page_that_crashes_shows_a_way_back_and_reports_it(browser):
    page = browser.new_page(viewport={"width": 1366, "height": 900})
    posted = []
    _fake_trainer(page, {**EXT_PUZZLE, "forcing": None}, posted)     # broken data: showing the list throws
    page.goto(URL + "#/tactics/due")
    page.wait_for_selector(".study-side .prompt", timeout=15000)
    page.get_by_role("button", name="check my list").click()
    page.wait_for_selector("[role=alert]", timeout=5000)
    assert "Something went wrong" in page.locator("[role=alert]").inner_text()
    page.wait_for_timeout(300)
    assert posted and posted[0]["url"] == "#/tactics/due" and posted[0]["message"]
    page.get_by_role("link", name="Back to Today").click()          # another page clears it
    page.wait_for_selector(".today-steps", timeout=15000)
    assert page.locator("[role=alert]").count() == 0
    page.close()


@pytest.mark.parametrize("route", list(PAGES))
def test_page_loads_without_errors(browser, route):
    page = browser.new_page(viewport={"width": 1366, "height": 768})
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.goto(URL + "#/" + route)
    page.wait_for_selector(PAGES[route], timeout=15000)
    page.wait_for_load_state("networkidle")
    page.close()
    assert errors == []


def _drag(page, uci):
    a = page.locator(f'[data-square="{uci[:2]}"]').first.bounding_box()
    b = page.locator(f'[data-square="{uci[2:4]}"]').first.bounding_box()
    page.mouse.move(a["x"] + a["width"] / 2, a["y"] + a["height"] / 2)
    page.mouse.down()
    page.mouse.move(b["x"] + b["width"] / 2, b["y"] + b["height"] / 2, steps=8)
    page.mouse.up()
    page.wait_for_timeout(500)


def test_review_forward_follows_the_game_and_arrows_switch_lines(browser):
    con = sqlite3.connect(DB_PATH)
    gid = con.execute("SELECT id FROM games WHERE ply_count >= 30 ORDER BY date DESC LIMIT 1").fetchone()[0]
    key = f"review-{gid}"
    saved = con.execute("SELECT key, tree, line, updated_at FROM analysis_lines WHERE key=?", (key,)).fetchone()
    moves = [r[0] for r in con.execute("SELECT san FROM moves WHERE game_id=? ORDER BY ply", (gid,))]
    try:
        page = browser.new_page(viewport={"width": 1366, "height": 768})
        page.goto(URL + f"#/games/{gid}")
        page.wait_for_selector(".move-tree")
        page.wait_for_timeout(800)
        for _ in range(10):
            page.keyboard.press("ArrowRight")
        b = chess.Board()
        for s in moves[:10]:
            b.push_san(s)
        game_next = b.parse_san(moves[10])
        alt = next(m for m in b.legal_moves if m != game_next and not b.is_capture(m))
        _drag(page, alt.uci())
        page.keyboard.press("ArrowLeft")
        page.keyboard.press("ArrowRight")
        page.wait_for_timeout(300)
        cur = lambda: page.locator(".mt-move.on").first.inner_text()
        assert cur().startswith(moves[10].rstrip("+#")), "▶ should follow the game, not the side line"
        page.keyboard.press("ArrowDown")
        page.wait_for_timeout(300)
        assert b.san(alt) in cur()
        page.keyboard.press("ArrowUp")
        page.wait_for_timeout(300)
        assert cur().startswith(moves[10].rstrip("+#"))
        page.wait_for_timeout(800)       # let the debounced save happen before restoring
        page.close()
    finally:
        con.execute("DELETE FROM analysis_lines WHERE key=?", (key,))
        if saved:
            con.execute("INSERT INTO analysis_lines (key, tree, line, updated_at) VALUES (?,?,?,?)", saved)
        con.commit()
        con.close()


def test_explorer_hover_draws_an_arrow(browser):
    page = browser.new_page(viewport={"width": 1366, "height": 768})
    page.goto(URL + "#/openings/explorer?color=black&path=e2e4,c7c6")
    page.wait_for_selector(".xp-row[role=row]:not(.xp-headrow)")
    page.wait_for_timeout(800)
    colors = "() => Array.from(document.querySelectorAll('.piece-board svg line, .piece-board svg path'))"              ".map(e => e.getAttribute('stroke') || e.getAttribute('fill')).filter(c => c && c.startsWith('rgba(230'))"
    assert page.evaluate(colors) == []
    page.locator(".xp-row[role=row]:not(.xp-headrow)").nth(1).hover()
    page.wait_for_timeout(300)
    assert page.evaluate(colors), "hovering a move should draw the amber arrow"
    page.close()


_ARROWS = "() => Array.from(document.querySelectorAll('.piece-board svg path[stroke]')).map(p => p.getAttribute('stroke'))"


def _rdrag(page, a, b):
    pa = page.locator(f'[data-square="{a}"]').first.bounding_box()
    pb = page.locator(f'[data-square="{b}"]').first.bounding_box()
    page.mouse.move(pa["x"] + pa["width"] / 2, pa["y"] + pa["height"] / 2)
    page.mouse.down(button="right")
    page.mouse.move(pb["x"] + pb["width"] / 2, pb["y"] + pb["height"] / 2, steps=8)
    page.mouse.up(button="right")
    page.wait_for_timeout(200)


def test_hover_arrow_does_not_stick_after_clicking_a_row(browser):
    # explorer drawings are kept per position in the saved lines; this test only draws temporary arrows
    page = browser.new_page(viewport={"width": 1366, "height": 768})
    page.goto(URL + "#/openings/explorer?color=black&path=e2e4")
    page.wait_for_selector(".xp-row[role=row]:not(.xp-headrow)")
    page.wait_for_timeout(1000)
    row = page.locator(".xp-row[role=row]:not(.xp-headrow)").nth(1)
    row.hover()
    row.click()
    page.wait_for_timeout(1500)
    assert not [c for c in page.evaluate(_ARROWS) if c.startswith("rgba(230")], "the hovered move's arrow stayed on the new position"
    page.close()


def test_arrows_on_the_same_squares_never_pile_up_and_can_be_cleared(browser):
    page = browser.new_page(viewport={"width": 1366, "height": 768})
    page.goto(URL + "#/openings/explorer?color=black&path=e2e4,e7e5")
    page.wait_for_selector(".xp-row[role=row]:not(.xp-headrow)")
    page.wait_for_timeout(1000)
    for _ in range(3):
        _rdrag(page, "g1", "f3")          # on top of the engine's arrow
        assert len(page.evaluate(_ARROWS)) == 1
        _rdrag(page, "g1", "f3")          # erase it by drawing it again
        assert len(page.evaluate(_ARROWS)) == 1
    page.keyboard.press("Escape")
    page.wait_for_timeout(200)
    assert page.evaluate(_ARROWS) == [], "Esc should clear every arrow"
    page.close()
