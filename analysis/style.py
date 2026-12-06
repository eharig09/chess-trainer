"""Play style: how I play compared with my opponents in the same games, and where my style works or costs me.

Every measure is taken for me and for my opponents over the same games, so they're people at my level playing the same
openings and time controls: a difference is about me, not about the rating pool. A difference is called out only when
it holds across games (a paired comparison, game by game: |mean difference| at least twice its standard error).

Per game (cached in style_games, recomputed when VERSION changes), for each side:
  sharpness    forcing moves (captures and checks); positions handed over with only one good move (the best is
               CRITICAL_GAP win% better than the second best: a problem set for the opponent)
  aggression   pressure on the enemy king (attacks on its square and the squares around it, middlegame);
               pawn storms (pawns pushed to the 4th rank or beyond next to the enemy king);
               sacrifices (2+ points given and not won back within two moves, while the engine says the position
               held up: material given for play, not a blunder)
  trading      equal trades I start (a piece takes a piece of the same value and is taken back on that square);
               queen trades I start; bishop-for-knight trades I start; keeping the bishop pair to move 25
  space        my pawns on the opponent's half (5th rank and beyond, middlegame); pawn moves in the middlegame
  king safety  castling by move 10; never castling
Where it works (win% lost per move, from the cached engine evals):
  sharp positions (one good move) vs calm ones; opening / middlegame / endgame;
  converting when clearly better, holding when clearly worse; open vs closed pawn structures at move 20 (score).
"""
from __future__ import annotations

import json
import math
from collections import defaultdict

import chess

from analysis.common import win_pct

VERSION = 2
CRITICAL_GAP = 15.0        # win%: the best move this much better than the second best = only one good move
MISTAKE = 10.0             # win% lost
OPENING_PLIES = 20         # moves 1-10
MIDDLE = (21, 80)          # plies counted as middlegame for pressure, storms and space
CLEARLY_BETTER = 80.0      # win% from move 15 on: "clearly better" (and 20 for clearly worse)
VALUE = {chess.PAWN: 1, chess.KNIGHT: 3, chess.BISHOP: 3, chess.ROOK: 5, chess.QUEEN: 9, chess.KING: 0}

SCHEMA = """
CREATE TABLE IF NOT EXISTS style_games (
    game_id  TEXT PRIMARY KEY,
    version  INTEGER NOT NULL,
    data     TEXT NOT NULL
);
"""


def ensure(con) -> None:
    con.executescript(SCHEMA)


# ------------------------------------------------------------------------------------------------ one game
def _material(b: chess.Board, color: chess.Color) -> int:
    return sum(VALUE[p.piece_type] for p in b.piece_map().values() if p.color == color)


def _win(ev, color: chess.Color) -> float | None:
    if not ev or (ev[0] is None and ev[1] is None):
        return None
    w = win_pct(ev[0], ev[1])
    return w if color == chess.WHITE else 100.0 - w


def _gap(ev, color: chess.Color) -> float | None:
    """How much better the best move is than the second best, for the side to move (win%)."""
    if not ev or not ev[2]:
        return None
    lines = json.loads(ev[2])
    if len(lines) < 2:
        return None
    a, b = (win_pct(x["cp"], x["mate"]) for x in lines[:2])
    return (a - b) if color == chess.WHITE else (b - a)


def _phase(b: chess.Board, ply: int) -> str:
    if ply <= OPENING_PLIES:
        return "opening"
    pieces = sum(1 for p in b.piece_map().values() if p.piece_type not in (chess.PAWN, chess.KING))
    return "endgame" if pieces <= 6 else "middlegame"


def _king_pressure(b: chess.Board, side: chess.Color) -> int:
    k = b.king(not side)
    if k is None:
        return 0
    zone = chess.SquareSet(chess.BB_KING_ATTACKS[k]) | chess.SquareSet.from_square(k)
    return sum(1 for sq in zone for a in b.attackers(side, sq) if b.piece_type_at(a) != chess.KING)


