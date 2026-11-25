"""Endgame variety: random positions per concept, checked against the tablebase.

Two uses:
  quiz     "Can it be done?" questions (can the king catch the pawn? win or draw?), with the answer from the
           tablebase, an explanation and a board overlay (the pawn's square, key squares)
  variant  a fresh position for a study ("new position like this"), with the goal decided by the tablebase

Every generated position is stored (endgame_generated), so it can be played out with the coach like any study
(id "gen-…"). When the side to move isn't the side with the task, the opponent's best tablebase move is
played first, so I always start with my move.
"""
from __future__ import annotations

import hashlib
import json
import random

import chess

from analysis import tablebase as tb

FAMILIES = {
    "square": {"title": "The square of the pawn", "question": "Can the king catch the pawn?",
               "options": ["Yes", "No"], "study": "kp-square"},
    "kp": {"title": "King and pawn vs king", "question": "Win or draw?", "options": ["Win", "Draw"],
           "study": "kp-key"},
    "rookpawn": {"title": "Rook pawn", "question": "Win or draw?", "options": ["Win", "Draw"], "study": "kp-rookpawn"},
    "qp": {"title": "Queen vs pawn on the 7th", "question": "Win or draw?", "options": ["Win", "Draw"], "study": "q-vs-dpawn"},
    "mate_kq": {"title": "Mate with king and queen", "study": "mate-kq"},
    "mate_kr": {"title": "Mate with king and rook", "study": "mate-kr"},
    "lucena": {"title": "Lucena on another file", "study": "rook-lucena"},
    "philidor": {"title": "Philidor on another file", "study": "rook-philidor"},
    # teaching mini-games (played with the coach like any generated study)
    "race": {"title": "Pawn race"},
    "qpawns": {"title": "Queen against pawns"},
}
QUIZ_FAMILIES = ["square", "kp", "rookpawn", "qp"]
STUDY_TO_FAMILY = {v["study"]: k for k, v in FAMILIES.items() if v.get("study")}
OUTCOME_FAMILIES = ["race"]          # the goal follows from the tablebase, for whichever side has the task
STUDY_TO_FAMILY.update({"kp-sixth": "kp", "kp-opposition": "kp"})


def _sq(f: int, r: int) -> chess.Square:
    return chess.square(f, r)


def _cheb(a: chess.Square, b: chess.Square) -> int:
    return chess.square_distance(a, b)


def _legal(b: chess.Board) -> bool:
    return b.is_valid() and not b.is_game_over()


def _rand_sq(rng: random.Random, files=range(8), ranks=range(8)) -> chess.Square:
    return _sq(rng.choice(list(files)), rng.choice(list(ranks)))


# ---------------------------------------------------------------------------------------- generators
def _kpk(rng: random.Random, files, near: bool) -> chess.Board | None:
    """White king + pawn vs black king (mirrored to Black half the time later)."""
    f = rng.choice(list(files))
    r = rng.choice([1, 2, 3, 4, 5])
    pawn = _sq(f, r)
    if near:
        wk = _sq(min(7, max(0, f + rng.choice([-1, 0, 1]))), min(7, max(0, r + rng.choice([-1, 0, 1, 2]))))
        bk = _sq(min(7, max(0, f + rng.choice([-2, -1, 0, 1, 2]))), min(7, r + rng.choice([1, 2, 3, 4])))  # in front
    else:   # square-rule positions: attacker king out of play, defender king somewhere on the other wing
        wk = _sq(7 - f if abs(7 - 2 * f) > 3 else rng.choice([0, 7]), rng.choice([0, 1]))
        bk = _rand_sq(rng, files=range(max(0, f - 6), min(8, f + 7)), ranks=range(max(r, 2), 8))
    if len({pawn, wk, bk}) < 3:
        return None
    b = chess.Board(None)
    b.set_piece_at(pawn, chess.Piece(chess.PAWN, chess.WHITE))
    b.set_piece_at(wk, chess.Piece(chess.KING, chess.WHITE))
    b.set_piece_at(bk, chess.Piece(chess.KING, chess.BLACK))
    b.turn = rng.choice([chess.WHITE, chess.BLACK])
    return b if _legal(b) and _cheb(wk, bk) > 1 else None


def _mirror_colors(b: chess.Board, rng: random.Random) -> chess.Board:
    return b.mirror() if rng.random() < 0.5 else b


