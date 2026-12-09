from __future__ import annotations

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


@dataclass(slots=True)
class RitualSession:
    warlock: Warlock
    slots: list[str]
    cursor_index: int = 0
    selected_index: int | None = None
    time_remaining: float = 18.0
    max_time: float = 18.0
    outcome: str = "ACTIVE"  # "ACTIVE" | "WON" | "LOST"

    @classmethod
    def start(cls, warlock: Warlock, rng: random.Random) -> RitualSession:
        letters = list(TARGET_WORD)
        swaps = max(2, warlock.scramble_swaps)
        for _ in range(swaps):
            i, j = rng.sample(range(len(letters)), 2)
            letters[i], letters[j] = letters[j], letters[i]
        if "".join(letters) == TARGET_WORD:
            letters[0], letters[1] = letters[1], letters[0]

        return cls(
            warlock=warlock,
            slots=letters,
            cursor_index=0,
            selected_index=None,
            time_remaining=warlock.ritual_duration,
            max_time=warlock.ritual_duration,
            outcome="ACTIVE",
        )

    def move_cursor(self, delta: int) -> None:
        if self.outcome != "ACTIVE":
            return
        self.cursor_index = (self.cursor_index + delta) % len(self.slots)

    def press_action(self) -> str:
        """Selects first letter or swaps with second letter. Returns event tag."""
        if self.outcome != "ACTIVE":
            return "NONE"
        if self.selected_index is None:
            self.selected_index = self.cursor_index
            return "SELECTED"
        if self.selected_index == self.cursor_index:
            self.selected_index = None
            return "DESELECTED"

        a, b = self.selected_index, self.cursor_index
        self.slots[a], self.slots[b] = self.slots[b], self.slots[a]
        self.selected_index = None

        if "".join(self.slots) == TARGET_WORD:
            self.outcome = "WON"
            self.warlock.defeated = True
            return "WON"
        return "SWAPPED"

    def tick(self, dt: float) -> str:
        if self.outcome != "ACTIVE":
            return self.outcome
        self.time_remaining = max(0.0, self.time_remaining - dt)
        if "".join(self.slots) == TARGET_WORD:
            self.outcome = "WON"
            self.warlock.defeated = True
        elif self.time_remaining <= 0.0:
            self.outcome = "LOST"
        return self.outcome


def scatter_warlock_runes(
    room: RoomState,
    origin_x: float,
    origin_y: float,
    rng: random.Random,
    ttl: float = 10.0,
) -> list[ActiveRuneDrop]:
    """Spawns 4 runes flying toward the 4 room corners after defeating a Warlock."""
    corner_targets = [
        (48.0, 48.0),
        (PLAYFIELD_W - 48.0, 48.0),
        (48.0, PLAYFIELD_H - 48.0),
        (PLAYFIELD_W - 48.0, PLAYFIELD_H - 48.0),
    ]
    chosen_runes = [rng.choice(RUNE_POOL) for _ in range(4)]
    drops: list[ActiveRuneDrop] = []
    for rune_type, (tx, ty) in zip(chosen_runes, corner_targets):
        vx = (tx - origin_x) * 1.6
        vy = (ty - origin_y) * 1.6
        drops.append(
            ActiveRuneDrop(
                rune_type=rune_type,
                x=origin_x,
                y=origin_y,
                vx=vx,
                vy=vy,
                ttl=ttl,
            )
        )
    room.active_runes.extend(drops)
    return drops
