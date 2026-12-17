from __future__ import annotations

import json
import random
from pathlib import Path

import pygame
import pytest

from src.core.difficulty import tier_for
from src.core.dungeon_gen import PLAYFIELD_H, PLAYFIELD_W, generate_dungeon_level
from src.core.energy_system import EnergyLoadoutState
from src.core.settings import GameSettings, load_settings, save_settings
from src.render.game_app import GameApp
from src.render.hud_renderer import HudRenderer
from src.render.menu_renderer import MenuRenderer
from src.render.sound_fx import SFX_NAMES, synth_sfx
from src.render.sprite_factory import SpriteFactory
from src.systems.combat_sim import (
    MINION_RADIUS,
    PLAYER_RADIUS,
    Minion,
    PlayerSimState,
    step_room_simulation,
)
from src.systems.glyph_system import cast_active_effect_spell


def test_power_regen_persistence_and_energy_recovery(
    tmp_path: Path, spells_db: dict
) -> None:
    settings_path = tmp_path / "settings.json"
    saved = GameSettings(difficulty="WARLOCK", power_regen=False)
    save_settings(settings_path, saved)

    raw = json.loads(settings_path.read_text(encoding="utf-8"))
    assert raw["power_regen"] is False

    loaded = load_settings(settings_path)
    assert loaded.power_regen is False

    # Non-boolean values fall back to default True
    settings_path.write_text('{"power_regen": "invalid"}', encoding="utf-8")
    assert load_settings(settings_path).power_regen is True

    # High-tier Power spell with minimal Tier-1 other spells regenerates when enabled
    state = EnergyLoadoutState(spells_db=spells_db, allow_power_regen=True)
    state.equip_spell("power_8_arcana")
    assert state.effective_drain_per_sec < 0.0
    assert state.drain_rating == "REGEN"

    state.current_energy = state.max_energy - 10.0
    state.tick_passive(1.0)
    assert state.current_energy > state.max_energy - 10.0

    # Clamps cleanly at max_energy without overflowing
    state.tick_passive(100.0)
    assert state.current_energy == pytest.approx(state.max_energy)

    # Disabling power_regen enforces strict 1987 non-negative MINIMAL drain
    state.allow_power_regen = False
    assert state.effective_drain_per_sec > 0.0
    assert state.drain_rating == "MINIMAL"

    # HUD renders REGEN cleanly without KeyError
    pygame.init()
    surf = pygame.Surface((640, 360))
    lvl = generate_dungeon_level(level_index=0, master_seed=1)
    HudRenderer(SpriteFactory()).draw(surf, lvl, PlayerSimState(room_coord=lvl.spawn_coord), state, ticks=10)


def test_grand_sorcerer_forbids_power_regen(tmp_path: Path) -> None:
    assert tier_for("GRAND SORCERER").allow_power_regen is False
    assert tier_for("WARLOCK").allow_power_regen is True

    renderer = MenuRenderer()
    gs_rows = renderer.options_items(
        GameSettings(difficulty="GRAND SORCERER", power_regen=True)
    )
    by_action = {row.action: row for row in gs_rows}
    assert by_action["power_regen"].value_text == "OFF (FORBIDDEN)"
    assert by_action["power_regen"].disabled is True

    normal_rows = renderer.options_items(
        GameSettings(difficulty="WARLOCK", power_regen=True)
    )
    normal_by_action = {row.action: row for row in normal_rows}
    assert normal_by_action["power_regen"].value_text == "ON"
    assert normal_by_action["power_regen"].disabled is False

    app = GameApp(
        headless=True,
        save_path=tmp_path / "save.json",
        scores_path=tmp_path / "scores.json",
        settings_path=tmp_path / "settings.json",
    )
    app.settings.difficulty = "GRAND SORCERER"
    app.difficulty = "GRAND SORCERER"
    app.settings.power_regen = True
    app._sync_power_regen()
    assert app.loadout.allow_power_regen is False

    # Attempting to toggle power_regen on Grand Sorcerer is blocked
    app._adjust_option("power_regen", 1)
    assert app.settings.power_regen is True
    assert app.loadout.allow_power_regen is False


