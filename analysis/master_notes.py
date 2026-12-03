"""Engine notes for master games: key moments, tactics, mistakes, and the evaluation curve.

When a master game is opened, every position from the end of the book moves on is analysed in the background
(NODES per position, three lines, cached in the evals table like everything else). From those evals each move
gets:

  symbol   "!" an only move found, "?!" / "?" / "??" a slip of 8 / 12 / 20+ win-% (a little above Lichess's scale:
           at this depth a few per cent is noise, and these are masters)
  key      worth stopping to guess: one move is clearly best, there's a tactic, the opponent just erred, or the
           master went wrong here (can I do better?)
  kind     why it's key ("only", "tactic", "punish", "mistake"), for the hint
  notes    plain-language engine notes: the tactic and its motif, what was missed, the better move and its line

The positional notes (analysis/themes.move_notes) stay; these sit next to them.
"""
from __future__ import annotations

import json
import threading
from contextlib import closing

import chess

from analysis import motifs
from analysis.common import connect, win_pct
from analysis.engine import ensure_evals
from analysis.tactics import diff, solution

NODES = 300_000
ONLY_GAP = 15.0           # best line this much better than the second: only move
KEY_GAP = 12.0            # ... a bit less still makes it worth a guess
CHOICE_GAP = 6.0          # a real choice (not a key moment): in key-moment mode these are guessed too
SLIPS = [(20.0, "??"), (12.0, "?"), (8.0, "?!")]
PUNISH = 12.0             # the opponent's previous move lost this much: a chance to punish

_progress: dict[str, dict] = {}
_lock = threading.Lock()


def positions(moves: list[dict], start_ply: int) -> list[str]:
    """EPDs to analyse: before each move after the book, and the final position."""
    out = [chess.Board(m["fen_before"]).epd() for m in moves[start_ply:]]
    if moves:
        b = chess.Board(moves[-1]["fen_before"])
        b.push(chess.Move.from_uci(moves[-1]["uci"]))
        if not b.is_game_over():
            out.append(b.epd())
    return out


def _cached(con, epds: list[str]) -> dict[str, dict]:
    out = {}
    for i in range(0, len(epds), 400):
        part = epds[i:i + 400]
        for r in con.execute(f"SELECT epd, cp, mate, best_uci, multipv FROM evals WHERE epd IN ({','.join('?' * len(part))})", part):
            out[r["epd"]] = {"cp": r["cp"], "mate": r["mate"], "best": r["best_uci"], "lines": json.loads(r["multipv"] or "[]")}
    return out


def start(gid: str, moves: list[dict], start_ply: int) -> dict:
    """Analyse the game in the background (once at a time per game). Returns the progress."""
    epds = positions(moves, start_ply)
    with _lock:
        p = _progress.get(gid)
        if p and p["running"]:
            return dict(p)
        _progress[gid] = p = {"done": 0, "total": len(epds), "running": True}

    def run():
        try:
            with closing(connect(schema=False, check_same_thread=False)) as con:
                have = _cached(con, epds)
                for e in epds:
                    h = have.get(e)
                    if not h or len(h["lines"]) < min(3, chess.Board(e).legal_moves.count()):
                        try:
                            ensure_evals(con, [e], nodes=NODES, multipv=3)
                        except Exception:     # a lost engine: the notes just stop here
                            break
                    with _lock:
                        p["done"] += 1
        finally:
            with _lock:
                p["running"] = False
    threading.Thread(target=run, name=f"master-{gid}", daemon=True).start()
    return dict(p)


def progress(gid: str) -> dict | None:
    with _lock:
        p = _progress.get(gid)
        return dict(p) if p else None


def _win(e: dict | None, color: chess.Color) -> float | None:
    if not e or (e["cp"] is None and e["mate"] is None):
        return None
    w = win_pct(e["cp"], e["mate"])
    return w if color == chess.WHITE else 100 - w


def _line_win(line: dict, color: chess.Color) -> float:
    w = win_pct(line.get("cp"), line.get("mate"))
    return w if color == chess.WHITE else 100 - w


def _san_line(b: chess.Board, ucis: list[str], n: int) -> str:
    b = b.copy()
    out = []
    for u in ucis[:n]:
        mv = chess.Move.from_uci(u)
        if mv not in b.legal_moves:
            break
        num = f"{b.fullmove_number}." if b.turn == chess.WHITE else (f"{b.fullmove_number}..." if not out else "")
        out.append(num + b.san(mv))
        b.push(mv)
    return " ".join(out)


def _motif_text(b: chess.Board, line: list[str]) -> str:
    tags = [motifs.label(t) for t in motifs.tag(b.fen(), line) if t not in ("quietMove",) and not t.startswith("mateIn")]
    return ", ".join(tags).lower()


