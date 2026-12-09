"""Two defensive drills on positions from my own games.

Blunder check ("Is my move safe?")
  The position before one of my moves, with the move I played drawn on the board. I say whether it's safe; if I
  say it isn't, I show the opponent's punishing reply. Half the moves really were mistakes that handed the
  opponent a tactic (puzzles with source='opponent': my move is the ply before), half were sound moves, chosen
  from those where something of mine is attacked afterwards, so "safe" isn't the obvious answer either.

Scan ("Anything loose?")
  A position on a short timer: mark every piece (not pawns or kings), mine or the opponent's, that is loose or hanging.
  One click marks a piece loose (nothing defends it, nothing attacks it yet: the next tactic's target), a second
  click hanging (attacked and undefended, or attacked by a cheaper piece), a third clears it. Each piece has to have
  the right mark. Most positions have two to four loose pieces and few have anything hanging (in my games about one in
  three), so the drill chooses positions with one to three hanging pieces most of the time and positions with only
  loose ones the rest. Positions with hardly any pieces left are passed over: there's nothing to scan.

Misses come back the next day; positions answered right rest for REST_DAYS. The page fetches the next position while I'm
still answering this one, so it says which it has shown (`skip`): the answer isn't recorded yet, and a due miss would
be served twice.
"""
from __future__ import annotations

import json
import random

import chess

from analysis import drills, motifs
from analysis.tactics import _max_gain, diff

SCHEMA = """
CREATE TABLE IF NOT EXISTS safety_attempts (
    id          INTEGER PRIMARY KEY,
    game_id     TEXT NOT NULL,
    ply         INTEGER NOT NULL,            -- my move
    unsafe      INTEGER NOT NULL,            -- the move really handed the opponent a tactic
    said_unsafe INTEGER NOT NULL,
    reply_uci   TEXT,                        -- the punishing reply I showed (if I said unsafe)
    reply_ok    INTEGER,
    correct     INTEGER NOT NULL,
    seconds     REAL,
    ts          TEXT DEFAULT (datetime('now'))
);
CREATE INDEX IF NOT EXISTS idx_safety_pos ON safety_attempts(game_id, ply);
CREATE TABLE IF NOT EXISTS scan_attempts (
    id          INTEGER PRIMARY KEY,
    game_id     TEXT NOT NULL,
    ply         INTEGER NOT NULL,
    hanging     TEXT NOT NULL,               -- JSON squares
    loose       TEXT,                        -- JSON squares (NULL: before loose pieces were part of the scan)
    picked      TEXT NOT NULL,               -- JSON {square: "loose" | "hanging"} (before: a list of squares)
    missed_mine INTEGER NOT NULL,            -- my hanging pieces I didn't mark (as either)
    missed_theirs INTEGER NOT NULL,
    missed_loose INTEGER NOT NULL DEFAULT 0, -- loose pieces I didn't mark (as either)
    wrong_kind  INTEGER NOT NULL DEFAULT 0,  -- marked loose but hanging, or the other way round
    extra       INTEGER NOT NULL,            -- marked but neither
    correct     INTEGER NOT NULL,            -- every piece with its right mark, nothing extra
    seconds     REAL,
    ts          TEXT DEFAULT (datetime('now'))
);
CREATE INDEX IF NOT EXISTS idx_scan_pos ON scan_attempts(game_id, ply);
"""

REST_DAYS = 21              # a position answered right doesn't come back for this long
SAFE_SHARE = 0.5            # share of blunder-check positions where my move was fine
SAFE_MAX_LOSS = 4.0         # win% a "safe" move may cost at most
SCAN_EMPTY_SHARE = 0.25     # scan positions with nothing hanging (only loose pieces)
SCAN_MAX_MARKS = 6          # loose and hanging pieces in a scan position, at most
SCAN_SECONDS = 20
SCAN_MIN_PIECES = 4         # pieces (not pawns or kings) on the board, with at least one on each side
SCAN_APART = 10             # plies between two scan positions of one game in a session (closer looks like a repeat)
DAILY_SAFETY = 10           # the day's plan: blunder-check positions ...
DAILY_SCAN = 8              # ... and scan positions
NAME = drills.NAME


def migrate(con) -> None:
    """Columns added to scan_attempts when loose pieces joined the scan (2026-12-09)."""
    cols = {r[1] for r in con.execute("PRAGMA table_info(scan_attempts)")}
    for col, decl in (("loose", "TEXT"), ("missed_loose", "INTEGER NOT NULL DEFAULT 0"),
                      ("wrong_kind", "INTEGER NOT NULL DEFAULT 0")):
        if col not in cols:
            con.execute(f"ALTER TABLE scan_attempts ADD COLUMN {col} {decl}")
    con.commit()


