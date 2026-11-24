"""Shared FastAPI dependencies."""
from __future__ import annotations

from contextlib import closing

from analysis.common import connect

with closing(connect()):  # create/upgrade tables once at startup
    pass


def db():
    # check_same_thread=False: FastAPI may close a sync dependency in a different worker thread.
    with closing(connect(schema=False, check_same_thread=False)) as con:
        yield con
