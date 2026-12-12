from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol

from src.core.dungeon_gen import (
    DOOR_OPEN_CELLS,
    GRID_H,
    GRID_W,
    cell_center,
)

SIGIL_WARNING_SECONDS = 1.0
SIGIL_ACTIVE_SECONDS = 0.4
SIGIL_COOLDOWN_SECONDS = 3.6
SIGIL_RADIUS = 26.0
SIGIL_DAMAGE = 16.0

DORMANT = "DORMANT"
WARNING = "WARNING"
ACTIVE = "ACTIVE"


class Sigil(Protocol):
    x: float
    y: float
    phase: str
    timer: float


class Positioned(Protocol):
    x: float
    y: float


@dataclass(slots=True)
class HazardEvents:
    damage: float = 0.0
    triggered: int = 0


_PERPENDICULAR = {
    "N": ((1, 0), (-1, 0)),
    "S": ((1, 0), (-1, 0)),
    "E": ((0, 1), (0, -1)),
    "W": ((0, 1), (0, -1)),
}


def _is_wall_cell(room: object, col: int, row: int) -> bool:
    cx, cy = cell_center(col, row)
    return any(
        rx <= cx < rx + rw and ry <= cy < ry + rh
        for rx, ry, rw, rh in room.wall_rects  # type: ignore[attr-defined]
    )


def cracked_wall_cells(room: object) -> set[tuple[int, int]]:
    """Stonework cells that conceal or flank a room's secret doors.

    For every ``room.secret_doors`` direction, the concealed ``DOOR_OPEN_CELLS``
    opening is included along with its in-room perpendicular neighbours. Only
    solid wall cells are returned; the result is deterministic and empty when
    the room has no secret doors.
    """
    secret = getattr(room, "secret_doors", None)
    if not secret:
        return set()

    candidates: set[tuple[int, int]] = set()
    for direction in secret:
        offsets = _PERPENDICULAR.get(direction, ())
        for col, row in DOOR_OPEN_CELLS[direction]:
            candidates.add((col, row))
            for dc, dr in offsets:
                candidates.add((col + dc, row + dr))

    return {
        (col, row)
        for col, row in candidates
        if 0 <= col < GRID_W
        and 0 <= row < GRID_H
        and _is_wall_cell(room, col, row)
    }


def mitigation_multiplier(def_tier: int, effect_tier: int) -> float:
    """Damage scale from combined Defence/Effect tiers, capped at 75% reduction."""
    combined = max(0, int(def_tier)) + max(0, int(effect_tier))
    return 1.0 - min(0.75, 0.05 * combined)


def _next_phase(phase: str) -> tuple[str, float]:
    if phase == DORMANT:
        return WARNING, SIGIL_WARNING_SECONDS
    if phase == WARNING:
        return ACTIVE, SIGIL_ACTIVE_SECONDS
    return DORMANT, SIGIL_COOLDOWN_SECONDS


def advance_sigil(sigil: Sigil, dt: float) -> str:
    """Advance a sigil's cycle by ``dt`` seconds and return the new phase.

    ``DORMANT(timer)`` -> ``WARNING`` (1.0 s) -> ``ACTIVE`` (0.4 s) ->
    ``DORMANT`` (3.6 s). Carries leftover time across phase boundaries so a
    large step cannot stall the cycle.
    """
    remaining = max(0.0, float(dt))
    while remaining > 0.0:
        timer = max(0.0, float(sigil.timer))
        if timer > remaining:
            sigil.timer = timer - remaining
            break
        remaining -= timer
        sigil.phase, sigil.timer = _next_phase(sigil.phase)
    return sigil.phase


def tick_sigils(
    sigils: list[Sigil],
    player: Positioned,
    dt: float,
    *,
    damage_multiplier: float = 1.0,
    invuln: bool = False,
) -> HazardEvents:
    """Advance every sigil and deal one hit on each transition into ACTIVE.

    Damage is applied at most once per pulse, only while the sigil is ACTIVE
    and the player is within ``SIGIL_RADIUS``. ``invuln`` suppresses damage.
    """
    events = HazardEvents()
    if invuln:
        for sigil in sigils:
            advance_sigil(sigil, dt)
        return events

    radius_sq = SIGIL_RADIUS * SIGIL_RADIUS
    scale = max(0.0, float(damage_multiplier))
    for sigil in sigils:
        before = sigil.phase
        after = advance_sigil(sigil, dt)
        if after != ACTIVE or before == ACTIVE:
            continue
        dx = player.x - sigil.x
        dy = player.y - sigil.y
        if dx * dx + dy * dy > radius_sq:
            continue
        events.damage += SIGIL_DAMAGE * scale
        events.triggered += 1
    return events
