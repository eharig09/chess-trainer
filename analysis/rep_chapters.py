"""Repertoire chapters: my lines grouped for study, the way an opening book splits them.

Each line has a chapter (repertoire.chapter). Lines without one are grouped automatically (`auto_groups`):
  1. the tree of my lines is split at its branch points until each part has at most MAX_LINES lines;
  2. a small part (SMALL lines or fewer) whose line reaches a position of a bigger part by another move order
     (a transposition: 1.d4 c6 2.e4 d5 is my Caro-Kann) joins it;
  3. small parts that branch off at the same position go together ("Other replies · 1...f5, 1...e6").
A new line joins the chapter its group-mates are already in, so renamed chapters keep their names. Chapters can be
renamed, lines moved between them, and everything regrouped; each change returns an `undo` (repertoire.undo_edit).
"""
from __future__ import annotations

from collections import Counter, defaultdict
from datetime import date

import chess

MAX_LINES = 8
SMALL = 2
GENERIC = ("Queen's Pawn Game", "King's Pawn Game")      # families named after the first move only: use the variation


def _epds(moves: list[str]) -> list[str]:
    b, out = chess.Board(), []
    for u in moves:
        try:
            b.push_uci(u)
        except ValueError:
            break
        out.append(b.epd())
    return out


def _common(paths: list[list[str]]) -> list[str]:
    if not paths:
        return []
    out = []
    for k, u in enumerate(paths[0]):
        if all(len(p) > k and p[k] == u for p in paths):
            out.append(u)
        else:
            break
    return out


def _majority_start(paths: list[list[str]]) -> list[str]:
    """The longest opening most of these lines share (lines reaching the chapter by another order aside)."""
    start: list[str] = []
    for k in range(1, max(map(len, paths)) + 1):
        top, n = Counter(tuple(p[:k]) for p in paths if len(p) >= k).most_common(1)[0]
        if n * 2 <= len(paths):
            break
        start = list(top)
    return start


def tree_order(paths: list[list[str]]) -> list[list[str]]:
    """Most-populated branch first at every step (the main line is the one with the most lines behind it), a line
    before the lines that continue it."""
    count = Counter(tuple(p[:k + 1]) for p in paths for k in range(len(p)))
    return sorted(paths, key=lambda p: [(-count[tuple(p[:k + 1])], p[k]) for k in range(len(p))])


def _split(root: list[str], lines: list[dict]) -> list[dict]:
    d = len(root)
    if len(lines) <= MAX_LINES:
        return [{"root": root, "lines": lines, "others": None}]
    groups: dict[str, list[dict]] = defaultdict(list)
    ended = []
    for ln in lines:
        (groups[ln["moves"][d]] if len(ln["moves"]) > d else ended).append(ln)
    parts: list[dict] = []
    for mv, ls in sorted(groups.items(), key=lambda kv: (-len(kv[1]), kv[0])):
        parts += _split(root + [mv], ls)
    if ended:                      # a line ending at the branch point goes with the biggest branch
        parts[0]["lines"].extend(ended)
    return parts


def _join_transpositions(parts: list[dict]) -> list[dict]:
    def reach(p):      # positions from the part's own branch point on
        return {e for ln in p["lines"] for e in ln["epds"][max(0, len(p["root"]) - 1):]}
    changed = True
    while changed:
        changed = False
        parts.sort(key=lambda p: -len(p["lines"]))
        for p in parts:
            if len(p["lines"]) > SMALL:
                continue
            for ln in list(p["lines"]):
                mine = set(ln["epds"][max(2, len(p["root"]) - 1):])
                for o in parts:
                    if o is not p and len(o["lines"]) > len(p["lines"]) and mine & reach(o):
                        o["lines"].append(ln)
                        p["lines"].remove(ln)
                        changed = True
                        break
        parts = [p for p in parts if p["lines"]]
    return parts


def _gather_small(parts: list[dict]) -> list[dict]:
    small: dict[tuple, list[dict]] = defaultdict(list)
    for p in parts:
        if p["root"] and len(p["lines"]) <= SMALL:
            small[tuple(p["root"][:-1])].append(p)
    for parent, ps in small.items():
        if len(ps) > 1 and sum(len(p["lines"]) for p in ps) <= MAX_LINES:
            keep = ps[0]
            keep["others"] = [p["root"] for p in ps]
            keep["root"] = list(parent)
            for p in ps[1:]:
                keep["lines"].extend(p["lines"])
                p["lines"] = []
    return [p for p in parts if p["lines"]]


