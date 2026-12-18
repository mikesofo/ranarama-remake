from __future__ import annotations

import json
import math
import random
from pathlib import Path

import pygame

from src.core.dungeon_gen import DungeonLevel, EnemyProjectile, RoomState, Warlock
from src.render.game_app import GameApp
from src.systems.combat_sim import PlayerSimState, step_room_simulation
from src.systems.ritual_combat import scatter_warlock_runes


def _make_level(warlock: Warlock) -> tuple[DungeonLevel, RoomState]:
    room = RoomState(coord=(0, 0), explored=True, warlock=warlock)
    level = DungeonLevel(
        level_index=max(0, warlock.tier - 1),
        grid_w=1,
        grid_h=1,
        spawn_coord=(0, 0),
        rooms={(0, 0): room},
    )
    return level, room


def test_warlock_offensive_spell_varieties_by_tier() -> None:
    expected_kinds = {
        1: {"warlock_bolt"},
        2: {"warlock_twin"},
        3: {"warlock_spread"},
        4: {"warlock_ricochet"},
        5: {"warlock_homing"},
        6: {"warlock_nova"},
        7: {"warlock_homing"},
        8: {"warlock_ricochet"},
    }
    weapon_stats: dict[str, float | int | bool] = {
        "tier": 1,
        "bolt_speed": 260.0,
        "fire_cooldown": 0.25,
        "damage": 10.0,
    }
    for tier, expected in expected_kinds.items():
        warlock = Warlock(
            warlock_id=2 if tier == 7 else 1,
            name=f"Warlock T{tier}",
            tier=tier,
            x=240.0,
            y=100.0,
            scramble_swaps=4,
            ritual_duration=15.0,
            cast_telegraph=0.05,
        )
        level, room = _make_level(warlock)
        player = PlayerSimState(room_coord=(0, 0), x=240.0, y=240.0)
        step_room_simulation(
            level=level,
            player=player,
            projectiles=[],
            move_x=0.0,
            move_y=0.0,
            fire_pressed=False,
            weapon_stats=weapon_stats,
            rng=random.Random(42),
            dt=0.1,
        )
        kinds = {p.kind for p in room.enemy_projectiles}
        assert kinds == expected, f"Tier {tier} produced {kinds}, expected {expected}"


def test_warlock_ricochet_and_homing_physics() -> None:
    warlock = Warlock(
        warlock_id=1,
        name="Test Warlock",
        tier=4,
        x=400.0,
        y=80.0,
        scramble_swaps=4,
        ritual_duration=15.0,
        attack_cooldown=99.0,
    )
    level, room = _make_level(warlock)
    ricochet = EnemyProjectile(
        x=12.0,
        y=180.0,
        vx=-120.0,
        vy=0.0,
        damage=10.0,
        remaining_range=300.0,
        kind="warlock_ricochet",
        bounces_left=2,
    )
    homing = EnemyProjectile(
        x=100.0,
        y=100.0,
        vx=150.0,
        vy=0.0,
        damage=10.0,
        remaining_range=300.0,
        kind="warlock_homing",
        turn_rate=3.0,
    )
    room.enemy_projectiles.extend([ricochet, homing])
    player = PlayerSimState(room_coord=(0, 0), x=100.0, y=260.0)
    weapon_stats: dict[str, float | int | bool] = {
        "tier": 1,
        "bolt_speed": 260.0,
        "fire_cooldown": 0.25,
        "damage": 10.0,
    }

    step_room_simulation(
        level=level,
        player=player,
        projectiles=[],
        move_x=0.0,
        move_y=0.0,
        fire_pressed=False,
        weapon_stats=weapon_stats,
        rng=random.Random(7),
        dt=0.1,
    )

    assert ricochet.alive is True
    assert ricochet.vx > 0.0
    assert ricochet.bounces_left == 1
    assert homing.alive is True
    assert homing.vy > 0.0
    assert math.isclose(math.hypot(homing.vx, homing.vy), 150.0, rel_tol=1e-4)


def test_scatter_warlock_runes_assigns_tier_matched_spells_and_unlocks() -> None:
    spells_raw = json.loads(Path("data/spells.json").read_text())["spells"]
    spells_db = {s["id"]: s for s in spells_raw}

    room = RoomState(coord=(0, 0))
    drops = scatter_warlock_runes(
        room,
        origin_x=240.0,
        origin_y=180.0,
        rng=random.Random(12),
        warlock_tier=4,
        spells_db=spells_db,
    )
    assert len(drops) == 4
    categories = {spells_db[d.spell_id]["category"] for d in drops if d.spell_id}
    assert categories == {"offensive", "defensive", "power", "effect"}
    for d in drops:
        assert d.spell_id is not None
        assert 4 <= int(spells_db[d.spell_id]["tier"]) <= 6

    app = GameApp(headless=True, start_on_title=False)
    cur_room = app.current_level.rooms[app.player.room_coord]
    target_spell = "off_4_conflagrate" if "off_4_conflagrate" in app.spells_db else drops[0].spell_id
    assert target_spell is not None
    app.loadout.unlocked.discard(target_spell)
    drops[0].spell_id = target_spell
    drops[0].x = app.player.x
    drops[0].y = app.player.y
    cur_room.active_runes.append(drops[0])

    app.step(0.016)
    assert target_spell in app.loadout.unlocked


def test_teleport_cheats_level_and_warlock() -> None:
    app = GameApp(headless=True, start_on_title=False)
    for ch in "LEVEL5":
        app._handle_cheat_code(pygame.event.Event(pygame.KEYDOWN, unicode=ch, key=ord(ch.lower())))
    assert app.current_level_idx == 4
    assert app.is_cheat is True

    for ch in "WARLOCK":
        app._handle_cheat_code(pygame.event.Event(pygame.KEYDOWN, unicode=ch, key=ord(ch.lower())))
    cur_room = app.current_level.rooms[app.player.room_coord]
    assert cur_room.warlock is not None and not cur_room.warlock.defeated
