# Chess Lab — Development Plan

Goal: a personal training app built from my own Lichess games (`eharig09`) that targets four areas:
**openings, tactics, endgames, and square identification**.

---

## 1. What the data looks like (first pass, 2026-11-24)

Source: `lichess_eharig09_2026-11-24.pgn`

| Fact | Value | What it means for the build |
|---|---|---|
| Games | 357, all Standard | Enough for patterns, but small per opening line |
| Time controls | 205 blitz (159 of them 3+2/5+3), 149 rapid, 3 classical | Most tactical misses will come from fast games, so clock data matters |
| Date spread | 2015: 103, 2016–19: 85, **2020: 153**, 2021–24: 3, **2026: 13** | Old games may not reflect how I play now. Filter or weight by date |
| Rating | ~1240 (2015) → ~1285 (now) | Puzzle difficulty target: about 1000–1600 |
| Engine evals in file | **None** | I have to run Stockfish myself |
| Clock times (`%clk`) | 227 of 357 games | Can link mistakes to time pressure |
| Time forfeits | 54 (27 lost, 27 won) | Time management is worth tracking too |
| Overall result | White 72W-5D-90L, Black 89W-6D-95L | |

### Early opening signal (results only, no engine yet)

**As White:**

| 1st move | Games | W-D-L | Score |
|---|---|---|---|
| 1.d4 | 101 | 41-3-57 | **42%** |
| 1.e4 | 45 | 24-2-19 | **56%** |
| 1.Nf3 | 11 | 2-0-9 | 18% |
| 1.c4 | 7 | 3-0-4 | 43% |

**As Black:**

| vs | My reply | Games | W-D-L | Score |
|---|---|---|---|---|
| 1.e4 | 1...e6 (French) | 91 | 48-4-39 | **55%** |
| 1.e4 | 1...c5 | 9 | 2-0-7 | 22% |
| 1.e4 | 1...e5 | 9 | 2-1-6 | 28% |
| 1.e4 | 1...d5 | 6 | 3-0-3 | 50% |
| 1.e4 | 1...c6 | 5 | 0-0-5 | 0% |
| 1.d4 | 1...e6 | 31 | 16-0-15 | 52% |
| 1.d4 | 1...d5 | 7 | 3-0-4 | 43% |
| 1.d4 | 1...f5 | 3 | 3-0-0 | — |
| 1.Nf3 | 1...e6 | 7 | 2-0-5 | 29% |

First impressions: the French is my most-played and best-scoring choice. As White, 1.e4 scores clearly better than my main move, 1.d4. Every sideline has too few games to judge. **Win/loss results at this level are noisy.** The real opening analysis (Phase 2) uses the engine evaluation after the opening rather than game results.

---

## 2. Architecture

```
chess_trainer/
├── data/
│   ├── raw/                    # PGN downloads (untouched)
│   └── trainer.db              # SQLite: games, positions, evals, puzzles, review history
├── analysis/                   # Python offline pipeline
│   ├── ingest.py               # PGN → SQLite (games, moves, FEN, clock)
│   ├── engine.py               # Stockfish batch analysis with caching
│   ├── openings.py             # repertoire tree + stats
│   ├── tactics.py              # missed-tactic detection → puzzles
│   ├── motifs.py               # tactical theme tagging
│   ├── endgames.py             # endgame extraction + tablebase checks
│   └── reports.py              # summary JSON/HTML reports
├── server/                     # FastAPI: serves data + records training results
├── web/                        # React + Vite front end
│   └── components/             # Board, PuzzleTrainer, OpeningTree, SquareDrill, EndgameDrill
└── PLAN.md
```

**Stack**
- **Analysis:** Python 3.11 (already installed), `python-chess`, Stockfish 17+ (UCI binary), SQLite.
- **App:** FastAPI back end and a React front end. The board uses `react-chessboard` (MIT) and move checking uses `chess.js`. Node 24 is already installed.
- **Why split it this way:** engine analysis is slow and only needs to run once per game, so it runs as an offline batch job. The app then only reads finished results and records how I do in training.

**Status (2026-11-24):**
- Installed: venv with `python-chess`, FastAPI, Stockfish 19 (`engines/stockfish.exe`), git repo.
- Games imported into `data/trainer.db`.
- Engine pass running in the background.
- Square trainer built.
- Phase 2 (openings) built:
  - opening report by first move and reply, with filters
  - explorer that counts transpositions together
  - "lines to repair" (repeated opening mistakes)
  - ranked suggestions with catalog lines
  - "My repertoire" (adopt / remove)
- Lichess explorer data is wired in, but needs `LICHESS_TOKEN` in `.env`.
- Phase 5 (endgames) built:
  - 19 tablebase-verified studies in 5 books: basic mates, king and pawn, rook, queen/minor, famous studies
  - a "From my games" book of endings I spoiled
  - Train mode: coach feedback on every move, graded hints, take-backs, classic solutions
  - Test mode: no help; passed tests come back at growing intervals (1, 3, 7, 16, 35, 80 days)

### Filtering by date and time control
Every report and drill that uses game data takes the same filter. It is built in `server/filters.py` and shown in the UI by the `FilterBar` component.

- **Dates:** presets for All time, Since 2020, Last 12 months and Last 90 days, or a custom from/to range.
- **Speed:** bullet / blitz / rapid / classical, using Lichess's definition (base time + 40 × increment).
- **Exact time control:** e.g. `300+3`. The list narrows to the selected speeds.
- **Rated only.**

The filter is stored once in the browser and applies everywhere: choosing "blitz since 2020" changes the opening, tactics and endgame reports together. API form: `?date_from=2020-01-01&speed=blitz&tc=300%2B3&rated_only=true`.

The engine analysis stays independent of the filter. Results are cached per position, and the filter only changes which games are counted. So changing filters never means re-running Stockfish.

---

## 3. Phases

### Phase 0 — Setup (½ day)
- `git init` and a `.gitignore` (venv, `trainer.db`, engine binary).
- Python venv with `python-chess`, `fastapi`, `uvicorn`, `pandas`.
- Download the Stockfish Windows binary and set its path in `config.toml`.
- Move the PGN into `data/raw/`.

### Phase 1 — Data pipeline (1–2 days)
1. **Ingest:** parse every game into these tables:
   - `games`: id, date, color, opponent Elo, my Elo, time control, result, termination.
   - `moves`: game_id, ply, SAN, UCI, FEN before the move, clock remaining, time spent on the move.
   - `is_mine` flag on each move.
