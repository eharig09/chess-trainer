# Chess Lab

<img src="packaging/logo.png" alt="Chess Lab logo" width="96">

A chess training app built from your own Lichess games: it finds your mistakes, turns them into puzzles and drills,
follows a 16-week study plan, and shows how you play. It runs on your own Windows computer; your games and progress
stay there. See [PLAN.md](PLAN.md) for how it's built and what's next.

## Setup (Windows 10 or 11)

You need about 1.5 GB of disk space and an internet connection for the setup. Nothing else has to be installed
first: the setup offers to install Python and Node.js if they're missing.

**1. Get the code.** Either
- with Git: `git clone https://github.com/eharig09/chess-trainer.git`, or
- without Git: on the GitHub page, click **Code → Download ZIP**, then right-click the ZIP and choose **Extract All**.

Put the folder wherever you like (your Documents, say). Your data will live inside it.

The repository is public at https://github.com/eharig09/chess-trainer, so no GitHub account is needed to copy it.

Your own data stays on your computer: the database (`data\trainer.db`), your account and token (`data\profile.json`),
`.env`, backups and logs are all left out of git, so they're never uploaded, even if you commit and push changes of
your own. The two PGN files already in `data\raw\` are the author's games; the app skips them for any other player.

**2. Run the setup.** Open the folder and double-click **`Setup.cmd`**. It takes 2-5 minutes and shows each step:

| Step | What it does |
|---|---|
| 1-2 | Checks for Python 3.11+ and Node.js, and offers to install them (with winget) if they're missing |
| 3 | Creates a private Python environment (`.venv`) and installs the packages |
| 4 | Builds the app's pages |
| 5 | Downloads the Stockfish chess engine into `engines\` |
| 6 | Creates your database; offers the optional Lichess puzzle library (300 MB, 5-15 minutes; you can add it later) |
| 7 | Builds `Chess Lab.exe` and puts it on your Desktop and in the Start menu |

If Windows warns about an unrecognised app when you double-click `Setup.cmd`, choose **More info → Run anyway**.

**3. Open Chess Lab and connect your Lichess account.** The welcome box on the first page shows the two steps:
1. **Connect your Lichess account:** click **Open Settings → Connect a token**, follow the link to create a token on
   Lichess (it asks for the two permissions the app uses), copy it, paste it into Chess Lab and click **Connect**.
   The token is checked with Lichess and kept on your computer only (in `data\profile.json`).
2. **Load your games:** click **Load my games**. Your whole Lichess history (blitz, rapid and classical) comes in once;
   later games come with **Sync Lichess** on the Plan and Today pages (also automatic every 30 minutes).

The engine then analyses your games in the background (progress at the bottom of the sidebar). Puzzles, reports and
drills fill in as it goes. The first pass over a long history can take a few hours; if you close the app, it stops and
carries on where it left off the next time you open it.

**4. Make the plan yours.** Your plan starts on the day you set up. In **My plan → Settings** you can change the start
date, your rating goal and your repertoire.

### Updating
Get the new code (`git pull`, or download the ZIP again and copy your old folder's `data`, `engines` and `.env` into
the new one), close Chess Lab, and double-click **`Setup.cmd`** again. Your data is never touched by the setup.

### Setup options
```powershell
powershell -ExecutionPolicy Bypass -File setup.ps1 -PuzzleLibrary   # add the puzzle library later
powershell -ExecutionPolicy Bypass -File setup.ps1 -NoDesktopApp    # no exe: start with .venv\Scripts\python chess_lab.py
powershell -ExecutionPolicy Bypass -File setup.ps1 -Yes             # no questions (installs Python/Node if missing)
```

### If something goes wrong
- **"Python/Node.js was installed but can't be found yet":** close the window and double-click `Setup.cmd` again.
- **"Chess Lab is running":** close Chess Lab, then run the setup again.
- **Connecting the token fails:** make sure you copied the whole token (it starts with `lip_`) and that it hasn't been
  deleted on Lichess. Each Chess Lab folder holds one player's games; to use a different account, use a fresh copy.
- **The app shows an error page:** the details are in `logs\chess-lab.log`.

---

# For developers

## Layout
| Path | What |
|---|---|
| `data/raw/` | Lichess PGN exports |
| `data/trainer.db` | SQLite: games, moves, engine evals, training history |
| `analysis/` | Pipeline + logic: `ingest.py` (PGN → DB), `engine.py` (Stockfish batch + on-demand), `names.py` (opening names), `openings.py` (report, tree, mistakes, suggestions), `catalog.py` (suggestable openings with main lines), `explorer.py` (Lichess explorer client), `endgame_books.py` (study books), `coach.py` (move judging + opponent), `tablebase.py`, `endgames.py` (studies from my games), `plan.py` (my 16-week study plan + progress measures), `sync.py` (Lichess game sync), `review.py` (game review + error categories), `tactics.py` (puzzles from my games + weakness report), `motifs.py` (tactic motif tags), `drills.py` (thinking routine + calculation worksheet grading), `themes.py` (positional theme detectors + examples), `masters.py` (Lichess masters games), `repertoire.py` (repertoire notes, game exits, drills, edits), `rep_chapters.py` (repertoire lines grouped into chapters), `rep_fixes.py` (opening mistakes from the journal fixed in the repertoire), `opening_puzzles.py` (puzzles from my openings), `rep_conflicts.py` (positions where my lines play more than one move), `books.py` (book work logged by hand, counted for the day and week), `book.py` (the opening book beside analysis boards: masters, club players, my games) |
| `data/ref/openings/` | Lichess chess-openings dataset (CC0) used for opening names |
| `server/` | FastAPI API (`main.py`, `openings_api.py`, `endgames_api.py`, `plan_api.py`, `review_api.py`, `tactics_api.py`, `drills_api.py`, `lines_api.py`, `themes_api.py`, `repertoire_api.py`, `books_api.py`) + shared game filter (`filters.py`) |
| `web/` | React + Vite front end |
| `chess_lab.py`, `packaging/` | Desktop app: launcher, icon, PyInstaller spec, build script |
| `engines/stockfish.exe` | Stockfish 19 (not committed) |

## Setup by hand
`setup.ps1` does all of this; by hand it is:
```powershell
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements-build.txt     # requirements.txt if you don't need the exe
cd web; npm ci; npm run build; cd ..
# Stockfish for Windows (https://stockfishchess.org/download/) saved as engines\stockfish.exe
```

## Everyday commands (run from the project root)
```powershell
# Import PGNs placed in data\raw\ (already-imported games, and games the player isn't in, are skipped)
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
the server and opens the app in its own window (Edge WebView2); closing the window shuts it all down within a few
seconds (the server, its Stockfish engines and a background engine pass, which resumes the next time the app opens). Wherever it is, it uses
the data of the project folder it was built from (database, Stockfish, `.env`, backups), whose path is built into the
exe, so it and the source runs share one database.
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

## The Lichess account and token
The app's player comes from the token (`analysis/profile.py`): connect it in **Settings → Lichess account**, and it's
kept in `data/profile.json` (git-ignored). A `LICHESS_TOKEN=lip_...` line in a `.env` file in the project root, or the
`LICHESS_TOKEN` environment variable, works too. Without a token the opening explorer (how 1200-1600 players score with
each move), master games and puzzle activity are off; games still sync.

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
