"""Opening analysis over (filtered) games: summary report, position tree, repeated mistakes and suggestions.

All evaluations are expressed as *my* win probability (0–100), so 55 means good for me whichever
colour I had. Engine data comes from the `evals` cache; positions not analysed yet are simply
left out of averages (the API reports coverage so the UI can say so).
"""
from __future__ import annotations

import json
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from statistics import mean
from typing import Callable

import chess

from analysis.catalog import CATALOG, LOAD_SCORE
from analysis.common import win_pct

OPENING_PLIES = 40          # positions tracked per game
LEAK_MAX_PLY = 24           # "opening mistakes" = my moves within the first 12 moves
LEAK_THRESHOLD = 8.0        # win-% points lost to count as a mistake
SCORE = {"win": 1.0, "draw": 0.5, "loss": 0.0}
RESULT_PRIOR_GAMES = 15     # pseudo-games at 50% blended into my results before ranking
ON_DEMAND_NODES = 400_000   # engine budget for positions the batch job hasn't reached


def pov(cp, mate, color: str) -> float | None:
    if cp is None and mate is None:
        return None
    w = win_pct(cp, mate)
    return w if color == "white" else 100.0 - w


@dataclass
class Mv:
    ply: int
    san: str
    uci: str
    epd_before: str
    epd_after: str
    is_mine: bool
    before: float | None     # my win% before the move (engine's best play)
    after: float | None      # my win% after the move actually played
    best_uci: str | None

    @property
    def loss(self) -> float | None:
        if self.before is None or self.after is None:
            return None
        return max(0.0, self.before - self.after)


@dataclass
class Game:
    id: str
    color: str
    result: str
    date: str
    speed: str
    time_control: str
    name: str
    family: str
    moves: list[Mv] = field(default_factory=list)

    @property
    def score(self) -> float:
        return SCORE.get(self.result, 0.5)

    def win_after(self, ply: int) -> float | None:
        return self.moves[ply - 1].after if len(self.moves) >= ply else None


def load_games(con, where: str, params: list, max_ply: int = OPENING_PLIES) -> list[Game]:
    games: dict[str, Game] = {}
    for r in con.execute(
        f"""SELECT g.id, g.my_color, g.result, g.date, g.speed, g.time_control,
                   COALESCE(o.name, 'Unknown') name, COALESCE(o.family, 'Unknown') family
            FROM games g LEFT JOIN game_openings o ON o.game_id = g.id WHERE {where}""", params):
        games[r["id"]] = Game(r["id"], r["my_color"], r["result"], r["date"], r["speed"], r["time_control"],
                              r["name"], r["family"])
    if not games:
        return []
    rows = con.execute(
        f"""SELECT m.game_id, m.ply, m.san, m.uci, m.epd_before, m.epd_after, m.is_mine,
                   eb.cp bcp, eb.mate bmate, eb.best_uci, ea.cp acp, ea.mate amate
            FROM moves m JOIN games g ON g.id = m.game_id
            LEFT JOIN evals eb ON eb.epd = m.epd_before
            LEFT JOIN evals ea ON ea.epd = m.epd_after
            WHERE {where} AND m.ply <= ? ORDER BY m.game_id, m.ply""", [*params, max_ply])
    for r in rows:
        g = games[r["game_id"]]
        g.moves.append(Mv(r["ply"], r["san"], r["uci"], r["epd_before"], r["epd_after"], bool(r["is_mine"]),
                          pov(r["bcp"], r["bmate"], g.color), pov(r["acp"], r["amate"], g.color), r["best_uci"]))
    return list(games.values())