def _advanced_pawns(b: chess.Board, side: chess.Color) -> int:
    return sum(1 for sq in b.pieces(chess.PAWN, side) if (chess.square_rank(sq) >= 4 if side == chess.WHITE else chess.square_rank(sq) <= 3))


def _locked_pawns(b: chess.Board) -> int:
    """White pawns with a black pawn right in front of them: the closed-centre count."""
    return sum(1 for sq in b.pieces(chess.PAWN, chess.WHITE)
               if chess.square_rank(sq) < 7 and b.piece_at(sq + 8) == chess.Piece(chess.PAWN, chess.BLACK))


def game_features(moves: list[dict], evals: dict, my_color: chess.Color, result: str) -> dict:
    """Both sides' style numbers for one game. `moves`: rows (ply, uci, fen_before, epd_before, epd_after)."""
    side_of = lambda ply: chess.WHITE if ply % 2 == 1 else chess.BLACK
    f = {c: defaultdict(float) for c in (chess.WHITE, chess.BLACK)}
    sacs: dict[chess.Color, list[int]] = {chess.WHITE: [], chess.BLACK: []}
    acc = {c: defaultdict(lambda: [0.0, 0, 0]) for c in (chess.WHITE, chess.BLACK)}   # bucket -> [loss sum, n, mistakes]
    boards, afters = [], []
    for m in moves:
        b = chess.Board(m["fen_before"])
        mv = chess.Move.from_uci(m["uci"])
        a = b.copy(stack=False)
        a.push(mv)
        boards.append((b, mv))
        afters.append(a)
    castled: dict[chess.Color, int | None] = {chess.WHITE: None, chess.BLACK: None}
    sac_until = {chess.WHITE: 0, chess.BLACK: 0}
    best_seen = {chess.WHITE: 0.0, chess.BLACK: 0.0}
    worst_seen = {chess.WHITE: 100.0, chess.BLACK: 100.0}
    locked_20 = pawns_20 = None

    for i, m in enumerate(moves):
        ply, (b, mv), a = m["ply"], boards[i], afters[i]
        s = side_of(ply)
        F = f[s]
        F["moves"] += 1
        capture = b.is_capture(mv)
        if capture or a.is_check():
            F["forcing"] += 1
        ev_before, ev_after = evals.get(m["epd_before"]), evals.get(m["epd_after"])
        # a problem set: the opponent now has only one good move
        g_next = _gap(ev_after, not s)
        if ply > 10 and g_next is not None:
            F["handed"] += 1
            if g_next >= CRITICAL_GAP:
                F["problems"] += 1
        # accuracy, by kind of position
        wb, wa = _win(ev_before, s), _win(ev_after, s)
        if wb is not None and wa is not None:
            loss = max(0.0, wb - wa)
            g_here = _gap(ev_before, s)
            for bucket in (_phase(b, ply), "sharp" if (g_here or 0) >= CRITICAL_GAP else "calm"):
                x = acc[s][bucket]
                x[0] += loss; x[1] += 1; x[2] += loss >= MISTAKE
            if ply >= 30:
                best_seen[s] = max(best_seen[s], wa)
                worst_seen[s] = min(worst_seen[s], wa)
        # aggression and space, middlegame
        if MIDDLE[0] <= ply <= MIDDLE[1]:
            F["mid_moves"] += 1
            F["pressure"] += _king_pressure(a, s)
            F["space"] += _advanced_pawns(a, s)
            F["mid_pawn_moves"] += b.piece_type_at(mv.from_square) == chess.PAWN
            k = a.king(not s)
            if b.piece_type_at(mv.from_square) == chess.PAWN and k is not None and chess.square_file(k) not in (3, 4):
                rank = chess.square_rank(mv.to_square) if s == chess.WHITE else 7 - chess.square_rank(mv.to_square)
                if rank >= 3 and abs(chess.square_file(mv.to_square) - chess.square_file(k)) <= 1 and not capture:
                    F["storm"] += 1
        # castling
        if b.is_castling(mv) and castled[s] is None:
            castled[s] = (ply + 1) // 2
        # trades started: a piece takes one of the same value and is taken back on that square
        if capture and i + 1 < len(moves):
            taken = b.piece_at(mv.to_square)
            mover = b.piece_at(mv.from_square)
            nb, nmv = boards[i + 1]
            if taken and mover and taken.piece_type != chess.PAWN and VALUE[taken.piece_type] == VALUE[mover.piece_type] \
                    and nmv.to_square == mv.to_square and nb.is_capture(nmv):
                F["trades"] += 1
                if mover.piece_type == chess.QUEEN:
                    F["queen_trade"] = 1
                if mover.piece_type == chess.BISHOP and taken.piece_type == chess.KNIGHT:
                    F["b_for_n"] += 1
        # a sacrifice: 2+ points down after their reply and still after my next move, the engine content
        if i + 3 < len(moves) and ply > sac_until[s]:
            m0 = _material(b, s) - _material(b, not s)
            m2 = _material(afters[i + 1], s) - _material(afters[i + 1], not s)
            m4 = _material(afters[i + 3], s) - _material(afters[i + 3], not s)
            w2 = _win(evals.get(moves[i + 1]["epd_after"]), s)
            if m2 <= m0 - 2 and m4 <= m0 - 2 and wb is not None and w2 is not None and w2 >= wb - 8 and w2 >= 35:
                F["sacrifices"] += 1
                sacs[s].append(ply)
                sac_until[s] = ply + 6
        if ply == 50:
            for c in (chess.WHITE, chess.BLACK):
                f[c]["reached_25"] = 1
                f[c]["bishop_pair_25"] = int(len(a.pieces(chess.BISHOP, c)) >= 2)
        if ply == 40:
            locked_20, pawns_20 = _locked_pawns(a), len(a.pieces(chess.PAWN, chess.WHITE) | a.pieces(chess.PAWN, chess.BLACK))

    score = {"win": 1.0, "draw": 0.5, "loss": 0.0}.get(result)
    out = {}
    for c in (chess.WHITE, chess.BLACK):
        mine = c == my_color
        s_score = None if score is None else (score if mine else 1 - score)
        F = {k: 0 for k in ("moves", "forcing", "handed", "problems", "mid_moves", "pressure", "space", "mid_pawn_moves",
                            "storm", "trades", "queen_trade", "b_for_n", "sacrifices")} | dict(f[c])
        F["castled_move"] = castled[c]
        F["long_game"] = int(len(moves) >= 40)
        F["clearly_better"] = int(best_seen[c] >= CLEARLY_BETTER)
        F["clearly_worse"] = int(worst_seen[c] <= 100 - CLEARLY_BETTER)
        F["score"] = s_score
        F["acc"] = {k: v for k, v in acc[c].items()}
        F["sac_plies"] = sacs[c]
        out["me" if mine else "opp"] = F
    out["structure"] = None if locked_20 is None else ("closed" if locked_20 >= 2 else "open" if locked_20 == 0 and pawns_20 <= 12 else "mixed")
    return out


