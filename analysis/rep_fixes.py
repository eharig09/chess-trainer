"""Opening mistakes from my games, fixed in my repertoire.

An error-journal entry in the "Opening misunderstandings" category is a move that cost me early in a game, usually a
few moves after the game left my lines (my line ended, or the opponent played something else). Its fix is one of:

  extend    the mistake came outside my lines: add the game's moves up to it with the engine's move instead, as a
            line in the chapter it belongs to (a shorter line of mine that it continues grows in place). When the game
            reached my lines by another move order, the line takes my order up to where the game left them.
            If one of my moves on the way was already a slip (SLIP or more), the fix starts there instead, with the
            engine's move: otherwise the slip itself would become a repertoire move to drill
  replace   my own repertoire move was the mistake: replace it with the engine's move
  drill     I had left my lines in that game, with a move my repertoire doesn't play, before the mistake or with it:
            the fix is knowing the line, so drill it (adding the later position would put my wrong move into the
            repertoire)

A fix added here is due at once, at the front of the drill queue (streak 0, due today), and asks for one note at that position.
It's done when my repertoire plays the engine's move in the mistake's position, by any move order; a drill fix is
done once the line has been drilled since the journal entry was made.
"""
from __future__ import annotations

from collections import Counter
from datetime import date

import chess

from analysis import repertoire as rp

CATEGORY = "Opening misunderstandings"
SLIP = 5.0        # win% one of my moves before the mistake may cost and still go into my repertoire
SLIP_FROM = 13    # ... from this ply (move 7): before it, a move the engine likes less is my choice of opening


def _game_path(con, game_id: str, upto: int) -> list[str]:
    """The game's moves (uci) before ply `upto` (plies count from 1)."""
    return [r[0] for r in con.execute("SELECT uci FROM moves WHERE game_id=? AND ply < ? ORDER BY ply", (game_id, upto))]


def _chapter_for(con, color: str, path: list[str]) -> str | None:
    """The chapter a new line belongs to: the one most common among my lines sharing the longest start with it."""
    best, chapters = 0, Counter()
    for r in con.execute("SELECT path, chapter FROM repertoire WHERE color=?", (color,)):
        q = r["path"].split()
        n = 0
        while n < min(len(q), len(path)) and q[n] == path[n]:
            n += 1
        if n > best:
            best, chapters = n, Counter()
        if n == best and n and r["chapter"]:
            chapters[r["chapter"]] += 1
    return chapters.most_common(1)[0][0] if chapters else None


def _label(ply: int, san: str | None) -> str | None:
    return rp.label(ply, san) if san else None


def _earlier_slip(con, game_id: str, ply: int) -> dict | None:
    """My first move in the game, from SLIP_FROM and before `ply`, that already cost SLIP or more (by the engine's cached view)."""
    from analysis.common import win_pct
    for m in con.execute("""SELECT m.ply, m.uci, m.san, m.fen_before, a.cp acp, a.mate amate, a.best_uci, b.cp bcp, b.mate bmate
                            FROM moves m JOIN evals a ON a.epd = m.epd_before JOIN evals b ON b.epd = m.epd_after
                            WHERE m.game_id = ? AND m.ply BETWEEN ? AND ? AND m.is_mine = 1 ORDER BY m.ply""", (game_id, SLIP_FROM, ply - 1)):
        if not m["best_uci"] or m["best_uci"] == m["uci"] or None in (
                m["acp"] if m["amate"] is None else 0, m["bcp"] if m["bmate"] is None else 0):
            continue
        board = chess.Board(m["fen_before"])
        loss = win_pct(m["acp"], m["amate"]) - win_pct(m["bcp"], m["bmate"])
        if (loss if board.turn == chess.WHITE else -loss) >= SLIP:
            return {"ply": m["ply"], "played_uci": m["uci"], "played_san": m["san"], "best_uci": m["best_uci"],
                    "best_san": board.san(chess.Move.from_uci(m["best_uci"])),
                    "loss": round(loss if board.turn == chess.WHITE else -loss, 1)}
    return None