# ---------------------------------------------------------------------------------------- aggregation
@dataclass
class Agg:
    games: int = 0
    win: int = 0
    draw: int = 0
    loss: int = 0
    ev10: list = field(default_factory=list)
    ev15: list = field(default_factory=list)
    losses: list = field(default_factory=list)
    names: Counter = field(default_factory=Counter)

    def add(self, g: Game) -> None:
        self.games += 1
        r = g.result if g.result in ("win", "draw", "loss") else "draw"
        setattr(self, r, getattr(self, r) + 1)
        if (e := g.win_after(20)) is not None:
            self.ev10.append(e)
        if (e := g.win_after(30)) is not None:
            self.ev15.append(e)
        self.losses += [m.loss for m in g.moves[:20] if m.is_mine and m.loss is not None]
        self.names[g.name] += 1

    def out(self) -> dict:
        n = self.games
        return {
            "games": n, "win": self.win, "draw": self.draw, "loss": self.loss,
            "score": round(100 * (self.win + self.draw / 2) / n, 1) if n else None,
            "eval10": round(mean(self.ev10), 1) if self.ev10 else None, "n_eval10": len(self.ev10),
            "eval15": round(mean(self.ev15), 1) if self.ev15 else None, "n_eval15": len(self.ev15),
            "avg_loss": round(mean(self.losses), 2) if self.losses else None,
            "top_names": [{"name": k, "games": v} for k, v in self.names.most_common(3)],
        }


def summary(games: list[Game]) -> dict:
    white: dict[str, Agg] = defaultdict(Agg)
    black: dict[str, dict] = defaultdict(lambda: {"agg": Agg(), "replies": defaultdict(Agg)})
    fam: dict[tuple[str, str], Agg] = defaultdict(Agg)
    for g in games:
        if not g.moves:
            continue
        fam[(g.color, g.family)].add(g)
        if g.color == "white":
            white[g.moves[0].san].add(g)
        elif len(g.moves) >= 2:
            b = black[g.moves[0].san]
            b["agg"].add(g)
            b["replies"][g.moves[1].san].add(g)

    def rows(d: dict[str, Agg], key: str, ucis: dict | None = None):
        return sorted(({key: k, "uci": (ucis or {}).get(k), **a.out()} for k, a in d.items()),
                      key=lambda r: -r["games"])

    first_uci = {g.moves[0].san: g.moves[0].uci for g in games if g.moves}
    reply_uci = {(g.moves[0].san, g.moves[1].san): g.moves[1].uci for g in games if len(g.moves) >= 2}
    return {
        "white": rows(white, "move", ucis=first_uci),
        "black": [
            {"opp_move": k, "opp_uci": first_uci.get(k), **v["agg"].out(),
             "replies": rows(v["replies"], "move", ucis={r: reply_uci.get((k, r)) for r in v["replies"]})}
            for k, v in sorted(black.items(), key=lambda kv: -kv[1]["agg"].games)
        ],
        "families": {
            c: sorted(({"family": f, **a.out()} for (cc, f), a in fam.items() if cc == c), key=lambda r: -r["games"])
            for c in ("white", "black")
        },
        "coverage": {
            "games": len(games),
            "with_eval10": sum(1 for g in games if g.win_after(20) is not None),
        },
    }


# ---------------------------------------------------------------------------------------- tree
def board_from_path(path: list[str]) -> chess.Board:
    board = chess.Board()
    for u in path:
        mv = chess.Move.from_uci(u)
        if mv not in board.legal_moves:
            raise ValueError(f"illegal move in path: {u}")
        board.push(mv)
    return board


def engine_at(con, board: chess.Board, color: str) -> dict | None:
    r = con.execute("SELECT cp, mate, multipv FROM evals WHERE epd=?", (board.epd(),)).fetchone()
    if not r:
        return None
    lines = []
    for ln in json.loads(r["multipv"] or "[]"):
        b = board.copy()
        pv_san = []
        for u in ln["pv"][:8]:
            mv = chess.Move.from_uci(u)
            if mv not in b.legal_moves:
                break
            pv_san.append(b.san(mv))
            b.push(mv)
        lines.append({"uci": ln["uci"], "san": pv_san[0] if pv_san else ln["uci"],
                      "win": round(pov(ln["cp"], ln["mate"], color), 1), "pv": pv_san})
    return {"win": round(pov(r["cp"], r["mate"], color), 1), "lines": lines}


