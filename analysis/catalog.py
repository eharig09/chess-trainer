"""Opening options the app can suggest at the first decision points.

Each entry belongs to a decision node (the moves before my choice) and a candidate move. It carries
human-readable context: main lines, plans, how much theory it needs, and which opening families it
resembles. "related" is used to score fit: if I already score well in a related family, the
suggestion builds on structures I know.

Every line is replayed with python-chess at import time, so a typo raises immediately.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import chess

LOAD_SCORE = {"low": 1.0, "medium": 0.6, "high": 0.3}


@dataclass(frozen=True)
class Setup:
    name: str
    lines: tuple[str, ...]           # full SAN lines from move 1, e.g. "1.e4 e6 2.d4 d5"
    plans: str
    load: str                        # low | medium | high (theory to learn)
    related: tuple[str, ...] = ()    # opening families (Lichess names) with similar structures
    fit_note: str = ""               # why it fits, shown when a related family is a strength
    style: tuple[str, ...] = field(default_factory=tuple)


def _s(name, lines, plans, load, related=(), fit_note="", style=()):
    return Setup(name, tuple(lines), plans, load, tuple(related), fit_note, tuple(style))


# key: (space-separated UCI path before my move, my move in UCI)
CATALOG: dict[tuple[str, str], list[Setup]] = {
    # ------------------------------------------------------------------ White, move 1
    ("", "e2e4"): [
        _s("1.e4 with Italian / Advance systems",
           ["1.e4 e5 2.Nf3 Nc6 3.Bc4 Bc5 4.c3 Nf6 5.d3 d6 6.O-O O-O",
            "1.e4 e6 2.d4 d5 3.e5 c5 4.c3 Nc6 5.Nf3 Qb6 6.a3",
            "1.e4 c5 2.c3 Nf6 3.e5 Nd5 4.d4 cxd4 5.Nf3 Nc6 6.cxd4",
            "1.e4 c6 2.d4 d5 3.e5 Bf5 4.Nf3 e6 5.Be2 c5 6.Be3"],
           "Develop quickly and fight for the centre. Against the French and Caro-Kann, play e5 and gain space; "
           "against the Sicilian, the Alapin (2.c3) builds a big centre with little theory.",
           "medium", related=("French Defense",),
           fit_note="You know the French pawn chain from Black's side. The Advance French gives you the other side of the same structure.",
           style=("open", "active")),
    ],
    ("", "d2d4"): [
        _s("London System",
           ["1.d4 d5 2.Bf4 Nf6 3.e3 e6 4.Nf3 c5 5.c3 Nc6 6.Nbd2 Bd6 7.Bg3",
            "1.d4 Nf6 2.Bf4 g6 3.e3 Bg7 4.Nf3 O-O 5.Be2 d6 6.h3",
            "1.d4 d5 2.Bf4 c5 3.e3 Nc6 4.c3 Qb6 5.Qb3 c4 6.Qc2"],
           "The same setup almost every game: d4, Bf4, e3, Nf3, c3, Nbd2, Bd3. Aim for an e4 break or a kingside attack with Ne5.",
           "low", related=("Queen's Pawn Game",), style=("solid", "system")),
        _s("Queen's Gambit",
           ["1.d4 d5 2.c4 e6 3.Nc3 Nf6 4.Bg5 Be7 5.e3 O-O 6.Nf3",
            "1.d4 d5 2.c4 c6 3.Nf3 Nf6 4.e3 Bf5 5.Nc3 e6",
            "1.d4 Nf6 2.c4 e6 3.Nf3 d5 4.Nc3 Be7 5.Bf4"],
           "Put pressure on d5 with c4, then play for the minority attack (b4-b5) or e4. Gives you more central play than the London.",
           "high", related=("Queen's Gambit Declined", "French Defense"),
           fit_note="The Queen's Gambit Declined pawn structure (e6/d5) is the same one you play in the French.",
           style=("classical", "positional")),
    ],
    ("", "g1f3"): [
        _s("King's Indian Attack",
           ["1.Nf3 d5 2.g3 Nf6 3.Bg2 e6 4.O-O Be7 5.d3 O-O 6.Nbd2 c5 7.e4",
            "1.Nf3 c5 2.g3 Nc6 3.Bg2 g6 4.O-O Bg7 5.d3 e6 6.e4 Nge7"],
           "Set up Nf3, g3, Bg2, O-O, d3, Nbd2, e4 against nearly anything. Then push e5 and attack the king.",
           "low", related=("French Defense",),
           fit_note="The King's Indian Attack is a classic weapon against French setups. You know Black's plans from playing them yourself.",
           style=("system", "kingside attack")),
    ],
    ("", "c2c4"): [
        _s("English Opening",
           ["1.c4 e5 2.Nc3 Nf6 3.g3 d5 4.cxd5 Nxd5 5.Bg2 Nb6 6.Nf3 Nc6 7.O-O",
            "1.c4 c5 2.Nc3 Nc6 3.g3 g6 4.Bg2 Bg7 5.Nf3"],
           "Control d5 from the flank, fianchetto the king's bishop, and expand on the queenside.",
           "medium", style=("positional",)),
    ],
    # ------------------------------------------------------------------ Black vs 1.e4
    ("e2e4", "e7e6"): [
        _s("French Defense",
           ["1.e4 e6 2.d4 d5 3.Nc3 Nf6 4.e5 Nfd7 5.f4 c5 6.Nf3 Nc6 7.Be3",
            "1.e4 e6 2.d4 d5 3.e5 c5 4.c3 Nc6 5.Nf3 Qb6 6.a3 c4",
            "1.e4 e6 2.d4 d5 3.Nd2 c5 4.Ngf3 cxd4 5.exd5 Qxd5 6.Bc4 Qd6"],
           "Strike back with ...c5 and ...f6 against White's pawn chain, and find a good square for the light-squared bishop.",
           "medium", related=("French Defense",), style=("solid", "counterattack")),
    ],
    ("e2e4", "c7c6"): [
        _s("Caro-Kann Defense",
           ["1.e4 c6 2.d4 d5 3.Nc3 dxe4 4.Nxe4 Bf5 5.Ng3 Bg6 6.h4 h6 7.Nf3 Nd7",
            "1.e4 c6 2.d4 d5 3.e5 Bf5 4.Nf3 e6 5.Be2 c5 6.Be3",
            "1.e4 c6 2.d4 d5 3.exd5 cxd5 4.Bd3 Nc6 5.c3 Nf6"],
           "Like the French, you challenge e4 with ...d5, but the light-squared bishop gets out first (...Bf5) before ...e6.",
           "medium", related=("French Defense",),
           fit_note="Same ...d5 strike as the French, with similar Advance structures, but without the problem light-squared bishop.",
           style=("solid",)),
    ],
    ("e2e4", "c7c5"): [
        _s("Sicilian Defense: Kan / Taimanov (...e6 systems)",
           ["1.e4 c5 2.Nf3 e6 3.d4 cxd4 4.Nxd4 a6 5.Bd3 Nf6 6.O-O Qc7",
            "1.e4 c5 2.Nf3 e6 3.d4 cxd4 4.Nxd4 Nc6 5.Nc3 Qc7",
            "1.e4 c5 2.c3 e6 3.d4 d5 4.e5 Nc6 5.Nf3 Qb6"],
           "A flexible ...e6/...a6/...Qc7 setup. Sharper and more unbalanced than the French, with play on the half-open c-file.",
           "high", related=("French Defense",),
           fit_note="...e6 Sicilians give French-like structures, and 2.c3 can even turn into the Advance French.",
           style=("dynamic", "counterattack")),
    ],
    ("e2e4", "e7e5"): [
        _s("Open Games (1...e5)",
           ["1.e4 e5 2.Nf3 Nc6 3.Bb5 a6 4.Ba4 Nf6 5.O-O Be7 6.Re1 b5 7.Bb3 d6",
            "1.e4 e5 2.Nf3 Nc6 3.Bc4 Bc5 4.c3 Nf6 5.d3 d6",
            "1.e4 e5 2.Nf3 Nc6 3.d4 exd4 4.Nxd4 Nf6 5.Nxc6 bxc6 6.e5 Qe7"],
           "Classical development and central pawns. Many White gambits (King's Gambit, Evans, Scotch) to prepare for.",
           "high", style=("classical", "open")),
    ],
    ("e2e4", "d7d5"): [
        _s("Scandinavian Defense",
           ["1.e4 d5 2.exd5 Qxd5 3.Nc3 Qa5 4.d4 Nf6 5.Nf3 c6 6.Bc4 Bf5",
            "1.e4 d5 2.exd5 Qxd5 3.Nc3 Qd6 4.d4 Nf6 5.Nf3 a6"],
           "Take on d5 right away. Same structure every game: ...c6, ...Bf5 and a solid Caro-Kann-like position.",
           "low", style=("solid", "system")),
    ],
    # ------------------------------------------------------------------ Black vs 1.d4
    ("d2d4", "e7e6"): [
        _s("1...e6: stay in French / QGD structures",
           ["1.d4 e6 2.c4 d5 3.Nc3 Nf6 4.Bg5 Be7",
            "1.d4 e6 2.e4 d5 3.Nc3 Nf6",
            "1.d4 e6 2.Nf3 d5 3.Bf4 Nf6 4.e3 c5 5.c3 Nc6"],
           "A flexible move order. 2.e4 gives a French, and 2.c4 lets you choose a QGD (...d5) or a Dutch (...f5).",
           "medium", related=("French Defense", "Queen's Gambit Declined"),
           fit_note="Keeps you in the e6/d5 structures you already play in the French.",
           style=("solid",)),
    ],
    ("d2d4", "d7d5"): [
        _s("Queen's Gambit Declined",
           ["1.d4 d5 2.c4 e6 3.Nc3 Nf6 4.Bg5 Be7 5.e3 O-O 6.Nf3 h6 7.Bh4 b6",
            "1.d4 d5 2.Bf4 c5 3.e3 Nc6 4.c3 Qb6 5.Qb3 c4 6.Qc2",
            "1.d4 d5 2.c4 e6 3.Nf3 Nf6 4.g3 Be7 5.Bg2 O-O"],
           "Hold d5 with ...e6, castle, and free your position with ...c5 or ...dxc4 followed by ...e5. Against the London, hit back fast with ...c5 and ...Qb6.",
           "medium", related=("French Defense", "Queen's Gambit Declined"),
           fit_note="The same e6/d5 pawn structure as your French, so the plans carry over.",
           style=("solid", "classical")),
    ],
    ("d2d4", "g8f6"): [
        _s("Nimzo-Indian / Queen's Indian",
           ["1.d4 Nf6 2.c4 e6 3.Nc3 Bb4 4.e3 O-O 5.Bd3 d5 6.Nf3 c5",
            "1.d4 Nf6 2.c4 e6 3.Nf3 b6 4.g3 Ba6",
            "1.d4 Nf6 2.Bf4 e6 3.e3 c5 4.Nf3 Nc6"],
           "Control e4 with pieces instead of pawns. The Nimzo's ...Bb4 pins the knight and often doubles White's pawns.",
           "high", related=("French Defense",),
           fit_note="An ...e6 setup, so the structures look like your French.",
           style=("positional",)),
    ],
    ("d2d4", "c7c6"): [
        _s("Slav setup (1...c6 against everything)",
           ["1.d4 c6 2.c4 d5 3.Nf3 Nf6 4.Nc3 dxc4 5.a4 Bf5 6.e3 e6 7.Bxc4 Bb4",
            "1.d4 c6 2.c4 d5 3.Nf3 Nf6 4.e3 Bf5 5.Nc3 e6 6.Nh4 Bg6",
            "1.d4 c6 2.Bf4 d5 3.e3 Bf5 4.Bd3 Bxd3 5.Qxd3 e6 6.Nf3 Nf6",
            "1.d4 c6 2.e4 d5 3.Nc3 dxe4 4.Nxe4 Bf5"],
           "Support d5 with ...c6, develop the light-squared bishop to f5 before playing ...e6, and aim for ...e5 or ...c5 breaks. "
           "2.e4 transposes to the Caro-Kann.",
           "medium", related=("Caro-Kann Defense", "Slav Defense"),
           fit_note="The same ...c6/...d5 structure as your Caro-Kann: one set of plans against both 1.e4 and 1.d4.",
           style=("solid", "system")),
    ],
    ("d2d4", "f7f5"): [
        _s("Dutch Defense: Stonewall",
           ["1.d4 f5 2.c4 Nf6 3.g3 e6 4.Bg2 d5 5.Nf3 c6 6.O-O Bd6",
            "1.d4 f5 2.Bf4 Nf6 3.e3 e6 4.Nf3 d5",
            "1.d4 f5 2.e4 fxe4 3.Nc3 Nf6 4.Bg5 e6"],
           "Pawns on c6, d5, e6 and f5, a knight on e4, and a kingside attack. Know the Staunton Gambit (2.e4, the last line).",
           "medium", related=("French Defense", "Dutch Defense"),
           fit_note="The Stonewall uses the same e6/d5 light-square pawn chain as your French.",
           style=("attacking", "system")),
    ],
    # ------------------------------------------------------------------ Black vs 1.c4
    ("c2c4", "e7e6"): [
        _s("1...e6 into QGD structures",
           ["1.c4 e6 2.Nc3 d5 3.d4 Nf6 4.Bg5 Be7",
            "1.c4 e6 2.Nf3 d5 3.g3 Nf6 4.Bg2 Be7 5.O-O O-O"],
           "Play ...d5 and develop normally. You get the same structures as against 1.d4.",
           "medium", related=("French Defense", "Queen's Gambit Declined"),
           fit_note="Leads to the e6/d5 structures you know from the French.", style=("solid",)),
    ],
    ("c2c4", "e7e5"): [
        _s("Reversed Sicilian (1...e5)",
           ["1.c4 e5 2.Nc3 Nf6 3.Nf3 Nc6 4.g3 d5 5.cxd5 Nxd5",
            "1.c4 e5 2.g3 Nf6 3.Bg2 c6 4.Nf3 e4 5.Nd4 d5"],
           "Take the centre with ...e5 and ...d5. Like an Open Sicilian with colours reversed and an extra tempo for White.",
           "medium", style=("active",)),
    ],
    # ------------------------------------------------------------------ Black vs 1.Nf3
    ("g1f3", "d7d5"): [
        _s("1...d5 classical setup",
           ["1.Nf3 d5 2.g3 Nf6 3.Bg2 e6 4.O-O Be7 5.d3 O-O",
            "1.Nf3 d5 2.c4 e6 3.d4 Nf6 4.Nc3 Be7",
            "1.Nf3 d5 2.d4 Nf6 3.Bf4 e6 4.e3 c5"],
           "Claim the centre with ...d5, then ...e6 and ...Be7. Simple and solid against all of White's systems.",
           "low", related=("French Defense", "Queen's Gambit Declined"),
           fit_note="The e6/d5 structure from your French again.", style=("solid",)),
    ],
    ("g1f3", "g8f6"): [
        _s("1...Nf6 flexible",
           ["1.Nf3 Nf6 2.c4 e6 3.Nc3 d5 4.d4 Be7",
            "1.Nf3 Nf6 2.g3 d5 3.Bg2 e6 4.O-O Be7"],
           "Mirror White's development and decide the structure later.",
           "low", related=("French Defense",), fit_note="Easily reaches ...e6/...d5 structures.", style=("flexible",)),
    ],
}


def _validate() -> None:
    for (path, move), setups in CATALOG.items():
        prefix = path.split() + [move]
        for s in setups:
            assert s.load in LOAD_SCORE, s.name
            for line in s.lines:
                board = chess.Board()
                for tok in line.split():
                    san = tok.split(".")[-1]
                    if san:
                        board.push_san(san)   # raises on an illegal or mistyped move
                played = [m.uci() for m in board.move_stack[: len(prefix)]]
                assert played == prefix, f"{s.name}: line '{line}' does not start with {prefix}"


_validate()
