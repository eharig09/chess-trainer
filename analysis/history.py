"""History track (section 7 of my plan): seven eras, each studied through famous games played as
"guess the move", and a written answer to the plan's question: what changed in chess thinking?

The games are stored as master games (master_games, ids "hist-…"), so they use the same guess-the-move
player, engine scoring and plan counting as the positional-themes master games.

Move lists were checked (2026-11-24):
  - every move is legal and the final position matches the known ending (8 games end in mate);
  - Fischer–Spassky 1972, Karpov–Kasparov 1985 and Kasparov–Topalov 1999 come from the Lichess masters
    database;
  - Steinitz–von Bardeleben (irlchess Hastings 1895 archive), Lasker–Bauer, Sämisch–Nimzowitsch,
    Deep Blue–Kasparov and Botvinnik–Capablanca (Wikipedia), Spassky–Bronstein (Exeter Chess Club PGN)
    matched published scores exactly;
  - Capablanca–Tartakower: moves 34–52 match ChessBase's New York 1924 report and the opening matches a
    published column; no full published score was available to check moves 19–33.
"""
from __future__ import annotations

import io
from datetime import date, timedelta

import chess
import chess.pgn

SESSION_EVERY_DAYS = 14          # the plan: about 30 minutes every other week

UNITS = [
    {
        "n": 1, "key": "origins", "title": "Origins and development",
        "people": "Chaturanga, Persia, medieval Europe, modern rules",
        "intro": ("Chess grew out of chaturanga, played in India by around the 6th century. It travelled to Persia "
                  "(shatranj) and through the Islamic world to Europe. For centuries the queen (then the vizier) moved "
                  "only one square diagonally and the bishop jumped two squares diagonally, so games were slow. Around "
                  "the end of the 15th century, in southern Europe, the queen and bishop got their modern long-range "
                  "moves, and chess became the fast, tactical game we know."),
        "changed": ["With a powerful queen, a game can be decided early: quick development and king safety start to matter.",
                    "Openings become worth studying; Greco's notebooks (early 1600s) spread short instructive games and traps.",
                    "Tactics (checks, captures, threats) become the heart of the game."],
        "question": "How would chess change if the queen could still move only one square? What would openings look like?",
        "games": [
            {"id": "castellvi-vinyoles-1475", "white": "Francesc de Castellví", "black": "Narcís Vinyoles",
             "event": "Valencia", "year": 1475, "result": "1-0", "guess": "white", "start": 6,
             "moves": "e4 d5 exd5 Qxd5 Nc3 Qd8 Bc4 Nf6 Nf3 Bg4 h3 Bxf3 Qxf3 e6 Qxb7 Nbd7 Nb5 Rc8 Nxa7 Nb6 Nxc8 Nxc8 d4 Nd6 Bb5+ Nxb5 Qxb5+ Nd7 d5 exd5 Be3 Bd6 Rd1 Qf6 Rxd5 Qg6 Bf4 Bxf4 Qxd7+ Kf8 Qd8#",
             "why": "Recorded in the Valencian poem Scachs d'amor, it is one of the oldest known games played with the modern queen.",
             "notes": {15: ("Qxb7", "The new long-range queen grabs a pawn deep in Black's camp: unthinkable under the old rules."),
                       41: ("Qd8#", "Mate by the queen. Count how many of Black's pieces never developed.")}},
            {"id": "greco-nn-1620", "white": "Gioachino Greco", "black": "NN",
             "event": "Greco's notebooks", "year": 1620, "result": "1-0", "guess": "white", "start": 4,
             "moves": "e4 b6 d4 Bb7 Bd3 f5 exf5 Bxg2 Qh5+ g6 fxg6 Nf6 gxh7+ Nxh5 Bg6#",
             "why": "Greco wrote down short games (often against an unnamed opponent, probably partly composed) to teach traps and attacking ideas.",
             "notes": {8: ("Bxg2", "Black takes a pawn and attacks the rook on h1, but White's pieces already point at the king."),
                       9: ("Qh5+", "The queen check opens the h5–e8 diagonal: weakened light squares around the king."),
                       15: ("Bg6#", "Mate with a bishop, one move after Black took White's queen.")}},
        ],
    },
    {
        "n": 2, "key": "romantic", "title": "Romantic chess",
        "people": "Anderssen, Morphy",
        "intro": ("In the mid-19th century chess was played for beauty and attack: king's gambits, early sacrifices and "
                  "open centres. Adolf Anderssen won the first international tournament (London 1851) and played the "
                  "'Immortal' and 'Evergreen' games, both casual games. Paul Morphy, an American, beat the leading "
                  "Europeans in 1858. His attacks worked because he developed quickly and opened lines first."),
        "changed": ["Development and the initiative decide attacks: Morphy's sacrifices came after he was ahead in development.",
                    "Open lines toward the king matter more than material.",
                    "Defence was weak in this era: later players would show that many of these sacrifices could be refuted."],
        "question": "Morphy's attacks worked because of something he did before the sacrifices. What was it?",
        "games": [
            {"id": "anderssen-kieseritzky-1851", "white": "Adolf Anderssen", "black": "Lionel Kieseritzky",
             "event": "London (casual game)", "year": 1851, "result": "1-0", "guess": "white", "start": 6,
             "moves": "e4 e5 f4 exf4 Bc4 Qh4+ Kf1 b5 Bxb5 Nf6 Nf3 Qh6 d3 Nh5 Nh4 Qg5 Nf5 c6 g4 Nf6 Rg1 cxb5 h4 Qg6 h5 Qg5 Qf3 Ng8 Bxf4 Qf6 Nc3 Bc5 Nd5 Qxb2 Bd6 Bxg1 e5 Qxa1+ Ke2 Na6 Nxg7+ Kd8 Qf6+ Nxf6 Be7#",
             "why": "The 'Immortal Game': Anderssen gives away a bishop, both rooks and his queen, then mates with his three minor pieces.",
             "notes": {35: ("Bd6", "Anderssen lets Black take both rooks: his pieces are all in play, Black's are not."),
                       43: ("Qf6+", "The queen sacrifice clears the way for the final blow."),
                       45: ("Be7#", "Mate with bishop and two knights. Count the material: Black is far ahead and lost.")}},
            {"id": "anderssen-dufresne-1852", "white": "Adolf Anderssen", "black": "Jean Dufresne",
             "event": "Berlin (casual game)", "year": 1852, "result": "1-0", "guess": "white", "start": 8,
             "moves": "e4 e5 Nf3 Nc6 Bc4 Bc5 b4 Bxb4 c3 Ba5 d4 exd4 O-O d3 Qb3 Qf6 e5 Qg6 Re1 Nge7 Ba3 b5 Qxb5 Rb8 Qa4 Bb6 Nbd2 Bb7 Ne4 Qf5 Bxd3 Qh5 Nf6+ gxf6 exf6 Rg8 Rad1 Qxf3 Rxe7+ Nxe7 Qxd7+ Kxd7 Bf5+ Ke8 Bd7+ Kf8 Bxe7#",
             "why": "The 'Evergreen Game', an Evans Gambit: Black's king never escapes the centre.",
             "notes": {37: ("Rad1", "Anderssen ignores the threat to his king and brings the last rook into the attack."),
                       41: ("Qxd7+", "The queen sacrifice drags the king onto the open d-file."),
                       47: ("Bxe7#", "Mate by the bishop that has waited on a3 since move 11.")}},
            {"id": "morphy-opera-1858", "white": "Paul Morphy", "black": "Duke Karl of Brunswick and Count Isouard",
             "event": "Paris, at the opera", "year": 1858, "result": "1-0", "guess": "white", "start": 6,
             "moves": "e4 e5 Nf3 d6 d4 Bg4 dxe5 Bxf3 Qxf3 dxe5 Bc4 Nf6 Qb3 Qe7 Nc3 c6 Bg5 b5 Nxb5 cxb5 Bxb5+ Nbd7 O-O-O Rd8 Rxd7 Rxd7 Rd1 Qe6 Bxd7+ Nxd7 Qb8+ Nxb8 Rd8#",
             "why": "The 'Opera Game': the clearest lesson in development ever played. Every one of Morphy's moves brings a piece into the game.",
             "notes": {19: ("Nxb5", "Morphy gives a knight to keep the lines open while Black is still undeveloped."),
                       23: ("O-O-O", "Castling brings the rook to the pinned d7-knight: development with a threat."),
                       31: ("Qb8+", "Queen sacrifice: the knight has to take, and that opens the d-file for the rook."),
                       33: ("Rd8#", "Mate by the last developed piece.")}},
        ],
    },
    {
        "n": 3, "key": "classical", "title": "Classical chess",
        "people": "Steinitz, Lasker, Capablanca",
        "intro": ("Wilhelm Steinitz, the first official world champion (1886–1894), argued that attacks succeed only "
                  "when the position justifies them, and that a sound position can be defended. He judged positions by "
                  "small, lasting advantages: pawn structure, weak squares, the bishop pair. Emanuel Lasker (champion "
                  "1894–1921) was a practical fighter. José Raúl Capablanca (champion 1921–1927) played with great "
                  "clarity and endgame technique."),
        "changed": ["Positions are judged by their elements (weak squares, pawn structure, piece activity), not only by tactics.",
                    "Accumulate small advantages; attack when you have earned it.",
                    "Defence becomes an art: many romantic sacrifices are refuted.",
                    "Endgame technique decides games between strong players."],
        "question": "Steinitz said an attack must be justified by the position. In Steinitz–von Bardeleben, what had White built before the attack?",
        "games": [
            {"id": "lasker-bauer-1889", "white": "Emanuel Lasker", "black": "Johann Bauer",
             "event": "Amsterdam", "year": 1889, "result": "1-0", "guess": "white", "start": 16,
             "moves": "f4 d5 e3 Nf6 b3 e6 Bb2 Be7 Bd3 b6 Nc3 Bb7 Nf3 Nbd7 O-O O-O Ne2 c5 Ng3 Qc7 Ne5 Nxe5 Bxe5 Qc6 Qe2 a6 Nh5 Nxh5 Bxh7+ Kxh7 Qxh5+ Kg8 Bxg7 Kxg7 Qg4+ Kh7 Rf3 e5 Rh3+ Qh6 Rxh6+ Kxh6 Qd7 Bf6 Qxb7 Kg7 Rf1 Rab8 Qd7 Rfd8 Qg4+ Kf8 fxe5 Bg7 e6 Rb7 Qg6 f6 Rxf6+ Bxf6 Qxf6+ Ke8 Qh8+ Ke7 Qg7+ Kxe6 Qxb7 Rd6 Qxa6 d4 exd4 cxd4 h4 d3 Qxd3",
             "why": "The most famous double-bishop sacrifice: both bishops go on h7 and g7 to strip the king.",
             "notes": {29: ("Bxh7+", "First bishop sacrifice."),
                       33: ("Bxg7", "Second bishop: now the king has no pawn cover at all."),
                       39: ("Rh3+", "The rook joins and the queen falls. Lasker then converts the extra material.")}},
            {"id": "steinitz-bardeleben-1895", "white": "Wilhelm Steinitz", "black": "Curt von Bardeleben",
             "event": "Hastings", "year": 1895, "result": "1-0", "guess": "white", "start": 12,
             "moves": "e4 e5 Nf3 Nc6 Bc4 Bc5 c3 Nf6 d4 exd4 cxd4 Bb4+ Nc3 d5 exd5 Nxd5 O-O Be6 Bg5 Be7 Bxd5 Bxd5 Nxd5 Qxd5 Bxe7 Nxe7 Re1 f6 Qe2 Qd7 Rac1 c6 d5 cxd5 Nd4 Kf7 Ne6 Rhc8 Qg4 g6 Ng5+ Ke8 Rxe7+ Kf8 Rf7+ Kg8 Rg7+ Kh8 Rxh7+",
             "why": "The champion of positional play wins with a brilliant attack, built on Black's king being stuck in the centre.",
             "notes": {33: ("d5", "A pawn sacrifice to open lines while Black's king can't castle."),
                       43: ("Rxe7+", "The famous rook: Black can't take it without losing to a combination, so it keeps checking."),
                       49: ("Rxh7+", "Von Bardeleben left the hall without resigning; Steinitz then showed the audience a forced mate.")}},
            {"id": "capablanca-tartakower-1924", "white": "José Raúl Capablanca", "black": "Savielly Tartakower",
             "event": "New York", "year": 1924, "result": "1-0", "guess": "white", "start": 24,
             "moves": "d4 e6 Nf3 f5 c4 Nf6 Bg5 Be7 Nc3 O-O e3 b6 Bd3 Bb7 O-O Qe8 Qe2 Ne4 Bxe7 Nxc3 bxc3 Qxe7 a4 Bxf3 Qxf3 Nc6 Rfb1 Rae8 Qh3 Rf6 f4 Na5 Qf3 d6 Re1 Qd7 e4 fxe4 Qxe4 g6 g3 Kf8 Kg2 Rf7 h4 d5 cxd5 exd5 Qxe8+ Qxe8 Rxe8+ Kxe8 h5 Rf6 hxg6 hxg6 Rh1 Kf8 Rh7 Rc6 g4 Nc4 g5 Ne3+ Kf3 Nf5 Bxf5 gxf5 Kg3 Rxc3+ Kh4 Rf3 g6 Rxf4+ Kg5 Re4 Kf6 Kg8 Rg7+ Kh8 Rxc7 Re8 Kxf5 Re4 Kf6 Rf4+ Ke5 Rg4 g7+ Kg8 Rxa7 Rg1 Kxd5 Rc1 Kd6 Rc2 d5 Rc1 Rc7 Ra1 Kc6 Rxa4 d6",
             "why": "A classic rook ending: a rook on the seventh rank and an active king are worth more than pawns.",
             "notes": {59: ("Rh7", "The rook reaches the seventh rank and ties Black down."),
                       67: ("Bxf5", "Capablanca gives up pawns so his king can walk in."),
                       103: ("d6", "The passed pawn and the active king decide it.")}},
        ],
    },
    {
        "n": 4, "key": "hypermodern", "title": "Hypermodernism",
        "people": "Nimzowitsch, Réti",
        "intro": ("In the 1920s Aron Nimzowitsch (My System, 1925) and Richard Réti challenged classical rules. The "
                  "centre, they argued, can be controlled from a distance by pieces (often fianchettoed bishops) instead "
                  "of being occupied by pawns at once. Nimzowitsch wrote about blockading passed pawns, prophylaxis "
                  "(preventing the opponent's plans) and overprotecting key points. Openings like the Queen's Indian, "
                  "the Nimzo-Indian and the Réti came from this school."),
        "changed": ["The centre can be controlled, not just occupied; a pawn centre can become a target.",
                    "Prophylaxis: ask what the opponent wants, and stop it.",
                    "Blockade a passed pawn with a piece, ideally a knight.",
                    "Restricting the opponent's pieces can win as surely as an attack (zugzwang)."],
        "question": "In Sämisch–Nimzowitsch, White ends with no good move at all. How did Black take away White's useful moves?",
        "games": [
            {"id": "reti-tartakower-1910", "white": "Richard Réti", "black": "Savielly Tartakower",
             "event": "Vienna", "year": 1910, "result": "1-0", "guess": "white", "start": 6,
             "moves": "e4 c6 d4 d5 Nc3 dxe4 Nxe4 Nf6 Qd3 e5 dxe5 Qa5+ Bd2 Qxe5 O-O-O Nxe4 Qd8+ Kxd8 Bg5+ Kc7 Bd8#",
             "why": "Young Réti, before his hypermodern ideas, punishes a Caro-Kann (your opening!) where Black grabs material with the king in the centre.",
             "notes": {12: ("Qa5+", "Black's queen comes out early; Black's king is still in the centre."),
                       15: ("O-O-O", "Castling with an open d-file pointing at the king: development first."),
                       17: ("Qd8+", "The queen sacrifice: the king has to take."),
                       21: ("Bd8#", "Mate with bishop and rook.")}},
            {"id": "saemisch-nimzowitsch-1923", "white": "Friedrich Sämisch", "black": "Aron Nimzowitsch",
             "event": "Copenhagen", "year": 1923, "result": "0-1", "guess": "black", "start": 14,
             "moves": "d4 Nf6 c4 e6 Nf3 b6 g3 Bb7 Bg2 Be7 Nc3 O-O O-O d5 Ne5 c6 cxd5 cxd5 Bf4 a6 Rc1 b5 Qb3 Nc6 Nxc6 Bxc6 h3 Qd7 Kh2 Nh5 Bd2 f5 Qd1 b4 Nb1 Bb5 Rg1 Bd6 e4 fxe4 Qxh5 Rxf2 Qg5 Raf8 Kh1 R8f5 Qe3 Bd3 Rce1 h6",
             "why": "The 'Immortal Zugzwang Game', a Queen's Indian: White resigns with all the pieces on the board because every move loses.",
             "notes": {40: ("fxe4", "Black gives up a knight for two connected pawns and the f-file."),
                       50: ("h6", "A quiet waiting move: White is in zugzwang, every move loses material.")}},
        ],
    },
    {
        "n": 5, "key": "soviet", "title": "Soviet chess",
        "people": "Botvinnik, Tal, Petrosian, Spassky",
        "intro": ("From the 1930s the Soviet Union built chess into a state-supported system with clubs, trainers and "
                  "schools, and Soviet players held the world title from 1948 to 1972. Mikhail Botvinnik made "
                  "preparation scientific: serious opening study, published self-critical analysis, training games and "
                  "physical fitness. Mikhail Tal won with daring sacrifices, Tigran Petrosian with prophylaxis, and "
                  "Boris Spassky played every kind of position."),
        "changed": ["Preparation and honest self-analysis become part of the game: analyse your own games and publish the truth.",
                    "Training is structured: coaches, schools, theory.",
                    "Dynamic and positional play combine: a player has to handle both."],
        "question": "Botvinnik analysed his own games critically and published his mistakes. How does that match the error journal in your plan?",
        "games": [
            {"id": "botvinnik-capablanca-1938", "white": "Mikhail Botvinnik", "black": "José Raúl Capablanca",
             "event": "AVRO, Netherlands", "year": 1938, "result": "1-0", "guess": "white", "start": 16,
             "moves": "d4 Nf6 c4 e6 Nc3 Bb4 e3 d5 a3 Bxc3+ bxc3 c5 cxd5 exd5 Bd3 O-O Ne2 b6 O-O Ba6 Bxa6 Nxa6 Bb2 Qd7 a4 Rfe8 Qd3 c4 Qc2 Nb8 Rae1 Nc6 Ng3 Na5 f3 Nb3 e4 Qxa4 e5 Nd7 Qf2 g6 f4 f5 exf6 Nxf6 f5 Rxe1 Rxe1 Re8 Re6 Rxe6 fxe6 Kg7 Qf4 Qe8 Qe5 Qe7 Ba3 Qxa3 Nh5+ gxh5 Qg5+ Kf8 Qxf6+ Kg8 e7 Qc1+ Kf2 Qc2+ Kg3 Qd3+ Kh4 Qe4+ Kxh5 Qe2+ Kh4 Qe4+ g4 Qe1+ Kh5",
             "why": "Botvinnik's masterpiece: a central pawn break, then a bishop and knight sacrifice to push the e-pawn through.",
             "notes": {37: ("e4", "The central break Botvinnik had prepared with f3."),
                       59: ("Ba3", "The bishop sacrifice deflects Black's queen from the defence."),
                       61: ("Nh5+", "And a knight sacrifice: the e-pawn will queen.")}},
            {"id": "spassky-bronstein-1960", "white": "Boris Spassky", "black": "David Bronstein",
             "event": "USSR Championship, Leningrad", "year": 1960, "result": "1-0", "guess": "white", "start": 8,
             "moves": "e4 e5 f4 exf4 Nf3 d5 exd5 Bd6 Nc3 Ne7 d4 O-O Bd3 Nd7 O-O h6 Ne4 Nxd5 c4 Ne3 Bxe3 fxe3 c5 Be7 Bc2 Re8 Qd3 e2 Nd6 Nf8 Nxf7 exf1=Q+ Rxf1 Bf5 Qxf5 Qd7 Qf4 Bf6 N3e5 Qe7 Bb3 Bxe5 Nxe5+ Kh7 Qe4+",
             "why": "A King's Gambit with a romantic finish; a version of this position appears in the film From Russia with Love (1963).",
             "notes": {29: ("Nd6", "Spassky lets Black queen with check and plays for mate."),
                       31: ("Nxf7", "Ignoring the pawn on e2: the attack is faster.")}},
        ],
    },
    {
        "n": 6, "key": "fkk", "title": "Fischer, Karpov, Kasparov",
        "people": "Fischer, Karpov, Kasparov",
        "intro": ("Bobby Fischer won the world title in 1972 after years of intense preparation, breaking the Soviet "
                  "run. Anatoly Karpov (champion 1975–1985) was a master of slow squeezing play. Garry Kasparov "
                  "(champion 1985–2000) brought dynamic play and deep opening preparation with a team of seconds, and "
                  "was among the first to use computers for preparation. Chess became fully professional."),
        "changed": ["Opening preparation goes deep, and a world-title match becomes a battle of preparation and strategy.",
                    "Professional teams of seconds; databases and then computers for preparation.",
                    "Universal players: attack, defence and technique are all expected."],
        "question": "Fischer usually opened 1.e4, but in game 6 of the 1972 match he played 1.c4. Why might surprising your opponent be a strategy in a match?",
        "games": [
            {"id": "byrne-fischer-1956", "white": "Donald Byrne", "black": "Robert James Fischer",
             "event": "Rosenwald Memorial, New York", "year": 1956, "result": "0-1", "guess": "black", "start": 12,
             "moves": "Nf3 Nf6 c4 g6 Nc3 Bg7 d4 O-O Bf4 d5 Qb3 dxc4 Qxc4 c6 e4 Nbd7 Rd1 Nb6 Qc5 Bg4 Bg5 Na4 Qa3 Nxc3 bxc3 Nxe4 Bxe7 Qb6 Bc4 Nxc3 Bc5 Rfe8+ Kf1 Be6 Bxb6 Bxc4+ Kg1 Ne2+ Kf1 Nxd4+ Kg1 Ne2+ Kf1 Nc3+ Kg1 axb6 Qb4 Ra4 Qxb6 Nxd1 h3 Rxa2 Kh2 Nxf2 Re1 Rxe1 Qd8+ Bf8 Nxe1 Bd5 Nf3 Ne4 Qb8 b5 h4 h5 Ne5 Kg7 Kg1 Bc5+ Kf1 Ng3+ Ke1 Bb4+ Kd1 Bb3+ Kc1 Ne2+ Kb1 Nc3+ Kc1 Rc2#",
             "why": "'The Game of the Century', played by 13-year-old Fischer: he gives up his queen for a crushing attack.",
             "notes": {22: ("Na4", "A knight offer that White can't safely accept."),
                       34: ("Be6", "Fischer leaves his queen to be taken and starts a discovered-check windmill."),
                       82: ("Rc2#", "Mate, with Black's minor pieces doing the work.")}},
            {"id": "fischer-spassky-1972", "white": "Robert James Fischer", "black": "Boris Spassky",
             "event": "World Championship, Reykjavik (game 6)", "year": 1972, "result": "1-0", "guess": "white", "start": 14,
             "moves": "c4 e6 Nf3 d5 d4 Nf6 Nc3 Be7 Bg5 O-O e3 h6 Bh4 b6 cxd5 Nxd5 Bxe7 Qxe7 Nxd5 exd5 Rc1 Be6 Qa4 c5 Qa3 Rc8 Bb5 a6 dxc5 bxc5 O-O Ra7 Be2 Nd7 Nd4 Qf8 Nxe6 fxe6 e4 d4 f4 Qe7 e5 Rb8 Bc4 Kh8 Qh3 Nf8 b3 a5 f5 exf5 Rxf5 Nh7 Rcf1 Qd8 Qg3 Re7 h4 Rbb7 e6 Rbc7 Qe5 Qe8 a4 Qd8 R1f2 Qe8 R2f3 Qd8 Bd3 Qe8 Qe4 Nf6 Rxf6 gxf6 Rxf6 Kg8 Bc4 Kh8 Qf4",
             "why": "Fischer surprises Spassky with 1.c4 and wins a model positional game; Spassky reportedly joined the audience's applause.",
             "notes": {1: ("c4", "A surprise: Fischer almost always opened with 1.e4."),
                       37: ("Nxe6", "Fischer exchanges the bishop that protected Black's centre pawns; from here they are targets.")}},
            {"id": "karpov-kasparov-1985", "white": "Anatoly Karpov", "black": "Garry Kasparov",
             "event": "World Championship, Moscow (game 16)", "year": 1985, "result": "0-1", "guess": "black", "start": 16,
             "moves": "e4 c5 Nf3 e6 d4 cxd4 Nxd4 Nc6 Nb5 d6 c4 Nf6 N1c3 a6 Na3 d5 cxd5 exd5 exd5 Nb4 Be2 Bc5 O-O O-O Bf3 Bf5 Bg5 Re8 Qd2 b5 Rad1 Nd3 Nab1 h6 Bh4 b4 Na4 Bd6 Bg3 Rc8 b3 g5 Bxd6 Qxd6 g3 Nd7 Bg2 Qf6 a3 a5 axb4 axb4 Qa2 Bg6 d6 g4 Qd2 Kg7 f3 Qxd6 fxg4 Qd4+ Kh1 Nf6 Rf4 Ne4 Qxd3 Nf2+ Rxf2 Bxd3 Rfd2 Qe3 Rxd3 Rc1 Nb2 Qf2 Nd2 Rxd1+ Nxd1 Re1+",
             "why": "Kasparov's pawn sacrifice in the Sicilian puts a knight on d3 that paralyses White for the rest of the game.",
             "notes": {16: ("d5", "Kasparov gives a pawn for quick development."),
                       32: ("Nd3", "The knight lands on d3, deep in White's position, and stays there for most of the game.")}},
            {"id": "kasparov-topalov-1999", "white": "Garry Kasparov", "black": "Veselin Topalov",
             "event": "Wijk aan Zee", "year": 1999, "result": "1-0", "guess": "white", "start": 16,
             "moves": "e4 d6 d4 Nf6 Nc3 g6 Be3 Bg7 Qd2 c6 f3 b5 Nge2 Nbd7 Bh6 Bxh6 Qxh6 Bb7 a3 e5 O-O-O Qe7 Kb1 a6 Nc1 O-O-O Nb3 exd4 Rxd4 c5 Rd1 Nb6 g3 Kb8 Na5 Ba8 Bh3 d5 Qf4+ Ka7 Rhe1 d4 Nd5 Nbxd5 exd5 Qd6 Rxd4 cxd4 Re7+ Kb6 Qxd4+ Kxa5 b4+ Ka4 Qc3 Qxd5 Ra7 Bb7 Rxb7 Qc4 Qxf6 Kxa3 Qxa6+ Kxb4 c3+ Kxc3 Qa1+ Kd2 Qb2+ Kd1 Bf1 Rd2 Rd7 Rxd7 Bxc4 bxc4 Qxh8 Rd3 Qa8 c3 Qa4+ Ke1 f4 f5 Kc1 Rd2 Qa7",
             "why": "Kasparov's rook sacrifice starts a king hunt that drives Black's king all the way to the first rank.",
             "notes": {47: ("Rxd4", "The rook sacrifice: Black's king is pulled out into the open."),
                       53: ("b4+", "The king hunt continues across the board.")}},
        ],
    },
    {
        "n": 7, "key": "modern", "title": "Modern era",
        "people": "Engines, neural networks, online chess, Carlsen",
        "intro": ("In 1997 IBM's Deep Blue beat Kasparov in a six-game match. Engines soon became far stronger than "
                  "any human, and since AlphaZero (2017) and neural-network engines such as Leela and Stockfish NNUE "
                  "they also play in a strikingly 'human' positional way. Every player can now check their games with "
                  "a super-grandmaster engine and study millions of games online. Magnus Carlsen (world champion "
                  "2013–2023) grew up in this world, and is known for grinding out small advantages."),
        "changed": ["Preparation is checked by engines; opening theory goes very deep.",
                    "Anyone can get world-class analysis, so honest self-analysis before the engine matters more than ever.",
                    "Practical skills (time management, choosing a plan, staying calm) decide many games between well-prepared players."],
        "question": "Your plan asks you to analyse before turning on the engine. Why does that matter more now that engines are everywhere?",
        "games": [
            {"id": "deepblue-kasparov-1997", "white": "Deep Blue", "black": "Garry Kasparov",
             "event": "IBM match, New York (game 6)", "year": 1997, "result": "1-0", "guess": "white", "start": 8,
             "moves": "e4 c6 d4 d5 Nc3 dxe4 Nxe4 Nd7 Ng5 Ngf6 Bd3 e6 N1f3 h6 Nxe6 Qe7 O-O fxe6 Bg6+ Kd8 Bf4 b5 a4 Bb7 Re1 Nd5 Bg3 Kc8 axb5 cxb5 Qd3 Bc6 Bf5 exf5 Rxe7 Bxe7 c4",
             "why": "The game that decided the first match a computer won against a world champion: a Caro-Kann (your opening) where Black allowed a known knight sacrifice.",
             "notes": {14: ("h6", "This move order allows a well-known knight sacrifice on e6."),
                       15: ("Nxe6", "The sacrifice: Black's king stays stuck in the centre."),
                       37: ("c4", "Kasparov resigned after 19 moves.")}},
            {"id": "carlsen-ernst-2004", "white": "Magnus Carlsen", "black": "Sipke Ernst",
             "event": "Wijk aan Zee (C group)", "year": 2004, "result": "1-0", "guess": "white", "start": 12,
             "moves": "e4 c6 d4 d5 Nc3 dxe4 Nxe4 Bf5 Ng3 Bg6 h4 h6 Nf3 Nd7 h5 Bh7 Bd3 Bxd3 Qxd3 e6 Bf4 Ngf6 O-O-O Be7 Ne4 Qa5 Kb1 O-O Nxf6+ Nxf6 Ne5 Rad8 Qe2 c5 Ng6 fxg6 Qxe6+ Kh8 hxg6 Ng8 Bxh6 gxh6 Rxh6+ Nxh6 Qxe7 Nf7 gxf7 Kg7 Rd3 Rd6 Rg3+ Rg6 Qe5+ Kxf7 Qf5+ Rf6 Qd7#",
             "why": "13-year-old Carlsen attacks against the Caro-Kann Classical, the line you play as Black. Watch the h-pawn.",
             "notes": {15: ("h5", "The h-pawn grabs space: a typical plan against Black's bishop in this line."),
                       35: ("Ng6", "A knight sacrifice that opens the h-file and the e6 square."),
                       41: ("Bxh6", "And a bishop: the king loses its last cover."),
                       57: ("Qd7#", "Mate. A good game to know as a Caro-Kann player: see what Black allowed.")}},
        ],
    },
]

