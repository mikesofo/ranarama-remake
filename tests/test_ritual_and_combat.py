from __future__ import annotations

import random

from src.core.dungeon_gen import PLAYFIELD_H, PLAYFIELD_W, generate_dungeon_level
from src.systems.combat_sim import (
    PlayerSimState,
    Projectile,
    can_fire_weapons,
    step_room_simulation,
)
from src.systems.ritual_combat import TARGET_WORD, RitualSession, scatter_warlock_runes


def test_ritual_combat_scramble_and_win() -> None:
    rng = random.Random(101)
    lvl = generate_dungeon_level(level_index=0, master_seed=101)
    warlock = next(r.warlock for r in lvl.rooms.values() if r.warlock is not None)

    session = RitualSession.start(warlock, rng)
    assert "".join(session.slots) != TARGET_WORD
    assert session.outcome == "ACTIVE"

    for target_idx, expected_char in enumerate(TARGET_WORD):
        if session.slots[target_idx] == expected_char:
            continue
        swap_idx = next(
            i for i in range(target_idx + 1, len(TARGET_WORD)) if session.slots[i] == expected_char
        )
        session.cursor_index = target_idx
        assert session.press_action() == "SELECTED"
        session.cursor_index = swap_idx
        res = session.press_action()
        if "".join(session.slots) == TARGET_WORD:
            assert res == "WON"
            break

    assert session.outcome == "WON"
    assert warlock.defeated is True


def test_ritual_combat_timeout_loses() -> None:
    rng = random.Random(7)
    lvl = generate_dungeon_level(level_index=1, master_seed=7)
    warlock = next(r.warlock for r in lvl.rooms.values() if r.warlock is not None)
    session = RitualSession.start(warlock, rng)

    outcome = session.tick(warlock.ritual_duration + 1.0)
    assert outcome == "LOST"
    assert warlock.defeated is False


def test_scattered_runes_lock_weapons_until_collected_or_expired() -> None:
    rng = random.Random(55)
    lvl = generate_dungeon_level(level_index=0, master_seed=55)
    room = lvl.rooms[lvl.spawn_coord]
    player = PlayerSimState(room_coord=lvl.spawn_coord, x=PLAYFIELD_W * 0.5, y=PLAYFIELD_H * 0.5)
    projectiles: list[Projectile] = []
    weapon = {"cooldown": 0.1, "cast_cost": 1.0, "damage": 20.0, "projectile_speed": 300.0}

    assert can_fire_weapons(room) is True
    drops = scatter_warlock_runes(room, PLAYFIELD_W * 0.5, PLAYFIELD_H * 0.5, rng, ttl=10.0)
    assert len(drops) == 4
    assert can_fire_weapons(room) is False

    ev = step_room_simulation(lvl, player, projectiles, 0.0, 0.0, True, weapon, rng, dt=0.016)
    assert ev.fired is False
    assert len(projectiles) == 0

    step_room_simulation(lvl, player, projectiles, 0.0, 0.0, False, weapon, rng, dt=10.5)
    assert can_fire_weapons(room) is True
    ev2 = step_room_simulation(lvl, player, projectiles, 0.0, 0.0, True, weapon, rng, dt=0.016)
    assert ev2.fired is True
    assert len(projectiles) == 1
