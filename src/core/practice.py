"""PyGame-free constants and state for the Practice Chamber sandbox."""

from __future__ import annotations

PRACTICE_BANNER = "PRACTICE CHAMBER - UNRANKED"
PRACTICE_RUNE_STOCK = 200
PRACTICE_SPAWN_INTERVAL_MIN = 6.0
PRACTICE_SPAWN_INTERVAL_MAX = 8.0
PRACTICE_MAX_MINIONS = 4

_RUNE_KINDS = ("RED", "BLUE", "GREEN", "GOLD")


def practice_runes() -> dict[str, int]:
    """Return a fresh dict stocking each rune kind at the practice amount."""
    return {kind: PRACTICE_RUNE_STOCK for kind in _RUNE_KINDS}