def opening_name(con, path: list[str]) -> dict | None:
    board, epds = chess.Board(), []
    for u in path:
        board.push_uci(u)
        epds.append(board.epd())
    if not epds:
        return None
    found = {r["epd"]: dict(r) for r in con.execute(
        f"SELECT epd, eco, name FROM opening_names WHERE epd IN ({','.join('?' * len(epds))})", epds)}
    for e in reversed(epds):
        if e in found:
            return {"eco": found[e]["eco"], "name": found[e]["name"]}
    return None


def tree(con, games: list[Game], color: str, path: list[str]) -> dict:
    board = board_from_path(path)
    epd = board.epd()
    my_turn = (board.turn == chess.WHITE) == (color == "white")
    node = Agg()
    kids: dict[str, list[tuple[Game, Mv]]] = defaultdict(list)
    for g in games:
        if g.color != color:
            continue
        for m in g.moves:
            if m.epd_before == epd:          # transpositions count: match by position, not move order
                node.add(g)
                kids[m.uci].append((g, m))
                break
    children = []
    for uci, lst in kids.items():
        a = Agg()
        for g, _ in lst:
            a.add(g)
        mine = [m.loss for _, m in lst if m.is_mine and m.loss is not None]
        after = next((m.after for _, m in lst if m.after is not None), None)
        children.append({
            "uci": uci, "san": board.san(chess.Move.from_uci(uci)),
            **{k: v for k, v in a.out().items() if k in ("games", "win", "draw", "loss", "score", "eval10", "n_eval10")},
            "win_after": round(after, 1) if after is not None else None,
            "avg_loss": round(mean(mine), 1) if mine else None,
        })
    children.sort(key=lambda c: -c["games"])
    san_path, b = [], chess.Board()
    for u in path:
        san_path.append(b.san(chess.Move.from_uci(u)))
        b.push_uci(u)
    return {
        "color": color, "path": path, "san_path": san_path, "fen": board.fen(), "my_turn": my_turn,
        "opening": opening_name(con, path), "stats": node.out(), "children": children,
        "engine": engine_at(con, board, color),
    }


# ---------------------------------------------------------------------------------------- repeated mistakes
def leaks(games: list[Game], limit: int = 20) -> list[dict]:
    reached: Counter = Counter()
    groups: dict[tuple[str, str], list[tuple[Game, Mv]]] = defaultdict(list)
    for g in games:
        for m in g.moves[:LEAK_MAX_PLY]:
            if not m.is_mine:
                continue
            reached[(g.color, m.epd_before)] += 1
            if m.loss is not None and m.loss >= LEAK_THRESHOLD and m.best_uci and m.best_uci != m.uci:
                groups[(m.epd_before, m.uci)].append((g, m))
    out = []
    for (epd, uci), lst in groups.items():
        g0, m0 = lst[0]
        board = chess.Board()
        board.set_epd(epd)
        best = chess.Move.from_uci(m0.best_uci)
        path_moves = g0.moves[: m0.ply - 1]
        out.append({
            "color": g0.color,
            "path": [m.uci for m in path_moves],
            "san_path": [m.san for m in path_moves],
            "fen": board.fen(),
            "played_san": m0.san, "played_uci": uci,
            "best_san": board.san(best) if best in board.legal_moves else m0.best_uci,
            "best_uci": m0.best_uci,
            "times_played": len(lst),
            "times_reached": reached[(g0.color, epd)],
            "avg_loss": round(mean(m.loss for _, m in lst), 1),
            "win_before": round(m0.before, 1) if m0.before is not None else None,
            "win_after": round(m0.after, 1) if m0.after is not None else None,
            "opening": g0.name,
            "game_ids": [g.id for g, _ in lst][:6],
            "move_number": (m0.ply + 1) // 2,
        })
    # Repeated mistakes are opening knowledge gaps; a one-off blunder at move 12 is more of a tactics
    # problem, so single occurrences only count in the first 10 moves. Huge losses are capped for
    # ranking so one hung piece doesn't outrank a habit.
    for r in out:
        r["repeated"] = r["times_played"] >= 2
    out = [r for r in out if r["repeated"] or r["move_number"] <= 10]
    out.sort(key=lambda r: (not r["repeated"], -(r["times_played"] * min(r["avg_loss"], 25)), r["move_number"]))
    return out[:limit]


