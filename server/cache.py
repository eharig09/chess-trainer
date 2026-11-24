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
