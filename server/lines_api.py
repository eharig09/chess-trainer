"""Saved variation trees for the analysis boards (opening explorer, game review)."""
from __future__ import annotations

import json

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

import chess

from analysis.common import win_pct
from analysis.engine import ensure_evals
from server.deps import db

router = APIRouter(prefix="/api/lines")
KEY = r"^[A-Za-z0-9_\-]{1,80}$"
MAX_BYTES = 2_000_000


class LinesIn(BaseModel):
    tree: dict
    line: list[str] = Field(default_factory=list)


@router.get("/{key}")
def get_lines(key: str, con=Depends(db)):
    r = con.execute("SELECT tree, line, updated_at FROM analysis_lines WHERE key=?", (key,)).fetchone()
    if not r:
        return None
    return {"tree": json.loads(r["tree"]), "line": json.loads(r["line"] or "[]"), "updated_at": r["updated_at"]}


@router.put("/{key}")
def put_lines(key: str, body: LinesIn, con=Depends(db)):
    import re
    if not re.match(KEY, key):
        raise HTTPException(400, "bad key")
    tree = json.dumps(body.tree, separators=(",", ":"))
    if len(tree) > MAX_BYTES:
        raise HTTPException(413, "tree too large")
    con.execute("""INSERT INTO analysis_lines (key, tree, line, updated_at) VALUES (?,?,?,datetime('now'))
                   ON CONFLICT(key) DO UPDATE SET tree=excluded.tree, line=excluded.line, updated_at=excluded.updated_at""",
                (key, tree, json.dumps(body.line)))
    con.commit()
    return {"ok": True}


# ---------------------------------------------------------------- engine lines for an analysis board
class AnalyseIn(BaseModel):
    fen: str


def _labels(board: chess.Board, pv: list[str]) -> tuple[list[str], list[str], list[str]]:
    b, sans, labels, ucis = board.copy(), [], [], []
    for i, u in enumerate(pv):
        mv = chess.Move.from_uci(u)
        if mv not in b.legal_moves:
            break
        san = b.san(mv)
        n = b.fullmove_number
        labels.append(f"{n}.{san}" if b.turn == chess.WHITE else (f"{n}...{san}" if i == 0 else san))
        sans.append(san)
        ucis.append(u)
        b.push(mv)
    return ucis, sans, labels


@router.post("/analyse")
def analyse(a: AnalyseIn, con=Depends(db)):
    """Top engine lines (White's point of view) for any position; cached like every other eval."""
    try:
        board = chess.Board(a.fen)
    except ValueError:
        raise HTTPException(400, "bad FEN")
    if board.is_game_over():
        return {"lines": []}
    ensure_evals(con, [board.epd()], nodes=600_000, multipv=3)
    r = con.execute("SELECT multipv FROM evals WHERE epd=?", (board.epd(),)).fetchone()
    out = []
    for line in json.loads(r["multipv"] or "[]") if r else []:
        ucis, sans, labels = _labels(board, line.get("pv", [])[:10])
        out.append({"uci": line["uci"], "cp": line.get("cp"), "mate": line.get("mate"),
                    "win_white": round(win_pct(line.get("cp"), line.get("mate")), 1),
                    "pv": ucis, "pv_san": sans, "labels": labels})
    return {"lines": out}