2. **Engine pass:** for each position, store the eval and the top 3 moves (MultiPV=3) from Stockfish.
   - Settings: a fixed node budget (about 1–2M nodes, roughly 0.5–1s per position).
   - Size: about 357 games × 55 plies ≈ 19.5k positions, so roughly 3–5 hours one time. It can be resumed, and the cache is keyed by FEN.
   - Run the 2020 and 2026 games first so results appear early.
3. **Derived fields:**
   - Win probability for each eval, using Lichess's formula: `50 + 50·(2/(1+e^(-0.00368·cp)) − 1)`.
   - Win-probability drop per move, labelled inaccuracy, mistake or blunder.
   - Game phase (opening / middlegame / endgame, based on material and move number).
   - A "time trouble" flag when the clock is under 10% of the starting time or under 30s.

**Done when:** `trainer.db` holds every game, and every one of my moves has an eval and a classification.

### Phase 2 — Opening analysis (1–2 days)
- **Track positions, not move orders:** build the opening tree from FEN, so lines that reach the same position by different move orders (e.g. 1.d4 e6 2.e4 d5 is a French) count together.
- **Name openings:** use the Lichess `chess-openings` dataset (CC0) to give each line its ECO code and name.
- **Stats for each node in my repertoire:**
  - Games, score, and the average eval at move 10 and move 15 (my side's view). The eval is the main signal; game results are secondary.
  - **Where I leave known lines** and how much eval I lose afterwards.
  - **My most common early mistakes:** the first move in the opening that drops at least 10% win probability, grouped by position.
- **Report:**
  - Best and worst first moves as White.
  - Best reply to each of 1.e4, 1.d4, 1.c4 and 1.Nf3 as Black.
  - A "lines to repair" list.
- **Compare with players at my level:** compare each node with the Lichess Opening Explorer (Lichess games, rating band 1200–1600, blitz and rapid) to see what opponents actually play there and how each reply scores.

**Opening suggestions and alternatives.** For each choice I make, especially weak ones (1.d4 as White, the 1.e4 sidelines as Black), the app suggests 2–4 alternatives. Each one is ranked on:
1. **Score at my level:** win rate in the Lichess database for 1200–1600 players at my time controls.
2. **Engine soundness:** the eval of the main line at move 10–12. This filters out traps that only work against weak play.
3. **Fit with what I already play:** similar pawn structures and plans to lines I score well in. For example, a French player gets White systems with an e5 pawn chain, or the Caro-Kann as a next step. Structure is compared by pawn layout.
4. **How much there is to learn:** how many positions I'd need to memorise to the depth that matters at my rating.

Each suggestion card shows:
- why it's suggested
- its score at my level against my current line
- the 3–5 main lines and typical plans
- an "Adopt" button that adds it to my opening drills, so I can practise it before playing it

The same approach works lower in the tree: wherever I regularly lose eval, the app suggests the better move at that point and gives the reason.

The app still recommends and never replaces my repertoire on its own: current lines stay in the drills until I adopt something new.

**Done when:**
- The report answers "what should I play as White, and what should I play against each first move?" with eval-based evidence and sample sizes.
- Each weak spot has concrete alternatives I can adopt.

### Phase 3 — Missed-tactic puzzles (2–3 days)
**Finding candidates.** A position (before my move) becomes a candidate if all of these hold:
- My move lost at least 15–20% win probability compared with the engine's best move.
- The best move gains material or forces mate within a short line (6 plies or fewer).
- The best move is clearly the only good one: the 2nd-best move is at least 10% win probability worse. This matches how Lichess builds its puzzles.

**Two kinds of puzzle:**
- **Missed shot (offense):** I had a winning tactic and didn't play it. This includes failing to punish an opponent's blunder.
- **Allowed shot (defense):** my move let the opponent play a tactic. The puzzle asks "what is the threat?" or starts from the position after my move, from the opponent's side.

**Puzzle record:**
- Starting FEN and solution line. The line is the engine's main line, played until the advantage settles; my moves must be found, the opponent's replies are automatic.
- Game link, my clock at the time, game phase, and motif tags.

**Motif tagging (`motifs.py`):** heuristics on the solution line for these themes:
- fork, pin, skewer, discovered attack, double check
- hanging piece / undefended piece, back-rank mate, mate-in-N
- removing the defender, deflection, trapped piece, promotion

Lichess's open-source puzzle tagger is a reference for the heuristics. It is AGPL, so I'll port the ideas rather than copy the code.

**Weakness report:**
- Miss rate by motif, by phase, and by piece type.
- In time trouble vs not.
- Blitz vs rapid.
- "Allowed" vs "missed".

**Adding outside puzzles:** pull extra puzzles with my weakest themes, rated about 1100–1500, from the Lichess puzzle database (CC0 CSV, about 4M puzzles).

**Done when:** puzzles are generated and verified (each solution replays as legal moves and the engine confirms the gain), with a ranked list of my most common tactical misses.

### Phase 4 — App MVP (3–5 days)
1. **Puzzle trainer:**
   - My own puzzles, using spaced repetition (SM-2 or FSRS): missed puzzles come back sooner, solved ones later.
   - Modes: "my misses", "by theme", and "timed" (simulates blitz pressure).
   - After each puzzle, show the original game context: "In this game you played X with 0:42 on the clock."
2. **Opening trainer:**
   - An explorer for my repertoire tree, showing stats at each node.
   - A drill mode: the app plays opponent moves (weighted by how often I actually met them), and I play my repertoire move.
   - Spaced repetition on each repertoire position, prioritising "lines to repair".
3. **Square trainer:**
   - *Find the square:* a name is shown (e.g. "f6") and I click it on a blank board, against a 30s timer.
   - *Name the square:* one square is highlighted and I type its name.
   - Both directions, from White's and Black's side, with a toggle for coordinate labels.
   - Personalized: extra drills on squares that show up in my missed tactics (e.g. squares where I missed forks).
   - Track speed and accuracy per square and show a heatmap of weak squares.
4. **Dashboard:** streak, puzzles due, accuracy by theme over time, and square-ID speed trend.

**Done when:** I can run the app locally and do a daily session of puzzles, openings and squares, and my progress is saved.

### Phase 5 — Endgames (2–3 days)
- **From my games:** pull positions where the game reached an endgame (each side has at most a queen-and-rook's worth of material, or 7 pieces or fewer).
- **Check them:** use the Lichess tablebase API (exact for 7 pieces or fewer) or Stockfish to find where I **failed to convert** a win or **lost a drawn position**.
- **Practice:** turn those into "play it out vs the engine" drills, where the goal is to win or hold the draw from that position.
- **Curriculum of standard endings:**
  - K+Q v K and K+R v K mates
  - King-and-pawn endings: opposition, the square of the pawn, key squares
  - Lucena and Philidor positions
  - Basic rook endgames
  - Each one is a drill against Stockfish.
- **Endgame report:** conversion rate (winning positions I actually won), hold rate, and time left on the clock when I reached the endgame.

### Phase 6 — Expansion (ongoing)
- **Auto-sync:** fetch new games from the Lichess API (`/api/games/user/eharig09?since=…`), analyse only the new ones, and turn them into puzzles automatically.
- **Time management module:** I lost 27 games on time. Show time spent by move number, find positions where I overthought, and add drills with a time budget per move.
- **Blunder-check habit drill:** positions where my move *hung* something. Before I may move, the app asks "what does your opponent threaten?"
- **Play-from-position:** start from any critical moment in my games and play it out against Stockfish at a set strength.
- **Progress tracking:** re-run the weakness report monthly and chart how my miss rate per motif changes.
- **Visualization drills (extends square ID):** blindfold-style move sequences ("after Nf3, Bc4, which squares does the knight attack?").
- **Mobile:** turn the web app into a PWA so it works on my phone.
- **Opponent prep (stretch):** pull an opponent's games and compare them with my repertoire.

---

## 4. Order of work & milestones

| # | Milestone | What I get |
|---|---|---|
| M1 | Phases 0–1 | Every game analysed and stored in SQLite |
| M2 | Phase 2 | Opening report: what to play as White / vs each first move |
| M3 | Phase 3 | Personal puzzle set + "my top tactical weaknesses" report |
| M4 | Phase 4 | Daily-use app: puzzles, opening drill, square trainer |
| M5 | Phase 5 | Endgame drills from my own games + standard endings |
| M6 | Phase 6 | Auto-sync, time management, progress tracking |

The square trainer has no dependency on the engine work. It can be built at any point as a quick first win.

## 5. Open decisions
- **Date range:** use all games since 2015, or weight 2020+ more heavily? Proposed default: analyse everything, and let reports filter by date.
- **Time control focus:** blitz is most of the data. Proposed default: report blitz and rapid separately.
- ~~**Repertoire changes**~~: decided. The app suggests alternatives, and I choose what to adopt (Phase 2).
- ~~**Date range / time control**~~: decided. Every report has date and time-control filters.

---

## 6. Following my study plan (added 2026-11-24)

The app is now the home of my 16-week *Chess Improvement and Tutoring Study Plan* (PDF in the repo root). The aim is to stand apart from Lichess by being built around my plan and my own games, and by targeting my main gap: a puzzle rating around 1930, but about 1200 in games.

**Decisions**
| Decision | Choice |
|---|---|
| Start | 2026-11-24 (week 1); 16 weeks end 2027-03-15 |
| Serious games | Any rapid or classical game (estimated duration base + 40 × increment ≥ 480 s); 15+10 or longer until 2026-12-05 |
| Baseline | Most recent ratings: rapid 1198, blitz 1051 (puzzle 1931 from the plan) |
| Repertoire | Black: 1...c6 against both 1.e4 (Caro-Kann) and 1.d4 (Slav). White: not chosen yet (the plan suggests 1.e4) |

**Built: plan hub ("My plan", the home page)**
- Shows the current week, day and phase, today's task from the weekly framework, and the first-seven-days checklist.
- Weekly targets for the current phase, with progress counted from synced games (serious games, blitz days, endgame sessions). Things the app can't see yet are logged by hand: tactics, calculation, master games, repertoire review, teaching.
- Lists this week's games, flags any that aren't serious, and lets me tick "analyzed before engine" for each one.
- Weekly review sheet: counts fill in automatically and the text fields are saved.
- Lists the phase content, with endgame topics linked to the matching studies.
- Progress measures (the plan's end-of-cycle comparison): blunders per game, games lost after a lasting material lead, games lost on time, endgames reached. These compare a baseline of my last 50 games before the plan against all games and serious games since it started.
- Sixteen-week tracker.
- Lichess sync: a button on Today and Plan, plus automatic sync after 30 minutes, and a full sweep of the whole history for missed games. New games are analysed automatically through a lock-protected background engine job.

**Built: game review and error journal (2026-11-24)**
- *Games → Review*:
  - **Step 1, my analysis (no engine):** step through the game; mark the turning point, where I first felt confused and the first move I now distrust; write notes on moves; answer the plan's questions. The server holds back all engine data until I've marked a turning point and written a note.
  - **Step 2, engine check:** a win-chance graph with my turning point next to the engine's, plain-language comparisons of my notes, and every mistake that lost 10%+ with the best move and a suggested error category with the reason.
  - **Step 3, lesson:** one sentence. Finishing ticks "analyzed" on the plan hub.
- *Error journal*: entries grouped by the plan's 8 categories with bar counts. Each entry is a review card: the position comes back and I play a move, which the engine judges (correct if within 5% of the best). Spaced repetition: 1, 3, 7, 16, 35, 80 days. The hub's "Most common error" field shows this week's journal counts.

**Built: tactics from my own games (2026-11-24)**
- `analysis/tactics.py` finds tactics in the cached multi-PV evals, with no extra engine time. A position is a tactic when the best line wins 2+ points (settled after the reply) or mates within 9 plies, the second-best move is 10%+ worse, the result is at least about level, and the solver's side plays at most one quiet move. Material is also measured from before the opponent's last move, so a plain recapture never counts.
  - **Mine:** I had the shot. It's "missed" if my move lost 10%+, "found" if within 5%. Found ones only feed the report.
  - **Allowed:** my move lost 10%+ and gave the opponent a shot. I solve it from their side.
  - **Quiet:** no tactic and several reasonable moves, from both sides so the side to move gives nothing away. Positions right after a capture (just recapture) are skipped. "False alarms" are where I played a capture or check that lost.
  - The same shot repeated on consecutive moves of one game is trained once but counted every time in the report.
  - First run: 213 chances of mine (77 missed, 36%), 181 allowed (opponents took 120), 2,426 quiet positions.
- `analysis/motifs.py` tags each solution with heuristics in the spirit of Lichess's tagger (ideas only, no code copied): fork, pin, skewer, discovered attack, double check, hanging piece, trapped piece, removing the defender, deflection, promotion, sacrifice, quiet move, mate, back-rank mate, smothered mate, mate in N. Tags are suggestions.
- **Tactics page:**
  - *Slow session:* due reviews first, then a mix of about 70% tactics and 30% quiet positions without saying which. Decide "is there a tactic?" first, tick the procedure steps (with an optional "check my list" of every check and capture), optionally type the line before moving, then solve. The written line is compared with the solution move by move, and after a correct solve I name the motif.
  - Also modes for missed shots, allowed shots, one motif, and due reviews.
  - A different move from the main line is checked by the engine: it must keep the advantage, or the forced mate.
  - Failed puzzles return on 1, 3, 7, 16, 35, 80 days.
  - A session counts toward the weekly tactics target at 15 minutes or 10 puzzles.
- *What I miss:* miss rate by motif, phase, clock, speed, starting piece and mate vs material, with the game filters. Also training accuracy by motif.
- Plan hub: the tactics target counts sessions automatically and links to a slow session, as do Monday/Thursday and the first-week puzzle task. The progress measures add "missed short tactics per game" (baseline 0.18) and the share of chances missed (32%).
- The background engine job rebuilds tactics and personal endgame studies when it finishes. After the full pass there are 28 endgame studies from my games, up from 8.

**Built: analysis lines kept (2026-11-24)**
- An analysis board with a variation tree, used by the opening explorer and game review. Going back keeps the moves ahead, and ▶ / → replays them, until a different move is played. That starts a new line, and the old one stays as a variation. You can click any move, delete from a move, make a line the main line, or clear everything.
- The explorer keeps one tree per colour. In a game review the game is the locked main line, my lines branch from it, and they're saved with the review (`analysis_lines`, `/api/lines/{key}`).

**Built: Think & calculate (2026-11-24)**
- *Thinking routine* on positions from my games, one question at a time and each graded from the board:
  1. Click my pieces the last move newly attacks. Afterwards the app shows the opponent's threat from a null-move engine probe.
  2. Find every legal check for both sides, collected by dragging.
  3. Pick 2–3 candidates; the engine grades each (within 8% of best).
  4. Click every hanging piece on either side: attacked and undefended, or attacked by a cheaper piece.
  5. Play the move.
- *Calculation worksheet* (no moving pieces): candidates, a main line typed in SAN, the opponent's best defence and an evaluation. The engine grades each part:
  - every move of my line is checked; a move that can't be played counts as a failure and is reported as "a piece misplaced in your head"
  - the evaluation is placed in a five-step band
  - afterwards I can step through my own line on the board.
- Worksheet sessions count toward the weekly "Calculation sessions" target at 15 minutes or 3 worksheets. Progress shows the average score per question and per part.

**Built: drawings, comments and engine lines on analysis boards (2026-11-24, reworked)**
- Drawings work like other chess programs. Right-click a square to circle it, right-drag for an arrow.
  - Colours: Shift/Ctrl red, Alt/Meta blue, both yellow.
  - Drawings are temporary: they vanish when the position changes or on a left click.
  - "Save drawings" keeps them on that position. They show again whenever I return; a click hides them; "Show saved drawings" and "Delete saved drawings" manage them.
- Moves can carry a comment and a move mark (!!, !, !?, ?!, ?, ??), shown inline in the move list like PGN annotations. The explorer saves them in its line tree.
- In game review, one comment box serves whatever move is on the board:
  - game moves keep the pre-engine note (and turning-point / confused / distrust toggles)
  - moves in my own lines keep their comment in the line tree.
  This replaces the separate "note" box and "your line" card. The plan's questions sit in one "Before the engine" card.
- After the reveal, an *Engine* panel shows the top 3 lines for whatever position is on the board, including my own lines. Clicking a move plays the line up to there as a new line (`POST /api/lines/analyse`).

**Built: positional themes (2026-11-24)**
- `analysis/themes.py` has detectors for the plan's four themes, built from board features plus the cached engine lines. Positions that are already tactics puzzles are skipped. First run found:
  - Piece activity: worst piece 17, rooks 85, development 47
  - Pawn structure: pawn breaks 202, passed pawns 30, self-inflicted weaknesses 45
  - Exchanges: trades when ahead 4, trades that helped the opponent 56
  - Plans: failed conversions 48, patience/prophylaxis 172
- You practise "find the engine's move" on each kind; the explanation and what you played in the game follow.
- Master games come from the Lichess masters database (`analysis/masters.py`, token required), starting from Caro-Kann / Slav positions chosen per theme:
  - Piece activity: Classical, Karpov
  - Pawn structure: Panov IQP, Advance
  - Exchanges: Exchange Caro, Slav Exchange
  - Plans: Slav main line, Advance Short system
- Guess-the-move for my side: an exact guess scores 2 points; a guess within 3% of the master's move (engine) scores 1. Each move is annotated with theme notes (worst piece improved, rook to an open file or the 7th, pawn breaks, isolated or doubled pawns once the position settles, passed pawns, trades and minor-piece imbalances). Guessing 20 moves, or to the end, counts toward the weekly "master games" target.

**Built: repertoire workflow (2026-11-24)**
- *Openings → My repertoire* shows all my lines as one tree (most-populated branch as the main line).
  - Click any move to see its notes.
  - Play other moves to try ideas; "Add this line to my repertoire" appears once the line ends on my move.
  - Lines can be removed.
  - With no White repertoire yet, the White tab explains week 9's first step (choose a first move; the plan suggests 1.e4).
- Notes attach to positions, using the plan's fields: piece placement, pawn breaks, recurring tactics, favorable exchanges, sidelines, plus "move to remember".
  - A note applies to every position deeper in the line and to the same position reached by another move order.
  - Noted positions get a dot.
- Where each game left my lines (`analysis/repertoire.py`, matched by position so transpositions count):
  - "you left your repertoire with 1...e6 (your move: 1...c6)"
  - "opponent left your lines with 2.Nc3"
  - "your line ended"
  - "not covered"
- A *Repertoire check* card in game review jumps to that position, with a one-note form whose field is chosen for the situation (sidelines / move to remember / plan). The repertoire page lists recent games with "Add a note".
- *Drill my lines*: play my side of a line from memory while the opponent follows the line. Slips show the right move. Lines are spaced 1/3/7/16/35/80 days.
- The plan's weekly "repertoire review" counts days with a note added or a line drilled.

**Built: the opening book beside analysis boards (2026-12-09)**
- An "Opening book" tab, like Lichess's explorer, on game review, the Explorer, chapter study, and every analysis board
  (after puzzles, drills and the safety check). For the position shown it lists each move with its game count, share
  and a White / draw / Black bar, from one of three sources: master games (Lichess masters database, 2200+ over the board),
  club players (Lichess 1200–1600 blitz and rapid, the opening pages' source) or my own games, found by position so
  transpositions count. Moves in my repertoire (for the colour I'm playing) are marked, and listed even with no games.
  Hover a move to see its arrow, click to play it. `analysis/book.py`, `GET /api/book`.
- On My repertoire's board the book sits in "This position", under "From here", so it's in view while building lines:
  click a book move to play it, then add the line.
- Lichess writes castling as king-takes-rook (e1h1); the book and the Explorer's club column now use the king's square.
- Fixed: a link to My repertoire with a colour but no moves crashed the page (Today's opening step when no gap is found).

**Changed: the scan marks loose pieces too (2026-12-09)**
- Most scan positions had a single hanging piece: in my games about two positions in three have nothing hanging, but
  nearly all have two to four loose pieces (nothing defending them, nothing attacking them yet).
- Now one click marks a piece loose, a second click marks it hanging and a third clears it. Each piece needs the right
  mark, and a hanging piece marked loose counts as wrong. About a quarter of positions have only loose pieces; the rest have
  one to three hanging, with at most six marks in all. The timer is 20 seconds instead of 12.
- The board shows L / H letters as well as colours. `scan_attempts` gained `loose`, `missed_loose` and `wrong_kind`.

**Fixed: games dated by my local day (2026-12-09)**
- Lichess dates games in UTC, so an evening game (after 7 pm here) landed on the next day: Tuesday's game didn't tick
  Tuesday's rhythm, and could count in the wrong plan week. `games.date` is now the local day the game started (this
  computer's time zone); the UTC date is kept in `games.utc_date` for the sync and for ordering games. Games stored the
  old way are converted whenever the database is opened (77 had moved a day).

**Built: book work (2026-12-08)**
- *Log book work* (a step on Today, a card on the Plan page): book, kind of work, minutes, and optionally how many puzzles,
  positions or games and where I got to. Entries can be dated back, edited and removed (with undo).
- It counts by the same rules as the app's own work (`analysis/books.py`): tactics join the day's new puzzles and slow
  session, endgames the endgame session, and calculation, annotated games and openings their weekly targets. Any entry
  makes a study day for the streak. Strategy counts as a study day only.
- *Plan → Settings → Weekly targets* has an optional "Book sessions" target (days with 15+ minutes), off at first. When
  it's on, Today asks for book work until it's met.
- The weekly review's suggestions name the books worked on.

**Built: editing lines while drilling, and old moves kept out of the drills (2026-12-07)**
- *Editing in the drill* (`web/src/features/openings/LineEdit.tsx`, shared with the repertoire board): after a move off the
  line, make it my move, keep both, or end the line before that point; at any time, edit the line on the analysis board or
  remove it. Everything can be undone; a line edited or looked at before it's finished isn't recorded.
- *Old moves* got into drills three ways, each closed:
  - a short line that a longer one plays in full is dropped at start and never added again (`repertoire.drop_covered`);
  - two of my moves in one position are flagged even in the same move order (unless I chose "Keep both"), so a move I've
    replaced doesn't linger;
  - an opening fix no longer copies my own earlier slip (5% or more, from move 7) from the game: it starts at the slip.

**Built: opening mistakes fixed in the repertoire, and puzzles from my openings (2026-12-07)**
- Why: after two weeks, "Opening misunderstandings" is the biggest journal category (6 of 17), and those mistakes come a
  few moves *after* the game leaves my lines (exit around move 4-5, mistake around move 7-12), so drilling the existing
  line doesn't fix them.
- *Fixes* (`analysis/rep_fixes.py`): each journal entry in that category gets a fix in my repertoire:
  - extend: the mistake came after my line ended or the opponent left it, so the game's moves with the engine's move
    go in as a line, in the chapter it belongs to. When the game reached my lines by another move order, the line takes
    my order up to where the game left them.
  - replace: my repertoire's own move was the mistake.
  - drill: I had left my lines earlier in that game, so the fix is drilling the line (done once drilled since).
- An added fix is due at once, with streak 0, at the front of the drill queue. The board then asks for one note
  (prefilled with the journal lesson). It counts as done when my repertoire plays the engine's move in that position
  (any move order). It can be undone.
- Shown in: the journal (each opening entry), review follow-ups (so Today's "Train on your reviewed games"), the
  Chapters view ("Opening mistakes to fix", and a "to fix" badge on its chapter) and the board (`?fix=<journal id>`).
- *Puzzles from my openings* (`analysis/opening_puzzles.py`): Lichess tags each puzzle with its game's opening. My
  openings are each line's deepest named position as the same keys: its variation, and the whole family when 2+
  lines end in it (not the broad families like Queen's Pawn Game or Indian Defense).
  - About 1,300 library puzzles match, 438 within 300 points of my library rating.
  - 70% are solved from my side, the rest from my opponents' side.
  - About 30% are tactics and quiet positions from my own games in those openings (before move 20).
- One day a week the day's new puzzles come from my openings (Tuesday at first). Any day: Tactics → "From my
  openings", or `#/tactics/slow?focus=openings`. It is a slow session, so it counts the same.
- *My plan → Settings → Opening puzzle day* (plan setting `opening_puzzles`):
  - the day, or off;
  - which openings: each family, or for a broad family the variation, with its puzzle counts near my rating;
  - whose side: half and half, mostly mine (7 in 10) or only mine;
  - whether positions from my own games come in.
- *Same position, different moves* (`analysis/rep_conflicts.py`): finds positions my lines reach by more than one
  move order and answer differently depending on the order.
  - Found two: as White, 3.c4 after 1.d4 g6 2.Bf4 Nf6 but 3.e3 after 1.d4 Nf6 2.Bf4 g6. As Black, 4...e6 after
    3.Nc3 Nf6 4.Nf3 but 4...dxc4 after 3.Nf3 Nf6 4.Nc3.
  - Two moves in the same order is a choice, not a conflict.
  - Shown on Chapters, as a card with the engine's view of each move, and on the board, as a strip and a callout at
    the position. It's checked again whenever my lines change.
  - "Play X in every order": the other order's lines through its move go, and that order gets X (a line that stops
    there, where it joins the other order).
  - "Keep both on purpose": not flagged again until the moves there change.
  - Both can be undone.

**Fixed: closing the app shuts everything down (2026-12-07)**
- What stayed behind: the background engine pass (started after a sync brings new games, then the tactics, themes and
  endgame rebuild) ran as its own detached "Chess Lab" process with three Stockfish engines, for minutes after the window
  closed. The rebuild check and Task Manager still saw Chess Lab. The server's shutdown could also wait without limit
  for open requests.
- Now:
  - the server gets 3 seconds for open requests;
  - its engines are closed (waiting at most 2 s for an analysis);
  - a pass the app started is stopped with its engines (`engine.stop_job`; a pass run by hand is left alone, and a
    stale process id is checked against the executable);
  - the process exits even if a thread is busy.
- The stopped pass resumes when the app next opens (`data/engine.resume`, `engine.resume_job` at server start). Its
  finished positions are kept, since each is committed as it's done.
- Checked with the built exe on a copy of my data: everything was gone 4.5 s after closing the window (the app, the
  pass and its 3 Stockfish). Reopening resumed the pass, and closing again took 3.9 s.

**Built: repertoire chapters (2026-12-06)**
- *My repertoire* opens on **Chapters**; the one-tree board is the **Board** view.
- Lines are grouped automatically (`analysis/rep_chapters.py`):
  - the tree of lines is split at the opponent's choices until each chapter has at most 8 lines;
  - a small group whose line reaches a bigger chapter's position by another move order joins it (1.d4 c6 2.e4 d5 is in the Caro-Kann chapter);
  - small groups that branch at the same position go together ("Other replies · 1...f5, 1...c5, ...").
- Inside a chapter, lines are grouped by variation (Classical, Exchange, Advance...) in book order. The moves a line shares with the line above it are greyed out.
- Each line has a status dot: solid (3+ clean drills in a row), learning, slipped or new. Each chapter has a bar of the same and a due count.
- Chapters can be renamed and lines moved between them (or into a new one); "Regroup automatically" starts again. Every change can be undone.
- A new line joins the chapter its neighbours are in; a longer line or a changed move keeps its chapter.
- **Study** goes through a chapter line by line on the analysis board. Each line opens where it leaves the one before it, with its key moves (green arrows) and my notes along it.
- **Drill** plays a chapter's lines from memory, due lines first. Due lines are recorded as usual; the others count as practice. It ends with a summary and a re-drill of the slips.

**Built: variety, fixes and polish (2026-11-24)**
- *Endgames, "Can it be done?"* (`analysis/endgame_drills.py`): random positions per concept, each checked with the tablebase.
  - Quizzes: can the king catch the pawn? K+P win or draw? rook pawn win or draw? queen vs 7th-rank pawn win or draw?
  - Answers come balanced. Each explanation is drawn on the board: the pawn's square, or the key squares.
  - "Prove it" plays the position out with the coach, starting with my move.
  - Studies get "New position like this": square, key squares, opposition, rook pawn, Q vs pawn, both basic mates, and Lucena/Philidor on other files.
  - Quiz days count as endgame sessions.
- *Motif tags corrected*:
  - forks need the forking piece to win the target
  - pins ignore pawns and pieces forced to block a check
  - sacrifices exclude trades and immediate recaptures
  - deflection includes attacking a defender away
  - discovered attacks need the uncovered piece to win material
- *Explore other lines* after any tactics puzzle or theme position: an analysis board with the solution, my game move and engine lines.
- *Themes*: practice pages work from a direct link or reload; a finished master game offers "Next game".
- *Performance*:
  - heavy reports (opening summary and leaks, plan measures) are cached until games, evals or the repertoire change: ~250 ms down to ~15 ms
  - the repertoire games list builds its position index once: 115 ms down to 13 ms
  - pages load on demand: the first-load script is 251 KB instead of 512 KB.
- *UX*:
  - grouped navigation (Review / Train / Study / Stats) that becomes a top bar on narrow screens
  - page titles, a favicon, visible keyboard focus, short dates that don't wrap
  - a *Due today* card on My plan: serious games to review, puzzles, journal cards, endgame tests and repertoire lines due, each one click away.

**Built: one-screen analysis and look and feel (2026-11-24)**
- *Analysis workspace* (`web/src/components/Workspace.tsx`), used by game review, explorer, repertoire and the analysis board after puzzles and theme positions:
  - the board is sized from the space left in the window, so the board, the move list and the tools are always on one screen
  - wide screens get three columns (board | moves | tools); laptops get the board beside a column with the move list on top and the tools scrolling under it; narrow screens stack
  - training screens (tactics, endgames, think, journal cards, master games) size the board the same way; master-game moves moved beside the board
- *Line navigation*: ▶ always follows the main line, or the variation I'm already in. Variations are entered on purpose:
  - ↓ steps into a variation (or to the next alternative move), ↑ steps back out to the line it branched from
  - at a branch point the controls list the choices ("Next: 6.c3 6.Bh6")
  - F or ⇅ flips the board; the mouse wheel over the board steps through moves; a ? button lists every shortcut
- *Look and feel*:
  - Lichess-style move list
  - line editing (make main line, delete) only shows when it applies
  - softer current-move highlight, card shadows, hover states, an accent bar on the current page in the sidebar
  - game list rows open on click; serious unreviewed games get a "Review" button and results are coloured
  - Due today now sits at the top of My plan, with waiting items highlighted

**Built: teaching toolkit (2026-11-24)** (`analysis/teaching.py`, `server/teaching_api.py`, `web/src/features/teach/`)
- *Lessons* in the plan's two shapes:
  - the weekly ten-minute lesson: example, guided question, student explanation, exercise, playful application, recap
  - the 45-minute lesson: warm-up 5, concept 10, guided exercises 10, game or simplified position 15, recap 5
- *Build a draft*: pick a concept and the lesson is filled from my library, with notes, coaching questions and a mini-game:
  - concepts: undefended pieces, checks/captures/threats, forks, pins, skewers, back-rank mate, opposition, the square, opening principles, K+Q mate
  - sources: puzzles from my games tagged with the right motif, error-journal positions, endgame studies
- *Editor*:
  - autosave, per-section minutes, notes, the plan's six coaching questions plus my own
  - each position has a question and a hidden answer
  - add positions from my puzzles, journal, studies, a pasted FEN, or a mini-game
- *Teach mode*:
  - one step per position, with a countdown per section
  - the answer stays hidden until I reveal it, then its line is in the move list
  - a free board (workspace layout) to show other lines
  - the plan's recap at the end (one success, one takeaway); logging it counts toward the week's teaching target
- *Mini-games* (the plan's list):
  - pawn race, opposition and queen against pawns: tablebase-checked positions played with the endgame coach (new generator families `race`, `qpawns`)
  - find every check, and spot the undefended pieces: positions from my games, self-checking
  - play from a finished opening (my repertoire lines and the Caro-Kann/Slav master starts) and play without queens: against Stockfish at five strength levels (skill 0–20), or two players on one board
- *Plan*: "Ten-minute lesson prepared" now counts lessons built (with at least one position) or taught that week; day 7 of the first week links to Teaching.

**Built: history track (2026-11-24)** (`analysis/history.py`, `server/history_api.py`, `web/src/features/history/`)
- The plan's seven units as a timeline:
  - each has a short era summary, "what changed in chess thinking", famous games, and a written answer to the unit's question
  - the current unit opens first
- 18 famous games, played as guess-the-move with the winner's side preselected:
  - from Castellví–Vinyoles 1475 and Greco through Anderssen, Morphy, Steinitz, Lasker, Capablanca, Nimzowitsch, Réti, Botvinnik, Spassky, Fischer, Karpov, Kasparov, Deep Blue and Carlsen–Ernst
  - three are Caro-Kanns, the repertoire opening
  - they are stored as master games, so the same player, engine scoring and plan counting apply
  - each game has hand-written key-moment notes, checked to sit on the right moves
- Move lists verified:
  - legality, and the expected mates
  - the Lichess masters database for three games
  - published scores (Wikipedia, the Hastings 1895 archive, Exeter CC) for six more
  - Capablanca–Tartakower is only partly checked: moves 34–52 against ChessBase
- Every other week (14 days since the last history game or answer), "history session" shows in Due today on My plan.
- Fix in passing: positional notes on master games credited a pawn weakness to the move *before* the one that created it (the check compared against positions two and four plies later). They now require the weakness right after the move as well.

**Built: second optimization and UX pass (2026-11-24)**
- *Performance* (measured per page in a browser):
  - openings requests reuse the loaded games and cache the tree and suggestions until data changes; the report page's slowest call went from ~730 ms to ~23 ms and an explorer step from ~100 ms to ~15 ms
  - heavy reports are warmed in the background when the server starts
  - `/api/meta` (polled every 15 s) is cached: ~25 ms to ~10 ms
  - every page's slowest API call is now under 70 ms
- *Sidebar badges*: the "Due today" numbers on each section (games to review, puzzles, journal cards, endgame tests, repertoire lines, history).
- *Rating over time* on Overview:
  - rapid or blitz, over 3 months, 1 year, all time or since the plan started
  - the 1550–1650 target band and a plan-start marker
  - hover for each game; a table of the numbers
  - long breaks in play aren't joined by a line
- *Openings report*: a sticky bar to jump between As White, each Black defence and Lines to repair.
- *My plan*:
  - local, relative sync time
  - games table dates no longer wrap and results are coloured
  - the sixteen-week tracker folds away
- *Error journal*: an empty journal points straight at the next serious game to review.

**Next, in order**
1. ~~**Game review with the engine hidden until I've written notes.**~~ Built (see above). Answer the plan's five questions, mark the turning point and write a one-sentence lesson before the engine is shown. Then compare my notes with the engine. Ticking a review marks the game "analyzed".
2. ~~**An error journal that fills itself in, using the plan's 8 categories.**~~ Built (see above). Each mistake gets a suggested category from the data:
   - hanging piece (undefended after my move)
   - missed threat (the opponent's tactic existed before my move)
   - time trouble (clock below 10%)
   - opening misunderstanding (in "lines to repair")
   - endgame (by game phase)

   I confirm the category and write a lesson. Entries become review cards.
3. ~~**Tactics from my own games, including puzzles that don't announce a tactic.**~~ Built (see above). Missed and allowed tactics, mixed with quiet positions where I first decide whether a tactic exists. The slow-puzzle procedure is built in (forcing moves → best defence → name the motif). Sessions count toward the weekly tactics target automatically.
4. ~~**Thinking-routine drill and calculation worksheet.**~~ Built (see above). The plan's four in-game questions as an exercise on my positions (includes "find every legal check"). The worksheet takes candidates, a main line typed without moving pieces, the opponent's best defence and an evaluation, and the engine grades each part.
5. ~~**Positional themes (weeks 5–8).**~~ Built (see above). Find examples of each theme in my games (piece activity, pawn structure, exchanges, plans), plus master games played as "guess the move".
6. ~~**Repertoire workflow (weeks 9–12).**~~ Built (see above). Notes per line using the plan's fields (piece placement, pawn breaks, recurring tactics, favorable exchanges, sidelines). After each game, jump to the move where I left my repertoire and add one note.
7. ~~**Teaching toolkit.**~~ Built (see above). A builder for 45-minute lessons, with positions pulled from my library. The plan's mini-games (pawn races, opposition, capture every undefended piece, queen against pawns, play without queens) as games against the engine.
8. ~~**History track.**~~ Built (see above). Seven units, each with famous games played as "guess the move".

## 7. Next steps (planned 2026-11-24)

All eight roadmap items are built, but little has been used yet: 0 games reviewed, an empty error journal, 4 of
2,681 puzzles tried, 1 serious game. The priority now is using the app, keeping the data safe, and building only
what makes daily training easier.

**Step 1: train with it for two weeks (me)**
- Review the 15+10 game vs Fede2017 to the lesson and add its mistakes to the journal.
- Each week: 3 serious games, 4 slow tactics sessions, one endgame session; the sidebar badges show what's due.
- Two weeks of real use decide the next features better than guesses.

**Step 2: protect the data (small, first)**: done except the git remote (2026-11-24)
- ~~Automatic daily backups~~ Built: `analysis/backup.py`. Daily backups of `data/trainer.db` (reviews, journal, notes, lessons all live there), keeping the last
  few, with a restore.
- ~~An off-machine copy of the code~~ Done: on GitHub at https://github.com/eharig09/chess-trainer (public since
  2026-12-06; set up with `Setup.cmd`, see the README).
- ~~Saved checks~~ Built: `tests/` (unit, API, browser) run with `python -m pytest`; 57 checks.
- Also: the Overview page shows the latest backup with a "Back up now" button; `BACKUP_DIR` in `.env` adds an off-machine copy.

**Step 3: build next, ranked by impact on the 1550–1650 rapid target**
1. ~~*Today's session*~~ Built (`#/today`, under My plan, with a badge): one button that runs due puzzles → journal cards → repertoire drill → endgame test, with a
   timer. Removes navigation, so daily training happens.
2. ~~*Time-use report*~~ Built (`#/time`, Stats → Time use; `analysis/timeuse.py`). From clock data (12,247 moves have clocks): where time goes, moves in time trouble, fast
   moves in critical positions. 7 of the last 50 games were lost on time.
3. ~~*Converting won positions*~~ Built (Train → Winning positions, `analysis/conversion.py`; 27 positions, 10 rapid): positions from my games where I was ahead and didn't win, replayed against the
   engine until converted. 12% of the last 50 games were lost after a lasting material lead.
   - Same "lasting lead" as the plan measure (3+ points after two opponent replies) plus the engine agreeing (≥80%).
     Played with the endgame coach under a new "convert" goal: done when the tablebase says win, or the engine
     gives ≥97% with a 5+ point lead; a move that drops the win is flagged. Each shows where the game slipped.
4. ~~*Sunday review*~~ Built (`analysis/weekly.py`; the weekly sheet on My plan, and a Sunday step in Today's session): the weekly sheet filled in automatically, with a suggested focus for next week from the
   journal and the plan's measures.
5. ~~*Pre-game warm-up*~~ Built (`#/warmup`, linked from Today's session; nothing recorded): five minutes before a serious game: the thinking routine plus three quick puzzles on my
   most-missed motifs.

   - First findings (2026-11-24): time losses are a blitz problem (22 of 184 blitz games, 2 of 46 rapid). In rapid
     the median player keeps 66% of the clock at move 20 and 36% at move 30. The actionable list is "critical moments
     rushed": only-move positions played in under 10 s with time left (66 so far, the latest two in the 15+10 game
     vs Fede2017: 54...Rxa4 in 1 s and 55...Ra2 in 4 s with 2½ minutes left).
   - Deliberately not shown: "found the only move fast vs slow". Fast only-moves are mostly obvious recaptures, so it
     made slow thinking look worse (79% vs 53%), which would teach the wrong lesson.

   - Three short shots (lines of 3 plies or fewer, not tried in 3 days) on the two most-missed named motifs (now
     hanging pieces and forks), the thinking routine, and the clock plan from the rapid time-use numbers.
- Also built on request: engine arrows. The engine panel shows the best move (blue) and other candidates (faint);
  hovering a move in a line shows it in amber with the moves before it. Hovering a move in the explorer table
  draws it too.

- Also on request (2026-11-24):
  - Tactics: pause (button or P; switching tabs pauses too) hides the board and stops the clock; a session counter
    shows time and puzzles against the plan's 15 minutes / 10 puzzles.
  - Analysis layout: from 1280px wide, board | full-height move list | tools; tools are one tabbed panel instead of a
    stack of cards (review: Your analysis / Engine check / Engine lines / Repertoire); the sidebar collapses to an
    icon rail (remembered; starts collapsed on screens under 1500px).

**Step 4: timed to the plan**
- Week 9 (Jan 19): choosing a White repertoire: pick a first move (the plan suggests 1.e4) and seed starter lines.
- Week 13 (Feb 16): import over-the-board games from PGN (phase 4 asks for an OTB session).
- Any time: install as a phone/tablet app for puzzles and drills away from the computer.

**Not now:** more content (studies, eras, mini-games) until usage shows a gap.

## 8. Play style and any Lichess player (2026-12-06)

### Play style (done)
`analysis/style.py`, page *Stats → Play style*. Every measure is taken for me and for my opponents in the same games
(players at my level, same openings and time controls), and a difference is called out only when it holds game by
game (paired comparison, |t| ≥ 2 over 15+ games). Axes: sharpness (forcing moves, problems set), aggression (king
pressure, pawn storms, sound sacrifices), trades (equal trades, queen trades, bishop for knight, bishop pair), space
(advanced pawns, pawn moves) and king safety (castling). Then where the style works: win% lost per move in sharp vs calm
positions and by phase, converting a clear edge vs holding a bad position, and score by pawn structure at move 20.
Per-game numbers are cached in `style_games` (recomputed when `style.VERSION` changes).

Ideas for later: style over time (this month vs last year), style by opening, and feeding the weak spots (e.g. sharp
positions) into the daily plan.

### Any Lichess player: first step (done)
- `analysis/profile.py`: the account comes from the token (Lichess `/api/account`), kept in `data/profile.json`
  (git-ignored). No username in the code. An install from before profiles finds its player in the games.
- Settings → Lichess account: paste a token (the link asks for puzzle:read and study:read), checked with Lichess first.
  A token of another account is refused while the database holds someone else's games.
- The token can still come from `LICHESS_TOKEN` in the environment or `.env`.

### Any Lichess player: still to do
1. **Per-player data folders.** `data/players/<name>/` with its own `trainer.db`, `profile.json`, raw PGNs and backups,
   and a player switcher. Engine evals, the explorer cache, tablebase results, opening names and the puzzle database don't
   depend on the player: move them to a shared database so a second player doesn't redo the engine work.
2. **First run.** No games yet: connect a token → full sync with progress → engine analysis in the background, with the
   pages saying what's still being prepared rather than showing empty reports.
3. **The plan is mine.** `analysis/plan.py` is my 16-week PDF plan (phases, bullets, targets) with my choices (start
   2026-11-24, rapid 1550–1650, puzzle start 1931, Caro-Kann/Slav, London). Make the phases a default template, and take
   the start date, goals and baseline from the player's own ratings at first sync (the settings are already editable).
4. **Constants tuned to me.** The opening explorer's rating buckets (`explorer.RATINGS`, 1200–1600) should follow the
   player's rating; the same for the club comparison in repertoire gaps.
5. **Wording.** README/PLAN describe a personal app; some page text speaks of "your plan" in ways that assume the PDF.
6. **The packaged app.** `packaging/build.ps1` points the exe at this project folder (`home.txt`), so it shares my
   database. A build for someone else must use its own folder (`%LOCALAPPDATA%\Chess Lab`, already the fallback).
7. **Tokens.** Stored in plain text beside the database, like `.env`. For a shared machine, use the Windows credential
   store instead.