def _move_label(moves: list[str]) -> str:
    from analysis.repertoire import label
    b = chess.Board()
    for u in moves[:-1]:
        b.push_uci(u)
    return label(len(moves), b.san(chess.Move.from_uci(moves[-1])))


def short_name(name: str | None) -> str | None:
    """'Queen's Pawn Game: Accelerated London System' -> 'Accelerated London System'."""
    if name and ": " in name and name.split(": ", 1)[0] in GENERIC:
        return name.split(": ", 1)[1]
    return name


def _title(con, color: str, p: dict) -> str:
    from analysis.openings import opening_name
    root = p["root"]
    if p["others"]:
        theirs = (len(root) % 2 == 0) != (color == "white")        # the moves gathered are the opponent's
        return f"Other {'replies' if theirs else 'moves'} · " + ", ".join(_move_label(r) for r in p["others"])
    starts = [ln["moves"] for ln in p["lines"] if ln["moves"][:len(root)] == root] or [ln["moves"] for ln in p["lines"]]
    name = short_name((opening_name(con, _common(starts)) or {}).get("name"))
    if not root:
        return name or "All lines"
    return f"{name} · {_move_label(root)}" if name else _move_label(root)


def auto_groups(con, color: str) -> list[dict]:
    """[{title, ids}] for every line of this colour."""
    lines = [{"id": r["id"], "moves": r["path"].split()} for r in
             con.execute("SELECT id, path FROM repertoire WHERE color=? ORDER BY id", (color,))]
    if not lines:
        return []
    for ln in lines:
        ln["epds"] = _epds(ln["moves"])
    parts = _gather_small(_join_transpositions(_split([], lines)))
    out, seen = [], Counter()
    for p in parts:
        t = _title(con, color, p)
        seen[t] += 1
        out.append({"title": t if seen[t] == 1 else f"{t} ({seen[t]})", "ids": [ln["id"] for ln in p["lines"]]})
    return out


def _rows(con, ids: list[int]) -> list[dict]:
    if not ids:
        return []
    q = ",".join("?" * len(ids))
    return [dict(r) for r in con.execute(f"SELECT * FROM repertoire WHERE id IN ({q})", ids)]


def _undo(rows: list[dict]) -> dict:
    return {"drop": [], "rows": rows, "drill": []}


def assign_missing(con, color: str) -> int:
    """Give lines without a chapter one: the chapter most of their group-mates are in, or the group's own title.
    Doesn't commit. Returns how many lines got one."""
    stored = {r["id"]: r["chapter"] for r in con.execute("SELECT id, chapter FROM repertoire WHERE color=?", (color,))}
    if all(stored.values()):
        return 0
    n = 0
    for g in auto_groups(con, color):
        have = Counter(stored[i] for i in g["ids"] if stored[i])
        name = have.most_common(1)[0][0] if have else g["title"]
        for i in g["ids"]:
            if not stored[i]:
                con.execute("UPDATE repertoire SET chapter=? WHERE id=?", (name, i))
                n += 1
    return n


def regroup(con, color: str) -> dict:
    """Group every line of this colour afresh (renamed chapters go back to automatic names)."""
    rows = [dict(r) for r in con.execute("SELECT * FROM repertoire WHERE color=?", (color,))]
    for g in auto_groups(con, color):
        q = ",".join("?" * len(g["ids"]))
        con.execute(f"UPDATE repertoire SET chapter=? WHERE id IN ({q})", [g["title"], *g["ids"]])
    con.commit()
    return {"undo": _undo(rows)}


def move_lines(con, ids: list[int], chapter: str) -> dict:
    chapter = chapter.strip()
    if not chapter:
        raise ValueError("a chapter needs a name")
    rows = _rows(con, ids)
    if not rows:
        raise LookupError("no such line")
    con.executemany("UPDATE repertoire SET chapter=? WHERE id=?", [(chapter, r["id"]) for r in rows])
    con.commit()
    return {"chapter": chapter, "undo": _undo(rows)}


