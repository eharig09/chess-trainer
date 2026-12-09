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
    """Days in [a, b] with repertoire work (a note added, a line drilled or an opening book): the plan's 'repertoire review'."""
    from analysis import books
    days = books.opening_days(con, a, b)
    days |= {r[0] for r in con.execute(
        """SELECT DISTINCT d FROM (
               SELECT substr(created_at,1,10) d FROM repertoire_notes
               UNION ALL SELECT substr(ts,1,10) FROM repertoire_activity)
           WHERE d BETWEEN ? AND ?""", (a, b))}
    return len(days)


# ------------------------------------------------------------------------------------------------------ editing
# Every edit returns `undo`: {drop: line ids to delete, rows: repertoire rows to put back, drill: their drill rows}.
REP_COLS = ("id", "color", "path", "san_line", "name", "source", "note", "created_at", "chapter")


def san_line(path: list[str]) -> str:
    """The line in SAN; ValueError naming the first illegal move."""
    b, sans = chess.Board(), []
    for u in path:
        try:
            mv = chess.Move.from_uci(u)
        except ValueError:
            raise ValueError(u) from None
        if mv not in b.legal_moves:
            raise ValueError(u)
        sans.append(b.san(mv))
        b.push(mv)
    return " ".join(sans)


def ends_on_mine(color: str, path: list[str]) -> bool:
    return bool(path) and (len(path) % 2 == 1) == (color == "white")


def lines_through(con, color: str, path: list[str]) -> list[dict]:
    """My lines that pass through (or end at) the position after `path`, played in this order."""
    pre = " ".join(path)
    return [dict(r) for r in con.execute("SELECT * FROM repertoire WHERE color=? ORDER BY id", (color,))
            if not pre or r["path"] == pre or r["path"].startswith(pre + " ")]


def _drill_rows(con, ids: list[int]) -> list[dict]:
    if not ids:
        return []
    q = ",".join("?" * len(ids))
    return [dict(r) for r in con.execute(f"SELECT * FROM repertoire_drill WHERE rep_id IN ({q})", ids)]


def _merge(undo: dict, more: dict) -> dict:
    """One undo for two edits made in order (`more` after `undo`)."""
    for k in ("drop", "rows", "drill"):
        undo[k] = undo[k] + more[k]
    return undo


def _delete(con, ids: list[int]) -> None:
    for i in ids:
        con.execute("DELETE FROM repertoire WHERE id=?", (i,))
        con.execute("DELETE FROM repertoire_drill WHERE rep_id=?", (i,))


def save_line(con, color: str, path: list[str], name: str | None = None, source: str = "current",
              note: str | None = None, commit: bool = True, chapter: str | None = None) -> dict:
    """Add a line ending on my move. A shorter line of mine that this one continues grows in place (it keeps its drill
    record and chapter, and comes up for a drill today, for the new moves); the same line again only updates its name
    and note; one that a longer line of mine already plays changes nothing (it would be drilled twice). A new line goes in `chapter`, or the chapter of the lines it's grouped with (analysis.rep_chapters)."""
    if not ends_on_mine(color, path):
        raise ValueError("the line must end with your own move")
    sans = san_line(path)
    p = " ".join(path)
    same = con.execute("SELECT * FROM repertoire WHERE color=? AND path=?", (color, p)).fetchone()
    if same:
        con.execute("UPDATE repertoire SET name=COALESCE(?, name), source=?, note=COALESCE(?, note) WHERE id=?",
                    (name, source, note, same["id"]))
        out = {"id": same["id"], "extended": None, "san_line": sans, "name": name or same["name"],
               "undo": {"drop": [same["id"]], "rows": [dict(same)], "drill": _drill_rows(con, [same["id"]])}}
    elif longer := lines_through(con, color, path):
        out = {"id": longer[0]["id"], "extended": None, "san_line": sans, "name": longer[0]["name"],
               "undo": {"drop": [], "rows": [], "drill": []}}
    else:
        shorter = [r for r in lines_through(con, color, []) if p.startswith(r["path"] + " ")]
        if not name:
            from analysis import openings
            name = (openings.opening_name(con, path) or {}).get("name")
        if shorter:
            old = max(shorter, key=lambda r: len(r["path"]))
            drill = _drill_rows(con, [old["id"]])
            con.execute("UPDATE repertoire SET path=?, san_line=?, name=?, note=COALESCE(?, note) WHERE id=?",
                        (p, sans, old["name"] or name, note, old["id"]))
            con.execute("UPDATE repertoire_drill SET due=MIN(due, ?) WHERE rep_id=?", (date.today().isoformat(), old["id"]))
            out = {"id": old["id"], "extended": old["san_line"], "san_line": sans, "name": old["name"] or name,
                   "undo": {"drop": [old["id"]], "rows": [old], "drill": drill}}
        else:
            cur = con.execute("INSERT INTO repertoire (color, path, san_line, name, source, note, chapter) "
                              "VALUES (?,?,?,?,?,?,?)", (color, p, sans, name, source, note, chapter))
            if not chapter:
                from analysis import rep_chapters
                rep_chapters.assign_missing(con, color)
            out = {"id": cur.lastrowid, "extended": None, "san_line": sans, "name": name,
                   "undo": {"drop": [cur.lastrowid], "rows": [], "drill": []}}
    if commit:
        con.commit()
    return out


