"""Repertoire workflow (plan weeks 9–12): notes per position, where each game left my repertoire, line drills.

Positions are matched by EPD, so transpositions count (1.d4 c6 2.e4 d5 is my Caro-Kann). For each game:
  mine      I played something other than my repertoire move  -> note the move to remember
  theirs    the opponent left my lines                          -> note the sideline
  line_end  the game followed my line to its end                 -> note the plan from there
  not_covered / no_repertoire / complete
"""
from __future__ import annotations

import random
from datetime import date, timedelta

import chess

FIELDS = {
    "placement": "Piece placement",
    "breaks": "Pawn breaks",
    "tactics": "Recurring tactics",
    "exchanges": "Favorable exchanges",
    "sidelines": "Sidelines",
    "reminder": "Move to remember",
}
INTERVALS = [1, 3, 7, 16, 35, 80]


def label(ply: int, san: str) -> str:
    return f"{(ply + 1) // 2}{'.' if ply % 2 else '...'}{san}"


def rep_index(con, color: str, before: str | None = None) -> dict:
    """epd -> {moves: {uci: san}, path: [uci...] (first path reaching it), names: set} for every position in my lines.
    `before`: only the lines added before then (a timestamp), i.e. my repertoire as it was at that moment."""
    pos: dict[str, dict] = {}
    sql, params = "SELECT path, name FROM repertoire WHERE color=?", [color]
    if before:
        sql += " AND created_at <= ?"
        params.append(before)
    for r in con.execute(sql, params):
        b = chess.Board()
        path: list[str] = []
        for u in r["path"].split():
            mv = chess.Move.from_uci(u)
            if mv not in b.legal_moves:
                break
            e = pos.setdefault(b.epd(), {"moves": {}, "path": list(path), "names": set()})
            e["moves"][u] = b.san(mv)
            if r["name"]:
                e["names"].add(r["name"])
            b.push(mv)
            path.append(u)
        pos.setdefault(b.epd(), {"moves": {}, "path": list(path), "names": set()})
        if r["name"]:
            pos[b.epd()]["names"].add(r["name"])
    return {"pos": pos}


def game_exit(con, game_id: str, indexes: dict | None = None, before: str | None = None) -> dict:
    """Where the game left my lines. Pass `indexes` (color -> rep_index) to reuse them across many games, or
    `before` to measure against my repertoire as it was then."""
    g = con.execute("SELECT id, my_color FROM games WHERE id=?", (game_id,)).fetchone()
    if not g:
        return {"kind": "unknown"}
    if indexes is not None:
        if g["my_color"] not in indexes:
            indexes[g["my_color"]] = rep_index(con, g["my_color"])
        idx = indexes[g["my_color"]]
    else:
        idx = rep_index(con, g["my_color"], before)
    if not idx["pos"]:
        return {"kind": "no_repertoire", "color": g["my_color"]}
    moves = con.execute("SELECT ply, san, uci, epd_before, fen_before, is_mine FROM moves WHERE game_id=? ORDER BY ply",
                        (game_id,)).fetchall()
    inside = False
    for m in moves:
        e = idx["pos"].get(m["epd_before"])
        if e is None or not e["moves"]:
            # inside my lines until now: the prepared line ended here; otherwise my lines never covered this game
            return _exit("line_end" if inside else "not_covered", m, e, g, None)
        inside = True
        if m["uci"] in e["moves"]:
            continue
        return _exit("mine" if m["is_mine"] else "theirs", m, e, g, e["moves"])
    return {"kind": "complete", "color": g["my_color"]}


def _exit(kind: str, m, e: dict | None, g, expected: dict | None) -> dict:
    return {"kind": kind, "color": g["my_color"], "ply": m["ply"], "fen": m["fen_before"], "epd": m["epd_before"],
            "played": label(m["ply"], m["san"]), "played_uci": m["uci"],
            "expected": [label(m["ply"], s) for s in (expected or {}).values()],
            "expected_uci": list((expected or {}).keys()),
            "rep_path": e["path"] if e else None, "names": sorted(e["names"]) if e else []}


DEFAULT_FIELD = {"mine": "reminder", "theirs": "sidelines", "line_end": "placement", "not_covered": "sidelines"}


MIX_PLIES = 4     # lines sharing their first four moves are the same branch: don't drill them back to back


LINES_PER_DAY = 12   # repertoire lines drilled a day; the rest of what's due waits for the next days


def _due(con, color: str | None = None) -> list[dict]:
    return [dict(r) for r in con.execute(
        """SELECT r.*, d.streak, d.due FROM repertoire r LEFT JOIN repertoire_drill d ON d.rep_id = r.id
           WHERE (? IS NULL OR r.color = ?) AND (d.due IS NULL OR d.due <= ?)""",
        (color, color, date.today().isoformat()))]


def drilled_today(con) -> int:
    try:
        return con.execute("""SELECT COUNT(*) FROM repertoire_activity
                              WHERE kind = 'drill' AND date(ts, 'localtime') = date('now', 'localtime')""").fetchone()[0]
    except Exception:      # no activity table yet (older or test databases)
        return 0


