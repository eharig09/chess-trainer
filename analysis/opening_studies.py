"""Annotated opening studies: chapters of moves with comments, variations and arrows, read from PGN.

Two kinds:
  built-in  written for my repertoire (1...c6: the Caro-Kann and the Slav setup). Every move is checked for
            legality by the tests; the main lines were checked with Stockfish when they were written.
  imported  any Lichess study (by its link) or pasted PGN, kept in `opening_studies`. Lichess's own
            annotations come along: comments, !/?/!? glyphs, variations and [%cal]/[%csl] arrows and squares.

A chapter becomes the same tree the analysis boards use (lib/lines.ts): {uci, san, comment, glyph, children},
children[0] the main line, with arrows and marked squares per position under `shapes` (key: the UCI path).
"""
from __future__ import annotations

import io
import json
import re
import urllib.error
import urllib.request
from functools import lru_cache

import chess
import chess.pgn

SCHEMA = """
CREATE TABLE IF NOT EXISTS opening_studies (
    id INTEGER PRIMARY KEY,
    title TEXT NOT NULL,
    source TEXT NOT NULL,              -- 'lichess' | 'pgn'
    url TEXT,
    pgn TEXT NOT NULL,
    created_at TEXT DEFAULT (datetime('now'))
);
"""
MAX_PGN = 2_000_000
NAG_GLYPH = {1: "!", 2: "?", 3: "!!", 4: "??", 5: "!?", 6: "?!"}
COMMAND = re.compile(r"\[%[^\]]*\]")
STUDY_URL = re.compile(r"lichess\.org/study/([A-Za-z0-9]{8})(?:/([A-Za-z0-9]{8}))?")


# ----------------------------------------------------------------------------------------- PGN -> tree
def _clean(comment: str) -> str:
    return re.sub(r"\s+", " ", COMMAND.sub("", comment or "")).strip()


def _shapes(node) -> list[dict]:
    out = []
    for a in node.arrows():
        s = {"from": chess.square_name(a.tail), "color": a.color if a.color in ("green", "red", "blue", "yellow") else "green"}
        if a.head != a.tail:
            s["to"] = chess.square_name(a.head)
        out.append(s)
    return out


def chapter_of(game: chess.pgn.Game) -> dict:
    h = game.headers
    title = h.get("ChapterName") or (h.get("Event", "").split(": ", 1)[-1] if ": " in h.get("Event", "") else "")
    if not title or title == "?":
        title = h.get("Event") if h.get("Event") not in (None, "?", "") else f"{h.get('White', '?')} – {h.get('Black', '?')}"
    orient = (h.get("Orientation") or "").lower()
    shapes: dict[str, list[dict]] = {}
    if s := _shapes(game):
        shapes[""] = s

    def walk(node, path: list[str]) -> list[dict]:
        kids = []
        for v in node.variations:
            p = [*path, v.move.uci()]
            k = {"uci": v.move.uci(), "san": node.board().san(v.move), "children": walk(v, p)}
            if c := _clean(v.comment):
                k["comment"] = c
            if g := next((NAG_GLYPH[n] for n in sorted(v.nags) if n in NAG_GLYPH), None):
                k["glyph"] = g
            if s := _shapes(v):
                shapes[" ".join(p)] = s
            kids.append(k)
        return kids

    tree = {"children": walk(game, [])}
    if shapes:
        tree["shapes"] = shapes
    return {"title": title.strip(), "color": orient if orient in ("white", "black") else None,
            "start_fen": game.board().fen(), "intro": _clean(game.comment), "tree": tree}


def parse(pgn: str) -> list[dict]:
    """Chapters with at least one move (or an intro) from a PGN text."""
    fh, out = io.StringIO(pgn), []
    while (g := chess.pgn.read_game(fh)) is not None:
        if g.errors:
            raise ValueError(f"PGN error: {g.errors[0]}")
        ch = chapter_of(g)
        if ch["tree"]["children"] or ch["intro"]:
            out.append(ch)
    return out


def study_title(pgn: str) -> str | None:
    m = re.search(r'\[StudyName "([^"]+)"\]', pgn) or re.search(r'\[Event "([^":]+):', pgn)
    return m.group(1).strip() if m else None