# ---------------------------------------------------------------------------------------- suggestions
def comfort_families(games: list[Game]) -> dict[str, dict]:
    """Families where I have a real track record (≥8 games), with my score."""
    agg: dict[str, Agg] = defaultdict(Agg)
    for g in games:
        agg[g.family].add(g)
    return {f: {"games": a.games, "score": a.out()["score"]} for f, a in agg.items() if a.games >= 8}


def _clamp(x: float) -> float:
    return max(0.0, min(1.0, x))


def _engine_phrase(w: float) -> str:
    if w >= 60:
        return f"Engine: clearly good for you ({w:.0f}% win chance)"
    if w >= 54:
        return f"Engine: slightly better for you ({w:.0f}%)"
    if w >= 46:
        return f"Engine: about equal ({w:.0f}%)"
    if w >= 40:
        return f"Engine: slightly worse for you ({w:.0f}%), fine at club level"
    return f"Engine: dubious ({w:.0f}%)"


def suggestions(con, games: list[Game], color: str, path: list[str],
                analyse: Callable[[list[str], int], int], explore: Callable[[chess.Board], dict | None],
                adopted: set[str]) -> dict:
    board = board_from_path(path)
    node = tree(con, games, color, path)
    if not node["my_turn"]:
        return {"node": node, "my_turn": False, "candidates": []}

    analyse([board.epd()], 3)          # node: top 3 lines
    node["engine"] = engine_at(con, board, color)
    exp = explore(board)
    exp_moves = {m["uci"]: m for m in (exp or {}).get("moves", [])}
    key = " ".join(path)
    cat = {mv: setups for (p, mv), setups in CATALOG.items() if p == key}
    mine = {c["uci"]: c for c in node["children"]}
    eng_lines = {ln["uci"]: ln for ln in (node["engine"] or {}).get("lines", [])}

    order: list[str] = []
    for src in (list(cat), [c["uci"] for c in node["children"][:4]], list(eng_lines),
                sorted(exp_moves, key=lambda u: -(exp_moves[u]["white"] + exp_moves[u]["draws"] + exp_moves[u]["black"]))[:4]):
        for u in src:
            if u not in order and chess.Move.from_uci(u) in board.legal_moves:
                order.append(u)
    order = order[:8]

    # engine value of each candidate: from the node's multipv, else the cached/new eval of the resulting position
    after_epd = {}
    for u in order:
        b = board.copy()
        b.push_uci(u)
        after_epd[u] = b.epd()
    analyse([after_epd[u] for u in order if u not in eng_lines], 1)   # candidates: score only (fast)
    evals = {r["epd"]: r for r in con.execute(
        f"SELECT epd, cp, mate FROM evals WHERE epd IN ({','.join('?' * len(after_epd))})", list(after_epd.values()))}

    comfort = comfort_families(games)
    current = node["children"][0]["uci"] if node["children"] else None
    is_repertoire_node = bool(cat)   # first-move decisions with catalog entries: fit and theory matter

    wins: dict[str, float | None] = {}
    for u in order:
        if u in eng_lines:
            wins[u] = eng_lines[u]["win"]
        elif after_epd[u] in evals:
            r = evals[after_epd[u]]
            wins[u] = round(pov(r["cp"], r["mate"], color), 1)
        else:
            wins[u] = None
    best_w = max((w for w in wins.values() if w is not None), default=None)

    cands = []
    for u in order:
        san = board.san(chess.Move.from_uci(u))
        w = wins[u]
        my = mine.get(u)
        e = exp_moves.get(u)
        e_total = (e["white"] + e["draws"] + e["black"]) if e else 0
        e_score = None
        if e and e_total:
            wins_e = e["white"] if color == "white" else e["black"]
            e_score = round(100 * (wins_e + e["draws"] / 2) / e_total, 1)

        setups = cat.get(u, [])
        why: list[str] = []
        comps: dict[str, float] = {}
        if w is not None and best_w is not None:
            gap = best_w - w
            comps["sound"] = _clamp(1 - gap / 12)      # 0 = 12+ points worse than the engine's best here
            why.append(_engine_phrase(w) + (" (the engine's top choice)" if gap < 0.5
                                            else f", {gap:.0f} points below the best move" if gap >= 3 else ""))
        if e_score is not None and e_total >= 50:
            comps["results"] = _clamp((e_score - 40) / 20)
            why.append(f"Players rated 1200–1600 score {e_score:.0f}% with it ({e_total:,} games)")
        else:
            # My own results, shrunk toward 50% so a handful of games can't dominate (no data = neutral).
            n = my["games"] if my else 0
            my_score = (my["score"] or 0) if my else 0
            adj = (my_score * n + 50 * RESULT_PRIOR_GAMES) / (n + RESULT_PRIOR_GAMES)
            comps["results"] = _clamp((adj - 30) / 40)
        if my:
            why.append(f"Your games: {my['win']}W {my['draw']}D {my['loss']}L ({my['score']:.0f}%)"
                       + (f", avg {my['avg_loss']:.1f}% lost on this move" if my.get("avg_loss") else ""))

        if is_repertoire_node:
            fit, fit_reason = 0.35, None
            for s in setups:
                for fam in s.related:
                    c = comfort.get(fam)
                    if c and (c["score"] or 0) >= 50:
                        fit, fit_reason = 1.0, s.fit_note or f"Similar to {fam}, where you score {c['score']:.0f}%"
                        break
                    if c and fit < 0.7:
                        fit, fit_reason = 0.7, s.fit_note or f"Related to {fam}, which you play often"
                if fit == 1.0:
                    break
            if my and my["games"] >= 5 and (my["score"] or 0) >= 50 and fit < 0.8:
                fit, fit_reason = 0.8, "You already play this with good results"
            comps["fit"] = fit
            if fit_reason:
                why.append(fit_reason)
            if setups:
                comps["load"] = max(LOAD_SCORE[s.load] for s in setups)   # credit the easiest setup on offer
                easiest = max(setups, key=lambda s: LOAD_SCORE[s.load])
                why.append({"low": "Low theory: mostly one setup to learn",
                            "medium": "Moderate theory: a few main lines to learn",
                            "high": "Heavy theory: many sharp lines to know"}[easiest.load])
            weights = {"sound": 0.3, "results": 0.3, "fit": 0.25, "load": 0.15}
        else:
            # Deeper in the tree the question is simply "what is the right move here?"
            weights = {"sound": 0.65, "results": 0.35}

        total_w = sum(weights[k] for k in comps)
        overall = round(100 * sum(weights[k] * v for k, v in comps.items()) / total_w) if total_w else None

        cands.append({
            "uci": u, "san": san, "overall": overall, "components": {k: round(v, 2) for k, v in comps.items()},
            "engine_win": w, "explorer": {"games": e_total, "score": e_score} if e else None,
            "mine": my, "is_current": u == current, "why": why,
            "adopted": " ".join([*path, u]) in adopted,
            "setups": [{"name": s.name, "lines": list(s.lines), "plans": s.plans, "load": s.load,
                        "style": list(s.style)} for s in setups],
        })
    cands.sort(key=lambda c: -(c["overall"] or 0))
    return {"node": node, "my_turn": True, "candidates": cands, "explorer_available": exp is not None,
            "current": current}
