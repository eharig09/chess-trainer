"""Endgame tutorials: a short interactive lesson per topic on the endgame path.

Each step is a position with text and markings. A step can be
  - an explanation ("claim" states the result for the side to move, checked with the tablebase),
  - a task ("task": the move I should find; every move that keeps the result is accepted, the textbook one is
    named if I play another),
  - a mate-in-one task ("task": {"mate": true}), or
  - a demonstration ("line": moves the board plays through, ending in a position that's still checked).

The content lives here; `build()` checks every claim and computes the accepted moves with the Lichess tablebase,
and writes tutorials.json next to this file. The app only reads the JSON (no network needed).

    python -m analysis.endgame_tutorials
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import chess

OUT = Path(__file__).with_name("tutorials.json")


def square_zone(pawn: str, toward: str, from_rank: int | None = None) -> list[str]:
    """The pawn's square (White pawn going up): from its rank (or `from_rank`) to the 8th, toward the given side."""
    f, r = chess.FILE_NAMES.index(pawn[0]), int(pawn[1])
    r = from_rank or r
    n = 8 - r
    files = range(f, f + n + 1) if toward == "right" else range(f - n, f + 1)
    return [f"{chess.FILE_NAMES[x]}{y}" for x in files if 0 <= x < 8 for y in range(r, 9)]


