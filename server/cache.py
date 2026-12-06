"""Tiny in-process cache for heavy report endpoints.

Results are reused until the underlying data changes: the stamp is the number of games, engine evals and
repertoire lines (cheap COUNT queries), so a Lichess sync, an engine pass or a repertoire edit invalidates it.
"""
from __future__ import annotations

import json
import threading
from typing import Any, Callable

_lock = threading.Lock()
_store: dict[str, tuple[tuple, Any]] = {}
MAX_ENTRIES = 256


def stamp(con) -> tuple:
    return tuple(con.execute(
        "SELECT (SELECT COUNT(*) FROM games), (SELECT COUNT(*) FROM evals), (SELECT COUNT(*) FROM repertoire), "
        "(SELECT COUNT(*) FROM game_openings)").fetchone())


def warm() -> None:
    """Fill the heavy report caches in the background (server start), so the first visit is fast too."""
    def run():
        from analysis.common import connect
        from server import openings_api as oa, plan_api as pa
        from server.filters import GameFilter
        try:
            con = connect(schema=False, check_same_thread=False)
            f = GameFilter()
            oa.opening_summary(f=f, con=con)
            oa.opening_leaks(color=None, f=f, con=con)
            for color, path in (("white", ""), ("black", "e2e4"), ("black", "d2d4"), ("black", "g1f3")):
                oa.opening_suggestions(color=color, path=path, f=f, con=con)
            pa.plan_measures(con=con)
            con.close()
        except Exception:      # warming is best effort; the endpoints compute on demand anyway
            pass
    threading.Thread(target=run, name="cache-warm", daemon=True).start()


def cached(con, name: str, params: Any, fn: Callable[[], Any]) -> Any:
    key = name + "|" + json.dumps(params, sort_keys=True, default=str)
    st = stamp(con)
    with _lock:
        hit = _store.get(key)
        if hit and hit[0] == st:
            return hit[1]
    value = fn()
    with _lock:
        if len(_store) >= MAX_ENTRIES:
            _store.clear()
        _store[key] = (st, value)
    return value


def clear() -> None:
    """Forget every cached report (the player's account changed)."""
    with _lock:
        _store.clear()
