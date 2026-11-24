"""Endgame study books.

Each study is a position, a side for me to play, and a goal:
  mate  - deliver checkmate within `max_moves` of my moves
  win   - reach a decisively won position (bare enemy king, or a queen/rook up with a tablebase win), or mate
  draw  - hold: reach a drawn result, or survive `hold_moves` of my moves with the draw intact

Every position's result was checked against the Lichess tablebase (or Stockfish for >7 pieces):
    python -m analysis.endgame_books --validate
`solution` lines (classic studies) are optional; when I follow one, the opponent prefers the
book reply as long as it is just as good, so the famous lines actually appear on the board.
"""
from __future__ import annotations

import sys
from dataclasses import asdict, dataclass, field

import chess


@dataclass(frozen=True)
class Study:
    id: str
    title: str
    fen: str
    goal: str                         # mate | win | draw
    summary: str
    ideas: tuple[str, ...]
    hints: tuple[str, ...]            # progressively stronger nudges (no move given away)
    difficulty: int = 1               # 1 basic … 3 hard
    max_moves: int = 40               # my moves allowed (mate/win)
    hold_moves: int = 15              # my moves to survive (draw)
    solution: tuple[str, ...] = ()    # SAN moves from the start position, both sides
    solution_notes: dict = field(default_factory=dict)   # ply index (0-based) -> comment
    source: str = ""

    @property
    def color(self) -> str:
        return "white" if chess.Board(self.fen).turn == chess.WHITE else "black"

    def to_dict(self) -> dict:
        d = asdict(self)
        d["color"] = self.color
        d["solution_notes"] = {str(k): v for k, v in self.solution_notes.items()}
        return d


@dataclass(frozen=True)
class Book:
    id: str
    title: str
    description: str
    studies: tuple[Study, ...]


