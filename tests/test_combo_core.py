from __future__ import annotations

import random

import pytest

from src.core.combo import (
    BANISH_DAMAGE_FREE_WINDOW,
    COMBO_DECAY_DELAY,
    COMBO_MAX,
    COMBO_MIN,
    COMBO_STEP,
    ComboState,
)
from src.core.dungeon_gen import DungeonLevel, Minion, RoomState
from src.systems.combat_sim import PlayerSimState, step_room_simulation


def _single_room_level(room: RoomState) -> DungeonLevel:
    return DungeonLevel(
        level_index=0,
        grid_w=1,
        grid_h=1,
        spawn_coord=(0, 0),
        rooms={(0, 0): room},
    )


def test_steps_up_in_six_hits_and_clamps_at_max() -> None:
    combo = ComboState()
    assert combo.multiplier == pytest.approx(COMBO_MIN)

    for _ in range(6):
        assert combo.register_minion_defeat() is True

    assert combo.multiplier == pytest.approx(COMBO_MAX)
    assert combo.step_up() is False
    assert combo.multiplier == pytest.approx(COMBO_MAX)
    assert combo.multiplier == pytest.approx(COMBO_MIN + 6 * COMBO_STEP)


def test_step_up_resets_idle_time() -> None:
    combo = ComboState(idle_time=3.9)
    assert combo.step_up() is True
    assert combo.idle_time == 0.0


def test_banish_steps_only_when_damage_free_long_enough() -> None:
    combo = ComboState(since_damage=0.0)
    assert combo.register_banish() is False
    assert combo.multiplier == pytest.approx(COMBO_MIN)

    combo.since_damage = BANISH_DAMAGE_FREE_WINDOW
    assert combo.register_banish() is True
    assert combo.multiplier == pytest.approx(COMBO_MIN + COMBO_STEP)


def test_decay_waits_for_delay_then_is_smooth_and_never_below_min() -> None:
    combo = ComboState(multiplier=2.0)

    combo.tick(COMBO_DECAY_DELAY)
    assert combo.multiplier == pytest.approx(2.0)

    combo.tick(0.5)
    assert combo.multiplier == pytest.approx(2.0 - 0.5 * 0.5)

    for _ in range(100):
        combo.tick(0.1)
    assert combo.multiplier == pytest.approx(COMBO_MIN)


def test_player_damage_zeros_multiplier_and_resets_damage_timer() -> None:
    combo = ComboState(multiplier=2.25, since_damage=10.0)
    combo.register_player_damage()
    assert combo.multiplier == pytest.approx(COMBO_MIN)
    assert combo.since_damage == 0.0


def test_scaled_points_rounds_with_multiplier() -> None:
    combo = ComboState(multiplier=2.0)
    assert combo.scaled_points(25) == 50
    combo.multiplier = COMBO_MIN
    assert combo.scaled_points(25) == 25


def test_chime_level_tracks_steps_in_range() -> None:
    combo = ComboState()
    levels = []
    for _ in range(6):
        levels.append(combo.chime_level())
        combo.step_up()
    levels.append(combo.chime_level())
    assert levels == [1, 2, 3, 4, 5, 6, 7]


def _kill_score(score_multiplier: float) -> int:
    room = RoomState(coord=(0, 0))
    room.minions.append(
        Minion(
            minion_id=1,
            archetype="IMP",
            x=200.0,
            y=170.0,
            vx=0.0,
            vy=0.0,
            hp=1.0,
            damage=1.0,
            speed=0.0,
        )
    )
    level = _single_room_level(room)
    player = PlayerSimState(room_coord=(0, 0), x=200.0, y=170.0)
    weapon = {
        "cooldown": 0.1,
        "cast_cost": 0.0,
        "damage": 100.0,
        "projectile_speed": 300.0,
        "projectile_range": 350.0,
        "tier": 1,
    }
    events = step_room_simulation(
        level,
        player,
        [],
        0.0,
        0.0,
        True,
        weapon,
        random.Random(1),
        0.016,
        score_multiplier=score_multiplier,
    )
    assert events.minions_killed == 1
    return player.score


def test_combat_sim_applies_score_multiplier_to_minion_kills() -> None:
    assert _kill_score(1.0) == 25
    assert _kill_score(2.0) == 50
