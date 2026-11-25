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