def gen_board(family: str, rng: random.Random) -> chess.Board | None:
    if family == "square":
        b = _kpk(rng, range(1, 7), near=False)
        if b is None:
            return None
        pawn = next(iter(b.pieces(chess.PAWN, chess.WHITE)))
        wk, bk = b.king(chess.WHITE), b.king(chess.BLACK)
        if _cheb(wk, pawn) < 4:          # the attacker's king must not be helping
            return None
        if _cheb(bk, pawn) < 3:          # and the defender isn't simply standing in front of it
            return None
        return _mirror_colors(b, rng)
    if family == "kp":
        b = _kpk(rng, range(1, 7), near=True)
        return _mirror_colors(b, rng) if b else None
    if family == "rookpawn":
        b = _kpk(rng, [0, 7], near=True)
        if b is None:
            return None
        if rng.random() < 0.5:           # half the time the defending king starts further from the corner
            pawn = next(iter(b.pieces(chess.PAWN, chess.WHITE)))
            f = chess.square_file(pawn)
            far = _sq(min(7, max(0, f + (rng.choice([3, 4, 5]) if f == 0 else -rng.choice([3, 4, 5])))),
                      rng.choice(range(chess.square_rank(pawn), 8)))
            if far not in (pawn, b.king(chess.WHITE)) and _cheb(far, b.king(chess.WHITE)) > 1:
                b.remove_piece_at(b.king(chess.BLACK))
                b.set_piece_at(far, chess.Piece(chess.KING, chess.BLACK))
        return _mirror_colors(b, rng) if _legal(b) else None
    if family == "qp":
        f = rng.choice(range(8))
        b = chess.Board(None)
        pawn, bk = _sq(f, 1), _sq(min(7, max(0, f + rng.choice([-1, 1]))), rng.choice([0, 1, 2]))
        q = _rand_sq(rng, ranks=range(4, 8))
        wk = _rand_sq(rng, ranks=range(4, 8))
        if len({pawn, bk, q, wk}) < 4:
            return None
        b.set_piece_at(pawn, chess.Piece(chess.PAWN, chess.BLACK))
        b.set_piece_at(bk, chess.Piece(chess.KING, chess.BLACK))
        b.set_piece_at(q, chess.Piece(chess.QUEEN, chess.WHITE))
        b.set_piece_at(wk, chess.Piece(chess.KING, chess.WHITE))
        b.turn = chess.WHITE
        return b if _legal(b) and _cheb(wk, bk) > 1 else None
    if family in ("mate_kq", "mate_kr"):
        b = chess.Board(None)
        sqs = rng.sample(range(64), 3)
        b.set_piece_at(sqs[0], chess.Piece(chess.KING, chess.WHITE))
        b.set_piece_at(sqs[1], chess.Piece(chess.QUEEN if family == "mate_kq" else chess.ROOK, chess.WHITE))
        b.set_piece_at(sqs[2], chess.Piece(chess.KING, chess.BLACK))
        b.turn = chess.WHITE
        if not _legal(b) or _cheb(sqs[0], sqs[2]) < 2 or b.is_check():
            return None
        # not an immediate giveaway: the rook/queen isn't en prise to the king
        if b.is_attacked_by(chess.BLACK, sqs[1]) and not b.is_attacked_by(chess.WHITE, sqs[1]):
            return None
        return _mirror_colors(b, rng)
    if family == "lucena":       # Lucena shifted along the board: pawn on b–g file, 7th rank
        f = rng.choice([1, 2, 3, 4])                    # mirror covers e–g
        side = 1 if f <= 3 else -1
        b = chess.Board(None)
        b.set_piece_at(_sq(f, 6), chess.Piece(chess.PAWN, chess.WHITE))
        b.set_piece_at(_sq(f, 7), chess.Piece(chess.KING, chess.WHITE))
        b.set_piece_at(_sq(f + 2 * side, 7), chess.Piece(chess.KING, chess.BLACK))
        b.set_piece_at(_sq(f - side, 1), chess.Piece(chess.ROOK, chess.BLACK))
        b.set_piece_at(_sq(f + side, 0), chess.Piece(chess.ROOK, chess.WHITE))
        b.turn = chess.WHITE
        if not _legal(b):
            return None
        return b.transform(chess.flip_horizontal) if rng.random() < 0.5 else b
    if family == "philidor":     # defender's rook on the 6th, attacker's king and pawn on the 5th
        f = rng.choice([2, 3, 4, 5])
        b = chess.Board(None)
        b.set_piece_at(_sq(f, 7), chess.Piece(chess.KING, chess.BLACK))
        b.set_piece_at(_sq(f, 4), chess.Piece(chess.PAWN, chess.WHITE))
        b.set_piece_at(_sq(f - 1 if f > 3 else f + 1, 4), chess.Piece(chess.KING, chess.WHITE))
        b.set_piece_at(_sq(rng.choice([0, 7]), 6), chess.Piece(chess.ROOK, chess.WHITE))
        b.set_piece_at(_sq(1 if f > 3 else 6, 5), chess.Piece(chess.ROOK, chess.BLACK))
        b.turn = chess.BLACK
        return b if _legal(b) else None
    if family == "race":         # pawns on opposite wings, each king near its own pawns: who queens first?
        b = chess.Board(None)
        for f in rng.sample(range(0, 3), rng.choice([1, 2])):
            b.set_piece_at(_sq(f, rng.choice([1, 2, 3])), chess.Piece(chess.PAWN, chess.WHITE))
        for f in rng.sample(range(5, 8), rng.choice([1, 2])):
            b.set_piece_at(_sq(f, rng.choice([4, 5, 6])), chess.Piece(chess.PAWN, chess.BLACK))
        wk, bk = _rand_sq(rng, files=range(0, 4), ranks=range(0, 3)), _rand_sq(rng, files=range(4, 8), ranks=range(5, 8))
        if b.piece_at(wk) or b.piece_at(bk):
            return None
        b.set_piece_at(wk, chess.Piece(chess.KING, chess.WHITE))
        b.set_piece_at(bk, chess.Piece(chess.KING, chess.BLACK))
        b.turn = rng.choice([chess.WHITE, chess.BLACK])
        if not _legal(b):
            return None
        if rng.random() < 0.5:
            b = b.transform(chess.flip_horizontal)
        return _mirror_colors(b, rng)
    if family == "qpawns":       # queen and king against two or three advanced pawns
        b = chess.Board(None)
        n = rng.choice([2, 3])
        if rng.random() < 0.6:
            f0 = rng.choice(range(0, 9 - n))
            files = list(range(f0, f0 + n))
        else:
            files = sorted(rng.sample(range(8), n))
        for f in files:
            b.set_piece_at(_sq(f, rng.choice([1, 2, 3])), chess.Piece(chess.PAWN, chess.BLACK))
        bk = _sq(min(7, max(0, files[0] + rng.choice([-1, 0, 1, 2]))), rng.choice([0, 1, 2, 3, 4]))
        q, wk = _rand_sq(rng, ranks=range(4, 8)), _rand_sq(rng, ranks=range(5, 8))
        if len({bk, q, wk}) < 3 or any(b.piece_at(s) for s in (bk, q, wk)):
            return None
        b.set_piece_at(bk, chess.Piece(chess.KING, chess.BLACK))
        b.set_piece_at(q, chess.Piece(chess.QUEEN, chess.WHITE))
        b.set_piece_at(wk, chess.Piece(chess.KING, chess.WHITE))
        b.turn = chess.WHITE
        if not _legal(b) or b.is_check() or _cheb(wk, bk) < 2:
            return None
        if b.is_attacked_by(chess.BLACK, q) and not b.is_attacked_by(chess.WHITE, q):
            return None
        return _mirror_colors(b, rng)
    return None