def fix_for(con, j: dict, indexes: dict | None = None) -> dict | None:
    """The repertoire fix for one journal entry (a row of `journal` joined to its game's date and opponent), or None
    when there's nothing to fix (no engine move, or not an opening entry). `later`: the entry's own move, when the fix
    starts at an earlier slip of mine."""
    if j.get("category") != CATEGORY or not j.get("best_uci"):
        return None
    indexes = indexes if indexes is not None else {}
    out = _fix_at(con, j, indexes)
    slip = _earlier_slip(con, j["game_id"], j["ply"])
    if slip:
        early = _fix_at(con, {**j, **slip}, indexes)
        # (once the slip is fixed, the game leaves my lines there: that's still this fix, done)
        if early["kind"] != "drill" and (early["fixed"] or out["kind"] != "drill"):
            return {**early, "later": out["played"]}
    return out


def _fix_at(con, j: dict, indexes: dict) -> dict:
    """The fix for the move the entry is about (or an earlier slip put in its place)."""
    color, ply = j["color"], j["ply"]
    if color not in indexes:
        indexes[color] = rp.rep_index(con, color)
    pos = indexes[color]["pos"]
    before = _game_path(con, j["game_id"], ply)
    path = [*before, j["best_uci"]]
    board = chess.Board()
    for u in before:
        board.push_uci(u)
    here = pos.get(board.epd())
    fixed = bool(here and j["best_uci"] in here["moves"])
    out = {
        "journal_id": j["id"], "game_id": j["game_id"], "color": color, "ply": ply,
        "date": j.get("date"), "opponent": j.get("opponent"), "lesson": j.get("lesson"), "loss": j.get("loss"),
        "played": _label(ply, j["played_san"]), "best": _label(ply, j["best_san"]), "best_uci": j["best_uci"],
        "later": None,
        "path": path, "fixed": fixed, "line_id": None, "chapter": None, "exit": None, "old": None,
    }
    if here and j["played_uci"] in here["moves"]:
        # my repertoire plays the mistake: replace it there (through the path my lines take to this position)
        out.update(kind="replace", old=[*here["path"], j["played_uci"]], path=[*here["path"], j["best_uci"]])
        out["chapter"] = _chapter_for(con, color, out["old"])
    else:
        ex = rp.game_exit(con, j["game_id"], indexes)
        out["exit"] = {k: ex.get(k) for k in ("kind", "ply", "played", "expected")}
        # I left my lines before the mistake, or with it (my repertoire has another move there): know the line
        if ex.get("kind") == "mine" and ex["ply"] <= ply and not fixed:
            from analysis.followups import _rep_line
            line = _rep_line(con, color, ex["rep_path"], ex.get("expected_uci") or [])
            if line:
                row = con.execute("SELECT chapter FROM repertoire WHERE id=?", (line["id"],)).fetchone()
                drilled = con.execute("SELECT 1 FROM repertoire_activity WHERE kind='drill' AND ref=? AND ts >= ?",
                                      (str(line["id"]), j.get("created_at") or "0000")).fetchone()
                out.update(kind="drill", line_id=line["id"], chapter=row["chapter"] if row else None, fixed=bool(drilled))
                return _with_note(con, out)
        out["kind"] = "extend"
        # the game may have reached my lines by another move order: the new line goes the way my lines go to where the
        # game left them, then on with the game's moves
        if here and here["path"] != before:
            out["path"] = [*here["path"], j["best_uci"]]
        elif ex.get("rep_path") is not None and ex.get("ply") and ex["ply"] <= ply:
            out["path"] = [*ex["rep_path"], *before[ex["ply"] - 1:], j["best_uci"]]
        out["chapter"] = _chapter_for(con, color, out["path"])
    if fixed:
        p = " ".join(out["path"])
        row = con.execute("SELECT id, chapter FROM repertoire WHERE color=? AND (path=? OR path LIKE ?) ORDER BY length(path)",
                          (color, p, p + " %")).fetchone()
        if row:
            out.update(line_id=row["id"], chapter=row["chapter"])
    return _with_note(con, out)