def _label(ply: int, san: str) -> str:
    return f"{(ply + 1) // 2}{'.' if ply % 2 else '...'}{san}"


def _status(con, table: str) -> dict[tuple[str, int], str]:
    """Per position: 'due' (last answer wrong, from an earlier day), 'rest' (right recently, or wrong today)."""
    out = {}
    for gid, ply, correct, today, recent in con.execute(
            f"""SELECT game_id, ply, correct, date(ts, 'localtime') = date('now', 'localtime'),
                       ts >= datetime('now', '-{REST_DAYS} days')
                FROM {table} a WHERE id = (SELECT MAX(id) FROM {table} b WHERE b.game_id = a.game_id AND b.ply = a.ply)"""):
        out[(gid, ply)] = "rest" if (correct and recent) or (not correct and today) else "due" if not correct else "old"
    return out


def _pick(keys: list[tuple[str, int]], status: dict) -> list[tuple[str, int]]:
    """Order: due misses, then never seen, then seen long ago; random within each group."""
    groups = {"due": [], "new": [], "old": []}
    for k in keys:
        s = status.get(k, "new")
        if s != "rest":
            groups[s].append(k)
    for g in groups.values():
        random.shuffle(g)
    return groups["due"] + groups["new"] + groups["old"]


def _move_row(con, gid: str, ply: int):
    return con.execute("SELECT * FROM moves WHERE game_id=? AND ply=?", (gid, ply)).fetchone()


def _game(con, gid: str) -> dict:
    g = con.execute("SELECT date, opponent, opp_elo, time_control, my_color FROM games WHERE id=?", (gid,)).fetchone()
    return dict(g) if g else {}


# ---------------------------------------------------------------------------------------- blunder check
def unsafe_keys(con) -> dict[tuple[str, int], dict]:
    """My moves that handed the opponent a tactic: (game, ply of my move) -> the opponent's puzzle."""
    out = {}
    for r in con.execute("""SELECT p.game_id, p.ply, p.line, p.motifs, p.found, m.fen_before FROM puzzles p
                            JOIN moves m ON m.game_id = p.game_id AND m.ply = p.ply - 1 AND m.is_mine = 1
                            WHERE p.source = 'opponent' AND p.dup = 0 AND p.line IS NOT NULL"""):
        if chess.Board(r["fen_before"]).legal_moves.count() < 2:
            continue                              # a forced move isn't a decision
        out[(r["game_id"], r["ply"] - 1)] = {"line": json.loads(r["line"]), "motifs": json.loads(r["motifs"] or "[]"),
                                             "found": r["found"]}
    return out


def _evals(con, *epds: str) -> list[dict | None]:
    out = []
    for e in epds:
        r = con.execute("SELECT cp, mate, best_uci, multipv FROM evals WHERE epd=?", (e,)).fetchone()
        out.append(None if not r else {"cp": r["cp"], "mate": r["mate"], "best": r["best_uci"],
                                       "lines": json.loads(r["multipv"] or "[]")})
    return out


def _safe_ok(con, row, ev_before, ev_after) -> bool:
    """A sound move of mine: costs little, gives the opponent nothing, and leaves something of mine attacked
    (otherwise "safe" is too easy to guess)."""
    me = chess.WHITE if row["fen_before"].split()[1] == "w" else chess.BLACK
    wb, wa = drills.win_for(ev_before, me), drills.win_for(ev_after, me)
    if wb is None or wa is None or wb - wa > SAFE_MAX_LOSS or not 15 <= wa <= 90:
        return False
    after = chess.Board(row["fen_before"])
    after.push(chess.Move.from_uci(row["uci"]))
    if after.is_game_over() or not ev_after["lines"]:
        return False
    if _max_gain(after, ev_after["lines"][0]["pv"], diff(after, after.turn)) >= 1:
        return False
    return any(after.attackers(not me, sq) for sq, p in after.piece_map().items()
               if p.color == me and p.piece_type != chess.KING)


