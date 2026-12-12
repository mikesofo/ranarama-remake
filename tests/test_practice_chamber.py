from __future__ import annotations

import random

import pygame

from src.core.dungeon_gen import (
    CENTER_CELL,
    GRID_ORIGIN_Y,
    TILE,
    DungeonLevel,
    RoomState,
    WeaponGenerator,
    generate_dungeon_level,
    reachable_floor_cells,
)
from src.core.energy_system import DEFAULT_LOADOUT, EnergyLoadoutState
from src.core.practice import (
    PRACTICE_BANNER,
    PRACTICE_MAX_MINIONS,
    PRACTICE_RUNE_STOCK,
    PRACTICE_SPAWN_INTERVAL_MAX,
    PRACTICE_SPAWN_INTERVAL_MIN,
    practice_runes,
)
from src.core.scoreboard import load_high_scores
from src.render.game_app import GameApp
from src.systems.combat_sim import PlayerSimState, step_room_simulation
from src.systems.glyph_system import craft_or_equip_spell
from src.systems.practice_room import (
    cycle_practice_spell,
    practice_spell_wheel,
    reset_practice_run,
    setup_practice_room,
)


def _practice_app(tmp_path):
    return GameApp(
        headless=True,
        start_on_title=True,
        save_path=tmp_path / "save.json",
        settings_path=tmp_path / "settings.json",
        scores_path=tmp_path / "scores.json",
    )


def _key(app, key, unicode="", mod=0):
    app.handle_event(
        pygame.event.Event(pygame.KEYDOWN, key=key, unicode=unicode, mod=mod)
    )


def test_practice_constants_and_rune_stock() -> None:
    assert PRACTICE_BANNER == "PRACTICE CHAMBER - UNRANKED"
    assert PRACTICE_RUNE_STOCK == 200
    assert 6.0 <= PRACTICE_SPAWN_INTERVAL_MIN <= PRACTICE_SPAWN_INTERVAL_MAX <= 8.0
    assert PRACTICE_MAX_MINIONS == 4
    assert set(practice_runes()) == {"RED", "BLUE", "GREEN", "GOLD"}
    assert set(practice_runes().values()) == {200}


