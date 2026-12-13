from __future__ import annotations

import getpass
import json
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from src.core import paths

DEFAULT_SCORES_PATH = paths.default_scores_path()
MAX_HIGH_SCORES = 10
MAX_PLAYER_NAME_LEN = 10
VALID_OUTCOMES = ("VICTORY", "DEFEAT")


def default_player_name() -> str:
    """Return the logged-in OS username sanitized for the arcade scoreboard."""
    raw = ""
    try:
        raw = getpass.getuser()
    except (OSError, KeyError, ImportError):
        raw = os.environ.get("USER") or os.environ.get("USERNAME") or ""
    cleaned = "".join(ch for ch in raw.upper() if ch.isalnum() or ch in ("_", "-"))
    return cleaned[:MAX_PLAYER_NAME_LEN] or "MERVYN"


def sanitize_player_name(name: str) -> str:
    cleaned = "".join(ch for ch in name.upper() if ch.isalnum() or ch in ("_", "-", " "))
    return cleaned.strip()[:MAX_PLAYER_NAME_LEN]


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
    is_cheat: bool = False
    player_name: str = field(default_factory=default_player_name)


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
    is_cheat = payload.get("is_cheat", False)
    if not isinstance(is_cheat, bool):
        is_cheat = False
    raw_name = payload.get("player_name")
    player_name = (
        sanitize_player_name(str(raw_name))
        if isinstance(raw_name, str) and sanitize_player_name(str(raw_name))
        else default_player_name()
    )
    return HighScoreEntry(
        score=score,
        difficulty=difficulty,
        outcome=outcome,
        rooms=rooms,
        depth=depth,
        clear_time=clear_time,
        date=date,
        is_daily=is_daily,
        is_cheat=is_cheat,
        player_name=player_name,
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
    payload = []
    for entry in scores[:MAX_HIGH_SCORES]:
        tags = []
        if entry.is_daily:
            tags.append("[DAILY]")
        if entry.is_cheat:
            tags.append("[CHEAT]")
        payload.append(
            {
                "player_name": entry.player_name,
                "score": entry.score,
                "difficulty": entry.difficulty,
                "outcome": entry.outcome,
                "rooms": entry.rooms,
                "depth": entry.depth,
                "clear_time": entry.clear_time,
                "date": entry.date,
                "is_daily": entry.is_daily,
                "is_cheat": entry.is_cheat,
                "tag": "".join(tags),
            }
        )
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


def update_high_score_name(path: Path, index: int | None, player_name: str) -> None:
    if index is None or index < 0:
        return
    scores = load_high_scores(path)
    if index >= len(scores):
        return
    cleaned = sanitize_player_name(player_name) or default_player_name()
    scores[index].player_name = cleaned
    save_high_scores(path, scores)


def reset_high_scores(path: Path) -> None:
    save_high_scores(path, [])
