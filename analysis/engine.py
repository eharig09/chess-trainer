"""Background Stockfish analysis of every position in the DB.

Usage:
    python -m analysis.engine                  # analyse everything not yet cached
    python -m analysis.engine --workers 3 --nodes 1000000
    python -m analysis.engine --status         # print progress and exit

Resumable: results are cached per position (EPD); stopping and restarting only loses in-flight work.
Most recent games are analysed first, so reports become useful early.
"""
from __future__ import annotations

import argparse
import json
import logging
import os
import subprocess
import sys
import queue
import threading
import time

import chess
import chess.engine

from analysis.common import DATA_DIR, FROZEN, ROOT, STOCKFISH, connect

log = logging.getLogger("chess_lab.engine")


def pending_positions(con) -> list[str]:
    """Positions without an eval, ordered by the most recent game they occur in."""
    rows = con.execute(
        """
        WITH pos AS (
            SELECT m.epd_before AS epd, g.date AS date FROM moves m JOIN games g ON g.id = m.game_id
            UNION ALL
            SELECT final_epd, date FROM games
        )
        SELECT epd, MAX(date) AS d, epd IN (SELECT epd FROM evals) AS have FROM pos
        WHERE epd NOT IN (SELECT epd FROM evals)
           -- quick single-line evals made on demand by the app get redone at full strength
           OR epd IN (SELECT epd FROM evals WHERE best_uci IS NOT NULL AND json_array_length(multipv) < 2)
        GROUP BY epd ORDER BY d DESC
        """
    ).fetchall()
    # ...except where there is only one legal move: one line is all the engine can give, so it's already complete
    return [r["epd"] for r in rows if not r["have"] or chess.Board.from_epd(r["epd"])[0].legal_moves.count() > 1]


def status(con) -> dict:
    total = con.execute(
        "SELECT COUNT(*) FROM (SELECT epd_before FROM moves UNION SELECT final_epd FROM games)"
    ).fetchone()[0]
    done = con.execute("SELECT COUNT(*) FROM evals").fetchone()[0]
    done = min(done, total)     # on-demand evals of positions outside my games also live in the cache
    return {"done": done, "total": total, "pct": round(100 * done / total, 1) if total else 0.0}


def _score(pov_score: chess.engine.PovScore) -> tuple[int | None, int | None]:
    s = pov_score.white()
    return s.score(), s.mate()


def analyse_epd(eng: chess.engine.SimpleEngine, epd: str, nodes: int, multipv: int, game: object | None = None) -> tuple:
    """One position → a row for the evals table."""
    name = eng.id.get("name", "stockfish")
    board = chess.Board()
    board.set_epd(epd)
    if board.is_game_over():
        if board.is_checkmate():   # side to move is mated
            return (epd, None, -1 if board.turn == chess.WHITE else 1, None, "[]", 0, 0, name)
        return (epd, 0, None, None, "[]", 0, 0, name)
    infos = eng.analyse(board, chess.engine.Limit(nodes=nodes), multipv=multipv, game=game)
    lines = []
    for info in infos:
        if "pv" not in info:
            continue
        cp, mate = _score(info["score"])
        lines.append({"uci": info["pv"][0].uci(), "cp": cp, "mate": mate,
                      "pv": [m.uci() for m in info["pv"][:12]]})
    top = infos[0]
    cp, mate = _score(top["score"])
    return (epd, cp, mate, lines[0]["uci"] if lines else None, json.dumps(lines),
            top.get("nodes", 0), top.get("depth", 0), name)


# Stockfish is a console program: started from the windowed Chess Lab.exe without this flag, Windows gives each new
# engine process its own console window (one pops up whenever an engine starts or is restarted).
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def open_stockfish() -> chess.engine.SimpleEngine:
    return chess.engine.SimpleEngine.popen_uci(str(STOCKFISH), creationflags=NO_WINDOW)