def test_setup_practice_room_places_adjacent_sorcery_reset_and_heals() -> None:
    level = generate_dungeon_level(level_index=0, master_seed=1987)
    setup_practice_room(level, level.spawn_coord)
    room = level.rooms[level.spawn_coord]
    reach = reachable_floor_cells(room)

    sorcery = [g for g in room.glyphs if g.glyph_type == "SORCERY"]
    assert len(sorcery) == 1, "practice spawn room needs exactly one Sorcery glyph"
    cell = (int(sorcery[0].x // TILE), int((sorcery[0].y - GRID_ORIGIN_Y) // TILE))
    col, row = CENTER_CELL
    assert abs(cell[0] - col) + abs(cell[1] - row) == 1, "Sorcery must be spawn-adjacent"
    assert cell in reach

    assert sum(g.glyph_type == "RESET" for g in room.glyphs) == 1
    heals = [c for c in room.crystals if getattr(c, "infinite", False)]
    assert len(heals) == 2
    assert all(c.energy_value > 0.0 for c in heals)

    generators = [g for g in room.generators if g.alive]
    assert generators, "practice room needs a spawner"
    assert generators[0].spawn_interval == PRACTICE_SPAWN_INTERVAL_MIN


def test_practice_stock_crafts_and_equips_every_tier_in_every_school(spells_db) -> None:
    loadout = EnergyLoadoutState(spells_db=spells_db)
    player = PlayerSimState(room_coord=(0, 0), runes=practice_runes())
    expected = practice_runes()

    spells = sorted(spells_db.values(), key=lambda s: (s["category"], int(s["tier"])))
    for spell in spells:
        assert craft_or_equip_spell(spell["id"], loadout, player), spell["id"]
        assert loadout.equipped[spell["category"]] == spell["id"]
        for rune, amount in spell["rune_cost"].items():
            expected[rune] -= amount

    assert player.runes == expected
    assert all(value >= 0 for value in player.runes.values()), (
        "200 stock must cover every purchase"
    )


def test_reset_practice_run_restores_stock_baseline_and_energy(spells_db) -> None:
    loadout = EnergyLoadoutState(spells_db=spells_db)
    player = PlayerSimState(
        room_coord=(0, 0),
        runes={"RED": 1, "BLUE": 2, "GREEN": 3, "GOLD": 4},
    )
    loadout.equip_spell("power_4_electra")
    loadout.current_energy = 1.0
    loadout.game_over = True

    reset_practice_run(player, loadout)

    assert player.runes == practice_runes()
    assert loadout.equipped == dict(DEFAULT_LOADOUT)
    assert loadout.unlocked == set(DEFAULT_LOADOUT.values())
    assert loadout.game_over is False
    expected = float(spells_db[DEFAULT_LOADOUT["power"]]["power_capacity"])
    assert loadout.max_energy == expected * loadout.health_multiplier
    assert loadout.current_energy == loadout.max_energy


def test_practice_spell_wheel_is_category_major_and_wraps(spells_db) -> None:
    wheel = practice_spell_wheel(spells_db)
    expected: list[str] = []
    for category in ("power", "offensive", "defensive", "effect"):
        spells = [s for s in spells_db.values() if s["category"] == category]
        spells.sort(key=lambda s: int(s["tier"]))
        expected.extend(s["id"] for s in spells)
    assert wheel == expected
    assert len(wheel) == 32

    loadout = EnergyLoadoutState(spells_db=spells_db)
    idx = cycle_practice_spell(loadout, spells_db, 0, 1)
    assert idx == 1
    assert loadout.equipped[spells_db[wheel[1]]["category"]] == wheel[1]

    idx = cycle_practice_spell(loadout, spells_db, 0, -1)
    assert idx == len(wheel) - 1
    assert loadout.equipped[spells_db[wheel[-1]]["category"]] == wheel[-1]


def test_practice_spawner_interval_and_alive_cap() -> None:
    room = RoomState(coord=(0, 0))
    room.generators.append(
        WeaponGenerator(
            gen_id=1,
            x=200.0,
            y=170.0,
            hp=100000.0,
            max_hp=100000.0,
            spawn_archetype="skull",
            spawn_interval=PRACTICE_SPAWN_INTERVAL_MIN,
            spawn_timer=0.0,
        )
    )
    level = DungeonLevel(
        level_index=0,
        grid_w=1,
        grid_h=1,
        spawn_coord=(0, 0),
        rooms={(0, 0): room},
    )
    player = PlayerSimState(room_coord=(0, 0), x=640.0, y=340.0)
    rng = random.Random(3)

    for _ in range(12):
        room.generators[0].spawn_timer = 0.0
        step_room_simulation(
            level, player, [], 0.0, 0.0, False, {"tier": 1}, rng, 0.05, practice=True
        )
        assert len(room.minions) <= PRACTICE_MAX_MINIONS
        assert PRACTICE_SPAWN_INTERVAL_MIN <= room.generators[0].spawn_timer <= (
            PRACTICE_SPAWN_INTERVAL_MAX
        )


def test_practice_app_flow_state_reset_hud_and_persistence(tmp_path) -> None:
    app = _practice_app(tmp_path)
    try:
        app._activate_title_action("practice")
        assert app.is_practice is True
        assert app.mode == "EXPLORE"
        assert app.player.runes == practice_runes()
        assert app.loadout.equipped == dict(DEFAULT_LOADOUT)

        room = app.current_level.rooms[app.current_level.spawn_coord]
        assert any(g.glyph_type == "SORCERY" for g in room.glyphs)

        seen: list[bool] = []
        original = app.hud.draw

        def spy(*args, **kwargs):
            seen.append(kwargs.get("practice"))
            return original(*args, **kwargs)

        app.hud.draw = spy
        app.render()
        assert seen == [True], "practice renders must request the HUD banner"

        wheel = practice_spell_wheel(app.spells_db)
        _key(app, pygame.K_TAB)
        assert app.practice_spell_idx == 1
        assert app.loadout.equipped[app.spells_db[wheel[1]]["category"]] == wheel[1]
        _key(app, pygame.K_TAB, mod=pygame.KMOD_SHIFT)
        assert app.practice_spell_idx == 0
        assert app.loadout.equipped[app.spells_db[wheel[0]]["category"]] == wheel[0]

        reset = next(g for g in room.glyphs if g.glyph_type == "RESET")
        app.player.x = reset.x
        app.player.y = reset.y
        app.player.runes = {"RED": 0, "BLUE": 1, "GREEN": 2, "GOLD": 3}
        app.loadout.current_energy = 0.0
        _key(app, pygame.K_e, "e")
        assert app.player.runes == practice_runes()
        assert app.loadout.current_energy == app.loadout.max_energy

        app._save_run()
        assert not (tmp_path / "save.json").exists()
        entry = app._record_run_score("DEFEAT")
        assert entry is not None
        assert app.last_score_index is None
        assert load_high_scores(tmp_path / "scores.json") == []
        assert not (tmp_path / "scores.json").exists()

        app._start_new_game()
        assert app.is_practice is False
        equipped_before = dict(app.loadout.equipped)
        _key(app, pygame.K_TAB)
        assert app.loadout.equipped == equipped_before, "campaign Tab must not cycle"

        app._save_run()
        assert (tmp_path / "save.json").exists()
        app.is_practice = True
        assert app._load_saved_run() is True
        assert app.is_practice is False
    finally:
        app.sound.stop_track()
        pygame.quit()
