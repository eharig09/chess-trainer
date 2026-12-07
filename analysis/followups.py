"""Follow-ups from a reviewed game: the training that game showed I need.

Once the engine has been shown for a game (a full review's second pass, or a quick analysis), its lessons are
already in the app's material; this module collects them, each with a link, the place in the game it came from,
and whether I have practised it since the review:

  puzzles     tactics I missed, or that my mistakes gave away (own-game puzzles)
  repertoire  where I left my lines (drill the line), or my opponent left them (prepare a reply); opening mistakes in
              my journal (add the engine's move to my lines)
  endgame     an ending I spoiled (play it again with the coach), with the related endgame-path lesson
  convert     a winning position I didn't convert

Nothing is copied or scheduled: an item counts as done once there is an attempt after the review was opened,
and after that the usual spaced repetition of each kind takes over.
"""
from __future__ import annotations

from datetime import date, timedelta

import chess

from analysis import repertoire

WINDOW_DAYS = 14          # follow-ups from games reviewed this recently show on Today
GAME_PUZZLES = "p.game_id=? AND p.dup=0 AND ((p.source='mine' AND p.found=0) OR p.source='opponent')"


def move_label(ply: int, san: str | None = None) -> str:
    n = (ply + 1) // 2
    return f"{n}{'.' if ply % 2 else '...'}{san}" if san else f"move {n}"


def related_topic(fen: str, goal: str) -> str | None:
    """The endgame-path topic closest to a position from my games (None when nothing fits)."""
    b = chess.Board(fen)
    pieces = lambda c: {pt: n for pt in (chess.KNIGHT, chess.BISHOP, chess.ROOK, chess.QUEEN) if (n := len(b.pieces(pt, c)))}
    w, bl = pieces(chess.WHITE), pieces(chess.BLACK)
    pawns = list(b.pieces(chess.PAWN, chess.WHITE)) + list(b.pieces(chess.PAWN, chess.BLACK))
    if not w and not bl:                                    # pawn endings
        if len(pawns) == 1:
            return "rookpawn" if chess.square_file(pawns[0]) in (0, 7) else "kp"
        both = b.pieces(chess.PAWN, chess.WHITE) and b.pieces(chess.PAWN, chess.BLACK)
        return "race" if both else "kp"
    if w == {chess.ROOK: 1} and bl == {chess.ROOK: 1} and len(pawns) <= 2:
        return "lucena" if goal == "win" else "philidor"
    for mine, other in ((w, bl), (bl, w)):
        if mine == {chess.QUEEN: 1} and not other and pawns:
            return "qp" if len(pawns) == 1 else "qpawns"
    return None


def _since(review: dict) -> str:
    return review.get("revealed_at") or review.get("completed_at") or "0000"