TUTORIALS: dict[str, list[dict]] = {
    "square": [
        {"title": "The square of the pawn",
         "text": "A pawn on c4 needs four moves to queen. Draw a square from the pawn to the queening rank: c4, c8, g8, g4. "
                 "If the defending king can step into this square, it catches the pawn. The rule only works for a pawn on "
                 "its own: here White's king is far away.",
         "fen": "8/8/8/7k/2P5/8/8/7K b - - 0 1", "orientation": "black", "claim": "draw",
         "marks": {"zone": square_zone("c4", "right")}},
        {"title": "Step into the square",
         "text": "Black to move. Step into the square.",
         "fen": "8/8/8/7k/2P5/8/8/7K b - - 0 1", "orientation": "black", "claim": "draw",
         "marks": {"zone": square_zone("c4", "right")},
         "task": {"move": "h5g5", "right": "In the square: the king reaches the pawn in time (for example c5 Kf6, c6 Ke7, c7 Kd7)."}},
        {"title": "Who moves matters",
         "text": "Same position, but White to move. Push the pawn: the square shrinks and the king on h5 is left outside.",
         "fen": "8/8/8/7k/2P5/8/8/7K w - - 0 1", "orientation": "white", "claim": "win",
         "marks": {"zone": square_zone("c5", "right")},
         "task": {"move": "c4c5", "right": "c5: the square is now c5–c8–f8–f5, and the king can't get in. The pawn queens."}},
        {"title": "A pawn on its starting square",
         "text": "A pawn that hasn't moved can jump two squares, so draw its square from the 3rd rank: b3, b8, g8, g3. "
                 "The king on g4 is inside it, so even after b4 it gets back in time (b4 Kf5).",
         "fen": "8/8/8/8/6k1/8/1P6/7K w - - 0 1", "orientation": "white", "claim": "draw",
         "marks": {"zone": square_zone("b2", "right", from_rank=3)}},
        {"title": "When the rule doesn't apply",
         "text": "The square rule assumes the pawn is on its own. Here Black's king is inside the square, but White's king "
                 "is close enough to escort the pawn: Black reaches the pawn, White's king arrives, and it becomes a won "
                 "king-and-pawn ending. Always check whether the other king can help.",
         "fen": "8/8/8/8/8/6k1/1P6/K7 b - - 0 1", "orientation": "black", "claim": "loss",
         "marks": {"zone": square_zone("b2", "right", from_rank=3)}},
        {"title": "Get in the king's way",
         "text": "The other king can also block. Black's king on e6 is inside the square of the b4 pawn, so pushing "
                 "the pawn only draws. But kings can never stand next to each other: White to move, put your king "
                 "between the black king and the pawn's path.",
         "fen": "3K4/8/4k3/8/1P6/8/8/8 w - - 0 1", "orientation": "white", "claim": "win",
         "marks": {"zone": square_zone("b4", "right")},
         "task": {"move": "d8c7", "right": "Kc7! guards b6, b7, b8 and c6, so the black king can't get near the "
                                           "pawn's path (for example Kd5 b5 Kc5 b6, and the pawn is protected). "
                                           "This shouldering costs the defender the tempo it needed."}},
        {"title": "Two targets at once: Réti's study",
         "text": "Réti, 1921. White's king is far outside the square of the h-pawn, and Black's king is about to take "
                 "the c6 pawn. It looks lost, but a king moving diagonally gets closer to two places at once. White "
                 "to move: head for both the h-pawn and your own c-pawn.",
         "fen": "7K/8/k1P5/7p/8/8/8/8 w - - 0 1", "orientation": "white", "claim": "draw",
         "marks": {"zone": ["h5", "h4", "h3", "h2", "h1", "g5", "g4", "g3", "g2", "g1", "f5", "f4", "f3", "f2",
                            "f1", "e5", "e4", "e3", "e2", "e1", "d5", "d4", "d3", "d2", "d1"]},
         "task": {"move": "h8g7", "right": "Kg7! h4 Kf6! Now if h3, Ke7 and the c-pawn queens too. If Black takes "
                                           "time to stop the c-pawn (Kb6), Ke5! and the king is in the square of the "
                                           "h-pawn: Kf4 catches it. The Réti manoeuvre."}},
    ],
    "kp": [
        {"title": "Key squares",
         "text": "For a pawn on the 2nd, 3rd or 4th rank, the key squares are the three squares two ranks in front of it: "
                 "here d6, e6 and f6. If the attacking king reaches a key square, it wins, whoever is to move "
                 "(rook's pawns are different: see the next topic).",
         "fen": "4k3/8/8/8/4P3/8/8/4K3 w - - 0 1", "orientation": "white",
         "marks": {"zone": ["d6", "e6", "f6"]}},
        {"title": "Further up the board",
         "text": "Once the pawn reaches the 5th or 6th rank, the three squares directly in front of it are key squares too: "
                 "d6, e6, f6 and d7, e7, f7.",
         "fen": "4k3/8/8/4P3/8/8/8/4K3 w - - 0 1", "orientation": "white",
         "marks": {"zone": ["d6", "e6", "f6", "d7", "e7", "f7"]}},
        {"title": "The opposition",
         "text": "The kings face each other with one square between them: that's the opposition. Whoever has to move must "
                 "give way. Here Black is to move, so White's king reaches a key square and wins.",
         "fen": "8/4k3/8/4K3/4P3/8/8/8 b - - 0 1", "orientation": "white", "claim": "loss",
         "marks": {"zone": ["d6", "e6", "f6"]}},
        {"title": "The other way round",
         "text": "With White to move, White has to give way and Black holds: for example Kd5 Kd7! keeps the opposition, "
                 "and pushing the pawn only leads to stalemate or a blocked king.",
         "fen": "8/4k3/8/4K3/4P3/8/8/8 w - - 0 1", "orientation": "white", "claim": "draw",
         "marks": {"zone": ["d6", "e6", "f6"]}},
        {"title": "Take the opposition",
         "text": "White to move. The key squares for the pawn on e3 are d5, e5 and f5. Take the opposition so Black has "
                 "to give way.",
         "fen": "8/8/4k3/8/3K4/4P3/8/8 w - - 0 1", "orientation": "white", "claim": "win",
         "marks": {"zone": ["d5", "e5", "f5"]},
         "task": {"move": "d4e4", "right": "Ke4: Black must give way (Kd6 Kf5, or Kf6 Kd5) and White's king walks onto a key square."}},
        {"title": "Now defend",
         "text": "Black to move. White has just played Kd5. Keep the opposition.",
         "fen": "8/4k3/8/3K4/4P3/8/8/8 b - - 0 1", "orientation": "black", "claim": "draw",
         "task": {"move": "e7d7", "right": "Kd7 keeps the opposition. If e5, then Ke7, and the king stays in front of the pawn all the way back."}},
    ],
    "rookpawn": [
        {"title": "The corner",
         "text": "With a rook's pawn, the defender draws by reaching the corner in front of the pawn: the attacking king "
                 "can never drive it out without stalemating it. Black to move: stay in the corner.",
         "fen": "7k/8/6K1/7P/8/8/8/8 b - - 0 1", "orientation": "black", "claim": "draw",
         "marks": {"good": ["g8", "h8"]},
         "task": {"move": "h8g8", "right": "Kg8, and after h6 Kh8, h7 is answered by shuffling between g8 and h8 (or stalemate)."}},
        {"title": "Shut the king out",
         "text": "The attacker only wins by keeping the defending king away from the corner. White to move: shut the black "
                 "king out.",
         "fen": "8/4k3/6K1/8/7P/8/8/8 w - - 0 1", "orientation": "white", "claim": "win",
         "marks": {"bad": ["g8", "h8"]},
         "task": {"move": "g6g7", "right": "Kg7 keeps the black king off f8, g8 and h8; the pawn simply walks up."}},
        {"title": "Race to the corner",
         "text": "Black to move. Head for the corner: the king only needs to reach f8, g8 or h8 before White's king closes "
                 "the door.",
         "fen": "8/8/3k4/8/8/6KP/8/8 b - - 0 1", "orientation": "black", "claim": "draw",
         "marks": {"good": ["f8", "g8", "h8"]},
         "task": {"move": "d6e7", "right": "Towards the corner: Black arrives in time, and the corner holds."}},
    ],
    "race": [
        {"title": "Count the moves",
         "text": "In a pawn race, count how many moves each pawn needs to queen, and remember who moves first. A pawn on "
                 "its starting square can save a move with the double step.",
         "fen": "8/6p1/8/8/8/8/1P6/K5k1 w - - 0 1", "orientation": "white", "claim": "win",
         "task": {"move": "b2b4", "right": "b4: the double step wins the race by a move."}},
        {"title": "Look past the promotion",
         "text": "Queening first isn't the end of it. Before you run, check what happens after both pawns queen: a new "
                 "queen that gives check, or that skewers the other king to its queen, decides the race. And a king "
                 "standing in front of its own pawn costs that pawn time.",
         "fen": "8/6p1/8/8/8/8/1P6/K5k1 w - - 0 1", "orientation": "white", "claim": "win",
         "line": ["b2b4", "g7g5", "b4b5", "g5g4", "b5b6", "g4g3", "b6b7", "g3g2", "b7b8q"]},
    ],
    "qp": [
        {"title": "Queen against a centre pawn",
         "text": "Against a b-, d-, e- or g-pawn on the 7th, the queen wins: check (or pin) until the defending king has to "
                 "stand in front of its pawn, then use that free move to bring your own king one step closer. Repeat.",
         "fen": "8/8/8/8/8/2Q5/3pk3/K7 w - - 0 1", "orientation": "white", "claim": "win",
         "task": {"move": "c3e5", "right": "Checking (or pinning) to force the king in front of the pawn is the method."}},
        {"title": "The rook's pawn",
         "text": "Against a rook's pawn the defender hides in the corner: once the queen takes the king's last squares it's "
                 "stalemate. With the white king far away, this is a draw.",
         "fen": "8/8/8/8/8/2Q5/p7/1k5K w - - 0 1", "orientation": "white", "claim": "draw",
         "marks": {"bad": ["a1"]}},
        {"title": "Unless the king is close",
         "text": "With the white king nearby, the queen wins even against a bishop's pawn: there's time to build a mating "
                 "net while the defender is busy.",
         "fen": "8/8/8/8/8/1Q6/2p5/K1k5 w - - 0 1", "orientation": "white", "claim": "win"},
    ],
    "mate_kq": [
        {"title": "Box the king in",
         "text": "With king and queen, shrink the king's box. A queen a knight's move away from the enemy king takes away "
                 "a lot of squares without giving check. Find a quiet queen move that boxes the king in.",
         "fen": "8/8/8/4k3/8/8/2Q5/4K3 w - - 0 1", "orientation": "white", "claim": "win",
         "task": {"move": "c2d3", "right": "The king is boxed in; now bring your own king up."}},
        {"title": "Stalemate!",
         "text": "Careful: the black king has no moves. Any quiet move that doesn't give it room is stalemate, so you can't "
                 "bring your king just yet. Give the king a little room (or check) first.",
         "fen": "k7/8/1Q6/8/8/8/8/4K3 w - - 0 1", "orientation": "white", "claim": "win",
         "marks": {"bad": ["a8"]},
         "task": {"move": "b6c6", "right": "That keeps the king in the corner without stalemating it."}},
        {"title": "The mate",
         "text": "With your king in front of the enemy king (opposition on the edge), the queen mates along the edge. "
                 "Mate in one.",
         "fen": "3k4/8/3K4/8/8/8/8/7Q w - - 0 1", "orientation": "white", "claim": "win",
         "task": {"mate": True, "move": "h1h8", "right": "Mate: the queen covers the back rank and your king covers the rest."}},
    ],
    "mate_kr": [
        {"title": "Cut the king off",
         "text": "With king and rook, use the rook to cut the king off on a rank or file, then bring your king up. "
                 "Cut the black king off.",
         "fen": "8/8/8/4k3/8/8/8/R3K3 w - - 0 1", "orientation": "white", "claim": "win",
         "task": {"move": "a1a4", "right": "The king is confined to the top half; now walk your own king up."}},
        {"title": "Check when the kings face each other",
         "text": "Push the king back with the rook when the kings stand in opposition: the check forces it back a rank. "
                 "White to move.",
         "fen": "8/3k4/8/3K4/8/8/8/7R w - - 0 1", "orientation": "white", "claim": "win",
         "task": {"move": "h1h7", "right": "With the kings in opposition the check drives the king back a rank."}},
        {"title": "The mate",
         "text": "On the edge, with the kings in opposition, the rook mates. Mate in one.",
         "fen": "3k4/8/3K4/8/8/8/8/7R w - - 0 1", "orientation": "white", "claim": "win",
         "task": {"mate": True, "move": "h1h8", "right": "Mate on the back rank."}},
    ],
    "qpawns": [
        {"title": "Stop them early",
         "text": "A queen beats a couple of pawns that haven't got far, even with their king beside them: check the king "
                 "away, pin or attack the pawns, and win them one at a time while your own king walks over.",
         "fen": "8/8/8/4pp2/5k2/8/8/K2Q4 w - - 0 1", "orientation": "white", "claim": "win"},
        {"title": "Too far advanced",
         "text": "The same two pawns on the 3rd rank, with their king guarding them and the white king far away: now the "
                 "queen can't stop them, and it's a draw. Bring the queen (and king) early; don't wait for the pawns to run.",
         "fen": "8/8/8/8/8/5pp1/6k1/K3Q3 w - - 0 1", "orientation": "white", "claim": "draw"},
    ],
    "lucena": [
        {"title": "The Lucena position",
         "text": "White's king is in front of its pawn on the 7th, Black's king is cut off on the other side, and Black's "
                 "rook checks from the side. The plan: build a bridge. Put the rook on the 4th rank, walk the king out, "
                 "and block the checks with the rook.",
         "fen": "3K4/3P2k1/8/8/8/8/2r5/5R2 w - - 0 1", "orientation": "white", "claim": "win",
         "task": {"move": "f1f4", "right": "Rf4: the bridge. The king comes out, and the rook blocks the checks on the 4th rank."}},
        {"title": "Building the bridge",
         "text": "Watch the plan: Rf4, then the king steps out to the side and walks up the file while Black checks. When it "
                 "reaches the 5th rank, the rook interposes on the 4th, and the checks are over.",
         "fen": "3K4/3P2k1/8/8/8/8/2r5/5R2 w - - 0 1", "orientation": "white", "claim": "win",
         "line": ["f1f4", "c2c1", "d8e7", "c1e1", "e7d6", "e1d1", "d6e6", "d1e1", "e6d5", "e1d1", "f4d4"]},
    ],
    "philidor": [
        {"title": "The Philidor defence",
         "text": "Black's rook guards its third rank (the 6th) so White's king can't come forward. Black to move: keep the "
                 "rook on that rank.",
         "fen": "4k3/7R/r7/3KP3/8/8/8/8 b - - 0 1", "orientation": "black", "claim": "draw",
         "marks": {"zone": ["a6", "b6", "c6", "d6", "e6", "f6", "g6", "h6"]},
         "task": {"move": "a6b6", "right": "Stay on the third rank until the pawn moves onto it."}},
        {"title": "Then check from behind",
         "text": "Once the pawn steps onto the 6th, White's king has no shelter in front of it any more. Go to the far end "
                 "and check from behind.",
         "fen": "4k3/7R/r3P3/3K4/8/8/8/8 b - - 0 1", "orientation": "black", "claim": "draw",
         "task": {"move": "a6a1", "right": "From behind, the checks never stop: the king can't hide in front of its pawn."}},
    ],
}


