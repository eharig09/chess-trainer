"""Puzzles from my openings: library puzzles that Lichess tagged with an opening of my repertoire, and tactics from my
own games in those openings.

Lichess tags each puzzle with the opening of the game it came from (only for puzzles that start before move 20), as
"Family Family_Variation", for example "Caro-Kann_Defense Caro-Kann_Defense_Advance_Variation". My openings are the
named positions along my repertoire lines, turned into the same keys:

  variation   each line's deepest named position gives its variation key ("Slav_Defense_Exchange_Variation"), or
              the family's "Other_variations" key when the name has no variation (not for the BROAD families:
              "Queen's Pawn Game" alone would be any 1.d4 game, while "Queen's Pawn Game: London System" is mine)
  family      a whole family counts when MIN_LINES of my lines end in it and it isn't BROAD

Each key remembers the colour of the lines it came from, and the group it is chosen by in the settings: the family
("Caro-Kann Defense"), or for a BROAD family the variation ("Queen's Pawn Game: London System"). A share of the
puzzles is solved from my side of the opening (`my_side` in the settings); the rest are from the other side: the
tactics my opponents look for against me.
"""
from __future__ import annotations

import random
import re
import time
from collections import Counter

import chess

MIN_LINES = 2
GAME_SHARE = 0.3            # share of the session drawn from my own games' tactics in these openings, while fresh ones last
# My choices (plan setting "opening_puzzles", in My plan -> Settings): the weekday (Monday = 0; None: no opening day),
# opening groups left out, the share solved from my side, and whether my own games' positions come in too.
DEFAULTS = {"day": 1, "exclude": [], "my_side": 0.7, "own_games": True}
SIDE_CHOICES = (0.5, 0.7, 1.0)
MAX_GAME_PLY = 40           # Lichess tags only puzzles that start before move 20; my games' tactics follow the same rule
BROAD = {"Queen's Pawn Game", "King's Pawn Game", "Indian Defense", "Zukertort Opening", "English Opening",
         "Van't Kruijs Opening", "Mieses Opening", "Hungarian Opening", "Horwitz Defense", "Modern Defense",
         "Pirc Defense", "Uncommon Opening", "Englund Gambit Complex", "Amazon Attack"}

_cache: dict = {"at": 0.0, "key": None, "tags": None, "pool": None}


def key(s: str) -> str:
    """A name as Lichess writes it in opening tags: "Queen's Pawn Game" -> "Queens_Pawn_Game"."""
    return re.sub(r"[^A-Za-z0-9_-]", "", s.strip().replace(" ", "_"))


def tags_of(name: str) -> tuple[str, str]:
    """(family key, variation key) of an opening name."""
    fam, _, rest = name.partition(":")
    fam = fam.split(",")[0]              # "London System, with Be2": the family is "London System"
    var = rest.split(",")[0].strip()
    return key(fam), key(f"{fam} {var}") if var else f"{key(fam)}_Other_variations"


_names: dict[str, str] = {}


def label(con, opening: str) -> str:
    """A puzzle's opening tags as a name: "Queens_Pawn_Game Queens_Pawn_Game_London_System" -> "Queen's Pawn Game:
    London System" (the spelling comes from the openings dataset when it has the name)."""
    if not _names:
        for (n,) in con.execute("SELECT DISTINCT name FROM opening_names"):
            fam, _, rest = n.partition(":")
            _names.setdefault(key(fam), fam.strip())
            var = rest.split(",")[0].strip()
            if var:
                _names.setdefault(key(var), var)
    parts = opening.split()
    fam = parts[0]
    name = _names.get(fam, fam.replace("_", " "))
    var = parts[1] if len(parts) > 1 else ""
    if var.startswith(fam + "_") and var != f"{fam}_Other_variations":
        v = var[len(fam) + 1:]
        name += ": " + _names.get(v, v.replace("_", " "))
    return name


def settings(con) -> dict:
    import sqlite3
    from analysis import plan
    try:
        return {**DEFAULTS, **(plan.get_settings(con).get("opening_puzzles") or {})}
    except sqlite3.OperationalError:       # no settings table (a test or very old database): the defaults
        return dict(DEFAULTS)


