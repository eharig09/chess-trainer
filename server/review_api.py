"""Game review (notes first, engine after) and the error journal with review cards."""
from __future__ import annotations

import json
from datetime import date, timedelta

import chess
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field

from analysis import review as rv
from analysis.common import SERIOUS_SQL, win_pct
from analysis.engine import ensure_evals
from analysis.plan import ERROR_TYPES
from server.deps import db

router = APIRouter(prefix="/api")
JOURNAL_INTERVALS = [1, 3, 7, 16, 35, 80]
KINDS = ("tactical", "strategic", "opening", "time")


# ---------------------------------------------------------------- games list
@router.get("/games")
def games(limit: int = Query(60, le=500), serious: bool = False, unreviewed: bool = False, con=Depends(db)):
    where = ["1=1"]
    if serious:
        where.append(SERIOUS_SQL)
    if unreviewed:
        where.append("(r.status IS NULL OR r.status != 'done')")
    rows = con.execute(
        f"""SELECT g.id, g.date, g.utc_time, g.speed, g.time_control, g.my_color, g.opponent, g.opp_elo, g.result,
                   g.termination, g.my_rating_diff, o.name opening, {SERIOUS_SQL} serious, r.status review_status
            FROM games g LEFT JOIN game_openings o ON o.game_id = g.id LEFT JOIN game_reviews r ON r.game_id = g.id
            WHERE {' AND '.join(where)} ORDER BY COALESCE(g.utc_date, g.date) DESC, g.utc_time DESC LIMIT ?""", (limit,))
    return [dict(r) for r in rows]


# ---------------------------------------------------------------- review
def _review_row(con, gid: str) -> dict:
    r = con.execute("SELECT * FROM game_reviews WHERE game_id=?", (gid,)).fetchone()
    return dict(r) if r else {"game_id": gid, "status": "notes", "mode": "full"}


def _payload(con, gid: str) -> dict:
    try:
        g, moves = rv.game_moves(con, gid)
    except KeyError:
        raise HTTPException(404, "game not found")
    r = _review_row(con, gid)
    notes = {row["ply"]: row["note"] for row in con.execute("SELECT ply, note FROM move_notes WHERE game_id=?", (gid,))}
    game = {k: g[k] for k in ("id", "date", "speed", "time_control", "my_color", "opponent", "opp_elo", "my_elo",
                              "result", "termination", "opening", "base_seconds", "increment", "site", "my_rating_diff")}
    out = {"game": game, "review": r, "notes": notes,
           "moves": [{k: m[k] for k in ("ply", "san", "uci", "fen_before", "fen_after", "is_mine", "clock_after",
                                         "time_spent", "clock_before")} for m in moves],
           "questions": ["Where did I first feel confused?", "Which moves did I seriously consider?",
                         "What did I expect my opponent to play?", "What is the first move I now distrust?",
                         "Was the deciding error tactical, strategic, opening-related, or time-related?"],
           "error_types": ERROR_TYPES}
    if r["status"] in ("revealed", "done"):       # the engine is only shown after my own analysis
        view = rv.engine_view(con, g, moves)
        journal = {row["ply"]: dict(row) for row in con.execute("SELECT id, ply, category, lesson FROM journal WHERE game_id=?", (gid,))}
        for m in view["mistakes"]:
            m["journal"] = journal.get(m["ply"])
        out["engine"] = view
        out["comparison"] = rv.compare(r, view, moves)
    return out


@router.get("/review/{gid}")
def get_review(gid: str, con=Depends(db)):
    return _payload(con, gid)


def conversions_of(con):
    """game id -> the game's conversion positions (found across all games, cached)."""
    from server.endgames_api import _conversions
    by_game: dict[str, list[dict]] = {}
    for p in _conversions(con).values():
        by_game.setdefault(p["game_id"], []).append(p)
    return lambda gid: by_game.get(gid, [])


@router.get("/review/{gid}/followups")
def review_followups(gid: str, con=Depends(db)):
    """The training this game showed I need (once the engine has been shown), and what's done since the review."""
    from analysis import followups
    r = _review_row(con, gid)
    if r["status"] == "notes":
        return {"game": None, "items": [], "journal_cards": 0, "locked": True}
    return followups.for_game(con, gid, conversions_of(con)(gid), r)


class ReviewIn(BaseModel):
    confused_ply: int | None = None
    distrust_ply: int | None = None
    turning_ply: int | None = None
    considered: str | None = Field(default=None, max_length=2000)
    expected: str | None = Field(default=None, max_length=2000)
    deciding_error: str | None = None
    lesson: str | None = Field(default=None, max_length=500)
    mode: str | None = Field(default=None, pattern="^(full|quick)$")


