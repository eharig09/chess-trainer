"""Chess Lab desktop launcher: starts the server and opens the app in its own window.

From source:   .venv\\Scripts\\python chess_lab.py
Packaged:      Chess Lab.exe   (built by packaging\\build.ps1)

The window is Microsoft Edge WebView2 (via pywebview); if that can't start, the app opens in the default browser and
the server runs until this process is ended. Closing the window shuts everything down: the server (open requests get a
few seconds), its Stockfish engines, and a background engine pass the app started (it carries on the next time the app
opens). Then the process exits, whatever threads are still running, so nothing named Chess Lab is left behind.

`Chess Lab.exe --run-module analysis.sync [args]` runs one of the command-line tools inside the packaged app (the
packaged app has no `python -m`); the engine's background job starts itself this way.
"""
from __future__ import annotations

import logging
import os
import runpy
import socket
import sys
import threading
import time
import urllib.request

HOST = "127.0.0.1"
PORT = int(os.environ.get("CHESS_LAB_PORT", "8765"))   # fixed, so the window's saved settings (by origin) persist
URL = f"http://{HOST}:{PORT}/"
SHUTDOWN_S = 3          # requests still running when the window closes get this long before they're cut off


def _quiet_streams(log_name: str) -> None:
    """A windowed exe has no console: sys.stdout/stderr are None and anything that prints would fail. Send them to a
    log file instead (only where they're missing, so a redirect from the caller still wins)."""
    if sys.stdout is not None and sys.stderr is not None:
        return
    from analysis.common import ROOT
    (ROOT / "logs").mkdir(parents=True, exist_ok=True)
    log = open(ROOT / "logs" / log_name, "a", encoding="utf-8", buffering=1)
    sys.stdout = sys.stdout or log
    sys.stderr = sys.stderr or log


def _run_module(argv: list[str]) -> None:
    module, args = argv[0], argv[1:]
    _quiet_streams(module.rsplit(".", 1)[-1] + ".log")
    sys.argv = [module, *args]
    runpy.run_module(module, run_name="__main__", alter_sys=True)


def _chess_lab_running() -> bool:
    try:
        with urllib.request.urlopen(URL + "api/backup", timeout=2) as r:
            return r.status == 200
    except OSError:
        return False


def _port_free() -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        return s.connect_ex((HOST, PORT)) != 0


def _start_server():
    import uvicorn
    from server.main import app
    server = uvicorn.Server(uvicorn.Config(app, host=HOST, port=PORT, log_level="warning", log_config=None,
                                           timeout_graceful_shutdown=SHUTDOWN_S))
    thread = threading.Thread(target=server.run, name="server", daemon=True)
    thread.start()
    deadline = time.time() + 60
    while not server.started:
        if not thread.is_alive() or time.time() > deadline:
            raise RuntimeError(f"Chess Lab's server didn't start on port {PORT} (see logs/chess-lab.log)")
        time.sleep(0.05)
    return server, thread


def _stop_server(server, thread) -> None:
    server.should_exit = True     # runs the app's shutdown: closes Stockfish
    thread.join(timeout=SHUTDOWN_S + 7)
    try:                          # the engines again, in case the shutdown didn't get that far
        from analysis.engine import close_live_engine
        from analysis.teaching import close_play_engine
        close_live_engine(timeout=2)
        close_play_engine(timeout=2)
    except Exception:
        pass
    try:                          # a background engine pass the app started: stopped now, resumed at the next start
        from analysis.engine import stop_job
        stop_job(resume=True)
    except Exception as exc:
        print(f"couldn't stop the engine pass: {exc!r}", file=sys.stderr)


def _exit_now(code: int = 0) -> None:
    """End the process even if a thread is still busy (a sync, a backup check, an engine analysis): those threads hold
    nothing that needs saving, since every database write is committed as it's made."""
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.flush()
        except Exception:
            pass
    logging.shutdown()
    os._exit(code)


def _open_window() -> bool:
    """The app in its own window; False if the WebView2 window couldn't be shown."""
    try:
        import webview
        from analysis.common import APP_NAME, BUNDLE, ROOT
    except Exception:
        return False
    icon = BUNDLE / "packaging" / "chess_lab.ico"
    try:
        webview.create_window(APP_NAME, URL, width=1440, height=920, min_size=(900, 600), text_select=True)
        # private_mode=False + a storage folder: settings the page keeps (sidebar, sound, puzzle mix) survive restarts
        webview.start(private_mode=False, storage_path=str(ROOT / "data" / "webview"),
                      icon=str(icon) if icon.exists() else None)
        return True
    except Exception as exc:
        print(f"window failed, using the browser: {exc!r}", file=sys.stderr)
        return False


def main() -> None:
    if len(sys.argv) > 2 and sys.argv[1] == "--run-module":
        _run_module(sys.argv[2:])
        return
    _quiet_streams("chess-lab.log")
    logging.basicConfig(level=logging.WARNING, format="%(asctime)s %(name)s %(levelname)s %(message)s")
    if sys.platform == "win32":    # own taskbar entry and icon rather than python's
        import ctypes
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("ChessLab.App")

    if not _port_free():
        if _chess_lab_running():   # Chess Lab already open: another window on the same server
            if not _open_window():
                import webbrowser
                webbrowser.open(URL)
            return
        raise SystemExit(f"Port {PORT} is in use by another program. Set CHESS_LAB_PORT to a free port.")

    server, thread = _start_server()
    try:
        if not _open_window():
            import webbrowser
            webbrowser.open(URL)
            thread.join()          # no window to close: run until the process is ended
    finally:
        _stop_server(server, thread)
    _exit_now(0)


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:       # a windowed exe would otherwise vanish without a word
        import traceback
        traceback.print_exc()
        if getattr(sys, "frozen", False) and sys.platform == "win32":
            import ctypes
            ctypes.windll.user32.MessageBoxW(None, f"Chess Lab couldn't start:\n\n{exc}", "Chess Lab", 0x10)
        raise SystemExit(1)
