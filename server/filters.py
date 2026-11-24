"""Shared game filter (date range, speed category, exact time control) used by every report endpoint."""
from __future__ import annotations

from dataclasses import dataclass, field

from fastapi import Query


@dataclass
class GameFilter:
    date_from: str | None = None          # YYYY-MM-DD inclusive
    date_to: str | None = None            # YYYY-MM-DD inclusive
    speeds: list[str] = field(default_factory=list)          # blitz, rapid, ...
    time_controls: list[str] = field(default_factory=list)   # "300+3", ...
    rated_only: bool = False

    def where(self, alias: str = "g") -> tuple[str, list]:
        """SQL WHERE fragment (always valid, starts with '1=1') plus params."""
        sql, params = ["1=1"], []
        if self.date_from:
            sql.append(f"{alias}.date >= ?")
            params.append(self.date_from)
        if self.date_to:
            sql.append(f"{alias}.date <= ?")
            params.append(self.date_to)
        if self.speeds:
            sql.append(f"{alias}.speed IN ({','.join('?' * len(self.speeds))})")
            params += self.speeds
        if self.time_controls:
            sql.append(f"{alias}.time_control IN ({','.join('?' * len(self.time_controls))})")
            params += self.time_controls
        if self.rated_only:
            sql.append(f"{alias}.rated = 1")
        return " AND ".join(sql), params


def game_filter(
    date_from: str | None = None,
    date_to: str | None = None,
    speed: list[str] = Query(default=[]),
    tc: list[str] = Query(default=[]),
    rated_only: bool = False,
) -> GameFilter:
    """FastAPI dependency: ?date_from=2020-01-01&speed=blitz&speed=rapid&tc=300%2B3"""
    return GameFilter(date_from, date_to, speed, tc, rated_only)