def _keeps(entry: dict, board: chess.Board) -> list[str]:
    """Moves that keep the tablebase result for the side to move."""
    best = entry["moves"][0]["category"]
    return [m["uci"] for m in entry["moves"] if m["category"] == best]


def build(con, write: bool = True) -> dict:
    from analysis import tablebase as tb
    out, problems = {}, []
    for topic, steps in TUTORIALS.items():
        built = []
        for i, st in enumerate(steps):
            s = dict(st)
            where = f"{topic} step {i + 1}"
            b = chess.Board(s["fen"])
            if not b.is_valid():
                problems.append(f"{where}: invalid position ({b.status()})")
                continue
            e = tb.probe(con, b) if "claim" in s or "task" in s or "line" in s else None
            if "claim" in s:
                if not e:
                    problems.append(f"{where}: no tablebase answer")
                elif e["category"] != s["claim"]:
                    problems.append(f"{where}: claims {s['claim']}, tablebase says {e['category']}")
            task = s.get("task")
            if task:
                mv = chess.Move.from_uci(task["move"])
                if mv not in b.legal_moves:
                    problems.append(f"{where}: task move {task['move']} is illegal")
                    continue
                if task.get("mate"):
                    accept = [m.uci() for m in b.legal_moves if b.is_checkmate() or _mates(b, m)]
                else:
                    accept = _keeps(e, b) if e else [task["move"]]
                if task["move"] not in accept:
                    problems.append(f"{where}: task move {task['move']} doesn't keep the result (keeping: {accept})")
                task = {**task, "accept": accept, "san": b.san(mv)}
                s["task"] = task
            if s.get("line"):
                lb = b.copy()
                sans = []
                for u in s["line"]:
                    m = chess.Move.from_uci(u)
                    if m not in lb.legal_moves:
                        problems.append(f"{where}: line move {u} is illegal")
                        break
                    sans.append(lb.san(m))
                    lb.push(m)
                else:
                    end = tb.probe(con, lb)
                    want = s.get("claim")
                    if end and want:
                        res = tb.outcome_for(end, lb, b.turn)
                        if res != want:
                            problems.append(f"{where}: after the line the result is {res}, not {want}")
                s["line_san"] = sans
            built.append(s)
        out[topic] = built
    if write and not problems:
        OUT.write_text(json.dumps(out, indent=1, ensure_ascii=False), encoding="utf-8")
    return {"problems": problems, "topics": {k: len(v) for k, v in out.items()}}


def _mates(b: chess.Board, m: chess.Move) -> bool:
    b.push(m)
    ok = b.is_checkmate()
    b.pop()
    return ok


def load() -> dict:
    return json.loads(OUT.read_text(encoding="utf-8")) if OUT.exists() else {}


if __name__ == "__main__":
    from analysis.common import connect
    sys.stdout.reconfigure(encoding="utf-8")
    r = build(connect())
    for p in r["problems"]:
        print("PROBLEM:", p)
    print(r["topics"], "written" if not r["problems"] else "not written")