BOOKS: tuple[Book, ...] = (
    Book("mates", "Basic checkmates",
         "The mates every player must be able to do quickly and without thinking.", (
        Study("mate-kq", "King and queen vs king", "8/8/8/3k4/8/8/8/KQ6 w - - 0 1", "mate",
              "Mate the lone king with king and queen.",
              ("Put your queen a knight's move away from the enemy king: it takes away squares without giving check.",
               "Shrink the box one step at a time until the king is on the edge.",
               "Then bring your own king up. The queen can't mate alone.",
               "Always check for stalemate: after your move, the enemy king must have a legal move or be in check."),
              ("Look for a queen move that boxes the king in without checking it.",
               "The king is in a box. Bring your own king toward it.",
               "On the edge, mate with the queen next to the enemy king, protected by your king."),
              difficulty=1, max_moves=15),
        Study("mate-kr", "King and rook vs king", "8/8/8/4k3/8/8/8/R3K3 w - - 0 1", "mate",
              "Mate with king and rook: the box method.",
              ("Use the rook to cut the king off along a rank or file.",
               "Bring your king up so the kings face each other (opposition), then check along the edge.",
               "If the kings aren't facing each other, make a waiting move with the rook along its line.",
               "Keep the rook far from the enemy king so it can't be attacked."),
              ("Cut the king off with a rook move along a file or rank.",
               "Walk your king toward the enemy king, staying a knight's move or 'opposition' away.",
               "When the kings stand directly opposite each other, check with the rook to push the king back."),
              difficulty=1, max_moves=25),
        Study("mate-kbb", "Two bishops vs king", "8/8/8/4k3/8/8/8/2B1KB2 w - - 0 1", "mate",
              "Mate with two bishops: they work as a team on adjacent diagonals.",
              ("Bishops side by side make a wall the king can't cross.",
               "Drive the king toward any corner; your king must help.",
               "Beware stalemate when the king is nearly trapped: leave it a square until you can mate."),
              ("Put the bishops next to each other to build a diagonal wall.",
               "Bring your king up beside the bishops.",
               "In the corner, mate with one bishop checking while the other covers the escape square."),
              difficulty=2, max_moves=30),
        Study("mate-kbn", "Bishop and knight vs king", "8/8/8/4k3/8/8/8/1N2KB2 w - - 0 1", "mate",
              "The hardest basic mate. You can only mate in a corner your bishop controls.",
              ("Your bishop is light-squared, so mate happens on a8 or h1.",
               "First drive the king to an edge, then toward the right corner.",
               "If the king runs to a dark corner, use the 'W' knight manoeuvre to chase it to a light corner.",
               "You have 50 moves. Optimal play needs about 30."),
              ("Centralise your king and pieces first.",
               "Push the king to the edge near a light-squared corner (a8 or h1).",
               "Knight, bishop and king must work together: the knight covers dark squares the bishop can't."),
              difficulty=3, max_moves=45),
    )),
    Book("pawns", "King and pawn endings",
         "Opposition, key squares and races: the foundation of every endgame.", (
        Study("kp-square", "The square of the pawn", "7k/8/8/8/1p6/8/8/5K2 w - - 0 1", "draw",
              "Can your king catch the b-pawn before it queens?",
              ("Draw an imaginary square from the pawn to its queening square (b4-b1-e1-e4).",
               "If your king can step into the square, it catches the pawn.",
               "Count moves, don't guess."),
              ("Which squares are inside the pawn's square?",
               "Move your king diagonally toward the pawn's path."),
              difficulty=1, hold_moves=6, source="Classic rule"),
        Study("kp-sixth", "King on the sixth rank", "4k3/8/4K3/4P3/8/8/8/8 w - - 0 1", "win",
              "Your king is in front of the pawn on the 6th rank. That always wins (except with a rook pawn).",
              ("With the king on the 6th rank in front of the pawn, you win whoever is to move.",
               "Don't let your king get pushed off the 6th rank: step sideways, not back.",
               "Push the pawn only when your king controls the squares in front of it."),
              ("Keep your king on the 6th rank. Which side step keeps control of the queening path?",
               "Once your king is beside the pawn's path, push with check if possible."),
              difficulty=1, max_moves=20),
        Study("kp-key", "Key squares", "8/8/3k4/8/3K4/8/3P4/8 w - - 0 1", "win",
              "For a pawn on the 2nd rank, the key squares are two ranks ahead: c4, d4, e4. Your king is already on one.",
              ("If your king reaches a key square, the pawn queens no matter who is to move.",
               "Keep the king in front of the pawn and use pawn moves as spare tempi.",
               "Advance the king first, the pawn second."),
              ("A pawn move here 'passes' the move to Black. Who wants to be on move?",
               "Get your king to the 6th rank in front of the pawn; then it's a known win."),
              difficulty=2, max_moves=25),
        Study("kp-opposition", "Hold with the opposition", "8/3k4/8/8/3K4/3P4/8/8 b - - 0 1", "draw",
              "Defend as Black. White's king is not yet on a key square (c5, d5, e5). Keep it out.",
              ("Direct opposition: kings face each other with one square between them; the side NOT to move holds.",
               "Stay in front of the pawn. When the pawn advances, step straight back.",
               "Only one move draws here."),
              ("Where must your king stand to face White's king?",
               "Keep facing the white king from the front as it tries to go around."),
              difficulty=2, hold_moves=12),
        Study("kp-rookpawn", "Rook pawn: run to the corner", "8/3k4/8/1K6/P7/8/8/8 b - - 0 1", "draw",
              "Defend as Black. A rook pawn is a draw if your king reaches the corner in front of it.",
              ("If your king gets to a8 (or the b8/a7 area), White can never force the pawn through.",
               "White's king can't help, because it would stalemate you or get stuck in front of its own pawn."),
              ("Head for the queening square of the a-pawn.",
               "Once there, shuffle in the corner. Be careful only that you're not cut off."),
              difficulty=1, hold_moves=10),
        Study("kp-outside", "The outside passed pawn", "8/6kp/8/8/8/P7/6KP/8 w - - 0 1", "win",
              "Your a-pawn is far from Black's king. Use it.",
              ("An outside passer decoys the enemy king: while it chases the pawn, your king wins everything else.",
               "Push the passer: every step pulls Black's king further away."),
              ("Which pawn can Black's king not reach in time?",
               "Keep pushing; your king guards the h-pawn."),
              difficulty=1, max_moves=25),
        Study("kp-zugzwang", "Zugzwang: win the b5 pawn", "8/8/2k5/1pP5/1P6/2K5/8/8 w - - 0 1", "win",
              "Black's king has to guard b5 and watch your c-pawn at the same time. It can't do both forever.",
              ("Bring your king to the centre (d4 and then d5).",
               "Pushing c6 at the right moment forces Black's king back and lets your king take b5.",
               "Zugzwang: Black would like to pass but must move."),
              ("Head for d5 with your king.",
               "With your king on d5, c6 forces Black's king to give way."),
              difficulty=2, max_moves=25),
    )),
    Book("rooks", "Rook endings",
         "The most common endings in practice. Know the Lucena and Philidor positions cold.", (
        Study("rook-lucena", "Lucena position: build a bridge", "1K1k4/1P6/8/8/8/8/r7/2R5 w - - 0 1", "win",
              "Your pawn is on the 7th and your king is in front of it. Free the king without losing the pawn.",
              ("First push Black's king one more file away with a rook check.",
               "Then put your rook on the 4th rank: this is 'building a bridge' to block checks later.",
               "Walk your king out; when the checks come, interpose the rook."),
              ("Check to push the black king further away from the pawn.",
               "Rook to the 4th rank (Rd4) prepares a shield against side checks.",
               "Now bring the king out toward the rook; block the last check with the rook."),
              difficulty=2, max_moves=30, source="Salvio (1634), named after Lucena",
              solution=("Rd1+", "Ke7", "Rd4", "Ra1", "Kc7", "Rc1+", "Kb6", "Rb1+", "Kc6", "Rc1+", "Kb5", "Rb1+", "Rb4"),
              solution_notes={0: "Push the king another file away.", 2: "Building the bridge on the 4th rank.",
                              12: "The bridge: the rook blocks the last check and the pawn queens."}),
        Study("rook-philidor", "Philidor position: third-rank defence", "4k3/R7/1r6/3KP3/8/8/8/8 b - - 0 1", "draw",
              "Defend as Black. Your king is in front of the pawn. Hold the draw.",
              ("Keep your rook on the 6th rank (your third rank) to keep White's king off it.",
               "When White pushes e6, the king loses its shelter: go to the back rank and check from behind.",
               "Never let your king be driven away from the queening square."),
              ("Stay on the 6th rank with your rook until the pawn advances.",
               "After e6, drop the rook to the 1st rank and check White's king from behind."),
              difficulty=2, hold_moves=15, source="Philidor (1777)"),
        Study("rook-vs-pawn", "Rook vs pawn: bring the king", "8/8/8/8/1pk5/8/4K3/7R w - - 0 1", "win",
              "A rook beats a lone pawn only if your king arrives in time.",
              ("The rook alone can't stop a pawn supported by its king. Bring your king first.",
               "Use the rook to cut off the black king or to get behind the pawn."),
              ("Which piece is too far away? Fix that first.",
               "Once your king is close, win the pawn with the rook."),
              difficulty=2, max_moves=25),
    )),
    Book("pieces", "Queen and minor-piece endings",
         "Special cases where the usual material count lies.", (
        Study("q-vs-dpawn", "Queen vs pawn on the 7th", "K7/8/8/8/8/8/3pk3/7Q w - - 0 1", "win",
              "Against a centre pawn on the 7th, the queen wins with a staircase of checks.",
              ("Check until the black king has to stand in front of its own pawn.",
               "That gives you one free move: bring your king one step closer.",
               "Repeat until your king helps win the pawn."),
              ("Check from a square that also watches the queening square.",
               "When the king blocks its own pawn, use the tempo for your king."),
              difficulty=2, max_moves=30),
        Study("minor-wrong-bishop", "Wrong bishop and rook pawn", "7k/8/8/6KP/8/3B4/8/8 b - - 0 1", "draw",
              "Defend as Black. White's bishop can't control h8, so your king can't be driven out of the corner.",
              ("A bishop that doesn't control the queening square of a rook pawn is the 'wrong' bishop.",
               "Just stay in or next to the corner. Only stalemate or a blunder lets White win."),
              ("Keep your king on g8, h8 or g7.",),
              difficulty=1, hold_moves=10),
    )),
    Book("classics", "Famous studies",
         "Composed positions with a surprising idea. Beautiful and instructive.", (
        Study("study-reti", "Réti: chasing two hares", "7K/8/k1P5/7p/8/8/8/8 w - - 0 1", "draw",
              "Your king looks hopelessly far from the h-pawn. Draw anyway.",
              ("A diagonal king march heads toward two goals at once: catching the h-pawn and supporting the c-pawn.",
               "Kings move diagonally as fast as straight: h8-g7-f6-e7 covers both directions."),
              ("Which king move gets closer to the h-pawn AND to your c-pawn?",
               "Keep walking diagonally. Black must choose between stopping your pawn and pushing theirs."),
              difficulty=3, hold_moves=8, source="Richard Réti (1921)",
              solution=("Kg7", "h4", "Kf6", "h3", "Ke7", "h2", "c7", "Kb7", "Kd7"),
              solution_notes={0: "Toward both goals at once.", 4: "Now the c-pawn will queen too.",
                              8: "Both sides queen: draw."}),
        Study("study-saavedra", "Saavedra: the underpromotion", "8/8/1KP5/3r4/8/8/8/k7 w - - 0 1", "win",
              "Queen the c-pawn. Black's rook has a stalemate trick ready.",
              ("Escape the checks by walking the king down toward the rook.",
               "When you promote, ask what Black's reply is. A queen may allow stalemate."),
              ("Push the pawn and walk the king down the b-file away from the checks.",
               "Would a new queen on c8 allow ...Rc4+ and stalemate after Qxc4? Consider another piece."),
              difficulty=3, max_moves=15, source="Barbier & Saavedra (1895)",
              solution=("c7", "Rd6+", "Kb5", "Rd5+", "Kb4", "Rd4+", "Kb3", "Rd3+", "Kc2", "Rd4", "c8=R", "Ra4", "Kb3"),
              solution_notes={9: "Black hopes for 6.c8=Q? Rc4+! 7.Qxc4 stalemate.",
                              10: "Underpromotion! A rook threatens Ra8# and avoids stalemate.",
                              12: "Double threat: Kxa4 and Rc1#. White wins."}),
        Study("study-breakthrough", "Pawn breakthrough", "8/ppp4k/8/PPP5/8/8/8/7K w - - 0 1", "win",
              "Three pawns against three, kings far away. Make a queen.",
              ("Sacrifice to break through: give up two pawns so the third runs free.",
               "Start with the middle pawn."),
              ("Push the b-pawn.",
               "Whichever pawn Black recaptures with, push the pawn next to the open file."),
              difficulty=2, max_moves=10, source="Classic pattern",
              solution=("b6", "cxb6", "a6", "bxa6", "c6"),
              solution_notes={0: "The breakthrough sacrifice.", 4: "Nothing stops the c-pawn."}),
    )),
)