# ---------------------------------------------------------------------------------------- overlays & words
def pawn_square(b: chess.Board) -> tuple[list[str], dict]:
    """Squares of 'the square of the pawn' for the side with the lone pawn."""
    color = chess.WHITE if b.pieces(chess.PAWN, chess.WHITE) else chess.BLACK
    pawn = next(iter(b.pieces(chess.PAWN, color)))
    f, r = chess.square_file(pawn), chess.square_rank(pawn)
    promo = 7 if color == chess.WHITE else 0
    start = r + (1 if color == chess.WHITE else -1) if r == (1 if color == chess.WHITE else 6) else r  # double step
    n = abs(promo - start)
    ranks = range(min(start, promo), max(start, promo) + 1)
    files = range(max(0, f - n), min(7, f + n) + 1)
    # the square extends to one side (toward the defender's king)
    dk = b.king(not color)
    if chess.square_file(dk) < f:
        files = range(max(0, f - n), f + 1)
    else:
        files = range(f, min(7, f + n) + 1)
    squares = [chess.square_name(_sq(ff, rr)) for ff in files for rr in ranks]
    moves_to_queen = n
    king_dist = _cheb(dk, _sq(f, promo))
    return squares, {"pawn": chess.square_name(pawn), "n": moves_to_queen, "king_dist": king_dist, "color": color}


