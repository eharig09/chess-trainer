"""Teaching toolkit (section 6 of my plan): lesson templates, a library of positions from my own games for
lessons, the plan's mini-games, and a deliberately weak engine to play them against.

Lessons follow the plan's two shapes:
  ten   the weekly ten-minute lesson: example, guided question, student explanation, exercise, playful
        application, one-sentence recap
  full  the 45-minute lesson: warm-up puzzle 5, one concept 10, guided exercises 10, game or simplified
        position 15, recap 5
"Build it for me" fills a lesson for a concept from my library (puzzles from my games tagged with the right
motif, journal positions, endgame studies), so preparing a lesson starts from a draft instead of a blank page.
"""
from __future__ import annotations

import json
import random
import threading
from datetime import date

import chess
import chess.engine

from analysis.common import STOCKFISH
from analysis.drills import checks as legal_checks
from analysis.endgame_books import STUDIES

COACHING_QUESTIONS = [
    "What changed after that move?",
    "Which pieces attack this square?",
    "What might your opponent play next?",
    "Can you find two possibilities?",
    "Which piece is doing the least work?",
    "What would make this move safer?",
]

FORMATS = {
    "ten": {"title": "Ten-minute lesson", "minutes": 10, "sections": [
        {"key": "example", "title": "Concrete example", "minutes": 2, "purpose": "Show the idea in one clear position."},
        {"key": "question", "title": "Guided question", "minutes": 1, "purpose": "Ask what they see before you tell them."},
        {"key": "explain", "title": "Student explanation", "minutes": 2, "purpose": "The student explains the idea in their own words."},
        {"key": "exercise", "title": "Short exercise", "minutes": 2, "purpose": "One or two positions to solve."},
        {"key": "play", "title": "Playful application", "minutes": 2, "purpose": "A mini-game that uses the idea."},
        {"key": "recap", "title": "One-sentence recap", "minutes": 1, "purpose": "The student says the idea in one sentence."},
    ]},
    "full": {"title": "45-minute lesson", "minutes": 45, "sections": [
        {"key": "warmup", "title": "Warm-up puzzle", "minutes": 5, "purpose": "Activate attention and confidence."},
        {"key": "concept", "title": "Introduce one concept", "minutes": 10, "purpose": "Use a concrete example."},
        {"key": "guided", "title": "Guided exercises", "minutes": 10, "purpose": "Ask questions and require explanation."},
        {"key": "apply", "title": "Game or simplified position", "minutes": 15, "purpose": "Apply the same concept."},
        {"key": "recap", "title": "Recap", "minutes": 5, "purpose": "Name one success and one takeaway."},
    ]},
}

# Beginner concepts, what to pull from my library for each, and the mini-game that practises it.
CONCEPTS = {
    "undefended": {"title": "Undefended pieces", "motifs": ["hangingPiece"], "game": "undefended",
                   "idea": "Before every move, look for pieces with no defender: yours and theirs.",
                   "questions": [1, 2, 5]},
    "checks": {"title": "Checks, captures and threats", "motifs": ["mate", "doubleCheck", "discoveredAttack"], "game": "checks",
               "idea": "Look at every check, capture and threat for both sides before choosing a move.",
               "questions": [0, 2, 3]},
    "fork": {"title": "Forks", "motifs": ["fork"], "game": "undefended",
             "idea": "One piece attacking two things at once: the opponent can only save one.", "questions": [1, 3, 2]},
    "pin": {"title": "Pins", "motifs": ["pin"], "game": "checks",
            "idea": "A piece that can't move without exposing something more valuable behind it.", "questions": [1, 4, 0]},
    "skewer": {"title": "Skewers", "motifs": ["skewer"], "game": "checks",
               "idea": "Attack a valuable piece so that, when it moves, the piece behind it falls.", "questions": [1, 3, 0]},
    "backrank": {"title": "Back-rank mate", "motifs": ["backRankMate"], "game": "checks",
                 "idea": "A king stuck behind its own pawns can be mated on the back rank: give it an escape square.",
                 "questions": [0, 2, 5]},
    "opposition": {"title": "Opposition and key squares", "studies": ["kp-opposition", "kp-key", "kp-sixth"], "game": "opposition",
                   "idea": "In king and pawn endings the king in front of the pawn decides; take the opposition.",
                   "questions": [0, 3, 2]},
    "square": {"title": "The square of the pawn", "studies": ["kp-square"], "game": "race",
               "idea": "Draw the square from the pawn to its queening rank: if the king can step in, it catches the pawn.",
               "questions": [0, 3, 2]},
    "development": {"title": "Opening principles", "game": "opening",
                    "idea": "Control the centre, develop knights and bishops, castle, then connect the rooks.",
                    "questions": [4, 2, 5]},
    "mate_kq": {"title": "Mate with king and queen", "studies": ["mate-kq"], "game": "qpawns",
                "idea": "Box the king in with the queen a knight's move away, then bring your king; watch for stalemate.",
                "questions": [0, 4, 5]},
}

