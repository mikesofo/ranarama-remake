from __future__ import annotations

import itertools
import random
from dataclasses import dataclass

from src.core.dungeon_gen import (
    PLAYFIELD_H,
    PLAYFIELD_W,
    ActiveRuneDrop,
    RoomState,
    RuneType,
    Warlock,
)

TARGET_WORD = "RANARAMA"
RUNE_POOL: tuple[RuneType, ...] = ("RED", "BLUE", "GREEN", "GOLD")

RITUAL_MODE_NORMAL = "normal"
RITUAL_MODE_EASY = "easy"

SCRAMBLE_MIN_SWAPS: int = 4
SCRAMBLE_MIN_DISTANCE: int = 4
SCRAMBLE_MAX_ATTEMPTS: int = 256


def _has_adjacent_duplicate(letters: list[str]) -> bool:
    """True if any two neighbouring letters are equal."""
    return any(a == b for a, b in itertools.pairwise(letters))


def _scramble_word(word: str, swaps: int, rng: random.Random) -> list[str]:
    """Return `word`'s letters after exactly `swaps` random two-index swaps."""
    letters = list(word)
    for _ in range(swaps):
        i, j = rng.sample(range(len(letters)), 2)
        letters[i], letters[j] = letters[j], letters[i]
    return letters


def normalize_ritual_mode(mode: str | None) -> str:
    """Return the canonical ritual mode; only exactly "easy" is EASY."""
    return RITUAL_MODE_EASY if mode == RITUAL_MODE_EASY else RITUAL_MODE_NORMAL


def adjacent_only_for_mode(mode: str | None) -> bool:
    """NORMAL swaps adjacent pairs only; EASY allows free two-index swaps."""
    return normalize_ritual_mode(mode) == RITUAL_MODE_NORMAL


@dataclass(slots=True)
class RitualSession:
    warlock: Warlock
    slots: list[str]
    cursor_index: int = 0
    selected_index: int | None = None
    time_remaining: float = 18.0
    max_time: float = 18.0
    outcome: str = "ACTIVE"  # "ACTIVE" | "WON" | "LOST"
    adjacent_only: bool = False
    target_word: str = TARGET_WORD

    @classmethod
    def start(
        cls,
        warlock: Warlock,
        rng: random.Random,
        *,
        adjacent_only: bool = False,
        target_word: str = TARGET_WORD,
        duration_multiplier: float = 1.0,
    ) -> RitualSession:
        letters = list(reversed(target_word))
        swaps = max(SCRAMBLE_MIN_SWAPS, warlock.scramble_swaps)
        for _ in range(SCRAMBLE_MAX_ATTEMPTS):
            candidate = _scramble_word(target_word, swaps, rng)
            distance = sum(a != b for a, b in zip(candidate, target_word))
            if not _has_adjacent_duplicate(candidate) and distance >= SCRAMBLE_MIN_DISTANCE:
                letters = candidate
                break

        duration = warlock.ritual_duration * duration_multiplier
        return cls(
            warlock=warlock,
            slots=letters,
            cursor_index=0,
            selected_index=None,
            time_remaining=duration,
            max_time=duration,
            outcome="ACTIVE",
            adjacent_only=adjacent_only,
            target_word=target_word,
        )

    def _pair_clamped_index(self) -> int:
        return min(max(self.cursor_index, 0), max(0, len(self.slots) - 2))

    def move_cursor(self, delta: int) -> None:
        if self.outcome != "ACTIVE":
            return
        n = len(self.slots)
        if n == 0:
            return
        if self.adjacent_only:
            self.cursor_index = min(max(self.cursor_index + delta, 0), max(0, n - 2))
        else:
            self.cursor_index = (self.cursor_index + delta) % n

    def _resolve_after_swap(self) -> str:
        if "".join(self.slots) == self.target_word:
            self.outcome = "WON"
            self.warlock.defeated = True
            return "WON"
        if self.time_remaining <= 0.0:
            self.outcome = "LOST"
            return "LOST"
        return "SWAPPED"

    def press_action(self) -> str:
        """Selects first letter or swaps with second letter. Returns event tag."""
        if self.outcome != "ACTIVE":
            return "NONE"
        if self.adjacent_only:
            if len(self.slots) < 2:
                return "NONE"
            a = self._pair_clamped_index()
            b = a + 1
            self.cursor_index = a
            self.selected_index = None
            self.slots[a], self.slots[b] = self.slots[b], self.slots[a]
            return self._resolve_after_swap()

        if self.selected_index is None:
            self.selected_index = self.cursor_index
            return "SELECTED"
        if self.selected_index == self.cursor_index:
            self.selected_index = None
            return "DESELECTED"

        a, b = self.selected_index, self.cursor_index
        self.slots[a], self.slots[b] = self.slots[b], self.slots[a]
        self.selected_index = None

        return self._resolve_after_swap()

    def tick(self, dt: float) -> str:
        """Clamp dt >= 0. A solved word wins even at 0.0s; otherwise expiry loses."""
        if self.outcome != "ACTIVE":
            return self.outcome
        self.time_remaining = max(0.0, self.time_remaining - max(0.0, dt))
        if "".join(self.slots) == self.target_word:
            self.outcome = "WON"
            self.warlock.defeated = True
        elif self.time_remaining <= 0.0:
            self.outcome = "LOST"
        return self.outcome


_CATEGORY_TO_RUNE: dict[str, str] = {
    "offensive": "RED",
    "defensive": "BLUE",
    "power": "GREEN",
    "effect": "GOLD",
}


def scatter_warlock_runes(
    room: RoomState,
    origin_x: float,
    origin_y: float,
    rng: random.Random,
    ttl: float = 10.0,
    warlock_tier: int = 1,
    spells_db: dict[str, dict] | None = None,
) -> list[ActiveRuneDrop]:
    """Spawns 4 spell runes flying toward the 4 room corners after defeating a Warlock."""
    corner_targets = [
        (48.0, 48.0),
        (PLAYFIELD_W - 48.0, 48.0),
        (48.0, PLAYFIELD_H - 48.0),
        (PLAYFIELD_W - 48.0, PLAYFIELD_H - 48.0),
    ]
    chosen_pairs: list[tuple[str, str | None]] = []
    if spells_db:
        categories = ["offensive", "defensive", "power", "effect"]
        rng.shuffle(categories)
        min_t = max(2, warlock_tier)
        max_t = min(8, warlock_tier + 2)
        for cat in categories:
            pool = [
                sp["id"]
                for sp in spells_db.values()
                if sp.get("category") == cat and min_t <= int(sp.get("tier", 1)) <= max_t
            ]
            if not pool:
                pool = [
                    sp["id"]
                    for sp in spells_db.values()
                    if sp.get("category") == cat and int(sp.get("tier", 1)) >= 2
                ]
            sid = rng.choice(pool) if pool else None
            chosen_pairs.append((_CATEGORY_TO_RUNE[cat], sid))
    else:
        chosen_pairs = [(rng.choice(RUNE_POOL), None) for _ in range(4)]

    drops: list[ActiveRuneDrop] = []
    for (rune_type, spell_id), (tx, ty) in zip(chosen_pairs, corner_targets):
        vx = (tx - origin_x) * 1.6
        vy = (ty - origin_y) * 1.6
        drops.append(
            ActiveRuneDrop(
                rune_type=rune_type,  # type: ignore[arg-type]
                x=origin_x,
                y=origin_y,
                vx=vx,
                vy=vy,
                ttl=ttl,
                spell_id=spell_id,
            )
        )
    room.active_runes.extend(drops)
    return drops