def key_squares(b: chess.Board) -> list[str]:
    color = chess.WHITE if b.pieces(chess.PAWN, chess.WHITE) else chess.BLACK
    pawn = next(iter(b.pieces(chess.PAWN, color)))
    f, r = chess.square_file(pawn), chess.square_rank(pawn)
    rel = r if color == chess.WHITE else 7 - r
    ahead = [2] if rel <= 3 else [1, 2]
    out = []
    for d in ahead:
        rr = r + d if color == chess.WHITE else r - d
        if not 0 <= rr <= 7:
            continue
        for ff in (f - 1, f, f + 1):
            if 0 <= ff <= 7:
                out.append(chess.square_name(_sq(ff, rr)))
    return out


def _side(c: chess.Color) -> str:
    return "White" if c == chess.WHITE else "Black"


def describe(family: str, b: chess.Board, result_for_mover: str) -> dict:
    """Question text, the correct option, explanation and overlay for a quiz position."""
    mover = b.turn
    if family == "square":
        squares, info = pawn_square(b)
        pc = info["color"]
        defender = not pc
        res_def = result_for_mover if mover == defender else {"win": "loss", "loss": "win", "draw": "draw"}[result_for_mover]
        catches = res_def == "draw"
        naive = info["king_dist"] <= info["n"] if mover == defender else info["king_dist"] <= info["n"] - 1
        text = (f"The pawn on {info['pawn']} needs {info['n']} move{'s' if info['n'] != 1 else ''} to queen. "
                f"Its square is shaded. {_side(mover)} is to move, so the {_side(defender).lower()} king "
                f"{'can' if naive else 'cannot'} step into the square in time.")
        if naive != catches:
            text += (" But the square rule isn't the whole story here: the other king gets in the way or helps, "
                     f"and the tablebase says the pawn {'is caught' if catches else 'promotes'}.")
        return {"question": f"{_side(mover)} to move. Can the {_side(defender).lower()} king catch the pawn?",
                "answer": "Yes" if catches else "No", "explanation": text, "zone": squares,
                "task_color": defender if catches else pc, "task_goal": "draw" if catches else "win"}
    if family in ("kp", "rookpawn"):
        pc = chess.WHITE if b.pieces(chess.PAWN, chess.WHITE) else chess.BLACK
        res_att = result_for_mover if mover == pc else {"win": "loss", "loss": "win", "draw": "draw"}[result_for_mover]
        win = res_att == "win"
        keys = key_squares(b) if family == "kp" else []
        on_key = chess.square_name(b.king(pc)) in keys
        if family == "kp":
            text = (f"The key squares for this pawn are shaded: if the {_side(pc).lower()} king reaches one, it wins. "
                    f"Right now it {'stands on' if on_key else 'is not on'} a key square. ")
            text += ("The attacker can force its way in." if win else
                     "The defending king keeps the opposition in front of the pawn, so it's a draw.")
        else:
            text = ("With a rook's pawn the defender draws if the king reaches the corner in front of the pawn "
                    "(or shuts the attacking king in). " + ("Here the attacker gets there first: it wins." if win else
                                                         "Here the defender makes it: draw."))
        return {"question": f"{_side(mover)} to move. Is this a win for {_side(pc)}, or a draw?",
                "answer": "Win" if win else "Draw", "explanation": text, "zone": keys,
                "task_color": pc if win else (not pc), "task_goal": "win" if win else "draw"}
    if family == "qp":
        res_w = result_for_mover   # White to move
        win = res_w == "win"
        pawn = next(iter(b.pieces(chess.PAWN, chess.BLACK)))
        fname = chess.FILE_NAMES[chess.square_file(pawn)]
        art = "an" if fname in "aefh" else "a"
        text = (f"Queen against {art} {fname}-pawn on the 7th. Against b-, d-, e- and g-pawns the queen wins: check until the "
                "king has to stand in front of its own pawn, then use that tempo to bring your king closer. Against a "
                "rook's pawn or a bishop's pawn the defending king can hide in the corner, where taking the pawn (or "
                "blocking it) would be stalemate, so the queen only wins if her king is already close enough to help. ")
        text += "Here White wins." if win else "Here it's a draw."
        return {"question": "White to move. Win or draw?", "answer": "Win" if win else "Draw", "explanation": text,
                "zone": [chess.square_name(pawn)], "task_color": chess.WHITE if win else chess.BLACK,
                "task_goal": "win" if win else "draw"}
    raise ValueError(family)


