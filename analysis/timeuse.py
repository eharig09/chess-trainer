"""Time use: where my clock goes, whether fast moves cost me, and the critical moments I rushed.

Uses the clock after each of my moves (Lichess %clk, increment included) and the time spent on it:
    clock before the move = clock after + time spent - increment
Move quality comes from the cached engine evals (win% for me before and after the move).

Not reported on purpose: "found the only move when fast vs slow". Fast only-moves are mostly obvious recaptures
and long thinks happen in hard positions, so that comparison says more about the positions than about speed.
"""
from __future__ import annotations

import json
from collections import defaultdict
from statistics import median

from analysis.openings import pov

BLUNDER = 20.0          # win% lost
MISTAKE = 10.0
CRITICAL_GAP = 15.0     # best move this much better (win%) than the second best: only one good move
RUSHED_SECONDS = 10.0
SPENT_BUCKETS = [(0, 5, "under 5 s"), (5, 15, "5–15 s"), (15, 45, "15–45 s"), (45, 120, "45 s – 2 min"), (120, 1e9, "over 2 min")]
CLOCK_BUCKETS = [(0.5, 1.01, "more than half left"), (0.2, 0.5, "half to a fifth"), (0.1, 0.2, "a fifth to a tenth"),
                 (0.0, 0.1, "under a tenth (time trouble)")]


def _rows(con, where: str, params: list):
    return con.execute(
        f"""SELECT m.game_id, m.ply, m.san, m.clock_after, m.time_spent, g.base_seconds base, g.increment inc,
                   g.my_color color, g.result, g.termination, g.date, g.opponent, g.speed, g.time_control,
                   eb.cp bcp, eb.mate bmate, eb.multipv bmulti, ea.cp acp, ea.mate amate
            FROM moves m JOIN games g ON g.id = m.game_id
            LEFT JOIN evals eb ON eb.epd = m.epd_before
            LEFT JOIN evals ea ON ea.epd = m.epd_after
            WHERE m.is_mine = 1 AND m.clock_after IS NOT NULL AND m.time_spent IS NOT NULL AND g.base_seconds > 0
              AND {where}
            ORDER BY g.date, m.game_id, m.ply""", params).fetchall()


def _gap(multi: str | None, color: str) -> float | None:
    """How much better the best move is than the second best, for me (win%)."""
    if not multi:
        return None
    lines = json.loads(multi)
    if len(lines) < 2:
        return None
    a, b = pov(lines[0]["cp"], lines[0]["mate"], color), pov(lines[1]["cp"], lines[1]["mate"], color)
    return None if a is None or b is None else a - b


def _spread(items: list[dict], per_game: int) -> list[dict]:
    """At most `per_game` moments from one game, so one time scramble doesn't fill the list."""
    seen: dict[str, int] = defaultdict(int)
    out = []
    for x in items:
        if seen[x["game_id"]] < per_game:
            seen[x["game_id"]] += 1
            out.append(x)
    return out


def report(con, where: str = "1=1", params: list | None = None) -> dict:
    rows = _rows(con, where, params or [])
    games: dict[str, dict] = {}
    curve = defaultdict(list)               # my move number -> share of the starting clock left
    spent = {b[2]: [0, 0, 0] for b in SPENT_BUCKETS}     # n, mistakes, blunders
    clock = {b[2]: [0, 0, 0] for b in CLOCK_BUCKETS}
    rushed, trouble_games = [], set()
    for r in rows:
        g = games.setdefault(r["game_id"], {"id": r["game_id"], "date": r["date"], "opponent": r["opponent"], "result": r["result"],
                                            "termination": r["termination"], "color": r["color"], "speed": r["speed"],
                                            "time_control": r["time_control"], "base": r["base"], "last_win": None})
        before = r["clock_after"] + r["time_spent"] - (r["inc"] or 0)
        share = max(0.0, min(1.0, before / r["base"]))
        move_no = (r["ply"] + 1) // 2
        curve[move_no].append(share)
        if share < 0.1:
            trouble_games.add(r["game_id"])
        wb, wa = pov(r["bcp"], r["bmate"], r["color"]), pov(r["acp"], r["amate"], r["color"])
        if wa is not None:
            g["last_win"] = wa
        if wb is None or wa is None:
            continue
        loss = max(0.0, wb - wa)
        for lo, hi, label in SPENT_BUCKETS:
            if lo <= r["time_spent"] < hi:
                s = spent[label]
                s[0] += 1; s[1] += loss >= MISTAKE; s[2] += loss >= BLUNDER
        for lo, hi, label in CLOCK_BUCKETS:
            if lo <= share < hi:
                c = clock[label]
                c[0] += 1; c[1] += loss >= MISTAKE; c[2] += loss >= BLUNDER
        gap = _gap(r["bmulti"], r["color"])
        if gap is not None and gap >= CRITICAL_GAP and r["time_spent"] < RUSHED_SECONDS and loss >= MISTAKE and share >= 0.1:
            rushed.append({"game_id": r["game_id"], "ply": r["ply"], "move": f"{move_no}{'.' if r['ply'] % 2 else '...'}{r['san']}",
                           "date": r["date"], "opponent": r["opponent"], "seconds": round(r["time_spent"]),
                           "clock_left": round(before), "loss": round(loss), "speed": r["speed"]})

    glist = list(games.values())
    on_time = [g for g in glist if g["result"] == "loss" and g["termination"] == "Time forfeit"]
    better_on_time = [g for g in on_time if (g["last_win"] or 0) >= 50]
    losses = sum(1 for g in glist if g["result"] == "loss")
    rate = lambda v: {"n": v[0], "mistake_rate": round(100 * v[1] / v[0], 1) if v[0] else None,
                      "blunder_rate": round(100 * v[2] / v[0], 1) if v[0] else None}
    checkpoints = {}
    for mv in (10, 20, 30, 40):
        if len(curve[mv]) >= 5:
            checkpoints[mv] = round(100 * median(curve[mv]))
    return {
        "games": len(glist),
        "moves": len(rows),
        "losses": losses,
        "lost_on_time": len(on_time),
        "lost_on_time_while_ok": len(better_on_time),
        "time_trouble_games": len(trouble_games),
        "checkpoints": checkpoints,
        "curve": [{"move": k, "left": round(100 * median(v), 1), "n": len(v)} for k, v in sorted(curve.items()) if len(v) >= 5 and k <= 60],
        "by_spent": [{"label": b[2], **rate(spent[b[2]])} for b in SPENT_BUCKETS],
        "by_clock": [{"label": b[2], **rate(clock[b[2]])} for b in CLOCK_BUCKETS],
        "rushed": _spread(sorted(rushed, key=lambda x: (x["date"], x["ply"]), reverse=True), per_game=2)[:12],
        "rushed_total": len(rushed),
        "on_time_games": [{k: g[k] for k in ("id", "date", "opponent", "color", "time_control", "speed")}
                          | {"win_at_end": None if g["last_win"] is None else round(g["last_win"])}
                          for g in sorted(on_time, key=lambda g: g["date"], reverse=True)[:12]],
        "thresholds": {"blunder": BLUNDER, "mistake": MISTAKE, "critical_gap": CRITICAL_GAP, "rushed_seconds": RUSHED_SECONDS},
    }
