"""Deterministic UTC daily-challenge date, seed and label helpers.

Pure standard-library module. A daily challenge is keyed on the UTC calendar
date so players in every timezone share the same run for a given day.
"""

from __future__ import annotations

from datetime import UTC, date, datetime

DAILY_DIFFICULTY = "WARLOCK"


def _utc_now(now: datetime | None) -> datetime:
    if now is None:
        return datetime.now(UTC)
    if now.tzinfo is None:
        return now.replace(tzinfo=UTC)
    return now.astimezone(UTC)


def daily_utc_date(now: datetime | None = None) -> date:
    return _utc_now(now).date()


def daily_seed(now: datetime | None = None) -> int:
    return int(daily_utc_date(now).strftime("%Y%m%d"))


def daily_label(now: datetime | None = None) -> str:
    return f"DAILY CHALLENGE ({daily_utc_date(now).isoformat()})"