# ----------------------------------------------------------------------------------------- built-in studies
BUILTIN: list[dict] = [
    {"id": "caro-kann", "title": "The Caro-Kann: 1.e4 c6", "color": "black",
     "about": "Your answer to 1.e4. Ideas first: where the pieces go, the pawn breaks and the plans in each main line.",
     "pgn": r"""
[ChapterName "Classical: 4...Bf5"]
[Orientation "black"]

{ The main line. Black brings the light-squared bishop out to f5 before playing ...e6, so it never gets
locked in behind its own pawns (the problem bishop of the French Defence). The price: White gains time
chasing it with Ng3, h4 and h5. }
1. e4 c6 { Prepares ...d5. If White ever takes on d5, Black takes back with the c-pawn and keeps a pawn in
the centre. } 2. d4 d5 3. Nc3 { The most popular move. 3.e5 is the Advance and 3.exd5 the Exchange: see
the next chapters. } (3. f3 { The Fantasy Variation: White wants to take back on e4 with a pawn. } 3... e6
{ Solid. Black follows with ...Bb4 or ...c5 and keeps the centre closed until the pieces are out. } 4. Nc3
Bb4) 3... dxe4 4. Nxe4 Bf5 { [%cal Gc8f5] Develops the bishop with a gain of time on the knight. } 5. Ng3
Bg6 6. h4 { White runs the h-pawn at the bishop to gain space on the kingside. } (6. Nf3 Nd7 7. h4 h6
{ The same position as the main line, by a different move order. }) 6... h6 { [%cal Gh7h6] The standard
reply: it frees h7 for the bishop and stops the pawn going on to h6. } 7. Nf3 Nd7 { [%csl Re5]
Stops Ne5, which would hit the bishop and the f7 square. } 8. h5 Bh7 9. Bd3 Bxd3 { Black is happy to
trade: White's bishop was aimed at the king, and Black's pawns will stand on light squares anyway. }
10. Qxd3 e6 { Only now ...e6: the bishop is already outside the pawn chain. } 11. Bd2 Ngf6 12. O-O-O Be7
13. Kb1 O-O { [%cal Gc6c5,Gd8c7] Black's plans: ...c5 to attack d4, ...Qc7, and the rooks to d8 and c8.
Later the h5 pawn can become a target. White usually attacks with Ne4, Qe2 and g4–g5. } *

[ChapterName "Advance: 3.e5 Bf5"]
[Orientation "black"]

{ White grabs space with e5 and closes the centre. The pawn structure looks like a French Defence, but Black's
light-squared bishop gets out first. Black's whole game is about attacking d4, the base of White's pawn chain. }
1. e4 c6 2. d4 d5 3. e5 Bf5 { [%cal Gc8f5] Out before ...e6. } 4. Nf3 { The quiet Short system: White
develops and castles. } (4. Nc3 e6 5. g4 Bg6 6. Nge2 c5 { The sharp line: White throws the kingside pawns
at the bishop, and Black hits back in the centre at once. }) (4. Bd3 Bxd3 5. Qxd3 e6 { Trading bishops
suits Black: it was White's good bishop (White's pawns are on dark squares). Next come ...c5 and ...Qb6. })
4... e6 5. Be2 c5 { [%cal Gc5d4] The key break: attack d4. } 6. Be3 cxd4 7. Nxd4 Ne7 { The knight heads
for f5 or g6, where it hits d4 and e5; the other knight comes to c6. } 8. O-O Nbc6 { [%csl Gd4,Ge5]
Black's plans: ...Nxd4, ...Qb6 against b2 and d4, ...Ng6 against e5, and ...a6 with ...Qc7. Equal, and
easy to play. } *

[ChapterName "Exchange and Panov: 3.exd5"]
[Orientation "black"]

{ After 3.exd5 cxd5 the pawns are symmetrical, but Black has the half-open c-file. White either plays
quietly (the Exchange Variation) or sharply with c4 (the Panov Attack), which leads to an isolated d-pawn. }
1. e4 c6 2. d4 d5 3. exd5 cxd5 4. Bd3 { The Exchange Variation: White aims the bishop at h7 and plans c3,
Bf4 and Qb3. } (4. c4 { The Panov Attack: White accepts an isolated pawn on d4 for quick development and
attacking chances. } 4... Nf6 5. Nc3 e6 6. Nf3 Be7 7. cxd5 Nxd5 { [%csl Gd5,Rd4] Black blockades the
isolated pawn with a knight on d5. Plans: trade pieces (the pawn gets weaker as pieces come off), keep a
piece on d5, and later pile up on d4. } 8. Bd3 Nc6 9. O-O O-O 10. Re1 { White's plans: Ne5, a kingside
attack, and the d4–d5 break. }) 4... Nc6 5. c3 Nf6 6. Bf4 Bg4 { Develop the bishop actively before ...e6
shuts it in. } 7. Qb3 { [%cal Rb3b7] Hits b7. } 7... Qd7 { Defends b7. 7...Na5 is also played. } 8. Nd2
e6 9. Ngf3 Bxf3 10. Nxf3 Bd6 { Offers to trade White's active bishop on f4. } 11. Bxd6 Qxd6 12. O-O
O-O 13. Rae1 Rab8 { [%cal Gb7b5,Gb5b4] The minority attack: ...b5 and ...b4 to leave White with a weak
pawn on c3 or d4. White looks for play on the kingside with Ne5 and f4. } *

[ChapterName "White avoids 2.d4"]
[Orientation "black"]

{ Not every opponent plays 2.d4. Against the slower lines Black still plays ...d5 and is comfortable. }
1. e4 c6 2. Nc3 (2. Nf3 d5 3. Nc3 { The same as the main line. }) (2. c4 d5 3. exd5 cxd5 4. cxd5 Nf6
{ Black wins the pawn back with ...Nxd5 or ...Qxd5. }) (2. d3 d5 3. Nd2 e5 { Against a quiet King's
Indian set-up Black takes the centre with ...e5. } 4. Ngf3 Bd6) 2... d5 3. Nf3 { The Two Knights
Variation. } 3... Bg4 { [%cal Gc8g4] Pins the knight; Black is happy to trade it. } 4. h3 Bxf3 5. Qxf3 e6
6. d3 Nf6 7. Bd2 Nbd7 { [%cal Gf8c5,Gd5d4] White has the bishop pair, but the position is closed. Black
plans ...Bc5 or ...Be7, ...Qb6 or ...Qc7, and sometimes ...d4 to gain space. } *
"""},
    {"id": "slav", "title": "The Slav set-up: 1.d4 c6", "color": "black",
     "about": "Your answer to 1.d4 and other first moves: ...c6 and ...d5, with the bishop out to f5 before ...e6.",
     "pgn": r"""
[ChapterName "Main Slav: 2.c4 d5 3.Nf3"]
[Orientation "black"]

{ The Slav: d5 is held by a pawn on c6, and the c8-bishop can still come out to f5 or g4 before ...e6. }
1. d4 c6 2. c4 d5 3. Nf3 Nf6 4. Nc3 (4. e3 Bf5 { [%cal Gc8f5] Out before ...e6. } 5. Nc3 e6 6. Nh4 Bg6
7. Nxg6 hxg6 { White gets the bishop pair; Black a half-open h-file and a very solid position. }) 4... dxc4
{ Black takes the pawn and plans ...Bf5. White usually wins it back, but has to spend time on it. } 5. a4 { Stops ...b5, which would
hold on to the pawn. } 5... Bf5 6. e3 e6 7. Bxc4 Bb4 { [%cal Gb4c3] Pins the knight, so e4 is hard to
play. } 8. O-O Nbd7 9. Qe2 Bg6 { [%cal Ge6e5,Gc6c5] Black's plans: ...O-O, then ...e5 or ...c5 to free
the position. } *

[ChapterName "Exchange Slav: 3.cxd5"]
[Orientation "black"]

{ White releases the tension. The pawns are symmetrical and the c-file is open. Black is fine by copying
White while it is safe, and getting the bishop out before ...e6. }
1. d4 c6 2. c4 d5 3. cxd5 cxd5 4. Nc3 Nf6 5. Bf4 Nc6 6. e3 Bf5 7. Nf3 e6 { [%cal Ga8c8] Plans: ...Bd6
or ...Be7, ...O-O and the rook to c8. Watch out for Qb3 hitting b7, and for Bb5 pinning the knight. } *

[ChapterName "London System: 2.Bf4"]
[Orientation "black"]

{ Against the London, Black plays the same set-up as in the Slav: ...d5, ...Bf5 before ...e6. }
1. d4 c6 2. Bf4 d5 3. e3 Bf5 { [%cal Gc8f5] Mirror White: bishop out first. } 4. Bd3 Bxd3 { Trading
removes White's best attacking piece. } 5. Qxd3 e6 6. Nf3 Nf6 7. Nbd2 Nbd7 8. O-O Be7 { [%cal Gd8b6,Gc6c5]
Plans: ...O-O, then ...c5 or ...Qb6 against b2. Equal and easy to play. } *

[ChapterName "Other move orders"]
[Orientation "black"]

{ 1...c6 works against everything: often the game transposes to the Caro-Kann or the Slav. }
1. d4 c6 2. e4 { Now it's a Caro-Kann: see that study. } (2. Nf3 d5 3. c4 Nf6 { The Slav, by another move
order. }) 2... d5 3. Nc3 dxe4 4. Nxe4 Bf5 *
"""},
    {"id": "london", "title": "The London System: 1.d4 and 2.Bf4", "color": "white",
     "about": "Your White repertoire: the same set-up against almost everything (d4, Bf4, e3, Nf3, c3, Nbd2, Bd3), "
              "and what to do when Black hits back early with ...c5 and ...Qb6.",
     "pgn": r"""
[ChapterName "Main set-up: 1...d5 2.Bf4 Nf6"]
[Orientation "white"]

{ The London is a system: White puts the pieces on the same squares almost every game, so there is little
theory to learn. The pawns on c3, d4 and e3 make a solid triangle, the dark-squared bishop sits outside it on
f4 or g3, and the knights go to f3 and d2. The plans: a kingside attack with Ne5 and the bishop on d3, or the
e3–e4 break to open the centre. }
1. d4 d5 2. Bf4 { [%cal Gc1f4] The bishop comes out first: once e3 is played it would be shut in. } 2... Nf6
3. e3 e6 4. Nf3 c5 { Black's most active set-up: the c-pawn hits d4. } 5. c3 { [%csl Gc3,Gd4,Ge3] The
triangle. If Black takes on d4, White takes back with a pawn and the centre stays solid. } 5... Nc6
6. Nbd2 { [%cal Gd2e4] The knight goes to d2, not c3: c3 is the pawn's square, and from d2 the knight
supports the e3–e4 break. } 6... Bd6 { Black offers to trade bishops. } 7. Bg3 { [%cal Gf4g3] Keep the
bishop. Taking on d6 would only help Black's queen into play. If Black takes on g3, hxg3 opens the h-file
for White's rook. } 7... O-O 8. Bd3 { [%cal Gd3h7] Aimed at h7, Black's castled king. } 8... b6 9. Qe2
{ The queen lines up behind e4. Playing 9.e4 at once is also strong. } 9... Bb7 10. e4 { [%cal Ge3e4]
The break. The centre opens while White's pieces are ready, and White castles next (short, or long for a
sharper game). } *

[ChapterName "Black copies: ...Bf5 and ...Nc6"]
[Orientation "white"]

{ Many players answer the London by copying it: ...d5, ...Bf5, ...e6. When the bishop leaves c8, the b7 pawn
loses its defender and d5 has one less guard. That is the moment for c4. }
1. d4 d5 2. Bf4 Bf5 (2... Nc6 { Another popular reply: the knight blocks the c-pawn, so Black can't hit
d4 with ...c5. } 3. e3 Bf5 (3... f6 { Black wants ...e5. } 4. Nf3 e5? 5. dxe5 fxe5 6. Nxe5! Nxe5 7. Bxe5
{ [%csl Ge5] The bishop on f4 and the knight on f3 both hit e5, so the pawn falls. White is a pawn up. })
4. c4 { [%cal Gc4d5] With the c-pawn blocked, c4 hits d5 and opens the c-file. } 4... e6 5. Nc3 Nf6 6. Nf3
Bb4 7. Rc1 { [%cal Gc1c6] The rook goes to the c-file, facing the knight on c6 and the c7 pawn once the
file opens with cxd5. } 7... O-O { White is a little better and plays Bd3 or Be2 and castles. })
3. e3 e6 4. c4 { [%cal Gc4d5,Gd1b3] The key idea. Pressure on d5, and Qb3 against b7 is in the air. The
quiet 4.Bd3 (trading bishops) is fine too, but gives Black an easy game. } 4... Nf6 (4... Bb4+ 5. Nc3 Nf6
6. Nf3 { The same position as the main line. }) 5. Nc3 Bb4 { [%cal Gb4c3] The pin stops the knight from
helping in the centre. } 6. Nf3 O-O 7. Be2 c5 8. O-O { Both kings are safe and the centre is tense.
White's plans: Qb3 against b7, Rc1 and dxc5 to open lines for the pieces. } *

[ChapterName "...c5 and ...Qb6: the b2 pawn"]
[Orientation "white"]

{ The most testing way to meet the London: Black hits d4 with ...c5 and brings the queen to b6, where it attacks
b2, the pawn the bishop on f4 left behind. Know these ideas and the London stays easy to play. }
1. d4 d5 2. Bf4 c5 3. e3 Nc6 (3... Qb6?! { Too early. } 4. Nc3! { Counter-attack: White offers b2. }
4... Qxb2? 5. Nxd5 { [%cal Gd5c7] Threatens Nc7+, forking the king and the a8 rook. White is winning. })
4. c3 { [%csl Gd4] c3 holds d4 and gives the queen the b3 square. } 4... Qb6 { [%cal Rb6b2] Hits b2. }
5. Qb3 { [%cal Gb3b6] Meet queen with queen. } 5... c4 { Black gains space on the queenside and pushes the
queen back, but the c-pawn no longer supports d5 or hits d4. } (5... Qxb3 6. axb3 { [%cal Ga1a7] Trading
suits White: the a-file opens for the rook, and the b3 pawn covers c4. }) 6. Qc2
{ [%cal Gc2e4] The queen keeps an eye on e4: the plan is Nd2 and the e3–e4 break against d5. } 6... Nf6
(6... e5!? { The sharpest try. } 7. dxe5 Bf5 8. Qc1 { Black has active pieces for the pawn: roughly equal
and sharp. Calm development and castling come next. }) 7. Nd2 { [%cal Ge3e4,Gb2b3] Next e4, and later b3 to
attack the c4 pawn. White is better. } *

[ChapterName "Against 1...Nf6"]
[Orientation "white"]

{ Against 1...Nf6 the London is the same: Bf4, e3, Nf3, Be2 or Bd3, h3, castle. Two habits matter: play h3 so the
bishop has a retreat on h2, and keep it on the board. }
1. d4 Nf6 2. Bf4 g6 (2... d5 3. e3 { Back to chapter 1. }) (2... e6 3. e3 c5 4. c3 b6 5. Nd2 Bb7 6. Ngf3
Be7 7. h3 { [%cal Gf4h2] Before Bd3: otherwise ...Nh5 hits the bishop, and it has no good square to go
to. } 7... O-O 8. Bd3 { The usual set-up. Next comes O-O, then Qe2 and e4. }) (2... c5 3. e3 Qb6 4. Nc3
{ The same idea as against 1...d5. } 4... Qxb2 5. Nb5 { [%cal Gb5c7] Here there is no d5 pawn to win, so
...Qxb2 is a real gambit: Black must deal with Nc7+, and White gets fast development for the pawn. })
3. e3 Bg7 { The King's Indian set-up. } 4. Nf3 O-O 5. Be2 d6 6. h3 { [%cal Gf4h2] A London habit: the
bishop gets h2 to retreat to, and ...Ng4 or ...Bg4 is stopped. } 6... Nbd7 7. O-O { Black's plan is
...e5. Meet it by keeping the bishop (Bh2: that is why h3 was played) and holding the centre with c3 and
Nbd2. } *

[ChapterName "Other first moves"]
[Orientation "white"]

{ Short answers to the rarer replies, starting with the Englund Gambit, which is all about one trap. }
1. d4 e5 { The Englund Gambit. } (1... e6 2. Bf4 d5 3. e3 { Back to chapter 1 or 3. }) (1... c5 2. d5
{ Against 1...c5, push past it: d5 gains space. } 2... e5 3. e4 d6 4. Nc3 Nf6 5. Nf3 Be7 6. Be2
{ A Benoni-type structure. Develop, castle, and keep the space advantage. }) (1... f5 { The Dutch. }
2. Bf4 Nf6 3. e3 e6 4. Nf3 b6 5. Bd3 Bb7 6. Nbd2 Be7 7. O-O { The usual London set-up. The fight is
over e4: Nbd2 and Bd3 both eye it, and later Ne5 or c4 comes. }) 2. dxe5 Nc6 3. Nf3 Qe7 4. Bf4 Qb4+
5. Bd2 Qxb2 { [%cal Rb2b1] Black has won the pawn back, and the knight on b1 is attacked. } 6. Nc3!
{ Develops and defends. } (6. Bc3? Bb4! 7. Qd2?? Bxc3 8. Qxc3 Qc1# { The famous Englund trap. })
6... Bb4 7. Rb1 Qa3 8. Rb3 Qa5 9. e4 { Material is level, but White is far ahead in development and
Black's queen is out on a limb. Develop the bishop, castle, and attack. } *
"""},
]