def todays_share(con) -> list[dict]:
    """Today's due lines, both colours, up to what's left of the day's LINES_PER_DAY: lines I slipped on (and new ones)
    first, then the longest overdue. When a lot comes due at once, the rest spreads over the next days."""
    room = max(0, LINES_PER_DAY - drilled_today(con))
    rows = sorted(_due(con), key=lambda r: (r["streak"] or 0, r["due"] or "", r["id"]))
    return rows[:room]


def drill_counts(con, color: str) -> dict:
    """{due: this colour's lines in today's share, waiting: its due lines held over for a later day}."""
    share = sum(1 for r in todays_share(con) if r["color"] == color)
    return {"due": share, "waiting": len(_due(con, color)) - share, "cap": LINES_PER_DAY}


def drill_next(con, color: str, after: int | None = None, any_line: bool = False, extra: bool = False) -> dict | None:
    """A line from today's share, picked at random so the drill comes in mixed order rather than the order lines were
    added. With `extra`, any due line of that colour (keeping going past the day's share).
    With `any_line`, any line of that colour (a practice drill on demand, due or not).
    After a line (`after`), one from a different branch when there is one, so neighbours don't prompt each other."""
    if any_line:
        due = [dict(r) for r in con.execute(
            "SELECT r.*, d.streak, d.due FROM repertoire r LEFT JOIN repertoire_drill d ON d.rep_id = r.id WHERE r.color=?",
            (color,))]
    elif extra:
        due = _due(con, color)
    else:
        due = [r for r in todays_share(con) if r["color"] == color]
    if not due:
        return None
    prev = con.execute("SELECT path FROM repertoire WHERE id=?", (after,)).fetchone() if after else None
    if prev:
        stem = prev["path"].split()[:MIX_PLIES]
        other = [r for r in due if r["id"] != after and r["path"].split()[:MIX_PLIES] != stem]
        due = other or [r for r in due if r["id"] != after] or due
    if any_line:   # practice: lines with key moves come up more often
        keys = key_moves(con, color)
        return random.choices(due, weights=[1 + keys.get(r["path"], 0) for r in due])[0]
    return random.choice(due)


def key_moves(con, color: str) -> dict[str, int]:
    """path -> how many key moves the engine check found in that line."""
    try:
        from analysis.rep_prep import VERSION
        rows = con.execute("SELECT path, data FROM rep_moments WHERE color=? AND version=?", (color, VERSION)).fetchall()
    except Exception:          # no engine check yet (older or test databases)
        return {}
    import json
    return {r["path"]: sum(1 for m in json.loads(r["data"]) if m["kind"] == "key") for r in rows}


def drill_result(con, rep_id: int, ok: bool, practice: bool = False) -> dict:
    """Record a drilled line. A due drill moves the line along its spacing (or back to tomorrow on a slip).
    A practice drill (on demand) leaves a clean line's schedule alone, so extra practice doesn't push it out of sight;
    a slip in practice still brings the line back tomorrow."""
    r = con.execute("SELECT streak, due FROM repertoire_drill WHERE rep_id=?", (rep_id,)).fetchone()
    tomorrow = (date.today() + timedelta(days=1)).isoformat()
    if practice and ok:
        streak, due = (r["streak"], r["due"]) if r else (0, None)
        con.execute("INSERT INTO repertoire_activity (kind, ref) VALUES ('practice', ?)", (str(rep_id),))
        con.commit()
        return {"streak": streak, "due": due, "practice": True}
    streak = ((r["streak"] if r else 0) + 1) if ok else 0
    line = con.execute("SELECT color, path FROM repertoire WHERE id=?", (rep_id,)).fetchone()
    # a line with key moves climbs the intervals one step slower, so it comes back more often
    slower = 1 if line and key_moves(con, line["color"]).get(line["path"]) else 0
    days = INTERVALS[max(0, min(streak, len(INTERVALS)) - 1 - slower)] if streak else 1
    due = (date.today() + timedelta(days=days)).isoformat()
    if practice and r and r["due"] and r["due"] < tomorrow:
        due = r["due"]                       # already due sooner: keep that
    con.execute("""INSERT INTO repertoire_drill (rep_id, streak, due, last_result, last_ts) VALUES (?,?,?,?,datetime('now'))
                   ON CONFLICT(rep_id) DO UPDATE SET streak=excluded.streak, due=excluded.due,
                   last_result=excluded.last_result, last_ts=excluded.last_ts""",
                (rep_id, streak, due, "ok" if ok else "failed"))
    con.execute("INSERT INTO repertoire_activity (kind, ref) VALUES (?, ?)", ("practice" if practice else "drill", str(rep_id)))
    con.commit()
    return {"streak": streak, "due": due, "practice": practice}


def week_repertoire(con, a: str, b: str) -> int:
    """Days in [a, b] with repertoire work (a note added or a line drilled): the plan's 'repertoire review'."""
    return con.execute(
        """SELECT COUNT(DISTINCT d) FROM (
               SELECT substr(created_at,1,10) d FROM repertoire_notes
               UNION ALL SELECT substr(ts,1,10) FROM repertoire_activity)
           WHERE d BETWEEN ? AND ?""", (a, b)).fetchone()[0]
