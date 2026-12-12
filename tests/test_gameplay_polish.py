from __future__ import annotations

import itertools
import math
import random

import pytest

from src.core.dungeon_gen import (
    DungeonLevel,
    EnergyCrystal,
    RoomState,
    Warlock,
)
from src.systems.combat_sim import (
    CRYSTAL_PULL_RADIUS,
    CRYSTAL_PULL_SPEED,
    PlayerSimState,
    _pull_crystal_toward_player,
    rune_blink_hidden,
    secret_door_shimmer_alpha,
    step_room_simulation,
    warlock_retreats,
)


def _level(room: RoomState) -> DungeonLevel:
    return DungeonLevel(
        level_index=0,
        grid_w=1,
        grid_h=1,
        spawn_coord=(0, 0),
        rooms={(0, 0): room},
    )


def _warlock(tier: int, kind: str = "WIZARD", x: float = 220.0) -> Warlock:
    return Warlock(
        warlock_id=1,
        name=f"Warlock Tier {tier}",
        tier=tier,
        x=x,
        y=170.0,
        scramble_swaps=4,
        ritual_duration=16.0,
        kind=kind,
    )


def test_crystal_pull_moves_closer_within_radius() -> None:
    player = PlayerSimState(room_coord=(0, 0), x=200.0, y=170.0)
    crystal = EnergyCrystal(crystal_id=1, x=240.0, y=170.0)
    before = math.hypot(player.x - crystal.x, player.y - crystal.y)
    assert before <= CRYSTAL_PULL_RADIUS

    _pull_crystal_toward_player(crystal, player, [], 0.1)

    after = math.hypot(player.x - crystal.x, player.y - crystal.y)
    assert after == pytest.approx(before - CRYSTAL_PULL_SPEED * 0.1)


def test_crystal_outside_radius_is_stationary() -> None:
    player = PlayerSimState(room_coord=(0, 0), x=200.0, y=170.0)
    crystal = EnergyCrystal(
        crystal_id=1, x=200.0 + CRYSTAL_PULL_RADIUS + 8.0, y=170.0
    )
    _pull_crystal_toward_player(crystal, player, [], 0.1)
    assert (crystal.x, crystal.y) == (200.0 + CRYSTAL_PULL_RADIUS + 8.0, 170.0)


def test_crystal_pickup_still_works_after_pull() -> None:
    room = RoomState(coord=(0, 0))
    room.crystals.append(EnergyCrystal(crystal_id=1, x=210.0, y=170.0))
    level = _level(room)
    player = PlayerSimState(room_coord=(0, 0), x=200.0, y=170.0)

    events = step_room_simulation(
        level, player, [], 0.0, 0.0, False, {"tier": 1}, random.Random(1), 0.05
    )

    assert events.energy_gained > 0.0
    assert room.crystals[0].collected is True
    assert player.score >= 50


def test_rune_blink_cadence_is_faster_in_final_seconds() -> None:
    def toggles(ttl: float) -> int:
        seq = [rune_blink_hidden(ttl, tick) for tick in range(48)]
        return sum(1 for a, b in itertools.pairwise(seq) if a != b)

    assert toggles(2.0) > toggles(8.0)
    assert rune_blink_hidden(2.0, 5) is False
    assert rune_blink_hidden(2.0, 6) is True
    assert rune_blink_hidden(8.0, 23) is False
    assert rune_blink_hidden(8.0, 24) is True


def test_secret_door_shimmer_alpha_curve() -> None:
    assert secret_door_shimmer_alpha(90.0, 0) == 0
    assert secret_door_shimmer_alpha(120.0, 0) == 0

    alphas = [secret_door_shimmer_alpha(d, 0) for d in (89.0, 60.0, 30.0, 10.0)]
    assert all(alpha > 0 for alpha in alphas)
    assert alphas == sorted(alphas)
    assert len(set(alphas)) == len(alphas), "shimmer must rise steadily as Mervyn nears"

    for distance in range(0, 100, 10):
        for ticks in range(0, 30, 6):
            assert 0 <= secret_door_shimmer_alpha(distance, ticks) <= 255


def test_warlock_retreat_rules() -> None:
    assert warlock_retreats(_warlock(2), 4) is True
    assert warlock_retreats(_warlock(2), 2) is False
    assert warlock_retreats(_warlock(3), 2) is False
    assert warlock_retreats(_warlock(4, kind="NECROMANCER"), 8) is False


def test_wizard_retreats_instead_of_triggering_ritual() -> None:
    room = RoomState(coord=(0, 0))
    room.warlock = _warlock(2)
    level = _level(room)
    player = PlayerSimState(room_coord=(0, 0), x=200.0, y=170.0)
    before = math.hypot(player.x - room.warlock.x, player.y - room.warlock.y)

    events = step_room_simulation(
        level, player, [], 0.0, 0.0, False, {"tier": 4}, random.Random(1), 0.05
    )

    after = math.hypot(player.x - room.warlock.x, player.y - room.warlock.y)
    assert events.triggered_warlock is None, "a retreating Wizard must not start a ritual"
    assert after > before, "the Wizard must be pushed away from Mervyn"


def test_necromancer_and_equal_tier_wizard_hold_and_trigger() -> None:
    for kind, tier, player_tier in (("NECROMANCER", 4, 4), ("WIZARD", 4, 4)):
        room = RoomState(coord=(0, 0))
        room.warlock = _warlock(tier, kind=kind)
        level = _level(room)
        player = PlayerSimState(room_coord=(0, 0), x=200.0, y=170.0)

        events = step_room_simulation(
            level,
            player,
            [],
            0.0,
            0.0,
            False,
            {"tier": player_tier},
            random.Random(1),
            0.05,
        )

        assert events.triggered_warlock is room.warlock, (kind, player_tier)