@router.put("/review/{gid}")
def save_review(gid: str, body: ReviewIn, con=Depends(db)):
    _payload(con, gid)   # 404 check
    if body.deciding_error and body.deciding_error not in KINDS:
        raise HTTPException(400, "deciding_error must be one of " + ", ".join(KINDS))
    fields = body.model_dump(exclude_unset=True)
    cur = _review_row(con, gid)
    if fields.get("mode") == "full" and cur.get("mode") == "quick" and cur["status"] != "notes":
        raise HTTPException(400, "The engine has been shown: this review can't become a full (engine-last) review any more.")
    con.execute("INSERT OR IGNORE INTO game_reviews (game_id) VALUES (?)", (gid,))
    for k, v in fields.items():
        con.execute(f"UPDATE game_reviews SET {k}=? WHERE game_id=?", (v, gid))
    con.commit()
    return _review_row(con, gid)


class NoteIn(BaseModel):
    ply: int = Field(ge=0)
    note: str = Field(max_length=2000)


@router.put("/review/{gid}/note")
def save_note(gid: str, n: NoteIn, con=Depends(db)):
    if n.note.strip():
        con.execute("INSERT INTO move_notes (game_id, ply, note) VALUES (?,?,?) ON CONFLICT(game_id, ply) "
                    "DO UPDATE SET note=excluded.note", (gid, n.ply, n.note.strip()))
    else:
        con.execute("DELETE FROM move_notes WHERE game_id=? AND ply=?", (gid, n.ply))
    con.execute("INSERT OR IGNORE INTO game_reviews (game_id) VALUES (?)", (gid,))
    con.commit()
    return {"ok": True}


@router.post("/review/{gid}/reveal")
def reveal(gid: str, con=Depends(db)):
    r = _review_row(con, gid)
    has_notes = con.execute("SELECT 1 FROM move_notes WHERE game_id=? LIMIT 1", (gid,)).fetchone()
    # a full review keeps the engine for last; a quick analysis brings it in whenever I ask
    if r.get("mode", "full") == "full" and (not r.get("turning_ply") or not (r.get("considered") or r.get("expected") or has_notes)):
        raise HTTPException(400, "Mark the turning point and write at least one note or answer before revealing the engine.")
    con.execute("INSERT OR IGNORE INTO game_reviews (game_id) VALUES (?)", (gid,))
    g, moves = rv.game_moves(con, gid)
    rv.ensure_game_evals(con, moves)
    con.execute("UPDATE game_reviews SET status='revealed', revealed_at=COALESCE(revealed_at, datetime('now')) "
                "WHERE game_id=? AND status='notes'", (gid,))
    con.commit()
    return _payload(con, gid)


class CompleteIn(BaseModel):
    lesson: str = Field(min_length=3, max_length=500)


@router.post("/review/{gid}/complete")
def complete(gid: str, c: CompleteIn, con=Depends(db)):
    r = _review_row(con, gid)
    if r["status"] == "notes":
        raise HTTPException(400, "Reveal the engine comparison first.")
    con.execute("UPDATE game_reviews SET status='done', lesson=?, completed_at=datetime('now') WHERE game_id=?",
                (c.lesson.strip(), gid))
    # a full review counts as "analyzed before engine" on the plan hub; a quick one had the engine from the start
    if r.get("mode", "full") == "full":
        con.execute("INSERT INTO plan_checks (key, done) VALUES (?, 1) ON CONFLICT(key) DO UPDATE SET done=1",
                    (f"analyzed-{gid}",))
    con.commit()
    return _payload(con, gid)


# ---------------------------------------------------------------- journal
class JournalIn(BaseModel):
    game_id: str
    ply: int = Field(ge=1)
    category: str
    lesson: str | None = Field(default=None, max_length=500)