MINIGAMES = {
    "race": {"title": "Pawn race", "how": "endgame", "family": "race",
             "text": "Pawns on opposite wings: count who queens first, then play it out against the coach."},
    "opposition": {"title": "Opposition game", "how": "endgame", "family": "kp",
                   "text": "King and pawn against king: win it or hold it by taking the opposition."},
    "checks": {"title": "Find every check", "how": "checks",
               "text": "A position from your games: play every legal check, one after another. Did you miss any?"},
    "undefended": {"title": "Capture the undefended pieces", "how": "undefended",
                   "text": "Click every piece that nothing defends, for both sides, then see which of them can simply be taken."},
    "qpawns": {"title": "Queen against pawns", "how": "endgame", "family": "qpawns",
               "text": "A queen against two or three advanced pawns: stop them all and win."},
    "opening": {"title": "Play from a finished opening", "how": "play",
                "text": "Start after the opening moves of a real line and play it out, against the engine or a student."},
    "noqueens": {"title": "Play without queens", "how": "play",
                 "text": "The normal start without queens: fewer early attacks, more development and planning."},
}

LEVELS = {1: (0, 0.05), 2: (3, 0.1), 3: (6, 0.15), 4: (10, 0.3), 5: (20, 0.6)}   # Stockfish skill level, seconds


# ---------------------------------------------------------------------------------------- library
def _numbered(fen: str, ucis: list[str]) -> tuple[str, list[str]]:
    b = chess.Board(fen)
    out, sans = [], []
    for i, u in enumerate(ucis):
        mv = chess.Move.from_uci(u)
        if mv not in b.legal_moves:
            break
        san = b.san(mv)
        n = b.fullmove_number
        out.append(f"{n}.{san}" if b.turn == chess.WHITE else (f"{n}...{san}" if i == 0 else san))
        sans.append(san)
        b.push(mv)
    return " ".join(out), sans


def _side(color: str) -> str:
    return "White" if color == "white" else "Black"


def library(con, kind: str, concept: str | None = None, limit: int = 30, seed: int | None = None) -> list[dict]:
    """Positions for lessons. Each item is ready to drop into a lesson: fen, side, question, answer, source."""
    rng = random.Random(seed)
    items: list[dict] = []
    if kind == "puzzle":
        motifs = CONCEPTS.get(concept or "", {}).get("motifs") or []
        rows = con.execute(
            """SELECT p.*, g.opponent, g.date FROM puzzles p JOIN games g ON g.id = p.game_id
               WHERE p.source IN ('mine','opponent') AND p.dup = 0 ORDER BY p.gain ASC, p.id""").fetchall()
        if motifs:
            rows = [r for r in rows if set(json.loads(r["motifs"] or "[]")) & set(motifs)]
        rows = list(rows)
        rng.shuffle(rows)
        for r in rows[:limit]:
            line = json.loads(r["line"])
            text, _ = _numbered(r["fen"], line)
            items.append({"type": "position", "fen": r["fen"], "orientation": r["solver"],
                          "prompt": f"{_side(r['solver'])} to move. What's the best move, and why?",
                          "answer": text, "line": line, "motifs": json.loads(r["motifs"] or "[]"),
                          "source": f"Your game vs {r['opponent']}, {r['date']}"})
    elif kind == "journal":
        for r in con.execute("""SELECT j.*, g.opponent, g.date FROM journal j JOIN games g ON g.id = j.game_id
                                ORDER BY j.created_at DESC LIMIT ?""", (limit,)):
            items.append({"type": "position", "fen": r["fen"], "orientation": r["color"],
                          "prompt": f"{_side(r['color'])} to move. What would you play here?",
                          "answer": f"In the game: {r['played_san']}. Better: {r['best_san']}." + (f" {r['lesson']}" if r["lesson"] else ""),
                          "line": [r["best_uci"]] if r["best_uci"] else [],
                          "source": f"Error journal ({r['category'] or 'uncategorised'}), vs {r['opponent']}"})
    elif kind == "endgame":
        wanted = CONCEPTS.get(concept or "", {}).get("studies")
        for sid, s in STUDIES.items():
            if wanted and sid not in wanted:
                continue
            goal = {"mate": "Mate", "win": "Win", "draw": "Hold the draw"}[s.goal]
            items.append({"type": "position", "fen": s.fen, "orientation": s.color,
                          "prompt": f"{goal}. {s.summary}", "answer": " ".join(s.ideas), "line": [],
                          "source": f"Endgame study: {s.title}", "study_id": sid})
    return items[:limit]