def test_defensive_shield_reactive_contact_burn_and_knockback() -> None:
    level = generate_dungeon_level(level_index=0, master_seed=42)
    room = level.rooms[level.spawn_coord]
    room.generators.clear()
    room.minions.clear()

    player = PlayerSimState(
        room_coord=level.spawn_coord,
        x=PLAYFIELD_W * 0.5,
        y=PLAYFIELD_H * 0.5,
    )
    contact_dist = (PLAYER_RADIUS + MINION_RADIUS) * 0.5
    bruiser = Minion(
        minion_id=901,
        archetype="goblin",
        x=player.x + contact_dist,
        y=player.y,
        vx=0.0,
        vy=0.0,
        hp=200.0,
        damage=10.0,
        speed=0.0,
    )
    fodder = Minion(
        minion_id=902,
        archetype="bat",
        x=player.x,
        y=player.y + contact_dist,
        vx=0.0,
        vy=0.0,
        hp=15.0,
        damage=5.0,
        speed=0.0,
    )
    room.minions.extend([bruiser, fodder])

    start_x = bruiser.x
    step_room_simulation(
        level=level,
        player=player,
        projectiles=[],
        move_x=0.0,
        move_y=0.0,
        fire_pressed=False,
        weapon_stats={"tier": 1},
        rng=random.Random(7),
        dt=0.016,
        defensive_tier=6,
    )

    # First contact burns and knocks back bruiser; reset invuln_timer for second hit on fodder
    assert bruiser.alive is True
    assert bruiser.hp == pytest.approx(156.0)
    assert bruiser.x > start_x

    player.invuln_timer = 0.0
    events2 = step_room_simulation(
        level=level,
        player=player,
        projectiles=[],
        move_x=0.0,
        move_y=0.0,
        fire_pressed=False,
        weapon_stats={"tier": 1},
        rng=random.Random(7),
        dt=0.016,
        defensive_tier=6,
    )
    assert fodder.alive is False
    assert events2.minions_killed >= 1


def test_demon_familiar_summon_and_autofire(spells_db: dict) -> None:
    level = generate_dungeon_level(level_index=0, master_seed=99)
    room = level.rooms[level.spawn_coord]
    room.generators.clear()
    room.minions.clear()

    player = PlayerSimState(
        room_coord=level.spawn_coord,
        x=PLAYFIELD_W * 0.5,
        y=PLAYFIELD_H * 0.5,
    )
    loadout = EnergyLoadoutState(spells_db=spells_db)
    loadout.equip_spell("power_4_electra")
    loadout.equip_spell("eff_4_demon")

    msg = cast_active_effect_spell(level, player, loadout, random.Random(1))
    assert "DEMON" in msg.upper()
    assert player.demon_timer > 0.0

    target = Minion(
        minion_id=777,
        archetype="imp",
        x=player.x + 60.0,
        y=player.y,
        vx=0.0,
        vy=0.0,
        hp=50.0,
        damage=5.0,
        speed=0.0,
    )
    room.minions.append(target)

    projectiles = []
    step_room_simulation(
        level=level,
        player=player,
        projectiles=projectiles,
        move_x=0.0,
        move_y=0.0,
        fire_pressed=False,
        weapon_stats={"tier": 1},
        rng=random.Random(1),
        dt=0.016,
    )

    assert len(projectiles) >= 1
    assert all(p.damage > 0 for p in projectiles)


def test_effect_spells_t1_to_t8_visual_fx(tmp_path: Path) -> None:
    app = GameApp(
        headless=True,
        save_path=tmp_path / "save.json",
        scores_path=tmp_path / "scores.json",
        settings_path=tmp_path / "settings.json",
    )
    app._init_new_run(master_seed=123)
    px, py = app.player.x, app.player.y
    minions = [(px + 40.0, py - 20.0), (px - 35.0, py + 25.0)]
    gens = [(px + 60.0, py + 30.0)]

    specials = [
        "reveal_secret_doors",
        "show_warlocks_on_map",
        "random_room_teleport",
        "summon_familiar",
        "flee_minions",
        "room_aoe_damage_120",
        "room_aoe_damage_250_nests",
        "clear_room_and_reveal_level",
    ]
    for special in specials:
        app._reset_transient_state()
        app._trigger_effect_spell_fx(special, px, py, minions, gens)
        assert len(app.particles) > 0
        assert len(app._effect_rings) > 0
        if special == "room_aoe_damage_120":
            assert len(app._effect_bolts) == len(minions)
        if special in (
            "flee_minions",
            "room_aoe_damage_120",
            "room_aoe_damage_250_nests",
            "clear_room_and_reveal_level",
        ):
            assert app._screen_flash_timer > 0.0

        # Ensure rendering & FX update execute cleanly without errors
        app._draw_effect_fx()
        app._update_effect_fx(0.1)


