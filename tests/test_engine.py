"""Checks that need Stockfish (engines/stockfish.exe); skipped without it."""
import chess
import chess.engine
import pytest

from analysis.common import STOCKFISH
from analysis.engine import SharedEngine

pytestmark = pytest.mark.skipif(not STOCKFISH.exists(), reason="Stockfish not installed")

BEST = lambda eng: eng.play(chess.Board(), chess.engine.Limit(nodes=2000)).move   # noqa: E731


def _kill(engine: SharedEngine) -> None:
    """Make the shared engine's Stockfish exit, as if it crashed or was stopped from outside."""
    proc = engine._engine.transport.get_extra_info("subprocess")
    proc.kill()
    proc.wait()


def test_shared_engine_replaces_an_engine_that_exited():
    engine = SharedEngine("test", {"Threads": 1, "Hash": 16})
    try:
        assert engine.run(BEST) is not None
        _kill(engine)
        engine._engine.returncode.result(timeout=5)       # python-chess has seen the exit
        assert engine.run(BEST) is not None                # a fresh engine, not "engine event loop dead"
    finally:
        engine.close()


def test_shared_engine_retries_when_the_engine_dies_during_a_call():
    engine = SharedEngine("test", {"Threads": 1, "Hash": 16})
    calls = []

    def dies_once(eng):
        calls.append(eng)
        if len(calls) == 1:
            _kill(engine)
            eng.returncode.result(timeout=5)
            return BEST(eng)                               # raises EngineTerminatedError
        return BEST(eng)

    try:
        assert engine.run(dies_once) is not None
        assert len(calls) == 2 and calls[0] is not calls[1]
    finally:
        engine.close()
