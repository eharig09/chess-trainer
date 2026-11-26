"""Backups of data/trainer.db: everything I write (reviews, journal, notes, lessons, attempts) lives there.

The server makes one backup a day (at start and then hourly checks), keeping the newest KEEP files in
data/backups/. Set BACKUP_DIR in .env to also copy each backup to a second folder (e.g. a OneDrive folder) so a
copy lives off this machine.

The Lichess puzzle library (lib_puzzles, lib_puzzle_themes: about 40 MB) is left out of the daily backups: it is
rebuilt from data/raw/lichess_db_puzzle.csv.zst with `python -m analysis.puzzle_library`, and a restore copies it
over from the database being replaced. My own library rating and practice history are kept as usual.

Usage:
    python -m analysis.backup             # back up now
    python -m analysis.backup --list      # list backups
    python -m analysis.backup --restore data/backups/trainer-2026-11-24.db
                                          # stop the server first; the current DB is backed up before restoring
"""
from __future__ import annotations

import argparse
import os
import shutil
import sqlite3
import threading
import time
from datetime import date, datetime
from pathlib import Path

from analysis.common import DATA_DIR, DB_PATH, ROOT

BACKUP_DIR = DATA_DIR / "backups"
KEEP = 14
LIBRARY_TABLES = ("lib_puzzles", "lib_puzzle_themes")    # rebuildable from the raw Lichess file


def _extra_dir() -> Path | None:
    val = os.environ.get("BACKUP_DIR")
    if not val:
        env = ROOT / ".env"
        if env.exists():
            for line in env.read_text(encoding="utf-8").splitlines():
                if line.strip().startswith("BACKUP_DIR="):
                    val = line.split("=", 1)[1].strip().strip('"')
    return Path(val) if val else None


def backup(db: Path = DB_PATH, dest_dir: Path | None = None, tag: str | None = None, keep: int = KEEP,
           library: bool = False) -> Path:
    """Consistent copy via SQLite's online backup (safe while the app and the engine job are writing).
    The puzzle library is left out unless `library`. Only a backup to the usual folder (no `dest_dir`) is also
    copied to the BACKUP_DIR folder: a copy made somewhere else (a test's temporary folder) never touches it."""
    usual = dest_dir is None
    dest_dir = dest_dir or BACKUP_DIR          # looked up at call time, so tests can point it elsewhere
    dest_dir.mkdir(parents=True, exist_ok=True)
    name = f"trainer-{tag or date.today().isoformat()}.db"
    out = dest_dir / name
    tmp = out.with_suffix(".tmp")
    src = sqlite3.connect(db)
    dst = sqlite3.connect(tmp)
    try:
        src.backup(dst)
        if not library:
            have = {r[0] for r in dst.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            for t in LIBRARY_TABLES:
                if t in have:
                    dst.execute(f"DELETE FROM {t}")
            dst.commit()
            dst.execute("VACUUM")
    finally:
        dst.close()
        src.close()
    os.replace(tmp, out)
    _prune(dest_dir, keep)
    extra = _extra_dir() if usual else None
    if extra:
        try:
            extra.mkdir(parents=True, exist_ok=True)
            shutil.copy2(out, extra / name)
            _prune(extra, keep)
        except OSError:
            pass            # the local backup still exists; the second copy is best effort
    return out


def _prune(folder: Path, keep: int) -> None:
    files = sorted(folder.glob("trainer-*.db"), key=lambda p: p.stat().st_mtime, reverse=True)
    for old in files[keep:]:
        try:
            old.unlink()
        except OSError:
            pass


def list_backups(folder: Path | None = None) -> list[dict]:
    folder = folder or BACKUP_DIR
    out = []
    for p in sorted(folder.glob("trainer-*.db"), key=lambda p: p.stat().st_mtime, reverse=True):
        st = p.stat()
        out.append({"name": p.name, "size_mb": round(st.st_size / 1e6, 1),
                    "time": datetime.fromtimestamp(st.st_mtime).isoformat(timespec="minutes")})
    return out


def status() -> dict:
    b = list_backups()
    extra = _extra_dir()
    return {"latest": b[0] if b else None, "count": len(b), "keep": KEEP, "folder": str(BACKUP_DIR),
            "extra_folder": str(extra) if extra else None}


def restore(path: Path, db: Path = DB_PATH, safety_dir: Path | None = None) -> Path:
    """Replace the DB with a backup (server stopped). The current DB is backed up first; returns that copy."""
    if not path.exists():
        raise FileNotFoundError(path)
    con = sqlite3.connect(path)
    try:
        ok = con.execute("PRAGMA integrity_check").fetchone()[0]
    finally:
        con.close()
    if ok != "ok":
        raise ValueError(f"{path} failed the integrity check: {ok}")
    safety = backup(db, safety_dir, tag=f"before-restore-{datetime.now():%Y%m%d-%H%M%S}", keep=KEEP + 5, library=True)
    for suffix in ("-wal", "-shm"):
        side = Path(str(db) + suffix)
        if side.exists():
            side.unlink()
    shutil.copy2(path, db)
    _refill_library(db, safety)
    return safety


def _refill_library(db: Path, source: Path) -> None:
    """After a restore: the puzzle library (left out of backups) comes back from the database that was replaced."""
    con = sqlite3.connect(db)
    try:
        con.execute("ATTACH DATABASE ? AS src", (str(source),))
        tables = lambda schema: {r[0] for r in con.execute(f"SELECT name FROM {schema}.sqlite_master WHERE type='table'")}
        main, src = tables("main"), tables("src")
        for t in LIBRARY_TABLES:
            if t in main and t in src and not con.execute(f"SELECT 1 FROM main.{t} LIMIT 1").fetchone():
                con.execute(f"INSERT INTO main.{t} SELECT * FROM src.{t}")
        con.commit()
    finally:
        con.close()


def start_daily(interval_s: int = 3600) -> None:
    """Background thread for the server: today's backup if missing, then check again every hour."""
    def run():
        while True:
            try:
                if not (BACKUP_DIR / f"trainer-{date.today().isoformat()}.db").exists():
                    backup()
            except Exception:
                pass
            time.sleep(interval_s)
    threading.Thread(target=run, name="daily-backup", daemon=True).start()


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--list", action="store_true")
    ap.add_argument("--restore", type=Path)
    a = ap.parse_args()
    if a.list:
        for b in list_backups():
            print(f"{b['time']}  {b['size_mb']:6.1f} MB  {b['name']}")
    elif a.restore:
        safety = restore(a.restore)
        print(f"Restored {a.restore}. The previous database was saved as {safety}.")
    else:
        print(f"Backed up to {backup()}")


if __name__ == "__main__":
    main()