def test_room_jump_sfx_synthesis_and_door_transition(tmp_path: Path) -> None:
    assert "room_jump" in SFX_NAMES
    pcm = synth_sfx("room_jump", sample_rate=22050)
    assert len(pcm) > 1000
    assert max(abs(s) for s in pcm) > 1000

    app = GameApp(
        headless=True,
        save_path=tmp_path / "save.json",
        scores_path=tmp_path / "scores.json",
        settings_path=tmp_path / "settings.json",
    )
    app._init_new_run(master_seed=456)
    played: list[str] = []
    orig_play = app.sound.play_sfx

    def _record_sfx(name: str) -> None:
        played.append(name)
        orig_play(name)

    app.sound.play_sfx = _record_sfx  # type: ignore[method-assign]

    room = app.current_level.rooms[app.player.room_coord]
    direction = next(iter(room.doors))
    if direction == "N":
        app.player.x = PLAYFIELD_W * 0.5
        app.player.y = 20.0
        mx, my = 0.0, -1.0
    elif direction == "S":
        app.player.x = PLAYFIELD_W * 0.5
        app.player.y = PLAYFIELD_H - 20.0
        mx, my = 0.0, 1.0
    elif direction == "W":
        app.player.x = 20.0
        app.player.y = PLAYFIELD_H * 0.5
        mx, my = -1.0, 0.0
    else:
        app.player.x = PLAYFIELD_W - 20.0
        app.player.y = PLAYFIELD_H * 0.5
        mx, my = 1.0, 0.0

    start_coord = app.player.room_coord
    for _ in range(25):
        step_events = step_room_simulation(
            level=app.current_level,
            player=app.player,
            projectiles=app.projectiles,
            move_x=mx,
            move_y=my,
            fire_pressed=False,
            weapon_stats=app.loadout.get_spell("offensive"),
            rng=app.rng,
            dt=0.05,
        )
        if step_events.room_changed:
            app.sound.play_sfx("room_jump")
            break

    assert app.player.room_coord != start_coord
    assert "room_jump" in played


def test_every_dungeon_level_has_varied_enemy_archetypes() -> None:
    from src.core.grimoire import GRIMOIRE_SECTIONS
    from src.systems.combat_sim import MINION_ARCHETYPE_STATS

    all_seen: set[str] = set()
    for lvl_idx in range(8):
        level = generate_dungeon_level(level_index=lvl_idx, master_seed=1987)
        floor_archetypes = {
            gen.spawn_archetype
            for room in level.rooms.values()
            for gen in room.generators
        }
        assert len(floor_archetypes) >= 4, (
            f"Level {lvl_idx + 1} only spawned {floor_archetypes}"
        )
        assert floor_archetypes.issubset(MINION_ARCHETYPE_STATS.keys())
        all_seen.update(floor_archetypes)

    # All 8 bestiary enemy archetypes appear across the 8-floor campaign
    assert all_seen == set(MINION_ARCHETYPE_STATS.keys())

    # Deeper floors introduce heavy juggernauts (Iron Golems) not present on Floor 1
    lvl1 = generate_dungeon_level(level_index=0, master_seed=1987)
    lvl8 = generate_dungeon_level(level_index=7, master_seed=1987)
    lvl1_types = {g.spawn_archetype for r in lvl1.rooms.values() for g in r.generators}
    lvl8_types = {g.spawn_archetype for r in lvl8.rooms.values() for g in r.generators}
    assert "golem" not in lvl1_types
    assert "golem" in lvl8_types

    # Grimoire documents all 8 enemy entries and the Warlock+ adjacent Travel rule
    by_title = {sec.title: sec for sec in GRIMOIRE_SECTIONS}
    minions_sec = by_title["MINIONS"]
    assert len(minions_sec.entries) == 8
    for entry in minions_sec.entries:
        assert "[FLOORS" in entry.detail

    glyphs_sec = by_title["GLYPHS"]
    travel_entry = next(e for e in glyphs_sec.entries if e.label == "TRAVEL")
    assert "adjacent" in travel_entry.detail.lower()
    assert "warlock" in travel_entry.detail.lower()


