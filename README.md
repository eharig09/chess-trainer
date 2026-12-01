# Chess Lab

<img src="packaging/logo.png" alt="Chess Lab logo" width="96">

A personal training app built from my Lichess games (`eharig09`). See [PLAN.md](PLAN.md) for the roadmap.

## Layout
| Path | What |
|---|---|
| `data/raw/` | Lichess PGN exports |
| `data/trainer.db` | SQLite: games, moves, engine evals, training history |
| `analysis/` | Pipeline + logic: `ingest.py` (PGN → DB), `engine.py` (Stockfish batch + on-demand), `names.py` (opening names), `openings.py` (report, tree, mistakes, suggestions), `catalog.py` (suggestable openings with main lines), `explorer.py` (Lichess explorer client), `endgame_books.py` (study books), `coach.py` (move judging + opponent), `tablebase.py`, `endgames.py` (studies from my games), `plan.py` (my 16-week study plan + progress measures), `sync.py` (Lichess game sync), `review.py` (game review + error categories), `tactics.py` (puzzles from my games + weakness report), `motifs.py` (tactic motif tags), `drills.py` (thinking routine + calculation worksheet grading), `themes.py` (positional theme detectors + examples), `masters.py` (Lichess masters games), `repertoire.py` (repertoire notes, game exits, drills) |
| `data/ref/openings/` | Lichess chess-openings dataset (CC0) used for opening names |
| `server/` | FastAPI API (`main.py`, `openings_api.py`, `endgames_api.py`, `plan_api.py`, `review_api.py`, `tactics_api.py`, `drills_api.py`, `lines_api.py`, `themes_api.py`, `repertoire_api.py`) + shared game filter (`filters.py`) |
| `web/` | React + Vite front end |
| `chess_lab.py`, `packaging/` | Desktop app: launcher, icon, PyInstaller spec, build script |
| `engines/stockfish.exe` | Stockfish 19 (not committed) |

## First-time setup
```powershell
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
cd web; npm install; cd ..
# Download Stockfish (Windows x86-64) from https://stockfishchess.org/download/ into engines\stockfish.exe
```

## Everyday commands (run from the project root)
```powershell
# Import new PGNs placed in data\raw\ (already-imported games are skipped)
.venv\Scripts\python -m analysis.ingest

# Engine analysis. Resumable and cached per position; safe to stop with Ctrl+C.
.venv\Scripts\python -m analysis.engine --workers 3       # use fewer workers to keep the laptop cooler
.venv\Scripts\python -m analysis.engine --status

# Run the app (serves the built web UI too) → http://127.0.0.1:8000
cd web; npm run build; cd ..
.venv\Scripts\python -m uvicorn server.main:app --port 8000

# Lichess games: new ones since my newest (the app's "Sync Lichess", also automatic every 30 minutes on Today
# and Plan), or a full sweep of my whole history for any game that's missing ("Full sweep"). Both import blitz,
# rapid and classical, and bullet from the plan's start; correspondence/AI games and old bullet stay out.
.venv\Scripts\python -m analysis.sync
.venv\Scripts\python -m analysis.sync --full

# Opening studies (Openings → Studies): built-in annotated chapters for my repertoire (1...c6 as Black, the London
# as White) live in analysis/opening_studies.py (PGN with comments, NAGs and [%cal] arrows); Lichess studies or PGN
# can be imported in the app. A chapter can be added to my repertoire (moves the study marks ?/??/?! are left out)
# and played from memory ("Quiz me"), which counts as repertoire work. The tests check every built-in move is legal.

# Tactics: rebuild puzzles from my games (also runs automatically after an engine pass) / print the report
.venv\Scripts\python -m analysis.tactics
.venv\Scripts\python -m analysis.tactics --report

# Positional theme examples from my games (also runs automatically after an engine pass)
.venv\Scripts\python -m analysis.themes

# Endgames: rebuild the "From my games" book (re-run after the engine pass for more studies)
.venv\Scripts\python -m analysis.endgames
# Check every endgame study position and solution against the tablebase / engine
.venv\Scripts\python -m analysis.endgame_books --validate

# Re-label opening names (after updating data/ref/openings/*.tsv)
.venv\Scripts\python -m analysis.names

# Front-end development with hot reload → http://localhost:5173 (proxies /api to :8000)
cd web; npm run dev
```