def clean(value) -> dict:
    """A settings value checked and completed (ValueError says what's wrong)."""
    if not isinstance(value, dict) or not set(value) <= set(DEFAULTS):
        raise ValueError(f"opening_puzzles takes {', '.join(DEFAULTS)}")
    out = {**DEFAULTS, **value}
    if out["day"] is not None and (not isinstance(out["day"], int) or isinstance(out["day"], bool) or not 0 <= out["day"] <= 6):
        raise ValueError("day must be a weekday number (Monday = 0) or none")
    if not isinstance(out["exclude"], list) or not all(isinstance(x, str) and len(x) <= 120 for x in out["exclude"]) \
            or len(out["exclude"]) > 200:
        raise ValueError("exclude must be a list of opening keys")
    if out["my_side"] not in SIDE_CHOICES:
        raise ValueError(f"my_side must be one of {SIDE_CHOICES}")
    if not isinstance(out["own_games"], bool):
        raise ValueError("own_games must be true or false")
    out["exclude"] = sorted(set(out["exclude"]))
    return out


def day(con) -> int | None:
    """The weekday of the opening puzzle day (Monday = 0), or None when it's off."""
    return settings(con)["day"]


def my_tags(con) -> dict[str, dict]:
    """Opening keys of my repertoire -> {colors: the colours whose lines reach them, group: the key it's chosen by in
    the settings, label: that group's name}."""
    names: dict[str, str] = {}
    lines: list[tuple[str, list[str]]] = []
    for r in con.execute("SELECT color, path FROM repertoire"):
        b, epds = chess.Board(), []
        for u in r["path"].split():
            try:
                b.push_uci(u)
            except ValueError:
                break
            epds.append(b.epd())
        lines.append((r["color"], epds))
    all_epds = sorted({e for _, es in lines for e in es})
    for i in range(0, len(all_epds), 500):
        chunk = all_epds[i:i + 500]
        names.update({row["epd"]: row["name"] for row in con.execute(
            f"SELECT epd, name FROM opening_names WHERE epd IN ({','.join('?' * len(chunk))})", chunk)})
    out: dict[str, dict] = {}
    fam_lines: Counter = Counter()
    fam_info: dict[str, dict] = {}

    def add(tag: str, color: str, group: str, glabel: str):
        e = out.setdefault(tag, {"colors": set(), "group": group, "label": glabel})
        e["colors"].add(color)

    for color, epds in lines:
        # Lichess tags a puzzle with its game's deepest named position, so a line counts by its own deepest name
        name = next((names[e] for e in reversed(epds) if e in names), None)
        if not name:
            continue
        fam_name = name.partition(":")[0].split(",")[0].strip()
        fam, var = tags_of(name)
        if fam_name in BROAD:
            if ":" in name:                  # "Queen's Pawn Game: London System" is specific; "Queen's Pawn Game" isn't
                add(var, color, var, name.split(",")[0].strip())
            continue
        add(var, color, fam, fam_name)
        fam_lines[fam] += 1
        fam_info.setdefault(fam, {"colors": set(), "label": fam_name})["colors"].add(color)
    for fam, n in fam_lines.items():
        if n >= MIN_LINES:
            for c in fam_info[fam]["colors"]:
                add(fam, c, fam, fam_info[fam]["label"])
    return out