def test_travel_glyph_adjacent_floors_on_warlock_and_above(tmp_path: Path) -> None:
    app = GameApp(
        headless=True,
        save_path=tmp_path / "save.json",
        scores_path=tmp_path / "scores.json",
        settings_path=tmp_path / "settings.json",
    )
    app._init_new_run(master_seed=1987)

    # Descent TRAVEL glyph is placed in a distant non-spawn room on every floor
    for lvl_idx in range(8):
        lvl = generate_dungeon_level(level_index=lvl_idx, master_seed=1987)
        spawn_glyph_types = {g.glyph_type for g in lvl.rooms[lvl.spawn_coord].glyphs}
        if lvl_idx == 0:
            assert "TRAVEL" not in spawn_glyph_types
        other_travel_rooms = [
            coord
            for coord, room in lvl.rooms.items()
            if coord != lvl.spawn_coord and any(g.glyph_type == "TRAVEL" for g in room.glyphs)
        ]
        assert len(other_travel_rooms) >= 1

    # Across all difficulties, arrival stair only ascends (N-1) and exit stair only descends (N+1)
    for tier_name in ("TADPOLE", "ACOLYTE", "WARLOCK", "ARCHMAGE", "GRAND SORCERER"):
        app.difficulty = tier_name
        app.current_level_idx = 3
        # At the spawn arrival stair, only upward retreat (level - 1) is unlocked; level + 1 is sealed
        app.player.room_coord = app.current_level.spawn_coord
        assert app._allowed_travel_levels() == [2, 3]
        # At the distant descent stair room, only downward descent (level + 1) is unlocked; level - 1 is sealed
        exit_room = next(
            c
            for c, r in app.current_level.rooms.items()
            if c != app.current_level.spawn_coord
            and any(g.glyph_type == "TRAVEL" for g in r.glyphs)
        )
        app.player.room_coord = exit_room
        assert app._allowed_travel_levels() == [3, 4]

        # Key navigation in TRAVEL mode cycles only within [3, 4] and renders cleanly
        app.mode = "TRAVEL"
        app.travel_sel_idx = 3
        app.render()
        app.handle_event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_DOWN))
        assert app.travel_sel_idx == 4
        app.handle_event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_DOWN))
        assert app.travel_sel_idx == 3

        # Direct selection of a sealed distant floor is blocked
        app.travel_sel_idx = 7
        app.handle_event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_RETURN))
        assert app.current_level_idx == 3


def test_travel_places_player_directly_on_destination_staircase(tmp_path: Path) -> None:
    app = GameApp(
        headless=True,
        save_path=tmp_path / "save.json",
        scores_path=tmp_path / "scores.json",
        settings_path=tmp_path / "settings.json",
    )
    app._init_new_run(master_seed=1987)
    app.difficulty = "TADPOLE"

    # Stand at Level 1's distant descent staircase and descend to Level 2 (1)
    lvl1 = app.current_level
    lvl1_exit = next(
        c
        for c, r in lvl1.rooms.items()
        if any(g.glyph_type == "TRAVEL" for g in r.glyphs)
    )
    app.player.room_coord = lvl1_exit
    app.mode = "TRAVEL"
    app.travel_sel_idx = 1
    app.handle_event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_RETURN))
    assert app.current_level_idx == 1
    lvl2 = app.current_level
    assert app.player.room_coord == lvl2.spawn_coord
    lvl2_stair = next(
        g for g in lvl2.rooms[lvl2.spawn_coord].glyphs if g.glyph_type == "TRAVEL"
    )
    assert app.player.x == lvl2_stair.x
    assert app.player.y == lvl2_stair.y

    # Ascend from Level 2 (1) back to Level 1 (0): player lands on Level 1 exit staircase
    app.mode = "TRAVEL"
    app.travel_sel_idx = 0
    app.handle_event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_RETURN))
    assert app.current_level_idx == 0
    lvl1 = app.current_level
    exit_coord = next(
        c
        for c, r in lvl1.rooms.items()
        if any(g.glyph_type == "TRAVEL" for g in r.glyphs)
    )
    assert app.player.room_coord == exit_coord
    lvl1_stair = next(
        g for g in lvl1.rooms[exit_coord].glyphs if g.glyph_type == "TRAVEL"
    )
    assert app.player.x == lvl1_stair.x
    assert app.player.y == lvl1_stair.y