UNIT_BY_KEY = {u["key"]: u for u in UNITS}
GAME_BY_ID = {f"hist-{g['id']}": (u, g) for u in UNITS for g in u["games"]}


def _sans(g: dict) -> list[str]:
    return g["moves"].split()


def validate() -> list[str]:
    """Every move legal, notes on the right moves. Returns problems (empty when all good)."""
    problems = []
    for u in UNITS:
        for g in u["games"]:
            b = chess.Board()
            played = []
            try:
                for s in _sans(g):
                    played.append(b.san(b.parse_san(s)))
                    b.push_san(s)
            except ValueError as e:
                problems.append(f"{g['id']}: illegal move at ply {len(played) + 1}: {e}")
                continue
            for ply, (san, _) in g["notes"].items():
                if ply > len(played) or played[ply - 1].rstrip("+#") != san.rstrip("+#"):
                    problems.append(f"{g['id']}: note for ply {ply} expects {san}, game has "
                                    f"{played[ply - 1] if ply <= len(played) else 'nothing'}")
            if g["moves"].endswith("#") and not b.is_checkmate():
                problems.append(f"{g['id']}: should end in mate")
    return problems


def _pgn(g: dict) -> str:
    game = chess.pgn.Game()
    game.headers.update({"Event": g["event"], "Site": "?", "Date": f"{g['year']}.??.??", "Round": "?",
                         "White": g["white"], "Black": g["black"], "Result": g["result"]})
    node = game
    b = chess.Board()
    for s in _sans(g):
        mv = b.parse_san(s)
        node = node.add_variation(mv)
        b.push(mv)
    return str(game)