# ---------------------------------------------------------------------------------------- storage & study
def _store(con, family: str, kind: str, fen: str, goal: str, meta: dict) -> str:
    gid = "gen-" + hashlib.sha1(f"{family}|{kind}|{fen}|{goal}".encode()).hexdigest()[:12]
    con.execute("""INSERT OR IGNORE INTO endgame_generated (id, family, kind, fen, goal, meta) VALUES (?,?,?,?,?,?)""",
                (gid, family, kind, fen, goal, json.dumps(meta)))
    con.commit()
    return gid


def _probe_outcome(con, b: chess.Board) -> str | None:
    e = tb.probe(con, b)
    if not e:
        return None
    return tb.outcome_for(e, b, b.turn)


def _start_for(con, b: chess.Board, task_color: chess.Color) -> chess.Board | None:
    """Position where it's my move: if the opponent is to move, play their best tablebase move first."""
    if b.turn == task_color:
        return b
    e = tb.probe(con, b)
    if not e or not e.get("moves"):
        return None
    best = e["moves"][0]          # Lichess orders moves best-first for the side to move
    nb = b.copy()
    nb.push(chess.Move.from_uci(best["uci"]))
    return nb if not nb.is_game_over() else None


def quiz(con, family: str, seed: int | None = None) -> dict | None:
    """A quiz position with a balanced mix of answers."""
    rng = random.Random(seed)
    want = rng.choice(FAMILIES[family]["options"])
    fallback = None
    for _ in range(14):
        b = gen_board(family, rng)
        if b is None:
            continue
        out = _probe_outcome(con, b)
        if out is None:
            continue
        d = describe(family, b, out)
        play = _start_for(con, b, d["task_color"])
        if play is None:
            continue
        cand = (b, d, play)
        if d["answer"] == want:
            fallback = cand
            break
        fallback = fallback or cand
    if not fallback:
        return None
    b, d, play = fallback
    study_id = _store(con, family, "play", play.fen(), d["task_goal"],
                      {"from_quiz": True, "task_side": "white" if d["task_color"] == chess.WHITE else "black"})
    qid = _store(con, family, "quiz", b.fen(), d["answer"].lower(),
                 {"question": d["question"], "answer": d["answer"], "explanation": d["explanation"], "zone": d["zone"],
                  "play_id": study_id, "task_goal": d["task_goal"]})
    return {"id": qid, "family": family, "fen": b.fen(), "question": d["question"],
            "options": FAMILIES[family]["options"], "title": FAMILIES[family]["title"]}


def variant(con, family: str, seed: int | None = None) -> str | None:
    """A new study position of the same kind; the goal follows from the tablebase."""
    rng = random.Random(seed)
    for _ in range(40):
        b = gen_board(family, rng)
        if b is None:
            continue
        if family in ("mate_kq", "mate_kr"):
            return _store(con, family, "play", b.fen(), "mate", {})
        out = _probe_outcome(con, b)
        if out is None:
            continue
        if family == "qpawns":        # the queen's side has the task, and it must be a win
            q_side = chess.WHITE if b.pieces(chess.QUEEN, chess.WHITE) else chess.BLACK
            if (out == "win") == (b.turn == q_side) and out != "draw":
                return _store(con, family, "play", b.fen(), "win", {})
            continue
        if family in OUTCOME_FAMILIES:
            task = b.turn if out in ("win", "draw") else (not b.turn)
            play = _start_for(con, b, task)
            if play is not None and not play.is_game_over():
                return _store(con, family, "play", play.fen(), "draw" if out == "draw" else "win", {})
            continue
        if family in QUIZ_FAMILIES:
            d = describe(family, b, out)
            play = _start_for(con, b, d["task_color"])
            if play is not None:
                return _store(con, family, "play", play.fen(), d["task_goal"], {})
        else:     # rook endings: keep the classic task (Lucena: win, Philidor: hold)
            goal = "win" if family == "lucena" else "draw"
            if (goal == "win" and out == "win") or (goal == "draw" and out == "draw"):
                return _store(con, family, "play", b.fen(), goal, {})
    return None