def test_mervyn_and_all_eight_minion_archetypes_have_distinct_sprites() -> None:
    from src.render.sprite_factory import SpriteFactory

    factory = SpriteFactory(scale=2)
    dir_sigs: set[bytes] = set()
    for facing in ("S", "N", "W", "E"):
        frames = factory.get_player_frames(facing=facing, moving=True)
        assert len(frames) == 4
        dir_sigs.add(pygame.image.tobytes(frames[0], "RGBA"))
        assert pygame.image.tobytes(frames[0], "RGBA") != pygame.image.tobytes(
            frames[1], "RGBA"
        )
    assert len(dir_sigs) == 4

    archetypes = ("rat", "skull", "blob", "bat", "blade", "archer", "wraith", "golem")
    signatures: set[bytes] = set()
    for arch in archetypes:
        frames = factory.get_enemy_frames(arch, frightened=False, hit=False)
        assert len(frames) == 4
        signatures.add(pygame.image.tobytes(frames[0], "RGBA"))
    assert len(signatures) == 8


def test_bone_archer_fires_aimed_arrows_that_damage_player() -> None:
    import random

    from src.core.dungeon_gen import Minion, generate_dungeon_level
    from src.systems.combat_sim import PlayerSimState, step_room_simulation

    level = generate_dungeon_level(42, 0)
    room = level.rooms[level.spawn_coord]
    room.generators.clear()
    room.minions.clear()
    room.enemy_projectiles.clear()
    room.wall_rects.clear()

    player = PlayerSimState(room_coord=level.spawn_coord, x=240.0, y=180.0)
    archer = Minion(
        minion_id=99,
        archetype="archer",
        x=360.0,
        y=180.0,
        vx=0.0,
        vy=0.0,
        hp=25.0,
        damage=12.0,
        speed=48.0,
        attack_cooldown=0.05,
    )
    room.minions.append(archer)

    rng = random.Random(7)
    projectiles = []
    step_room_simulation(
        level=level,
        player=player,
        projectiles=projectiles,
        move_x=0.0,
        move_y=0.0,
        fire_pressed=False,
        weapon_stats={},
        rng=rng,
        dt=0.1,
    )
    assert len(room.enemy_projectiles) == 1
    arrow = room.enemy_projectiles[0]
    assert arrow.vx < 0.0

    # Advance simulation until the arrow reaches Mervyn
    total_dmg = 0.0
    for _ in range(25):
        ev = step_room_simulation(
            level=level,
            player=player,
            projectiles=projectiles,
            move_x=0.0,
            move_y=0.0,
            fire_pressed=False,
            weapon_stats={},
            rng=rng,
            dt=0.05,
        )
        total_dmg += ev.damage_taken
    assert total_dmg > 0.0
    assert len(room.enemy_projectiles) == 0


def test_custom_ritual_word_editor_accepts_a_and_d_keys() -> None:
    import pygame

    from src.render.game_app import GameApp

    app = GameApp(master_seed=42, headless=True)
    try:
        app._start_word_edit()
        assert app.word_editor is not None
        for ch in ("A", "D", "A", "M", "A", "N", "T", "S"):
            ev = pygame.event.Event(
                pygame.KEYDOWN,
                {"key": getattr(pygame, f"K_{ch.lower()}"), "unicode": ch},
            )
            app._handle_word_edit_key(ev)
        ret = pygame.event.Event(pygame.KEYDOWN, {"key": pygame.K_RETURN, "unicode": "\r"})
        app._handle_word_edit_key(ret)
        assert app.word_editor is None
        assert app.ritual_word == "ADAMANTS"
    finally:
        pygame.quit()