def worker(jobs: queue.Queue, results: queue.Queue, nodes: int, multipv: int, hash_mb: int) -> None:
    eng = open_stockfish()
    eng.configure({"Threads": 1, "Hash": hash_mb})
    try:
        while (epd := jobs.get()) is not None:
            results.put(analyse_epd(eng, epd, nodes, multipv))
    finally:
        eng.quit()


# ------------------------------------------------------------------ on-demand analysis (used by the API)
class SharedEngine:
    """One Stockfish kept running between calls and shared by the server's threads (one call at a time).

    If the process has exited, or dies during a call, it's replaced by a fresh one and the call is tried once more,
    so a lost engine never leaves analysis broken until the app restarts. Each replacement is logged with the old
    process's exit code."""

    def __init__(self, name: str, options: dict):
        self.name, self.options = name, options
        self._engine: chess.engine.SimpleEngine | None = None
        self._lock = threading.Lock()

    def run(self, fn):
        """fn(engine) on the running engine (started if needed); returns what fn returns."""
        with self._lock:
            for attempt in range(2):
                if self._engine is not None and self._engine.returncode.done():
                    self._drop("had exited")
                if self._engine is None:
                    self._engine = open_stockfish()
                    self._engine.configure(self.options)
                try:
                    return fn(self._engine)
                except chess.engine.EngineTerminatedError:
                    if attempt:
                        raise
                    self._drop("stopped during a call")

    def _drop(self, why: str) -> None:
        eng, self._engine = self._engine, None
        code = eng.returncode.result() if eng.returncode.done() else "still running"
        log.warning("Stockfish (%s) %s (exit code: %s); starting a new one", self.name, why, code)
        try:
            eng.close()
        except Exception:
            pass

    def close(self, timeout: float = -1) -> None:
        """Stop the engine (on server shutdown, so reloads don't hang). With a `timeout`, give up waiting for an
        analysis still running after that many seconds (the app is exiting: the engine quits when its pipe closes)."""
        if not self._lock.acquire(timeout=timeout):
            return
        try:
            if self._engine is not None:
                try:
                    self._engine.quit()
                except Exception:
                    pass
                self._engine = None
        finally:
            self._lock.release()


_live = SharedEngine("live analysis", {"Threads": 2, "Hash": 64})


def close_live_engine(timeout: float = -1) -> None:
    """Stop the on-demand engine (called on server shutdown so reloads don't hang)."""
    _live.close(timeout)


def ensure_evals(con, epds: list[str], nodes: int = 1_000_000, multipv: int = 3) -> int:
    """Analyse any of `epds` not yet in the cache (same settings as the batch job). Returns how many ran."""
    wanted = list(dict.fromkeys(epds))
    if not wanted:
        return 0
    have = set()
    for epd, n_lines, best in con.execute(
            f"SELECT epd, json_array_length(multipv), best_uci FROM evals WHERE epd IN ({','.join('?' * len(wanted))})",
            wanted):
        b = chess.Board()
        b.set_epd(epd)
        # good enough if terminal, or it has as many lines as asked for (or as there are legal moves)
        if best is None or n_lines >= min(multipv, b.legal_moves.count()):
            have.add(epd)
    missing = [e for e in wanted if e not in have]
    if not missing:
        return 0
    rows = _live.run(lambda eng: [analyse_epd(eng, e, nodes, multipv) for e in missing])
    con.executemany("INSERT OR REPLACE INTO evals (epd,cp,mate,best_uci,multipv,nodes,depth,engine) "
                    "VALUES (?,?,?,?,?,?,?,?)", rows)
    con.commit()
    return len(rows)


MIN_PV = 6   # plies: shorter lines (that don't end in mate) get re-analysed for display


