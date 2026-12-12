from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from src.core import paths

DEFAULT_SCORES_PATH = paths.default_scores_path()
MAX_HIGH_SCORES = 10
VALID_OUTCOMES = ("VICTORY", "DEFEAT")


@dataclass(slots=True)
class HighScoreEntry:
    score: int
    difficulty: str
    outcome: str
    rooms: int
    depth: int
    clear_time: float
    date: str
    is_daily: bool = False


def _sort_key(entry: HighScoreEntry) -> tuple[int, str]:
    return (entry.score, entry.date)


def _entry_from_payload(payload: object) -> HighScoreEntry | None:
    if not isinstance(payload, dict):
        return None
    try:
        score = int(payload["score"])
        rooms = int(payload["rooms"])
        depth = int(payload["depth"])
        clear_time = float(payload["clear_time"])
        difficulty = str(payload["difficulty"])
        outcome = str(payload["outcome"])
        date = str(payload["date"])
    except (KeyError, TypeError, ValueError):
        return None
    if outcome not in VALID_OUTCOMES:
        return None
    is_daily = payload.get("is_daily", False)
    if not isinstance(is_daily, bool):
        is_daily = False
    return HighScoreEntry(
        score=score,
        difficulty=difficulty,
        outcome=outcome,
        rooms=rooms,
        depth=depth,
        clear_time=clear_time,
        date=date,
        is_daily=is_daily,
    )


def load_high_scores(path: Path) -> list[HighScoreEntry]:
    try:
        payload: Any = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    if not isinstance(payload, list):
        return []
    entries = [entry for item in payload if (entry := _entry_from_payload(item)) is not None]
    entries.sort(key=_sort_key, reverse=True)
    return entries


def save_high_scores(path: Path, scores: list[HighScoreEntry]) -> None:
    payload = [
        {
            "score": entry.score,
            "difficulty": entry.difficulty,
            "outcome": entry.outcome,
            "rooms": entry.rooms,
            "depth": entry.depth,
            "clear_time": entry.clear_time,
            "date": entry.date,
            "is_daily": entry.is_daily,
            "tag": "[DAILY]" if entry.is_daily else "",
        }
        for entry in scores[:MAX_HIGH_SCORES]
    ]
    path.write_text(json.dumps(payload, indent=2), encoding="utf-8")


def record_high_score(
    path: Path, entry: HighScoreEntry, *, is_practice: bool = False
) -> tuple[list[HighScoreEntry], int | None]:
    if is_practice:
        return [], None
    scores = load_high_scores(path)
    scores.append(entry)
    scores.sort(key=_sort_key, reverse=True)
    trimmed = scores[:MAX_HIGH_SCORES]
    inserted: int | None = None
    for idx, candidate in enumerate(trimmed):
        if candidate is entry:
            inserted = idx
            break
    save_high_scores(path, trimmed)
    return trimmed, inserted


def reset_high_scores(path: Path) -> None:
    save_high_scores(path, [])