def safety_position(con, skip: set[tuple[str, int]] = frozenset()) -> dict | None:
    """The next position; `skip`: those already shown this session (see the module docstring)."""
    unsafe = unsafe_keys(con)
    status = _status(con, "safety_attempts") | {k: "rest" for k in skip}
    want_unsafe = random.random() >= SAFE_SHARE
    if want_unsafe:
        for gid, ply in _pick(list(unsafe), status):
            return _safety_item(con, gid, ply)
    # a sound move: due ones first, then a random sample of my moves with cached evals
    due = [k for k, s in status.items() if s == "due" and k not in unsafe]
    random.shuffle(due)
    rows = [_move_row(con, g, p) for g, p in due]
    rows += con.execute("""SELECT m.* FROM moves m WHERE m.is_mine = 1 AND m.ply >= 12
                           AND EXISTS (SELECT 1 FROM evals e WHERE e.epd = m.epd_before)
                           AND EXISTS (SELECT 1 FROM evals e WHERE e.epd = m.epd_after)
                           ORDER BY random() LIMIT 300""").fetchall()
    for row in rows:
        k = (row["game_id"], row["ply"])
        if k in unsafe or (status.get(k) == "rest"):
            continue
        eb, ea = _evals(con, row["epd_before"], row["epd_after"])
        if eb and ea and _safe_ok(con, row, eb, ea):
            return _safety_item(con, *k)
    for gid, ply in _pick(list(unsafe), status):   # nothing sound found: fall back to a mistake
        return _safety_item(con, gid, ply)
    return safety_position(con) if skip else None   # everything has been shown: a repeat beats nothing


def _safety_item(con, gid: str, ply: int) -> dict:
    m = _move_row(con, gid, ply)
    prev = _move_row(con, gid, ply - 1)
    g = _game(con, gid)
    return {"game_id": gid, "ply": ply, "fen": m["fen_before"], "color": g.get("my_color", "white"),
            "move": {"uci": m["uci"], "san": m["san"], "label": _label(ply, m["san"])},
            "last_move": {"uci": prev["uci"], "label": _label(ply - 1, prev["san"])} if prev else None, "game": g}


def _line_san(board: chess.Board, line: list[str]) -> list[str]:
    b, out = board.copy(), []
    for u in line:
        mv = chess.Move.from_uci(u)
        if mv not in b.legal_moves:
            break
        out.append(b.san(mv))
        b.push(mv)
    return out


def safety_answer(con, gid: str, ply: int, said_unsafe: bool, reply_uci: str | None, seconds: float | None) -> dict:
    m = _move_row(con, gid, ply)
    if m is None or not m["is_mine"]:
        raise ValueError("no such move")
    tactic = unsafe_keys(con).get((gid, ply))
    unsafe = tactic is not None
    before = chess.Board(m["fen_before"])
    me = before.turn
    after = before.copy()
    after.push(chess.Move.from_uci(m["uci"]))
    eb, ea = drills._eval(con, before), drills._eval(con, after)
    w_before, w_after = drills.win_for(eb, me), drills.win_for(ea, me)

    reply = None
    reply_ok = None
    if said_unsafe and reply_uci:
        mv = chess.Move.from_uci(reply_uci)
        if mv not in after.legal_moves:
            raise ValueError("illegal reply")
        j = drills.judge_move(con, after, mv, best_win=drills.win_for(ea, after.turn))
        mine_after = None if j["win"] is None else round(100 - j["win"], 1)
        exact = unsafe and reply_uci == tactic["line"][0]
        # the reply punishes the move if it's the tactic, or about as strong (and it really hurts me)
        hurts = mine_after is not None and w_before is not None and w_before - mine_after >= 10
        reply_ok = bool(exact or (unsafe and j["ok"] and hurts))
        replied = after.copy()
        replied.push(mv)
        answer = (drills._eval(con, replied) or {}).get("best")     # my best answer to it
        reply = {"uci": reply_uci, "san": j["san"], "my_win_after": mine_after, "ok": reply_ok,
                 "answer": replied.san(chess.Move.from_uci(answer)) if answer else None}
    correct = said_unsafe == unsafe and (not unsafe or bool(reply_ok))
    con.execute("""INSERT INTO safety_attempts (game_id, ply, unsafe, said_unsafe, reply_uci, reply_ok, correct, seconds)
                   VALUES (?,?,?,?,?,?,?,?)""",
                (gid, ply, int(unsafe), int(said_unsafe), reply_uci, None if reply_ok is None else int(reply_ok),
                 int(correct), seconds))
    con.commit()

    out = {"unsafe": unsafe, "correct": correct, "said_unsafe": said_unsafe, "reply": reply,
           "win_before": None if w_before is None else round(w_before, 1),
           "win_after": None if w_after is None else round(w_after, 1)}
    best = eb["best"] if eb else None
    if best and best != m["uci"]:
        bm = chess.Move.from_uci(best)
        out["better"] = {"uci": best, "san": before.san(bm)}
    if unsafe:
        out["line"] = tactic["line"]
        out["line_san"] = _line_san(after, tactic["line"])
        from analysis.master_notes import _san_line
        out["line_text"] = _san_line(after, tactic["line"], len(tactic["line"]))
        out["motifs"] = [motifs.label(t) for t in tactic["motifs"] if t != "quietMove"]
        out["opponent_found"] = bool(tactic["found"])
        played = _move_row(con, gid, ply + 1)
        out["opponent_played"] = _label(ply + 1, played["san"]) if played else None
    elif ea and ea["lines"]:
        out["their_best"] = {"uci": ea["lines"][0]["uci"], "san": _line_san(after, ea["lines"][0]["pv"][:1])[0]}
    return out