def display_lines(con, epd: str, nodes: int = 600_000, multipv: int = 3) -> list[dict]:
    """Engine lines to show for a position. Uses the cached eval when its lines are long enough; otherwise
    analyses again with the live engine and keeps the result in engine_lines. The evals table (which game
    reviews are built on) is never changed here."""
    ensure_evals(con, [epd], nodes=nodes, multipv=multipv)
    r = con.execute("SELECT multipv FROM evals WHERE epd=?", (epd,)).fetchone()
    lines = json.loads(r[0] or "[]") if r else []
    short = any(len(l.get("pv", [])) < MIN_PV and l.get("mate") is None for l in lines)
    if not short:
        return lines
    d = con.execute("SELECT multipv FROM engine_lines WHERE epd=?", (epd,)).fetchone()
    if d:
        return json.loads(d[0])
    # a new "game" makes python-chess send ucinewgame: a clean hash, so the lines come back whole
    row = _live.run(lambda eng: analyse_epd(eng, epd, nodes, multipv, game=object()))
    deeper = json.loads(row[4] or "[]")
    if not deeper:
        return lines
    con.execute("INSERT OR REPLACE INTO engine_lines (epd, multipv, nodes) VALUES (?,?,?)", (epd, json.dumps(deeper), row[5]))
    con.commit()
    return deeper


LOCK = DATA_DIR / "engine.lock"


def _pid_alive(pid: int) -> bool:
    if os.name == "nt":   # os.kill(pid, 0) would *terminate* the process on Windows
        import ctypes
        h = ctypes.windll.kernel32.OpenProcess(0x1000, False, pid)   # PROCESS_QUERY_LIMITED_INFORMATION
        if not h:
            return False
        code = ctypes.c_ulong()
        ctypes.windll.kernel32.GetExitCodeProcess(h, ctypes.byref(code))
        ctypes.windll.kernel32.CloseHandle(h)
        return code.value == 259   # STILL_ACTIVE
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False


APP_JOB = DATA_DIR / "engine.app"        # the process id of a pass the app started (not one run by hand)
RESUME = DATA_DIR / "engine.resume"      # a pass the app stopped when it closed: run it again when the app opens


def _image_name(pid: int) -> str | None:
    """The executable file name of a running process (Windows), so a stale id isn't mistaken for the pass."""
    if os.name != "nt":
        return None
    import ctypes
    from ctypes import wintypes
    h = ctypes.windll.kernel32.OpenProcess(0x1000, False, pid)   # PROCESS_QUERY_LIMITED_INFORMATION
    if not h:
        return None
    try:
        buf = ctypes.create_unicode_buffer(1024)
        size = wintypes.DWORD(len(buf))
        if not ctypes.windll.kernel32.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(size)):
            return None
        return os.path.basename(buf.value).lower()
    finally:
        ctypes.windll.kernel32.CloseHandle(h)


def job_running() -> bool:
    try:
        return _pid_alive(int(LOCK.read_text().strip()))
    except (OSError, ValueError):
        return False


def start_job(workers: int = 3) -> bool:
    """Start the batch analysis in the background unless one is already running."""
    if job_running():
        return False
    (ROOT / "logs").mkdir(exist_ok=True)
    log = open(ROOT / "logs" / "engine.log", "a", encoding="utf-8")
    flags = NO_WINDOW | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
    # the packaged app has no "python -m": Chess Lab.exe runs a module itself (see chess_lab.py)
    cmd = [sys.executable, "--run-module"] if FROZEN else [sys.executable, "-u", "-m"]
    proc = subprocess.Popen(cmd + ["analysis.engine", "--workers", str(workers)],
                            cwd=ROOT, stdout=log, stderr=subprocess.STDOUT, creationflags=flags)
    APP_JOB.write_text(str(proc.pid))
    return True