def seed(con) -> int:
    """Store (or refresh) the history games as master games. Returns how many rows were written."""
    n = 0
    for u in UNITS:
        for g in u["games"]:
            gid = f"hist-{g['id']}"
            start_line = " ".join(_sans(g)[: g["start"]])
            winner = {"1-0": "white", "0-1": "black"}.get(g["result"])
            con.execute(
                """INSERT INTO master_games (id, theme, start_name, start_line, white, black, year, winner, pgn)
                   VALUES (?,?,?,?,?,?,?,?,?)
                   ON CONFLICT(id) DO UPDATE SET theme=excluded.theme, start_name=excluded.start_name,
                     start_line=excluded.start_line, white=excluded.white, black=excluded.black, year=excluded.year,
                     winner=excluded.winner, pgn=excluded.pgn""",
                (gid, f"history-{u['key']}", f"History {u['n']}: {u['title']}", start_line, g["white"], g["black"], g["year"], winner, _pgn(g)))
            n += 1
    con.commit()
    return n


def notes_for(gid: str) -> dict[int, str]:
    hit = GAME_BY_ID.get(gid)
    return {ply: text for ply, (_, text) in hit[1]["notes"].items()} if hit else {}


def overview(con) -> dict:
    ids = list(GAME_BY_ID)
    best = {r["game_id"]: dict(r) for r in con.execute(
        f"""SELECT game_id, MAX(finished) finished, MAX(CAST(points AS REAL) / NULLIF(max_points, 0)) score, MAX(ts) last
            FROM master_attempts WHERE game_id IN ({','.join('?' * len(ids))}) GROUP BY game_id""", ids)}
    notes = {r["unit"]: dict(r) for r in con.execute("SELECT unit, text, updated_at FROM history_notes")}
    sessions = sessions_by_day(con)
    last = max(sessions) if sessions else None
    due = (date.fromisoformat(last) + timedelta(days=SESSION_EVERY_DAYS)).isoformat() if last else date.today().isoformat()
    units = []
    for u in UNITS:
        games = []
        for g in u["games"]:
            gid = f"hist-{g['id']}"
            a = best.get(gid, {})
            games.append({"id": gid, "white": g["white"], "black": g["black"], "event": g["event"], "year": g["year"],
                          "result": g["result"], "guess": g["guess"], "why": g["why"], "plies": len(_sans(g)),
                          "studied": bool(a.get("finished")), "score": a.get("score"), "last": a.get("last")})
        note = notes.get(u["key"])
        units.append({k: u[k] for k in ("n", "key", "title", "people", "intro", "changed", "question")}
                     | {"games": games, "note": note["text"] if note else "", "note_updated": note["updated_at"] if note else None,
                        "done": bool(note and note["text"].strip()) and all(x["studied"] for x in games)})
    current = next((u["key"] for u in units if not u["done"]), units[-1]["key"])
    return {"units": units, "current": current, "last_session": last, "next_due": due,
            "every_days": SESSION_EVERY_DAYS, "sessions": len(sessions)}


def sessions_by_day(con) -> set[str]:
    """Days with history work: a history game studied or a unit's answer written."""
    days = {r[0] for r in con.execute("SELECT DISTINCT substr(ts,1,10) FROM master_attempts WHERE game_id LIKE 'hist-%'")}
    days |= {r[0] for r in con.execute("SELECT DISTINCT substr(updated_at,1,10) FROM history_notes WHERE trim(text) != ''")}
    return days