def _with_note(con, out: dict) -> dict:
    out["noted"] = bool(con.execute("SELECT 1 FROM repertoire_notes WHERE game_id=? AND ply=?",
                                    (out["game_id"], out["ply"])).fetchone())
    return out


def _rows(con, where: str = "", params: tuple = ()) -> list[dict]:
    return [dict(r) for r in con.execute(
        f"""SELECT j.*, g.date, g.opponent FROM journal j JOIN games g ON g.id = j.game_id
            WHERE j.category = ? {where} ORDER BY g.date DESC, j.ply""", (CATEGORY, *params))]


def fixes(con, color: str | None = None, open_only: bool = False) -> list[dict]:
    """Every opening-mistake fix from my journal (newest game first), optionally one colour's or only those not done."""
    indexes: dict = {}
    out = []
    for j in _rows(con, "AND j.color = ?" if color else "", (color,) if color else ()):
        f = fix_for(con, j, indexes)
        if f and not (open_only and f["fixed"]):
            out.append(f)
    return out


def fix(con, journal_id: int) -> dict | None:
    rows = _rows(con, "AND j.id = ?", (journal_id,))
    return fix_for(con, rows[0]) if rows else None


def for_game(con, game_id: str) -> list[dict]:
    indexes: dict = {}
    return [f for j in _rows(con, "AND j.game_id = ?", (game_id,)) if (f := fix_for(con, j, indexes))]


def apply(con, journal_id: int, chapter: str | None = None) -> dict:
    """Put the engine's move into my repertoire for this journal entry (extend or replace), in `chapter` or the one it
    belongs to, and bring the line to the front of the drill queue. Returns the line, its chapter and the undo.
    LookupError when there's no such entry, ValueError when it has nothing to add (a drill fix, or already fixed)."""
    f = fix(con, journal_id)
    if not f:
        raise LookupError("no opening entry with an engine move")
    if f["kind"] == "drill" or f["fixed"]:
        raise ValueError("nothing to add: " + ("drill the line instead" if f["kind"] == "drill" else "already in your repertoire"))
    chapter = chapter or f["chapter"]
    if f["kind"] == "replace":
        r = rp.replace_move(con, f["color"], f["old"], f["path"])
        line_id, undo, san = r["id"], r["undo"], r["added"]
        if chapter:
            con.execute("UPDATE repertoire SET chapter=? WHERE id=?", (chapter, line_id))
    else:
        r = rp.save_line(con, f["color"], f["path"], source="game", commit=False, chapter=chapter)
        line_id, undo, san = r["id"], r["undo"], r["san_line"]
        if r["extended"] and chapter:          # a line that grows in place keeps its chapter unless one was picked
            row = con.execute("SELECT chapter FROM repertoire WHERE id=?", (line_id,)).fetchone()
            if not row["chapter"]:
                con.execute("UPDATE repertoire SET chapter=? WHERE id=?", (chapter, line_id))
    # new moves to learn: due now, ahead of lines I already know
    con.execute("""INSERT INTO repertoire_drill (rep_id, streak, due, last_result, last_ts) VALUES (?, 0, ?, NULL, NULL)
                   ON CONFLICT(rep_id) DO UPDATE SET streak=0, due=excluded.due""", (line_id, date.today().isoformat()))
    con.commit()
    row = con.execute("SELECT chapter FROM repertoire WHERE id=?", (line_id,)).fetchone()
    return {"id": line_id, "san_line": san, "chapter": row["chapter"] if row else chapter, "undo": undo,
            "extended": r.get("extended"), "kind": f["kind"]}