# --------------------------------------------------------------------------------------------- all games
def _compute_missing(con, ids: list[str]) -> None:
    have = {r[0] for r in con.execute(f"SELECT game_id FROM style_games WHERE version = {VERSION}")}
    todo = [g for g in ids if g not in have]
    for gid in todo:
        g = con.execute("SELECT my_color, result FROM games WHERE id=?", (gid,)).fetchone()
        moves = [dict(r) for r in con.execute(
            "SELECT ply, uci, fen_before, epd_before, epd_after FROM moves WHERE game_id=? ORDER BY ply", (gid,))]
        if not moves:
            continue
        epds = {m["epd_before"] for m in moves} | {m["epd_after"] for m in moves}
        evals = {}
        for k in range(0, len(epds), 400):
            chunk = list(epds)[k:k + 400]
            for r in con.execute(f"SELECT epd, cp, mate, multipv FROM evals WHERE epd IN ({','.join('?' * len(chunk))})", chunk):
                evals[r[0]] = (r[1], r[2], r[3])
        try:
            data = game_features(moves, evals, chess.WHITE if g[0] == "white" else chess.BLACK, g[1])
        except Exception:          # a damaged game shouldn't stop the report
            continue
        con.execute("INSERT OR REPLACE INTO style_games (game_id, version, data) VALUES (?,?,?)", (gid, VERSION, json.dumps(data)))
    if todo:
        con.commit()