@lru_cache(maxsize=None)
def builtin_chapters(sid: str) -> tuple:
    b = next(x for x in BUILTIN if x["id"] == sid)
    return tuple(json.dumps(c) for c in parse(b["pgn"]))


# ----------------------------------------------------------------------------------------- storage
def study_list(con) -> list[dict]:
    out = [{"id": f"b-{b['id']}", "title": b["title"], "about": b["about"], "source": "built-in", "url": None,
            "color": b["color"], "chapters": [json.loads(c)["title"] for c in builtin_chapters(b["id"])]}
           for b in BUILTIN]
    for r in con.execute("SELECT id, title, source, url, pgn FROM opening_studies ORDER BY id DESC"):
        try:
            chs = parse(r["pgn"])
        except ValueError:
            continue
        out.append({"id": f"i-{r['id']}", "title": r["title"], "about": None, "source": r["source"], "url": r["url"],
                    "color": next((c["color"] for c in chs if c["color"]), None), "chapters": [c["title"] for c in chs]})
    return out


def get(con, sid: str) -> dict | None:
    if sid.startswith("b-"):
        b = next((x for x in BUILTIN if x["id"] == sid[2:]), None)
        if not b:
            return None
        chs = [json.loads(c) for c in builtin_chapters(b["id"])]
        return {"id": sid, "title": b["title"], "about": b["about"], "source": "built-in", "url": None, "chapters": chs}
    if sid.startswith("i-") and sid[2:].isdigit():
        r = con.execute("SELECT * FROM opening_studies WHERE id=?", (int(sid[2:]),)).fetchone()
        if r:
            return {"id": sid, "title": r["title"], "about": None, "source": r["source"], "url": r["url"],
                    "chapters": parse(r["pgn"])}
    return None