def _minigame_item(key: str) -> dict:
    g = MINIGAMES[key]
    return {"type": "minigame", "game": key, "prompt": g["text"], "source": "Mini-game"}


def build(con, concept: str, fmt: str, seed: int | None = None) -> dict:
    """A draft lesson for a concept, with positions pulled from my library."""
    c = CONCEPTS[concept]
    rng = random.Random(seed)
    puzzles = library(con, "puzzle", concept, 12, seed=rng.randint(0, 10**6)) if c.get("motifs") else []
    if c.get("motifs") and len(puzzles) < 3:      # not enough of this motif in my games: any tactic will do
        puzzles += library(con, "puzzle", None, 6, seed=rng.randint(0, 10**6))
    warm = library(con, "puzzle", None, 3, seed=rng.randint(0, 10**6))
    studies = library(con, "endgame", concept) if c.get("studies") else []
    examples = studies or puzzles
    qs = [COACHING_QUESTIONS[i] for i in c.get("questions", [0, 2, 3])]
    game = _minigame_item(c["game"])

    sections = []
    for sec in FORMATS[fmt]["sections"]:
        s = {**sec, "notes": "", "questions": [], "items": []}
        k = sec["key"]
        if k == "warmup":
            s["items"] = warm[:1]
            s["notes"] = "An easy one to start: let them enjoy finding it."
        elif k in ("example", "concept"):
            s["items"] = examples[:1]
            s["notes"] = c["idea"]
            s["questions"] = qs[:1]
        elif k == "question":
            s["questions"] = qs[1:3]
            s["items"] = examples[1:2] or examples[:1]
        elif k == "explain":
            s["notes"] = "Let the student explain the idea back. Don't correct straight away: ask what would happen next."
            s["questions"] = [COACHING_QUESTIONS[3]]
        elif k in ("exercise", "guided"):
            pool = (puzzles if c.get("motifs") else studies) or examples
            s["items"] = pool[1:3] if k == "exercise" else pool[1:4]
            s["questions"] = qs
        elif k in ("play", "apply"):
            s["items"] = [game]
        elif k == "recap":
            s["notes"] = ("One sentence from the student: " + c["idea"]) if fmt == "ten" else \
                         "Ask: what went well today? What's the one thing to remember?"
        sections.append(s)
    return {"title": f"{c['title']} ({FORMATS[fmt]['title'].lower()})", "concept": concept, "format": fmt,
            "audience": "", "sections": sections}


def blank(fmt: str, title: str = "New lesson") -> dict:
    return {"title": title, "concept": None, "format": fmt, "audience": "",
            "sections": [{**s, "notes": "", "questions": [], "items": []} for s in FORMATS[fmt]["sections"]]}


# ---------------------------------------------------------------------------------------- mini-game positions
def _random_game_position(con, rng: random.Random, accept) -> dict | None:
    rows = con.execute("SELECT game_id, ply, fen_before FROM moves WHERE ply BETWEEN 14 AND 70 ORDER BY RANDOM() LIMIT 400").fetchall()
    for r in rows:
        b = chess.Board(r["fen_before"])
        res = accept(b)
        if res:
            g = con.execute("SELECT opponent, date FROM games WHERE id=?", (r["game_id"],)).fetchone()
            return {"fen": b.fen(), "source": f"Your game vs {g['opponent']}, {g['date']} (move {(r['ply'] + 1) // 2})",
                    "game_id": r["game_id"], "ply": r["ply"], **res}
    return None