def _paired(pairs: list[tuple[float, float]]) -> dict:
    """Means for me and the opponents over the same games, and whether the difference holds up game by game."""
    pairs = [(a, b) for a, b in pairs if a is not None and b is not None]
    n = len(pairs)
    if not n:
        return {"me": None, "opp": None, "n": 0, "t": 0.0, "notable": False}
    me = sum(a for a, _ in pairs) / n
    opp = sum(b for _, b in pairs) / n
    d = [a - b for a, b in pairs]
    md = sum(d) / n
    sd = math.sqrt(sum((x - md) ** 2 for x in d) / (n - 1)) if n > 1 else 0.0
    t = md / (sd / math.sqrt(n)) if sd > 0 else 0.0
    return {"me": me, "opp": opp, "n": n, "t": round(t, 2), "notable": n >= 15 and abs(t) >= 2}


def _ratio(num: str, den: str, scale: float = 100.0):
    return lambda F: (scale * F.get(num, 0) / F[den]) if F.get(den) else None


METRICS = [
    # axis, key, label, per-game value, unit, what "more" means
    ("sharpness", "forcing", "Forcing moves (captures and checks)", _ratio("forcing", "moves"), "% of moves", "sharper"),
    ("sharpness", "problems", "Problems set: only one good move left for the other side", _ratio("problems", "handed"), "% of moves", "sharper"),
    ("aggression", "pressure", "Pressure on the enemy king (attacks on its squares)", _ratio("pressure", "mid_moves", 1.0), "per move", "more aggressive"),
    ("aggression", "storm", "Pawn storms (pushes next to the enemy king)", lambda F: F.get("storm", 0), "per game", "more aggressive"),
    ("aggression", "sacrifices", "Sacrifices the engine agreed with", lambda F: F.get("sacrifices", 0), "per game", "more aggressive"),
    ("trading", "trades", "Equal trades you start", lambda F: F.get("trades", 0), "per game", "trade more"),
    ("trading", "queen_trade", "Queen trades you start", lambda F: 100.0 * F.get("queen_trade", 0), "% of games", "trade more"),
    ("trading", "b_for_n", "Bishop-for-knight trades you start", lambda F: F.get("b_for_n", 0), "per game", "trade more"),
    ("trading", "bishop_pair", "Bishop pair kept to move 25", lambda F: 100.0 * F["bishop_pair_25"] if F.get("reached_25") else None, "% of games", "keep pieces"),
    ("space", "space", "Pawns on the other half of the board", _ratio("space", "mid_moves", 1.0), "on average", "more space"),
    ("space", "pawn_moves", "Pawn moves in the middlegame", _ratio("mid_pawn_moves", "mid_moves"), "% of moves", "more space"),
    ("king", "castled_10", "Castled by move 10", lambda F: 100.0 * (F.get("castled_move") is not None and F["castled_move"] <= 10), "% of games", "safer king"),
    ("king", "never_castled", "Never castled (games of 20+ moves)", lambda F: 100.0 * (F.get("castled_move") is None) if F.get("long_game") else None, "% of games", "riskier king"),
]