def for_game(con, gid: str, conversions: list[dict] | None = None, review: dict | None = None) -> dict:
    """Follow-ups from one game. `conversions` are the conversion positions of this game (they're found elsewhere)."""
    g = con.execute("SELECT id, date, opponent, my_color, result FROM games WHERE id=?", (gid,)).fetchone()
    if not g:
        return {"game": None, "items": []}
    if review is None:
        r = con.execute("SELECT * FROM game_reviews WHERE game_id=?", (gid,)).fetchone()
        review = dict(r) if r else {}
    since = _since(review)
    src = f"vs {g['opponent']}"
    items: list[dict] = []

    # puzzles: one item for the game's tactics, done when each has been tried since the review
    rows = con.execute(f"SELECT p.id, p.ply, p.source FROM puzzles p WHERE {GAME_PUZZLES} ORDER BY p.ply", (gid,)).fetchall()
    if rows:
        tried = {r[0] for r in con.execute(
            f"SELECT DISTINCT puzzle_id FROM puzzle_attempts WHERE ts >= ? AND puzzle_id IN ({','.join('?' * len(rows))})",
            (since, *[r["id"] for r in rows]))}
        left = [r for r in rows if r["id"] not in tried]
        missed = sum(1 for r in rows if r["source"] == "mine")
        allowed = sum(1 for r in rows if r["source"] == "opponent")
        what = " and ".join(x for x in (f"{missed} you missed" if missed else "", f"{allowed} your moves gave away" if allowed else "") if x)
        items.append({"kind": "puzzles", "title": f"Solve {len(rows)} tactic{'s' if len(rows) != 1 else ''}",
                      "detail": what,
                      "where": ", ".join(move_label(r["ply"]) for r in rows[:4]) + ("…" if len(rows) > 4 else ""),
                      "href": f"#/tactics/game/{gid}", "total": len(rows), "left": len(left), "done": not left})

    # repertoire: where the game left my lines, measured against the repertoire I had when I reviewed it (so adding
    # the missing reply closes this item instead of turning it into a different one)
    ex = repertoire.game_exit(con, gid, before=since if since != "0000" else None)
    if ex["kind"] == "mine" and ex.get("rep_path") is not None:
        line = _rep_line(con, ex["color"], ex["rep_path"], ex.get("expected_uci") or [])
        if line:
            drilled = con.execute("SELECT 1 FROM repertoire_activity WHERE kind='drill' AND ref=? AND ts >= ?",
                                  (str(line["id"]), since)).fetchone()
            items.append({"kind": "repertoire", "title": f"Drill your line: {', '.join(ex['expected'])}",
                          "detail": f"You played {ex['played']} and left your repertoire.", "where": ex["played"],
                          "href": f"#/openings/repertoire?drill={line['id']}", "total": 1, "left": 0 if drilled else 1,
                          "done": bool(drilled)})
    elif ex["kind"] == "theirs" and ex.get("rep_path") is not None:
        game_path = [r[0] for r in con.execute("SELECT uci FROM moves WHERE game_id=? AND ply <= ? ORDER BY ply",
                                               (gid, ex["ply"]))]
        covered = reply_added(con, ex["color"], ex["fen"], ex["played_uci"])
        noted = con.execute("SELECT 1 FROM repertoire_notes WHERE game_id=?", (gid,)).fetchone()
        items.append({"kind": "repertoire", "title": f"Prepare a reply to {ex['played']}",
                      "detail": f"Your opponent left your lines (you prepared {' / '.join(ex['expected'])}). "
                                "Choose a reply in this position and add the line to your repertoire.",
                      "where": ex["played"],
                      "href": f"#/openings/repertoire?color={ex['color']}&path={','.join(game_path)}&game={gid}",
                      "total": 1, "left": 0 if covered or noted else 1, "done": bool(covered or noted)})

    # opening mistakes in my journal: the engine's move goes into my lines (analysis/rep_fixes.py); when I had left my
    # lines before the mistake, the "Drill your line" item above is the fix
    from analysis import rep_fixes
    for fx in rep_fixes.for_game(con, gid):
        if fx["kind"] == "drill":
            continue
        where = f" (chapter “{fx['chapter']}”)" if fx["chapter"] else ""
        items.append({"kind": "repertoire",
                      "title": f"Replace {fx['played']} with {fx['best']} in your lines" if fx["kind"] == "replace"
                      else f"Add {fx['best']} to your repertoire",
                      "detail": f"Your opening mistake was {fx['played']}. Put the engine's move into your lines{where}; "
                                "it's then due at once, at the front of your drill queue.",
                      "where": fx["played"], "href": f"#/openings/repertoire?fix={fx['journal_id']}&color={fx['color']}",
                      "total": 1, "left": 0 if fx["fixed"] else 1, "done": fx["fixed"]})

    # endings I spoiled, and winning positions I didn't convert: play them again with the coach
    from analysis import endgame_drills as drills
    studies = [(r["id"], r["ply"], r["fen"], r["goal"], "endgame",
                f"{'Win' if r['goal'] == 'win' else 'Hold'} the ending again",
                f"In the game you played {move_label(r['ply'], r['played_san'])} and "
                f"{'threw away the win' if r['goal'] == 'win' else 'lost a drawn ending'}.")
               for r in con.execute("SELECT * FROM endgame_mine WHERE game_id=? ORDER BY ply", (gid,))]
    studies += [(p["id"], p["ply"], p["fen"], "win", "convert", f"Convert your {p['lead']}-point lead",
                 f"You were winning (win chance {p['win']}%) and the game ended in a {p['result']}.")
                for p in (conversions or [])]
    for sid, ply, fen, goal, kind, title, detail in studies:
        tried = con.execute("SELECT 1 FROM endgame_attempts WHERE study_id=? AND ts >= ?", (sid, since)).fetchone()
        topic = related_topic(fen, goal) if kind == "endgame" else None
        items.append({"kind": kind, "title": title, "detail": detail, "where": move_label(ply),
                      "href": f"#/endgames/study/{sid}?mode=train", "total": 1, "left": 0 if tried else 1, "done": bool(tried),
                      "lesson": {"title": drills.TOPIC[topic]["title"], "href": f"#/endgames/learn/{topic}"}
                      if topic in drills.TOPIC else None})

    for it in items:
        it["source"] = f"{src}, {it['where']}" if it.get("where") else src
    cards = con.execute("SELECT COUNT(*) FROM journal WHERE game_id=?", (gid,)).fetchone()[0]
    return {"game": {**dict(g), "review_status": review.get("status"), "since": since}, "items": items, "journal_cards": cards}


def reply_added(con, color: str, fen: str, played_uci: str) -> bool:
    """Whether my repertoire now has a move in the position after the opponent's move (any move order reaching it)."""
    b = chess.Board(fen)
    b.push(chess.Move.from_uci(played_uci))
    return bool(repertoire.rep_index(con, color)["pos"].get(b.epd(), {}).get("moves"))


def _rep_line(con, color: str, rep_path: list[str], expected: list[str]) -> dict | None:
    """The shortest line in my repertoire through the position where I left it, playing my prepared move."""
    best = None
    for u in expected:
        prefix = " ".join([*rep_path, u])
        r = con.execute("SELECT id, path FROM repertoire WHERE color=? AND (path = ? OR path LIKE ?) "
                        "ORDER BY length(path) LIMIT 1", (color, prefix, prefix + " %")).fetchone()
        if r and (best is None or len(r["path"]) < len(best["path"])):
            best = dict(r)
    return best


def recent(con, conversions_for=None, days: int = WINDOW_DAYS) -> list[dict]:
    """Follow-ups still to do from games whose engine was shown in the last `days` days (any game I chose to
    review, serious or not), newest first."""
    since = (date.today() - timedelta(days=days)).isoformat()
    out = []
    for r in con.execute(
            """SELECT rv.* FROM game_reviews rv JOIN games g ON g.id = rv.game_id
                WHERE rv.status IN ('revealed', 'done')
                  AND COALESCE(rv.revealed_at, rv.completed_at, '') >= ?
                ORDER BY COALESCE(rv.revealed_at, rv.completed_at) DESC""", (since,)):
        f = for_game(con, r["game_id"], conversions_for(r["game_id"]) if conversions_for else None, dict(r))
        left = [it for it in f["items"] if not it["done"]]
        if left:
            out.append({**f, "items": left})
    return out