def rename(con, color: str, old: str, new: str) -> dict:
    new = new.strip()
    if not new:
        raise ValueError("a chapter needs a name")
    rows = [dict(r) for r in con.execute("SELECT * FROM repertoire WHERE color=? AND chapter=?", (color, old))]
    if not rows:
        raise LookupError("no such chapter")
    con.execute("UPDATE repertoire SET chapter=? WHERE color=? AND chapter=?", (new, color, old))
    con.commit()
    return {"chapter": new, "undo": _undo(rows)}


def status(row: dict) -> str:
    """new (never drilled) | slipped (last drill had a slip) | learning | solid (3+ clean drills in a row)."""
    if not row.get("last_result"):
        return "new"
    if row["last_result"] == "failed":
        return "slipped"
    return "solid" if (row.get("streak") or 0) >= 3 else "learning"


def chapters(con, color: str) -> list[dict]:
    """My lines by chapter, for study: each chapter's lines in book order (a line before its continuations, the
    biggest branch first), with how well I know each one. Chapters come grouped by their first move, the most
    lines first."""
    from analysis.openings import opening_name
    from analysis.repertoire import key_moves
    if assign_missing(con, color):
        con.commit()
    today = date.today().isoformat()
    rows = {r["id"]: dict(r) for r in con.execute(
        """SELECT r.id, r.color, r.path, r.san_line, r.name, r.source, r.chapter, r.created_at,
                  d.streak, d.due, d.last_result, d.last_ts
           FROM repertoire r LEFT JOIN repertoire_drill d ON d.rep_id = r.id WHERE r.color=?""", (color,))}
    keys = key_moves(con, color)
    note_paths = [r["path"].split() for r in con.execute("SELECT path FROM repertoire_notes WHERE color=?", (color,))]
    by_chapter: dict[str, list[dict]] = defaultdict(list)
    for r in rows.values():
        by_chapter[r["chapter"] or "Unsorted"].append(r)

    place = {" ".join(p): k for k, p in enumerate(tree_order([r["path"].split() for r in rows.values()]))}
    out = []
    for name, ls in by_chapter.items():
        by_path = {r["path"]: r for r in ls}
        ordered = [by_path[" ".join(p)] for p in tree_order([r["path"].split() for r in ls])]
        start = _majority_start([r["path"].split() for r in ordered])
        home = (start or ordered[0]["path"].split())[0]
        book = (opening_name(con, start) or {}).get("name") if start else None
        for r in ordered:
            moves = r["path"].split()
            r["opening"] = (opening_name(con, moves) or {}).get("name")
            r["status"] = status(r)
            r["is_due"] = not r["due"] or r["due"] <= today
            r["keys"] = keys.get(r["path"], 0)
            r["notes"] = sum(1 for n in note_paths if moves[:len(n)] == n)
        for r in ordered:              # the line's own variation, beyond the chapter's opening
            o = r["opening"] or ""
            r["variation"] = "" if o == book else o[len(book) + 2:] if book and o.startswith(book + ": ") else short_name(o) or ""
        # lines of one variation together (the variations in book order), so 1.d4 c6 2.e4 sits with the other
        # Classical lines; what each line shares with the one before it is counted again in that order
        first: dict[str, int] = {}
        for k, r in enumerate(ordered):
            first.setdefault(r["variation"], k)
        ordered.sort(key=lambda r: first[r["variation"]])
        prev: list[str] = []
        for r in ordered:
            moves = r["path"].split()
            r["shared"] = len(_common([prev, moves])) if prev else 0
            prev = moves
        count = Counter(r["status"] for r in ordered)
        out.append({"name": name, "home": home, "start": start, "book": short_name(book),
                    "place": min(place[r["path"]] for r in ordered),
                    "start_san": _san(start), "lines": ordered,
                    "due": sum(r["is_due"] for r in ordered),
                    **{k: count.get(k, 0) for k in ("new", "slipped", "learning", "solid")}})
    totals = Counter()
    for c in out:
        totals[c["home"]] += len(c["lines"])
    out.sort(key=lambda c: (-totals[c["home"]], c["home"], c["place"]))
    return out


def _san(moves: list[str]) -> str:
    b, sans = chess.Board(), []
    for u in moves:
        mv = chess.Move.from_uci(u)
        sans.append(b.san(mv))
        b.push(mv)
    return " ".join(sans)