STUDIES: dict[str, Study] = {s.id: s for b in BOOKS for s in b.studies}


def solution_moves(study: Study) -> list[chess.Move]:
    board = chess.Board(study.fen)
    out = []
    for san in study.solution:
        mv = board.parse_san(san)
        out.append(mv)
        board.push(mv)
    return out


def validate() -> int:
    """Check every FEN, solution and stated result. Returns the number of problems."""
    from analysis.common import connect
    from analysis import tablebase
    con = connect()
    problems = 0
    for s in STUDIES.values():
        b = chess.Board(s.fen)
        if not b.is_valid():
            print(f"BAD {s.id}: invalid FEN ({b.status()})"); problems += 1; continue
        try:
            moves = solution_moves(s)
        except ValueError as e:
            print(f"BAD {s.id}: bad solution move ({e})"); problems += 1; continue
        me = b.turn
        e = tablebase.probe(con, b)
        if e:
            res = tablebase.outcome_for(e, b, me)
            src = f"tablebase dtm={e.get('dtm')}"
        else:
            from analysis.engine import ensure_evals
            from analysis.common import win_pct
            ensure_evals(con, [b.epd()], nodes=2_000_000, multipv=1)
            r = con.execute("SELECT cp, mate FROM evals WHERE epd=?", (b.epd(),)).fetchone()
            w = win_pct(r["cp"], r["mate"])
            w = w if me == chess.WHITE else 100 - w
            res = "win" if w >= 80 else "loss" if w <= 20 else "draw"
            src = f"engine {w:.0f}%"
        want = "win" if s.goal in ("win", "mate") else "draw"
        ok = res == want
        problems += not ok
        sol = ""
        if moves:   # the solution should keep the result for me at every one of my moves
            bb = chess.Board(s.fen)
            for i, mv in enumerate(moves):
                bb.push(mv)
                if i % 2 == 0:
                    ee = tablebase.probe(con, bb)
                    if ee and tablebase.outcome_for(ee, bb, me) != want:
                        sol = f"  BAD solution loses the result after ply {i + 1} ({mv.uci()})"
                        problems += 1
                        break
            else:
                sol = f"  solution ok ({len(moves)} plies)"
        print(f"{'OK ' if ok else 'BAD'} {s.id:22} {s.color:5} goal={s.goal:4} result={res} ({src}){sol}")
    return problems


if __name__ == "__main__":
    if "--validate" in sys.argv:
        from analysis.engine import close_live_engine
        try:
            n = validate()
        finally:
            close_live_engine()
        sys.exit(1 if n else 0)
    print(f"{len(BOOKS)} books, {len(STUDIES)} studies")