def _pool(con, use_settings: bool = True) -> tuple[dict[str, dict], list[tuple]]:
    """My keys (without the groups I left out), and the library puzzles tagged with one of them: (id, rating, solver
    colour, the puzzle's opening tags, my colours, group). Cached for ten minutes, or until my repertoire or the
    settings change."""
    exclude = set(settings(con)["exclude"]) if use_settings else set()
    stamp = (*con.execute("SELECT COUNT(*), MAX(id), MAX(created_at) FROM repertoire").fetchone(), tuple(sorted(exclude)))
    if _cache["pool"] is not None and _cache["key"] == stamp and time.time() - _cache["at"] < 600:
        return _cache["tags"], _cache["pool"]
    tags = {t: v for t, v in my_tags(con).items() if v["group"] not in exclude}
    pool = []
    for pid, rating, fen, opening in con.execute(
            "SELECT id, rating, fen, opening FROM lib_puzzles WHERE opening IS NOT NULL AND themes NOT LIKE '%oneMove%'"):
        parts = opening.split()
        hit = next((t for t in reversed(parts) if t in tags), None)
        if not hit:
            continue
        # the FEN is before the opponent's move that sets the puzzle: the solver is the side not to move
        solver = "black" if fen.split()[1] == "w" else "white"
        pool.append((pid, rating, solver, opening, tags[hit]["colors"], tags[hit]["group"]))
    _cache.update(at=time.time(), key=stamp, tags=tags, pool=pool)
    return tags, pool


def groups(con, around: int | None = None, width: int = 300) -> list[dict]:
    """My openings as the settings list them: each group with its colours, whether it's on, and how many library
    puzzles it has (all, and near `around`, and of those how many from my side)."""
    exclude = set(settings(con)["exclude"])
    tags, pool = _pool(con, use_settings=False)
    out: dict[str, dict] = {}
    for t in tags.values():
        g = out.setdefault(t["group"], {"key": t["group"], "label": t["label"], "colors": set(), "on": t["group"] not in exclude,
                                        "total": 0, "near": 0, "mine": 0})
        g["colors"] |= t["colors"]
    for _, rating, solver, _, colors, group in pool:
        g = out[group]
        g["total"] += 1
        if around is None or abs(rating - around) <= width:
            g["near"] += 1
            g["mine"] += solver in colors
    return sorted(({**g, "colors": sorted(g["colors"])} for g in out.values()), key=lambda g: (-g["total"], g["label"]))


def counts(con, around: int | None = None, width: int = 300) -> dict:
    """How many library puzzles come from my chosen openings (and how many of them near a rating), by family."""
    tags, pool = _pool(con)
    near = [p for p in pool if around is None or abs(p[1] - around) <= width]
    by_open = Counter(label(con, p[3].split()[0]) for p in near)      # by family
    return {"total": len(pool), "near": len(near), "openings": by_open.most_common(),
            "mine": sum(1 for p in near if p[2] in p[4])}


def next_library(con, around: int, exclude: set[str], rng: random.Random | None = None) -> dict | None:
    """A library puzzle from my chosen openings near my library rating, not in `exclude`: solved from my side of the
    opening the settings' share of the time (all of the time: only my side). Returns {id, opening, my_side, solver} or
    None when there's nothing left."""
    rng = rng or random.Random()
    mine_share = settings(con)["my_side"]
    _, pool = _pool(con)
    fresh = [p for p in pool if p[0] not in exclude and (mine_share < 1 or p[2] in p[4])]
    if not fresh:
        return None
    want_mine = rng.random() < mine_share
    for width in (100, 200, 350, 600, 3000):
        near = [p for p in fresh if abs(p[1] - around) <= width]
        side = [p for p in near if (p[2] in p[4]) == want_mine]
        if side or (width >= 350 and near):
            pid, _, solver, opening, colors, _ = rng.choice(side or near)
            return {"id": pid, "opening": label(con, opening), "my_side": solver in colors, "solver": solver}
    return None


def game_share(con) -> float:
    return GAME_SHARE if settings(con)["own_games"] else 0.0


def my_game_puzzle_ids(con, pool_sql: str) -> list[tuple[str, str]]:
    """(puzzle id, opening name) of the tactics from my games (matching `pool_sql`, on puzzles p) that come early in
    a game played in one of my chosen openings."""
    tags = _pool(con)[0]
    out = []
    for r in con.execute(f"""SELECT p.id, o.name FROM puzzles p JOIN game_openings o ON o.game_id = p.game_id
                             WHERE {pool_sql} AND p.ply <= ?""", (MAX_GAME_PLY,)):
        if not r["name"]:
            continue
        fam, var = tags_of(r["name"])
        if var in tags or fam in tags:
            out.append((r["id"], r["name"]))
    return out