def annotate(con, moves: list[dict], start_ply: int) -> dict:
    """Engine notes for every analysed move after the book, and White's win% after each ply (None if not yet)."""
    epds = positions(moves, start_ply)
    ev = _cached(con, epds)
    out: dict[int, dict] = {}
    curve: list[float | None] = []
    prev_loss = 0.0
    for i in range(start_ply, len(moves)):
        m = moves[i]
        b = chess.Board(m["fen_before"])
        mover = b.turn
        mv = chess.Move.from_uci(m["uci"])
        after = b.copy()
        after.push(mv)
        e0 = ev.get(b.epd())
        e1 = ev.get(after.epd()) if not after.is_game_over() else None
        if after.is_checkmate():
            e1 = {"cp": None, "mate": 0, "best": None, "lines": []}
            w_after = 100.0
        else:
            w_after = _win(e1, mover) if e1 else (50.0 if after.is_game_over() else None)
        curve.append(None if w_after is None else round(w_after if mover == chess.WHITE else 100 - w_after, 1))
        if not e0 or not e0["lines"] or w_after is None:
            prev_loss = 0.0
            continue
        lines = e0["lines"]
        best = lines[0]
        w_best = _line_win(best, mover)
        loss = max(0.0, w_best - w_after)
        legal = b.legal_moves.count()
        gap = (w_best - _line_win(lines[1], mover)) if len(lines) > 1 else (100.0 if legal == 1 else 0.0)
        prev = moves[i - 1] if i > 0 else None
        recapture = bool(prev and b.is_capture(mv) and chess.Move.from_uci(prev["uci"]).to_square == mv.to_square)
        baseline = diff(b, mover)
        if prev:
            pb = chess.Board(prev["fen_before"])
            baseline = max(baseline, diff(pb, mover))
        tac = solution(b, best["pv"], baseline)
        played_best = m["uci"] == best["uci"] or loss < 1.0

        notes: list[str] = []
        symbol = ""
        kind = None
        if tac and m["uci"] == tac[0][0]:
            line_txt = _san_line(b, tac[0], 5)
            what = f"mate in {tac[2]}" if tac[2] else _motif_text(b, tac[0]) or "wins material"
            notes.append(f"Tactic ({what}): {line_txt}.")
            kind = "tactic"
        elif tac and loss >= SLIPS[-1][0]:
            what = f"mate in {tac[2]}" if tac[2] else _motif_text(b, tac[0]) or "won material"
            notes.append(f"Missed: {_san_line(b, tac[0], 5)} ({what}).")
            kind = "mistake"
        if played_best and gap >= ONLY_GAP and legal > 1 and not recapture:
            symbol = "!"
            notes.append(f"Only move: everything else gives away about {round(gap)}%.")
            kind = kind or "only"
        if prev_loss >= PUNISH and played_best:
            notes.append("Punishes the previous move.")
            kind = kind or "punish"
        for t, s in SLIPS:
            if loss >= t and 8 <= w_best <= 97:          # in a dead-won or dead-lost position nothing much is lost
                symbol = s
                notes.append(f"{s} Costs about {round(loss)}%. Better: {_san_line(b, best['pv'], 4)}.")
                if loss >= SLIPS[1][0]:
                    kind = kind or "mistake"
                break
        key = bool(kind) or (gap >= KEY_GAP and legal > 1 and not recapture)
        if key and not kind:
            kind = "only"
        out[m["ply"]] = {"symbol": symbol, "key": key, "kind": kind, "loss": round(loss, 1), "notes": notes,
                         "choice": legal > 1 and not recapture and gap >= CHOICE_GAP,
                         "best": best["uci"], "best_san": b.san(chess.Move.from_uci(best["uci"]))}
        prev_loss = loss if symbol in ("?", "??") or loss >= PUNISH else 0.0
    return {"moves": out, "curve": curve}


def guess_feedback(con, b: chess.Board, guess: chess.Move) -> dict:
    """For a guess: the engine's best move here, and if the guess goes wrong, how it's punished."""
    ensure_evals(con, [b.epd()], nodes=NODES, multipv=3)
    e0 = _cached(con, [b.epd()]).get(b.epd())
    me = b.turn
    out: dict = {}
    if e0 and e0["lines"]:
        out["best_san"] = b.san(chess.Move.from_uci(e0["lines"][0]["uci"]))
        out["best_win"] = round(_line_win(e0["lines"][0], me), 1)
    after = b.copy()
    after.push(guess)
    if after.is_game_over():
        return out
    ensure_evals(con, [after.epd()], nodes=NODES, multipv=1)
    e1 = _cached(con, [after.epd()]).get(after.epd())
    if not e1 or not e1["lines"]:
        return out
    w = _win(e1, me)
    out["guess_win"] = None if w is None else round(w, 1)
    if w is not None and "best_win" in out and out["best_win"] - w >= 10:
        pv = e1["lines"][0]["pv"]
        tac = solution(after, pv, diff(after, after.turn))
        if tac:
            what = f"mate in {tac[2]}" if tac[2] else _motif_text(after, tac[0]) or "wins material"
            out["refutation"] = f"{_san_line(after, tac[0], 5)} ({what})"
        else:
            out["refutation"] = _san_line(after, pv, 4)
    return out