# ---------------------------------------------------------------------------------------- drill topics
# The endgame path, in the plan's order. "judge": first say what the result is, then play it out.
TOPICS = [
    {"id": "square", "family": "square", "title": "The square of the pawn", "judge": True,
     "about": "Can the king catch the pawn? Count the square, then prove it."},
    {"id": "kp", "family": "kp", "title": "King and pawn vs king", "judge": True,
     "about": "Key squares and the opposition: win it as the attacker, hold it as the defender."},
    {"id": "rookpawn", "family": "rookpawn", "title": "The rook's pawn", "judge": True,
     "about": "The corner draw: when a rook's pawn wins and when the defender gets there first."},
    {"id": "race", "family": "race", "title": "Pawn races", "judge": True,
     "about": "Both sides queen: count the moves, watch for checks and skewers."},
    {"id": "qp", "family": "qp", "title": "Queen vs pawn on the 7th", "judge": True,
     "about": "Which pawns the queen beats alone, and when the stalemate trick saves the defender."},
    {"id": "mate_kq", "family": "mate_kq", "title": "Mate with king and queen", "judge": False,
     "about": "Box the king in, bring your own king, mate. No stalemates."},
    {"id": "mate_kr", "family": "mate_kr", "title": "Mate with king and rook", "judge": False,
     "about": "Cut the king off and walk it to the edge with your king's help."},
    {"id": "qpawns", "family": "qpawns", "title": "Queen against pawns", "judge": False,
     "about": "Stop the pawns with checks and pins, then win them."},
    {"id": "lucena", "family": "lucena", "title": "The Lucena position", "judge": False,
     "about": "Build the bridge and promote."},
    {"id": "philidor", "family": "philidor", "title": "The Philidor defence", "judge": False,
     "about": "Rook on the third rank, then check from behind: hold the draw."},
]
TOPIC = {t["id"]: t for t in TOPICS}
RACE_OPTIONS = ["White wins", "Draw", "Black wins"]


def outcome_quiz(con, family: str, seed: int | None = None) -> dict | None:
    """A "who wins?" question for families without a special rule (pawn races): then play the side with a task."""
    rng = random.Random(seed)
    want = rng.choice(RACE_OPTIONS)
    fallback = None
    for _ in range(24):
        b = gen_board(family, rng)
        if b is None:
            continue
        out = _probe_outcome(con, b)
        if out is None:
            continue
        mover = b.turn
        winner = None if out == "draw" else (mover if out == "win" else (not mover))
        answer = "Draw" if winner is None else f"{_side(winner)} wins"
        task = mover if winner is None else winner
        play = _start_for(con, b, task)
        if play is None or play.is_game_over():
            continue
        cand = (b, answer, task, winner)
        if answer == want:
            fallback = cand
            break
        fallback = fallback or cand
    if not fallback:
        return None
    b, answer, task, winner = fallback
    play = _start_for(con, b, task)
    goal = "draw" if winner is None else "win"
    explanation = ("Count the moves each pawn needs to queen, remembering who moves first. Then look past the "
                   "promotion: a queen that arrives with check, or that skewers the other king to its new queen, "
                   "decides the race. ") + (f"Here {answer.lower()}." if winner is not None else "Here neither side can force a win.")
    study_id = _store(con, family, "play", play.fen(), goal,
                      {"from_quiz": True, "task_side": "white" if task == chess.WHITE else "black"})
    qid = _store(con, family, "quiz", b.fen(), answer.lower(),
                 {"question": f"{_side(b.turn)} to move. With best play, what's the result?", "answer": answer,
                  "explanation": explanation, "zone": [], "play_id": study_id, "task_goal": goal})
    return {"id": qid, "family": family, "fen": b.fen(), "question": f"{_side(b.turn)} to move. With best play, what's the result?",
            "options": RACE_OPTIONS, "title": FAMILIES[family]["title"]}


def drill_item(con, topic: str, seed: int | None = None) -> dict | None:
    """The next position for a topic: a question to judge (then play it out), or a position to play."""
    t = TOPIC[topic]
    if t["judge"]:
        q = quiz(con, t["family"], seed) if t["family"] in QUIZ_FAMILIES else outcome_quiz(con, t["family"], seed)
        return {"topic": topic, "kind": "judge", **q} if q else None
    sid = variant(con, t["family"], seed)
    return {"topic": topic, "kind": "play", "study_id": sid} if sid else None