# ---------------------------------------------------------------------------------------- scan
def hanging_pieces(b: chess.Board) -> list[chess.Square]:
    """drills.hanging without pawns: the scan is about loose pieces."""
    return [s for s in drills.hanging(b) if b.piece_type_at(s) != chess.PAWN]


def loose_pieces(b: chess.Board) -> list[chess.Square]:
    """Pieces (not pawns or kings) that nothing defends and nothing attacks yet: loose, not hanging."""
    return [s for s, p in b.piece_map().items() if p.piece_type not in (chess.PAWN, chess.KING)
            and not b.attackers(p.color, s) and not b.attackers(not p.color, s)]


def _enough_pieces(b: chess.Board) -> bool:
    kings, pawns = b.kings, b.pawns
    n = [chess.popcount(b.occupied_co[c] & ~kings & ~pawns) for c in chess.COLORS]
    return sum(n) >= SCAN_MIN_PIECES and min(n) > 0


def scan_position(con, skip: set[tuple[str, int]] = frozenset()) -> dict | None:
    """The next position; `skip`: those already shown this session (see the module docstring)."""
    status = _status(con, "scan_attempts") | {k: "rest" for k in skip}
    want_empty = random.random() < SCAN_EMPTY_SHARE
    due = [k for k, s in status.items() if s == "due"]
    random.shuffle(due)
    rows = [_move_row(con, g, p) for g, p in due[:3]]
    rows += con.execute("""SELECT * FROM moves WHERE ply BETWEEN 14 AND 90 ORDER BY random() LIMIT 300""").fetchall()
    fallback = None
    for i, row in enumerate(rows):
        if row is None:
            continue
        k = (row["game_id"], row["ply"])
        if status.get(k) == "rest" or any(g == k[0] and abs(p - k[1]) < SCAN_APART for g, p in skip):
            continue
        b = chess.Board(row["fen_before"])
        if b.is_check() or not _enough_pieces(b):
            continue
        prev = _move_row(con, row["game_id"], row["ply"] - 1)
        if prev is not None and chess.Board(prev["fen_before"]).is_capture(chess.Move.from_uci(prev["uci"])):
            continue                 # mid-exchange: the recapture is too obvious
        n, n_loose = len(hanging_pieces(b)), len(loose_pieces(b))
        fits = (n == 0 and n_loose >= 1) if want_empty else 1 <= n <= 3
        if i < len(due[:3]) or fits and n + n_loose <= SCAN_MAX_MARKS:
            return _scan_item(con, row)
        fallback = fallback or row
    if fallback:
        return _scan_item(con, fallback)
    return scan_position(con) if skip else None     # everything has been shown: a repeat beats nothing


def _scan_item(con, row) -> dict:
    g = _game(con, row["game_id"])
    prev = _move_row(con, row["game_id"], row["ply"] - 1)
    return {"game_id": row["game_id"], "ply": row["ply"], "fen": row["fen_before"], "color": g.get("my_color", "white"),
            "seconds": SCAN_SECONDS, "last_move": {"uci": prev["uci"], "label": _label(row["ply"] - 1, prev["san"])} if prev else None,
            "game": g}