def fetch_lichess(url: str, token: str | None = None) -> str:
    """The PGN of a Lichess study (all chapters) or one chapter, from its link."""
    m = STUDY_URL.search(url)
    if not m:
        raise ValueError("That isn't a Lichess study link (lichess.org/study/…).")
    api = f"https://lichess.org/api/study/{m.group(1)}" + (f"/{m.group(2)}" if m.group(2) else "") + ".pgn"
    headers = {"Accept": "application/x-chess-pgn", "User-Agent": "chess-trainer-local"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    try:
        with urllib.request.urlopen(urllib.request.Request(api + "?comments=true&variations=true&clocks=false&orientation=true",
                                                           headers=headers), timeout=30) as r:
            return r.read(MAX_PGN + 1).decode("utf-8")
    except urllib.error.HTTPError as e:
        raise ValueError("Lichess didn't find that study. Is it private?" if e.code in (403, 404)
                         else f"Lichess answered {e.code}.") from e
    except (urllib.error.URLError, TimeoutError) as e:
        raise ValueError(f"Couldn't reach Lichess: {e}") from e


def add(con, pgn: str, title: str | None, source: str, url: str | None) -> dict:
    if len(pgn) > MAX_PGN:
        raise ValueError("That PGN is too large (2 MB at most).")
    chapters = parse(pgn)
    if not chapters:
        raise ValueError("No chapters with moves in that PGN.")
    title = (title or "").strip() or study_title(pgn) or chapters[0]["title"] or "Imported study"
    cur = con.execute("INSERT INTO opening_studies (title, source, url, pgn) VALUES (?,?,?,?)", (title[:120], source, url, pgn))
    con.commit()
    return {"id": f"i-{cur.lastrowid}", "title": title, "chapters": len(chapters)}


def remove(con, sid: str) -> bool:
    if not (sid.startswith("i-") and sid[2:].isdigit()):
        return False
    n = con.execute("DELETE FROM opening_studies WHERE id=?", (int(sid[2:]),)).rowcount
    con.execute("DELETE FROM analysis_lines WHERE key LIKE ?", (f"study-{sid}-%",))   # my own lines in it
    con.commit()
    return bool(n)


# ----------------------------------------------------------------------------------------- into my repertoire
BAD_GLYPHS = {"?", "??", "?!"}


def repertoire_lines(chapter: dict) -> list[dict]:
    """The chapter's lines as repertoire lines for its side: every line of the tree, cut before a move of mine the
    study marks as a mistake (a trap shown as a warning isn't my repertoire) and ending on my own move.
    Only for chapters from the normal starting position with a side (Orientation)."""
    color = chapter.get("color")
    if not color or chapter["start_fen"].split(" ")[0] != chess.STARTING_BOARD_FEN:
        return []
    mine = 0 if color == "white" else 1          # my moves are the even (white) or odd (black) plies
    paths: list[list[dict]] = []

    def walk(node, at: list[dict]):
        if not node["children"]:
            paths.append(at)
        for k in node["children"]:
            if len(at) % 2 == mine and k.get("glyph") in BAD_GLYPHS:
                paths.append(at)                   # stop before my bad move
                continue
            walk(k, [*at, k])

    walk(chapter["tree"], [])
    out, seen = [], set()
    for p in paths:
        while p and (len(p) - 1) % 2 != mine:      # end on my move
            p = p[:-1]
        key = " ".join(k["uci"] for k in p)
        if p and key not in seen:
            seen.add(key)
            out.append({"path": key, "san_line": " ".join(k["san"] for k in p)})
    keys = [o["path"] for o in out]                # a line that is the start of a longer one adds nothing
    return [o for o in out if not any(k != o["path"] and k.startswith(o["path"] + " ") for k in keys)]


def repertoire_status(con, sid: str, chapter: int | None = None) -> dict | None:
    """The study's (or one chapter's) repertoire lines, each with whether it is already in my repertoire."""
    st = get(con, sid)
    if not st:
        return None
    idx = range(len(st["chapters"])) if chapter is None else [chapter]
    lines = []
    for ci in idx:
        if not 0 <= ci < len(st["chapters"]):
            return None
        ch = st["chapters"][ci]
        for ln in repertoire_lines(ch):
            lines.append({**ln, "color": ch["color"], "chapter": ci, "name": f"{st['title']}: {ch['title']}"[:120]})
    have = {(r["color"], r["path"]) for r in con.execute("SELECT color, path FROM repertoire")}
    for ln in lines:      # covered when my repertoire already has the line or a longer one through it
        ln["in_repertoire"] = (ln["color"], ln["path"]) in have or any(
            c == ln["color"] and p.startswith(ln["path"] + " ") for c, p in have)
    return {"lines": lines, "missing": sum(not ln["in_repertoire"] for ln in lines)}


def add_to_repertoire(con, sid: str, chapter: int | None = None) -> dict | None:
    """Adds the lines that aren't in my repertoire yet (nothing already there is changed)."""
    st = repertoire_status(con, sid, chapter)
    if st is None:
        return None
    added = 0
    for ln in st["lines"]:
        if not ln["in_repertoire"]:
            added += con.execute(
                "INSERT INTO repertoire (color, path, san_line, name, source) VALUES (?,?,?,?,'adopted') "
                "ON CONFLICT(color, path) DO NOTHING", (ln["color"], ln["path"], ln["san_line"], ln["name"])).rowcount
    con.commit()
    return {"added": added, "lines": len(st["lines"])}


# ----------------------------------------------------------------------------------------- notes by position
def notes_at(con, fen: str) -> list[dict]:
    """Study moves that reach this position (transpositions count), with their comments, for the explorer."""
    target = chess.Board(fen).epd()
    out = []
    for s in study_list(con):
        st = get(con, s["id"])
        for ci, ch in enumerate(st["chapters"]):
            try:
                board = chess.Board(ch["start_fen"])
            except ValueError:
                continue
            stack = [(ch["tree"], board, [])]
            while stack:
                node, b, path = stack.pop()
                if path and b.epd() == target:
                    nxt = [k["san"] for k in node["children"]]
                    if node.get("comment") or nxt:
                        out.append({"study_id": s["id"], "study": s["title"], "chapter": ch["title"], "ch": ci,
                                    "path": path, "comment": node.get("comment"), "glyph": node.get("glyph"), "next": nxt})
                    continue
                for k in node["children"]:
                    nb = b.copy()
                    nb.push(chess.Move.from_uci(k["uci"]))
                    stack.append((k, nb, [*path, k["uci"]]))
    # one note per chapter: the shortest way there
    seen, uniq = set(), []
    for n in sorted(out, key=lambda n: len(n["path"])):
        if (n["study_id"], n["ch"]) not in seen:
            seen.add((n["study_id"], n["ch"]))
            uniq.append(n)
    return uniq