def checks_position(con, seed: int | None = None) -> dict | None:
    def accept(b: chess.Board):
        cs = legal_checks(b)
        if 2 <= len(cs) <= 9 and not b.is_check():
            return {"checks": [{"uci": m.uci(), "san": b.san(m)} for m in cs],
                    "side": "white" if b.turn == chess.WHITE else "black"}
        return None
    return _random_game_position(con, random.Random(seed), accept)


def undefended(board: chess.Board) -> tuple[list[str], list[str]]:
    """Pieces (not kings) that nothing of their own colour defends; and those of them that are attacked."""
    loose, hanging = [], []
    for sq, p in board.piece_map().items():
        if p.piece_type == chess.KING:
            continue
        if not board.attackers(p.color, sq):
            loose.append(chess.square_name(sq))
            if board.attackers(not p.color, sq):
                hanging.append(chess.square_name(sq))
    return loose, hanging


def undefended_position(con, seed: int | None = None) -> dict | None:
    def accept(b: chess.Board):
        loose, hanging = undefended(b)
        if 2 <= len(loose) <= 7:
            return {"undefended": loose, "hanging": hanging, "side": "white" if b.turn == chess.WHITE else "black"}
        return None
    return _random_game_position(con, random.Random(seed), accept)


def opening_starts(con) -> list[dict]:
    """Positions after the opening: my repertoire lines and the master-game openings from the themes."""
    from analysis.themes import MASTER_STARTS
    out = []
    for theme, lines in MASTER_STARTS.items():
        for name, san_line in lines:
            b = chess.Board()
            for s in san_line.split():
                b.push_san(s)
            out.append({"name": name, "fen": b.fen(), "moves": san_line, "side": "black"})   # my Caro-Kann / Slav
    for r in con.execute("SELECT color, path, name FROM repertoire"):
        b = chess.Board()
        try:
            for u in r["path"].split():
                b.push_uci(u)
        except ValueError:
            continue
        if len(b.move_stack) >= 6:
            out.append({"name": f"My {r['color']} line: {r['name'] or 'repertoire'}", "fen": b.fen(),
                        "moves": chess.Board().variation_san(b.move_stack), "side": r["color"]})
    return out


NO_QUEENS = "rnb1kbnr/pppppppp/8/8/8/8/PPPPPPPP/RNB1KBNR w KQkq - 0 1"


# ---------------------------------------------------------------------------------------- a weak engine to play
_play_engine: chess.engine.SimpleEngine | None = None
_play_lock = threading.Lock()


def engine_move(fen: str, level: int) -> chess.Move | None:
    global _play_engine
    board = chess.Board(fen)
    if board.is_game_over():
        return None
    skill, secs = LEVELS.get(level, LEVELS[2])
    with _play_lock:
        if _play_engine is None:
            _play_engine = chess.engine.SimpleEngine.popen_uci(str(STOCKFISH))
            _play_engine.configure({"Threads": 1, "Hash": 16})
        _play_engine.configure({"Skill Level": skill})
        return _play_engine.play(board, chess.engine.Limit(time=secs)).move


def close_play_engine() -> None:
    global _play_engine
    with _play_lock:
        if _play_engine is not None:
            try:
                _play_engine.quit()
            except Exception:
                pass
            _play_engine = None


# ---------------------------------------------------------------------------------------- plan
def week_teaching(con, a: str, b: str) -> int:
    """Lessons prepared (created with at least one position) or practised during the week."""
    ids = {r[0] for r in con.execute(
        "SELECT id FROM lessons WHERE substr(created_at,1,10) BETWEEN ? AND ? AND n_items > 0", (a, b))}
    ids |= {r[0] for r in con.execute(
        "SELECT lesson_id FROM teaching_log WHERE kind='practiced' AND substr(ts,1,10) BETWEEN ? AND ?", (a, b))}
    return len(ids)


def count_items(body: dict) -> int:
    return sum(len(s.get("items", [])) for s in body.get("sections", []))


def today() -> str:
    return date.today().isoformat()
