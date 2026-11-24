"""Saved variation trees for the analysis boards (opening explorer, game review)."""
from __future__ import annotations

import json

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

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