## Desktop app (Chess Lab.exe)
`dist\Chess Lab.exe` is one self-contained file: copy it anywhere (the Desktop, say) and double-click it. It starts
the server and opens the app in its own window (Edge WebView2); closing the window stops it. Wherever it is, it uses
this project folder's data (database, Stockfish, `.env`, backups), whose path is built into the exe, so it and the
source runs share one database.
```powershell
# Build (or rebuild after changing the code). Close Chess Lab first. Builds the web UI and dist\Chess Lab.exe,
# replaces a Chess Lab.exe on the Desktop with the new build (or makes a Desktop shortcut), adds a Start menu shortcut
powershell -ExecutionPolicy Bypass -File packaging\build.ps1

# New logo: regenerate every icon from it, then rebuild
.venv\Scripts\python packaging\make_icons.py "path\to\logo.png"

# Run the desktop app from source instead
.venv\Scripts\python chess_lab.py

# The command-line tools, run through the packaged app
& "dist\Chess Lab.exe" --run-module analysis.sync     # output goes to logs\sync.log
```
The app serves on http://127.0.0.1:8765 (set `CHESS_LAB_PORT` to change it); opening it again while it's running
opens a second window. Its errors go to `logs\chess-lab.log`. `CHESS_LAB_HOME`, or a `home.txt` beside the exe
holding a folder path, points it at another data folder.

## Optional: compare with players at your rating
The Lichess Opening Explorer requires a (free) personal API token. Create one at
https://lichess.org/account/oauth/token (no scopes needed) and put it in a `.env` file in the project root:
```
LICHESS_TOKEN=lip_xxxxxxxxxxxxxxxx
```
Restart the server. The opening explorer and suggestions will then show how 1200–1600 rated players score
with each move (blitz + rapid). Responses are cached in the database, so each position is fetched once.
Without a token, suggestions use the engine and your own games only.

## Puzzle library (Lichess puzzle database)

Endgame puzzles and the tactics themes come from the Lichess puzzle database (public domain, CC0). To (re)build
the library: download https://database.lichess.org/lichess_db_puzzle.csv.zst (about 300 MB) to `data/raw/`, then

    .venv\Scripts\python -m analysis.puzzle_library data/raw/lichess_db_puzzle.csv.zst

It keeps a balanced selection (well-rated, often-played puzzles, up to 400 per theme and 200-point band, about
87,000 in all). The download itself isn't needed afterwards and is ignored by git.

## Backups
Everything you write in the app (reviews, journal, notes, lessons, attempts) is in `data/trainer.db`. The server
backs it up once a day to `data/backups/` (the newest 14 are kept); the Overview page shows the latest backup and
has a "Back up now" button. The Lichess puzzle library (~40 MB, rebuilt from the raw download) is left out of the
backups; a restore copies it over from the database being replaced.
```
.venv\Scripts\python -m analysis.backup            # back up now
.venv\Scripts\python -m analysis.backup --list     # list backups
# restore: stop the server first; the current database is saved before it's replaced
.venv\Scripts\python -m analysis.backup --restore data\backups\trainer-2026-11-24.db
```
To keep a copy off this computer, add a second folder to `.env`, for example a OneDrive folder:
```
BACKUP_DIR=C:\Users\<you>\OneDrive\chess-trainer-backups
```

## Checks
```
.venv\Scripts\python -m pip install -r requirements-dev.txt   # once
.venv\Scripts\python -m pytest                                # unit + API checks; browser checks too if the server is running
```
The browser checks use your installed Microsoft Edge (no browser download) against http://127.0.0.1:8000 with
the built front end, so run `npm run build` in `web` first. They only read data, except the review-navigation
check, which restores the game's saved lines afterwards.

## Notes
- `uvicorn --reload` can hang on Windows when started from a background shell; restart the server manually instead.