AXES = {
    "sharpness": ("Sharpness", "How often you force matters and set the other side problems.",
                  ("Sharper than your opponents", "Calmer than your opponents", "About as sharp as your opponents")),
    "aggression": ("Aggression", "How hard you go after the enemy king, and whether you give material for an attack.",
                   ("More aggressive than your opponents", "More cautious than your opponents", "About as aggressive as your opponents")),
    "trading": ("Trades", "Whether you simplify or keep the pieces on.",
                ("You trade more than your opponents", "You keep pieces on more than your opponents", "You trade about as much as your opponents")),
    "space": ("Space", "How far your pawns go, and how much you play with them.",
              ("You take more space than your opponents", "You play more compactly than your opponents", "About the same space as your opponents")),
    "king": ("King safety", "How soon your king is tucked away.",
             ("Your king is safer than your opponents'", "Your king is more exposed than your opponents'", "Your king is about as safe as your opponents'")),
}
# metrics that lean the axis the other way when higher
AGAINST = {"bishop_pair", "never_castled"}


def report(con, where: str = "1=1", params: list | None = None) -> dict:
    ensure(con)
    params = params or []
    ids = [r[0] for r in con.execute(f"SELECT g.id FROM games g WHERE {where}", params)]
    _compute_missing(con, ids)
    rows = []
    for k in range(0, len(ids), 400):
        chunk = ids[k:k + 400]
        rows += [(r[0], json.loads(r[1])) for r in con.execute(
            f"SELECT game_id, data FROM style_games WHERE version = {VERSION} AND game_id IN ({','.join('?' * len(chunk))})", chunk)]
    games = [d for _, d in rows]
    if not games:
        return {"games": 0}

    axes = []
    for key, (title, blurb, words) in AXES.items():
        metrics, lean = [], 0
        for axis, mkey, label, fn, unit, more in METRICS:
            if axis != key:
                continue
            p = _paired([(fn(g["me"]), fn(g["opp"])) for g in games])
            if p["notable"]:
                up = p["me"] > p["opp"]
                lean += (1 if up else -1) * (-1 if mkey in AGAINST else 1)
            metrics.append({"key": mkey, "label": label, "unit": unit, "more": more, **p})
        axes.append({"key": key, "title": title, "blurb": blurb, "metrics": metrics,
                     "verdict": words[0] if lean > 0 else words[1] if lean < 0 else words[2], "lean": lean})

    # where it works: win% lost per move, by kind of position, for me and the opponents
    def acc(side: str, bucket: str) -> dict:
        s = n = mis = 0.0
        for g in games:
            x = g[side]["acc"].get(bucket)
            if x:
                s += x[0]; n += x[1]; mis += x[2]
        return {"loss": round(s / n, 1) if n else None, "mistakes": round(100 * mis / n, 1) if n else None, "n": int(n)}
    buckets = [("sharp", "Sharp positions (only one good move)"), ("calm", "Calm positions"),
               ("opening", "Opening (moves 1–10)"), ("middlegame", "Middlegame"), ("endgame", "Endgame (6 pieces or fewer)")]
    accuracy = [{"key": k, "label": lab, "me": acc("me", k), "opp": acc("opp", k)} for k, lab in buckets]

    def rate(side: str, cond: str, good) -> dict:
        hit = [g for g in games if g[side].get(cond) and g[side].get("score") is not None]
        ok = sum(1 for g in hit if good(g[side]["score"]))
        return {"n": len(hit), "ok": ok, "pct": round(100 * ok / len(hit)) if hit else None}
    conversion = {"me": rate("me", "clearly_better", lambda s: s == 1), "opp": rate("opp", "clearly_better", lambda s: s == 1)}
    holding = {"me": rate("me", "clearly_worse", lambda s: s >= 0.5), "opp": rate("opp", "clearly_worse", lambda s: s >= 0.5)}

    structures = []
    for st, lab in (("open", "Open (12 pawns or fewer, none locked)"), ("mixed", "In between"), ("closed", "Closed (2+ locked pawn pairs)")):
        sel = [g for g in games if g.get("structure") == st and g["me"].get("score") is not None]
        loss = [g["me"]["acc"].get("middlegame") for g in sel]
        ls = sum(x[0] for x in loss if x); ln = sum(x[1] for x in loss if x)
        structures.append({"key": st, "label": lab, "games": len(sel),
                           "score": round(100 * sum(g["me"]["score"] for g in sel) / len(sel)) if sel else None,
                           "loss": round(ls / ln, 1) if ln else None})

    sacrifices = []
    for gid, d in rows:
        for ply in d["me"].get("sac_plies", []):
            sacrifices.append({"game_id": gid, "ply": ply})
    if sacrifices:
        meta = {r[0]: r for r in con.execute(
            f"SELECT id, date, opponent, result FROM games WHERE id IN ({','.join('?' * len({s['game_id'] for s in sacrifices}))})",
            list({s["game_id"] for s in sacrifices}))}
        sans = {(r[0], r[1]): r[2] for r in con.execute(
            f"SELECT game_id, ply, san FROM moves WHERE game_id IN ({','.join('?' * len(meta))})", list(meta))}
        for s in sacrifices:
            g = meta[s["game_id"]]
            s.update(date=g[1], opponent=g[2], result=g[3], san=sans.get((s["game_id"], s["ply"]), "?"))
        sacrifices.sort(key=lambda s: s["date"], reverse=True)

    return {"games": len(games), "axes": axes, "accuracy": accuracy, "conversion": conversion, "holding": holding,
            "structures": structures, "sacrifices": sacrifices[:12], "sacrifices_total": len(sacrifices),
            "headlines": _headlines(axes, accuracy, conversion, holding, structures),
            "thresholds": {"critical_gap": CRITICAL_GAP, "mistake": MISTAKE, "clearly_better": CLEARLY_BETTER}}