def scan_answer(con, gid: str, ply: int, picked: dict[str, str], seconds: float | None) -> dict:
    """Grade the marks: `picked` maps squares to "loose" or "hanging". Every loose and hanging piece needs its own mark;
    found / wrong kind / missed / extra are by square, and `pieces` says what each one really was."""
    row = _move_row(con, gid, ply)
    if row is None:
        raise ValueError("no such position")
    if any(k not in ("loose", "hanging") for k in picked.values()):
        raise ValueError("a mark is loose or hanging")
    b = chess.Board(row["fen_before"])
    g = _game(con, gid)
    me = chess.WHITE if g.get("my_color", "white") == "white" else chess.BLACK
    hang, loose = hanging_pieces(b), loose_pieces(b)
    truth = {chess.square_name(s): "hanging" for s in hang} | {chess.square_name(s): "loose" for s in loose}
    found = sorted(s for s, k in picked.items() if truth.get(s) == k)
    wrong = sorted(s for s, k in picked.items() if s in truth and truth[s] != k)
    missed = sorted(set(truth) - set(picked))
    extra = sorted(set(picked) - set(truth))
    mine = lambda s: b.color_at(chess.parse_square(s)) == me
    missed_hang = [s for s in missed if truth[s] == "hanging"]
    missed_mine = sum(1 for s in missed_hang if mine(s))
    correct = not missed and not extra and not wrong
    con.execute("""INSERT INTO scan_attempts (game_id, ply, hanging, loose, picked, missed_mine, missed_theirs, missed_loose,
                                              wrong_kind, extra, correct, seconds)
                   VALUES (?,?,?,?,?,?,?,?,?,?,?,?)""",
                (gid, ply, json.dumps(sorted(chess.square_name(s) for s in hang)),
                 json.dumps(sorted(chess.square_name(s) for s in loose)), json.dumps(dict(sorted(picked.items()))),
                 missed_mine, len(missed_hang) - missed_mine, len(missed) - len(missed_hang), len(wrong), len(extra),
                 int(correct), seconds))
    con.commit()
    return {"correct": correct, "found": found, "wrong": wrong, "missed": missed, "extra": extra,
            "pieces": [{"square": s, "kind": k, "mine": mine(s), "name": NAME[b.piece_type_at(chess.parse_square(s))]}
                       for s, k in sorted(truth.items())],
            "details": [_why_hanging(b, s, me) for s in hang]}


def _why_hanging(b: chess.Board, sq: chess.Square, me: chess.Color) -> str:
    p = b.piece_at(sq)
    whose = "Your" if p.color == me else "Their"
    att = sorted(b.attackers(not p.color, sq), key=lambda s: drills.VALUE[b.piece_type_at(s)])
    by = f"{NAME[b.piece_type_at(att[0])]} on {chess.square_name(att[0])}"
    if not b.attackers(p.color, sq):
        return f"{whose} {NAME[p.piece_type]} on {chess.square_name(sq)}: attacked by the {by}, and undefended."
    return f"{whose} {NAME[p.piece_type]} on {chess.square_name(sq)}: attacked by the cheaper {by}."


# ---------------------------------------------------------------------------------------- stats and the day
def summary(con) -> dict:
    """Accuracy over the last 50 answers of each drill, split the way the misses happen."""
    s = con.execute("""SELECT COUNT(*) n, SUM(correct) ok, SUM(unsafe AND said_unsafe = 0) missed_blunders,
                              SUM(unsafe = 0 AND said_unsafe) false_alarms, SUM(unsafe AND said_unsafe AND NOT reply_ok) wrong_reply,
                              SUM(unsafe) n_unsafe, SUM(unsafe = 0) n_safe
                       FROM (SELECT * FROM safety_attempts ORDER BY id DESC LIMIT 50)""").fetchone()
    c = con.execute("""SELECT COUNT(*) n, SUM(correct) ok, SUM(missed_mine) missed_mine, SUM(missed_theirs) missed_theirs,
                              SUM(missed_loose) missed_loose, SUM(wrong_kind) wrong_kind,
                              SUM(extra) extra, SUM(json_array_length(hanging)) hanging,
                              SUM(json_array_length(COALESCE(loose, '[]'))) loose
                       FROM (SELECT * FROM scan_attempts ORDER BY id DESC LIMIT 50)""").fetchone()
    return {"safety": {k: s[k] or 0 for k in s.keys()}, "scan": {k: c[k] or 0 for k in c.keys()},
            "today": today_counts(con), "pool": len(unsafe_keys(con))}


def today_counts(con) -> dict:
    q = "SELECT COUNT(*) FROM {} WHERE date(ts, 'localtime') = date('now', 'localtime')"
    return {"safety": con.execute(q.format("safety_attempts")).fetchone()[0],
            "scan": con.execute(q.format("scan_attempts")).fetchone()[0]}