def stop_job(resume: bool = True, wait_s: float = 10) -> bool:
    """Stop a background pass the app started, with its engines (the desktop app does this when it closes). Positions
    already analysed are kept (each is committed as it's done); with `resume`, the next start of the app runs the pass
    again, which also redoes the rebuild that follows it. A pass run by hand is left alone. True if one was stopped."""
    try:
        pid = int(APP_JOB.read_text().strip())
    except (OSError, ValueError):
        return False
    APP_JOB.unlink(missing_ok=True)
    if not _pid_alive(pid):
        return False
    if os.name == "nt":
        if _image_name(pid) != os.path.basename(sys.executable).lower():
            return False          # the id now belongs to another program
        if resume:
            RESUME.write_text(str(pid))
        # the whole tree: in the packaged app the pass is a launcher process with the Python process and Stockfish
        # engines under it
        subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"], capture_output=True, creationflags=NO_WINDOW,
                       timeout=30)
    else:
        import signal
        if resume:
            RESUME.write_text(str(pid))
        try:
            os.killpg(pid, signal.SIGTERM)
        except OSError:
            os.kill(pid, signal.SIGTERM)
    deadline = time.time() + wait_s
    while _pid_alive(pid) and time.time() < deadline:
        time.sleep(0.1)
    if not job_running():
        LOCK.unlink(missing_ok=True)
    return True


def resume_job() -> bool:
    """Run the pass the app stopped when it last closed (see stop_job). True if it started."""
    if not RESUME.exists():
        return False
    RESUME.unlink(missing_ok=True)
    return start_job()


def run(workers: int, nodes: int, multipv: int, hash_mb: int) -> None:
    if job_running():
        print("Another analysis job is already running; exiting.", flush=True)
        return
    LOCK.write_text(str(os.getpid()))
    try:
        _run(workers, nodes, multipv, hash_mb)
        _after_pass()
    finally:
        LOCK.unlink(missing_ok=True)


def _after_pass() -> None:
    """Rebuild what depends on full-strength evals: tactics, theme examples, my endgame studies."""
    from analysis import endgames, tactics, themes
    con = connect()
    try:
        print("tactics:", tactics.generate(con), flush=True)
        print("themes:", themes.generate(con), flush=True)
        endgames.scan(con)
        print("endgame studies rescanned", flush=True)
    except Exception as exc:     # never lose the engine results over a post-processing bug
        print(f"post-processing failed: {exc!r}", flush=True)
    finally:
        con.close()


def _run(workers: int, nodes: int, multipv: int, hash_mb: int) -> None:
    con = connect()
    todo = pending_positions(con)
    st = status(con)
    print(f"{st['done']}/{st['total']} cached; {len(todo)} to analyse "
          f"with {workers} workers @ {nodes:,} nodes", flush=True)
    if not todo:
        return

    jobs: queue.Queue = queue.Queue()
    results: queue.Queue = queue.Queue()
    for epd in todo:
        jobs.put(epd)
    for _ in range(workers):
        jobs.put(None)
    threads = [threading.Thread(target=worker, args=(jobs, results, nodes, multipv, hash_mb), daemon=True)
               for _ in range(workers)]
    for t in threads:
        t.start()

    start, written = time.time(), 0
    while written < len(todo):
        try:
            row = results.get(timeout=5)
        except queue.Empty:
            if not any(t.is_alive() for t in threads):
                break
            continue
        con.execute("INSERT OR REPLACE INTO evals (epd,cp,mate,best_uci,multipv,nodes,depth,engine) "
                    "VALUES (?,?,?,?,?,?,?,?)", row)
        con.commit()   # commit per row: holding the write lock longer blocks the app's own writes
        written += 1
        if written % 250 == 0:
            rate = written / (time.time() - start)
            eta_min = (len(todo) - written) / rate / 60
            print(f"{written}/{len(todo)}  {rate:.1f} pos/s  ETA {eta_min:.0f} min", flush=True)
    con.commit()
    print(f"Finished: {written} positions in {(time.time() - start) / 60:.1f} min", flush=True)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--workers", type=int, default=3, help="parallel single-thread engines")
    ap.add_argument("--nodes", type=int, default=1_000_000, help="node budget per position")
    ap.add_argument("--multipv", type=int, default=3)
    ap.add_argument("--hash", type=int, default=128, help="MB hash per engine")
    ap.add_argument("--status", action="store_true")
    a = ap.parse_args()
    if a.status:
        print(status(connect()))
        return
    run(a.workers, a.nodes, a.multipv, a.hash)


if __name__ == "__main__":
    main()