def _headlines(axes, accuracy, conversion, holding, structures) -> list[str]:
    """A few plain sentences: the clearest differences first."""
    out = []
    for a in axes:
        best = max((m for m in a["metrics"] if m["notable"]), key=lambda m: abs(m["t"]), default=None)
        if best:
            fmt = (lambda v: f"{v:.0f}%") if "%" in best["unit"] else (lambda v: f"{v:.1f}")
            out.append((abs(best["t"]), f"{a['verdict']}: {best['label'].lower()} {fmt(best['me'])} "
                                         f"{'' if '%' in best['unit'] else best['unit'] + ' '}against their {fmt(best['opp'])}."))
    sharp, calm = (next(x for x in accuracy if x["key"] == k) for k in ("sharp", "calm"))
    if sharp["me"]["loss"] and calm["me"]["loss"] and sharp["me"]["n"] >= 30:
        ratio = sharp["me"]["loss"] / max(0.1, calm["me"]["loss"])
        opp_ratio = (sharp["opp"]["loss"] or 0) / max(0.1, calm["opp"]["loss"] or 0.1)
        out.append((2.5, f"In sharp positions you lose {sharp['me']['loss']:.1f}% win chance a move, {ratio:.1f}× your calm-position "
                         f"rate ({calm['me']['loss']:.1f}%); your opponents' jump is {opp_ratio:.1f}×."))
    c = conversion
    if c["me"]["n"] >= 8 and c["opp"]["n"] >= 8 and abs(c["me"]["pct"] - c["opp"]["pct"]) >= 10:
        out.append((2.2, f"When clearly better you won {c['me']['pct']}% of games ({c['me']['ok']} of {c['me']['n']}); your opponents "
                         f"won {c['opp']['pct']}% from the same kind of edge."))
    h = holding
    if h["me"]["n"] >= 8 and h["opp"]["n"] >= 8 and abs(h["me"]["pct"] - h["opp"]["pct"]) >= 10:
        out.append((2.1, f"When clearly worse you saved {h['me']['pct']}% of games; your opponents saved {h['opp']['pct']}%."))
    st = [s for s in structures if s["games"] >= 10 and s["score"] is not None and s["key"] != "mixed"]
    if len(st) == 2 and abs(st[0]["score"] - st[1]["score"]) >= 10:
        hi, lo = sorted(st, key=lambda s: -s["score"])
        out.append((2.0, f"You score {hi['score']}% in {hi['key']} positions and {lo['score']}% in {lo['key']} ones."))
    return [t for _, t in sorted(out, key=lambda x: -x[0])][:5]