@router.post("/journal")
def journal_add(j: JournalIn, con=Depends(db)):
    if j.category not in ERROR_TYPES:
        raise HTTPException(400, "unknown category")
    g, moves = rv.game_moves(con, j.game_id)
    m = next((x for x in moves if x["ply"] == j.ply and x["is_mine"]), None)
    if not m:
        raise HTTPException(400, "not one of my moves")
    view = rv.engine_view(con, g, moves)
    mk = next((x for x in view["mistakes"] if x["ply"] == j.ply), None)
    board = chess.Board(m["fen_before"])
    con.execute(
        """INSERT INTO journal (game_id, ply, fen, color, played_san, played_uci, best_san, best_uci, loss, category,
                                auto_category, lesson, due)
           VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)
           ON CONFLICT(game_id, ply) DO UPDATE SET category=excluded.category, lesson=excluded.lesson""",
        (j.game_id, j.ply, m["fen_before"], "white" if board.turn else "black", m["san"], m["uci"],
         mk and mk["best_san"], mk and mk["best_uci"], mk and mk["loss"], j.category, mk and mk["category"],
         j.lesson, (date.today() + timedelta(days=1)).isoformat()))
    con.commit()
    return {"ok": True}


@router.get("/journal")
def journal_list(con=Depends(db)):
    entries = [dict(r) for r in con.execute(
        """SELECT j.*, g.date, g.opponent, g.time_control, g.result,
                  pm.san AS prev_san, pm.uci AS prev_uci, pm.fen_before AS prev_fen
           FROM journal j JOIN games g ON g.id = j.game_id
           LEFT JOIN moves pm ON pm.game_id = j.game_id AND pm.ply = j.ply - 1
           ORDER BY j.created_at DESC""")]
    today = date.today().isoformat()
    counts = {c: 0 for c in ERROR_TYPES}
    from analysis import rep_fixes
    fixes = {f["journal_id"]: f for f in rep_fixes.fixes(con)}     # opening mistakes: their fix in my repertoire
    for e in entries:
        e["fix"] = fixes.get(e["id"])
        counts[e["category"]] = counts.get(e["category"], 0) + 1
        e["is_due"] = bool(e["due"]) and e["due"] <= today
        if e["prev_san"]:   # "29...Qxc2": the move that led to the card's position
            p = e["ply"] - 1
            e["prev_san"] = f"{(p + 1) // 2}{'.' if p % 2 else '...'}{e['prev_san']}"
    return {"entries": entries, "counts": counts, "due": sum(1 for e in entries if e["is_due"]),
            "categories": ERROR_TYPES}


@router.delete("/journal/{jid}")
def journal_delete(jid: int, con=Depends(db)):
    con.execute("DELETE FROM journal WHERE id=?", (jid,))
    con.execute("DELETE FROM journal_attempts WHERE journal_id=?", (jid,))
    con.commit()
    return {"ok": True}


class AttemptIn(BaseModel):
    uci: str = Field(min_length=4, max_length=5)


@router.post("/journal/{jid}/attempt")
def journal_attempt(jid: int, a: AttemptIn, con=Depends(db)):
    j = con.execute("SELECT * FROM journal WHERE id=?", (jid,)).fetchone()
    if not j:
        raise HTTPException(404, "not found")
    board = chess.Board(j["fen"])
    mv = chess.Move.from_uci(a.uci)
    if mv not in board.legal_moves:
        raise HTTPException(400, "illegal move")
    white = board.turn == chess.WHITE
    after = board.copy()
    after.push(mv)
    ensure_evals(con, [board.epd()], nodes=500_000, multipv=3)
    ensure_evals(con, [after.epd()], nodes=500_000, multipv=1)
    eb = con.execute("SELECT cp, mate, best_uci FROM evals WHERE epd=?", (board.epd(),)).fetchone()
    ea = con.execute("SELECT cp, mate FROM evals WHERE epd=?", (after.epd(),)).fetchone()
    pov = lambda r: (win_pct(r["cp"], r["mate"]) if white else 100 - win_pct(r["cp"], r["mate"]))
    best_w, got_w = pov(eb), pov(ea)
    correct = a.uci == eb["best_uci"] or best_w - got_w <= 5
    streak = j["streak"] + 1 if correct else 0
    days = JOURNAL_INTERVALS[min(streak, len(JOURNAL_INTERVALS)) - 1] if streak else 1
    due = (date.today() + timedelta(days=days)).isoformat()
    con.execute("UPDATE journal SET streak=?, interval_days=?, due=? WHERE id=?", (streak, days, due, jid))
    con.execute("INSERT INTO journal_attempts (journal_id, uci, correct) VALUES (?,?,?)", (jid, a.uci, int(correct)))
    con.commit()
    best = chess.Move.from_uci(eb["best_uci"]) if eb["best_uci"] else None
    return {"correct": correct, "san": board.san(mv), "best_san": board.san(best) if best else None,
            "best_uci": eb["best_uci"], "loss": round(max(0.0, best_w - got_w), 1), "due": due, "streak": streak,
            "lesson": j["lesson"], "played_san": j["played_san"]}