def drop_covered(con) -> list[str]:
    """Remove lines that a longer line of mine plays in full (left from when extending a line added a second one), so
    the drill doesn't ask for the old, shorter version too. Lines with a note of their own stay."""
    rows = [dict(r) for r in con.execute("SELECT id, color, path, san_line, note FROM repertoire")]
    old = [r for r in rows if not r["note"] and any(
        o["color"] == r["color"] and o["path"].startswith(r["path"] + " ") for o in rows)]
    _delete(con, [r["id"] for r in old])
    con.commit()
    return [r["san_line"] for r in old]


def remove_through(con, color: str, path: list[str], keep_before: bool = True, commit: bool = True) -> dict:
    """Remove the last move of `path` and everything after it: every line through it. With `keep_before`, when none of
    my lines is left through the moves before it (back to my own last move), those moves stay as a shorter line."""
    gone = lines_through(con, color, path)
    if not path or not gone:
        raise LookupError("no line of yours goes through this move")
    ids = [r["id"] for r in gone]
    undo = {"drop": [], "rows": gone, "drill": _drill_rows(con, ids)}
    _delete(con, ids)
    kept = None
    before = path[:-1] if ends_on_mine(color, path[:-1]) else path[:-2]
    if keep_before and before and not lines_through(con, color, before):
        kept = save_line(con, color, before, name=gone[0]["name"], commit=False, chapter=gone[0].get("chapter"))
        _merge(undo, kept["undo"])
    if commit:
        con.commit()
    return {"removed": [r["san_line"] for r in gone], "kept": kept and kept["san_line"], "undo": undo}


def replace_move(con, color: str, old: list[str], new: list[str]) -> dict:
    """Change my move: every line through `old` (which ends on my move) goes, and `new` (another move of mine from the
    same position, and whatever follows it) comes in."""
    k = len(old) - 1
    if not ends_on_mine(color, old) or len(new) <= k or new[:k] != old[:k] or new[k] == old[k]:
        raise ValueError("the new line must leave the old one at the same move of yours")
    san_line(new)                                      # check it before removing anything
    r = remove_through(con, color, old, keep_before=False, commit=False)
    a = save_line(con, color, new, commit=False, chapter=(r["undo"]["rows"] or [{}])[0].get("chapter"))
    con.commit()
    _merge(r["undo"], a["undo"])
    return {"removed": r["removed"], "added": a["san_line"], "id": a["id"], "undo": r["undo"]}


def undo_edit(con, undo: dict) -> None:
    """Put back what an edit changed (its `undo`)."""
    _delete(con, [int(i) for i in undo.get("drop", [])])
    for row in undo.get("rows", []):
        con.execute(f"INSERT OR REPLACE INTO repertoire ({', '.join(REP_COLS)}) VALUES ({', '.join('?' * len(REP_COLS))})",
                    tuple(row.get(c) for c in REP_COLS))
    for d in undo.get("drill", []):
        con.execute("INSERT OR REPLACE INTO repertoire_drill (rep_id, streak, due, last_result, last_ts) VALUES (?,?,?,?,?)",
                    (d["rep_id"], d["streak"], d["due"], d.get("last_result"), d.get("last_ts")))
    con.commit()
