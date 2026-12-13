from __future__ import annotations

import pathlib

import pygame
import pytest

from src.core.dungeon_gen import (
    GRID_ORIGIN_Y,
    PLAYFIELD_H,
    PLAYFIELD_W,
    TILE,
    Minion,
)
from src.render.game_app import GameApp
from tests.perf_tools import (
    CACHE_CLEAR_RATE,
    DETAIL_RATE,
    TRACK_TEST_RATE,
    cheap_resample_spy,
)


def test_headless_game_app_smoke(tmp_path) -> None:
    app = GameApp(
        master_seed=1987,
        headless=True,
        save_path=tmp_path / "save.json",
        scores_path=tmp_path / "scores.json",
    )
    for _ in range(180):
        app.step(1.0 / 60.0)
        app.render()

    assert app.ticks == 180
    assert app.mode in ("EXPLORE", "RITUAL")
    pygame.quit()


def test_headless_renders_every_room_with_decorations() -> None:
    app = GameApp(master_seed=1987, headless=True)
    level = app.levels[0]
    assert level.rooms[level.spawn_coord].decorations, "spawn room should be decorated"
    app.ticks = 17
    for coord in level.rooms:
        app.player.room_coord = coord
        app.render()
        assert level.rooms[coord].decorations, f"room {coord} should be decorated"
    pygame.quit()


def test_headless_renders_every_room_of_every_level() -> None:
    app = GameApp(master_seed=1987, headless=True)
    app.ticks = 23
    for level_index, level in app.levels.items():
        app.current_level_idx = level_index
        for coord in level.rooms:
            app.player.room_coord = coord
            app.render()
    pygame.quit()


def test_rugs_drawn_with_rug_builder_and_floor_props_shadowed(monkeypatch) -> None:
    from src.render.game_app import GameApp
    from src.render.sprite_factory import SpriteFactory

    rug_calls: list[str] = []
    orig_rug = SpriteFactory.build_carpet_rug

    def spy_rug(self, kind):
        rug_calls.append(kind)
        return orig_rug(self, kind)

    monkeypatch.setattr(SpriteFactory, "build_carpet_rug", spy_rug)

    shadow_calls = {"n": 0}
    orig_shadow = GameApp._blit_ground_shadow

    def spy_shadow(self, *args, **kwargs):
        shadow_calls["n"] += 1
        return orig_shadow(self, *args, **kwargs)

    monkeypatch.setattr(GameApp, "_blit_ground_shadow", spy_shadow)

    app = GameApp(master_seed=1987, headless=True)
    level = app.levels[0]
    floor_kinds = {
        "brazier", "barrel", "bookshelf", "pedestal",
        "cauldron", "weapon_rack", "chest", "gargoyle",
    }
    for coord, room in level.rooms.items():
        floor_props = [d for d in room.decorations if d[0] in floor_kinds]
        if not floor_props:
            continue
        # Strip entities so only the player + floor props request contact shadows.
        room.minions.clear()
        room.generators.clear()
        room.glyphs.clear()
        room.crystals.clear()
        room.warlock = None
        app.player.room_coord = coord
        app.ticks = 11
        rug_calls.clear()
        shadow_calls["n"] = 0
        app.render()
        assert rug_calls, f"room {coord} rugs were not drawn via build_carpet_rug"
        assert set(rug_calls) <= {
            "carpet_rug_2x2", "carpet_runner_h", "carpet_runner_v"
        }
        assert shadow_calls["n"] >= len(floor_props), (
            f"room {coord} floor props missing contact shadows"
        )
        pygame.quit()
        return
    pygame.quit()
    raise AssertionError("no room with floor props found")


def test_wall_shadow_strips_sit_under_walls() -> None:
    app = GameApp(master_seed=1987, headless=True)
    room = app.current_level.rooms[app.player.room_coord]
    strips = app._wall_shadow_strips(room)
    assert strips, "expected at least one wall drop-shadow strip"
    for strip in strips:
        col = int(strip.x // TILE)
        row = int((strip.y - GRID_ORIGIN_Y) // TILE) - 1
        assert app._is_wall_cell(room, col, row), "strip must start under a wall"
        assert not app._is_wall_cell(room, col, row + 1), "strip needs floor below"
        assert strip.x >= 0 and strip.y >= 0
        assert strip.right <= int(PLAYFIELD_W)
        assert strip.bottom <= int(PLAYFIELD_H)
    pygame.quit()


def test_damaged_minion_flashes_but_undamaged_does_not() -> None:
    app = GameApp(master_seed=1987, headless=True)
    room = app.current_level.rooms[app.player.room_coord]
    damaged = Minion(
        minion_id=777,
        archetype="skull",
        x=PLAYFIELD_W * 0.3,
        y=PLAYFIELD_H * 0.3,
        vx=0.0,
        vy=0.0,
        hp=50.0,
        damage=0.0,
        speed=0.0,
    )
    untouched = Minion(
        minion_id=778,
        archetype="blob",
        x=PLAYFIELD_W * 0.7,
        y=PLAYFIELD_H * 0.3,
        vx=0.0,
        vy=0.0,
        hp=50.0,
        damage=0.0,
        speed=0.0,
    )
    room.minions.extend([damaged, untouched])
    app._refresh_hit_flash(room)

    damaged.hp -= 5.0
    app.step(1.0 / 60.0)

    assert app._minion_hit_until.get(777, 0) > 0, "damaged minion should flash"
    assert app._minion_hit_until.get(778, 0) == 0, "undamaged minion should not flash"
    pygame.quit()


def test_popup_spawns_and_expires() -> None:
    app = GameApp(master_seed=1987, headless=True)
    app._spawn_popup(120.0, 90.0, "+5", (255, 255, 255))
    assert len(app.popups) == 1
    for _ in range(20):
        app._update_popups(0.1)
    assert app.popups == []
    pygame.quit()


def test_glyph_activation_still_spawns_burst() -> None:
    app = GameApp(master_seed=1987, headless=True)
    room = app.current_level.rooms[app.player.room_coord]
    assert room.glyphs, "spawn room should hold glyphs"
    glyph = room.glyphs[0]
    app.player.x = glyph.x
    app.player.y = glyph.y
    before = len(app.particles)
    app.handle_event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_e, unicode="e"))
    assert len(app.particles) > before, "glyph activation should spawn a burst"
    pygame.quit()



def test_headless_ritual_overlay_renders() -> None:
    import random

    from src.core.dungeon_gen import Warlock
    from src.systems.ritual_combat import TARGET_WORD, RitualSession

    app = GameApp(master_seed=1987, headless=True)
    warlock = Warlock(
        warlock_id=1,
        name="Warlock Tier 3",
        tier=3,
        x=200.0,
        y=160.0,
        scramble_swaps=6,
        ritual_duration=16.0,
    )
    app.ritual = RitualSession.start(warlock, random.Random(7))
    app.mode = "RITUAL"
    app.ritual.selected_index = 1

    # Render several frames across a draining time bar without error.
    for t in range(0, 80, 7):
        app.ticks = t
        app.ritual.time_remaining = max(0.5, 16.0 * (1.0 - t / 90.0))
        app.render()

    # Force a fully matched word so the lock-spark burst path runs.
    app.ritual.slots = list(TARGET_WORD)
    app.ritual.time_remaining = 2.0
    for t in range(80, 120, 5):
        app.ticks = t
        app.render()

    assert app.ritual is not None
    pygame.quit()


def test_ritual_lock_spark_state_resets_for_new_session() -> None:
    import random

    from src.core.dungeon_gen import Warlock
    from src.render.overlay_renderer import OverlayRenderer
    from src.render.sprite_factory import SpriteFactory
    from src.systems.ritual_combat import TARGET_WORD, RitualSession

    pygame.init()
    overlay = OverlayRenderer()
    sprites = SpriteFactory(scale=2)
    surface = pygame.Surface((640, 360), flags=pygame.SRCALPHA)
    warlock = Warlock(
        warlock_id=1,
        name="Warlock Tier 2",
        tier=2,
        x=200.0,
        y=160.0,
        scramble_swaps=4,
        ritual_duration=16.0,
    )

    first = RitualSession.start(warlock, random.Random(1))
    first.slots = list(TARGET_WORD[:4]) + first.slots[4:]
    overlay.draw_ritual(surface, first, sprites, 10)
    assert overlay._last_matched > 0

    second = RitualSession.start(warlock, random.Random(2))
    second.slots = ["Z"] * len(TARGET_WORD)
    overlay.draw_ritual(surface, second, sprites, 20)
    assert overlay._last_matched == 0
    assert overlay._lock_spark_tick == -10_000
    pygame.quit()


def test_systems_layer_has_no_pygame_import() -> None:
    import src.core as core_pkg
    import src.systems as systems_pkg

    for pkg in (core_pkg, systems_pkg):
        pkg_dir = pathlib.Path(pkg.__file__).parent
        for source in pkg_dir.glob("*.py"):
            text = source.read_text(encoding="utf-8")
            assert "import pygame" not in text, f"pygame leaked into {source.name}"
            assert "from pygame" not in text, f"pygame leaked into {source.name}"


def test_title_ritual_mode_toggle_and_survives_enter(tmp_path) -> None:
    app = GameApp(headless=True, start_on_title=True, save_path=tmp_path / "save.json")
    assert app.ritual_mode == "normal"
    assert app._ritual_mode_line() == "[M] RITUAL MODE: NORMAL (PAIR SWAP)"

    app.handle_event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_m, unicode="m"))
    assert app.ritual_mode == "easy"
    assert app._ritual_mode_line() == "[M] RITUAL MODE: EASY (ANY SWAP)"

    app.handle_event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_m, unicode="m"))
    assert app.ritual_mode == "normal"

    app.handle_event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_m, unicode="m"))
    app.handle_event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_RETURN, unicode="\r"))
    assert app.mode == "EXPLORE"
    assert app.ritual_mode == "easy"
    pygame.quit()


def test_normal_mode_starts_adjacent_only_ritual(tmp_path) -> None:
    import random

    from src.core.dungeon_gen import Warlock
    from src.systems.ritual_combat import RitualSession, adjacent_only_for_mode

    app = GameApp(headless=True, start_on_title=True, save_path=tmp_path / "save.json")
    warlock = Warlock(
        warlock_id=1,
        name="Warlock Tier 1",
        tier=1,
        x=200.0,
        y=160.0,
        scramble_swaps=4,
        ritual_duration=16.0,
    )

    assert adjacent_only_for_mode(app.ritual_mode) is True
    normal = RitualSession.start(
        warlock, random.Random(1), adjacent_only=adjacent_only_for_mode(app.ritual_mode)
    )
    assert normal.adjacent_only is True

    app.ritual_mode = "easy"
    assert adjacent_only_for_mode(app.ritual_mode) is False
    easy = RitualSession.start(
        warlock, random.Random(1), adjacent_only=adjacent_only_for_mode(app.ritual_mode)
    )
    assert easy.adjacent_only is False
    pygame.quit()


def test_save_and_load_ritual_mode_through_app(tmp_path) -> None:
    import json

    save_path = tmp_path / "save.json"
    app = GameApp(headless=True, save_path=save_path)
    app.ritual_mode = "easy"
    app.difficulty = "ARCHMAGE"
    app.mode = "SORCERY"
    app.handle_event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_F5, unicode=""))
    payload = json.loads(save_path.read_text(encoding="utf-8"))
    assert payload["ritual_mode"] == "easy"
    assert payload["difficulty"] == "ARCHMAGE"

    loaded = GameApp(headless=True, start_on_title=True, save_path=save_path)
    loaded.handle_event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_F9, unicode=""))
    assert loaded.ritual_mode == "easy"
    assert loaded.difficulty == "ARCHMAGE"
    pygame.quit()


def test_old_save_without_ritual_mode_loads_normal(tmp_path) -> None:
    import json

    save_path = tmp_path / "save.json"
    app = GameApp(headless=True, save_path=save_path)
    app.ritual_mode = "easy"
    app.mode = "SORCERY"
    app.handle_event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_F5, unicode=""))

    payload = json.loads(save_path.read_text(encoding="utf-8"))
    del payload["ritual_mode"]
    del payload["difficulty"]
    save_path.write_text(json.dumps(payload), encoding="utf-8")

    loaded = GameApp(headless=True, start_on_title=True, save_path=save_path)
    loaded.handle_event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_F9, unicode=""))
    assert loaded.ritual_mode == "normal"
    assert loaded.difficulty == "WARLOCK"
    pygame.quit()


def _ritual_session(adjacent_only: bool, seed: int = 5):
    import random

    from src.core.dungeon_gen import Warlock
    from src.systems.ritual_combat import RitualSession

    warlock = Warlock(
        warlock_id=1,
        name="Warlock Tier 2",
        tier=2,
        x=200.0,
        y=160.0,
        scramble_swaps=5,
        ritual_duration=16.0,
    )
    return RitualSession.start(warlock, random.Random(seed), adjacent_only=adjacent_only)


def test_ritual_chamber_renders_both_modes_and_outcomes() -> None:
    from src.render.overlay_renderer import OverlayRenderer
    from src.render.sprite_factory import SpriteFactory
    from src.systems.ritual_combat import TARGET_WORD

    pygame.init()
    overlay = OverlayRenderer()
    sprites = SpriteFactory(scale=2)
    surface = pygame.Surface((640, 360), flags=pygame.SRCALPHA)

    for adjacent_only in (True, False):
        session = _ritual_session(adjacent_only)
        if not adjacent_only:
            session.selected_index = 1
        for t in (0, 17, 44, 90):
            session.time_remaining = 1.0
            overlay.draw_ritual(surface, session, sprites, t)

        session.slots = list(TARGET_WORD)
        session.outcome = "WON"
        overlay.draw_ritual(surface, session, sprites, 120)
        session.outcome = "LOST"
        overlay.draw_ritual(surface, session, sprites, 140)
    pygame.quit()


def test_normal_ritual_uses_pair_bracket_without_cursor(monkeypatch) -> None:
    from src.render.overlay_renderer import OverlayRenderer
    from src.render.sprite_factory import SpriteFactory

    pygame.init()
    seen_cursor: list[bool] = []
    orig_stone = SpriteFactory.build_runestone

    def spy_stone(self, ch, locked, selected, cursor, frame=0):
        seen_cursor.append(cursor)
        return orig_stone(self, ch, locked, selected, cursor, frame)

    seen_pairs: list[int] = []
    orig_bracket = OverlayRenderer._draw_ritual_pair_bracket

    def spy_bracket(self, surface, rects, pair):
        seen_pairs.append(pair)
        return orig_bracket(self, surface, rects, pair)

    monkeypatch.setattr(SpriteFactory, "build_runestone", spy_stone)
    monkeypatch.setattr(OverlayRenderer, "_draw_ritual_pair_bracket", spy_bracket)

    overlay = OverlayRenderer()
    session = _ritual_session(adjacent_only=True)
    session.cursor_index = 99
    surface = pygame.Surface((640, 360), flags=pygame.SRCALPHA)
    overlay.draw_ritual(surface, session, SpriteFactory(scale=2), 10)

    assert seen_cursor
    assert not any(seen_cursor), "NORMAL must not draw the EASY cursor frame"
    assert seen_pairs == [len(session.slots) - 2], "pair must clamp to the last two stones"
    pygame.quit()


def test_easy_ritual_draws_cursor_and_mode_footer(monkeypatch) -> None:
    from src.render.overlay_renderer import OverlayRenderer
    from src.render.sprite_factory import SpriteFactory

    pygame.init()
    cursor_chars: list[str] = []
    orig_stone = SpriteFactory.build_runestone

    def spy_stone(self, ch, locked, selected, cursor, frame=0):
        if cursor:
            cursor_chars.append(ch)
        return orig_stone(self, ch, locked, selected, cursor, frame)

    footers: list[str] = []
    orig_center = OverlayRenderer._center_text

    def spy_center(self, surface, msg, y, color, centerx=240):
        if "LEFT/RIGHT" in msg:
            footers.append(msg)
        return orig_center(self, surface, msg, y, color, centerx)

    monkeypatch.setattr(SpriteFactory, "build_runestone", spy_stone)
    monkeypatch.setattr(OverlayRenderer, "_center_text", spy_center)

    overlay = OverlayRenderer()
    session = _ritual_session(adjacent_only=False)
    session.slots = list("ABCDEFGH")
    session.cursor_index = 2
    surface = pygame.Surface((640, 360), flags=pygame.SRCALPHA)
    overlay.draw_ritual(surface, session, SpriteFactory(scale=2), 10)

    assert cursor_chars == ["C"], "EASY cursor frame should mark cursor_index"
    assert footers == ["[LEFT/RIGHT] MOVE   [E/SPACE] SELECT & SWAP"]
    pygame.quit()


def test_ritual_backdrop_covers_screen_and_footer_band(monkeypatch) -> None:
    from src.render.overlay_renderer import OverlayRenderer
    from src.render.sprite_factory import SpriteFactory

    pygame.init()
    sentinel = pygame.Surface((640, 360), flags=pygame.SRCALPHA)
    sentinel.fill((1, 2, 3, 255))
    calls: list[tuple[int, int]] = []

    def spy_backdrop(self, w=640, h=360):
        calls.append((w, h))
        return sentinel

    monkeypatch.setattr(SpriteFactory, "build_chamber_backdrop", spy_backdrop)

    surfaces: list[tuple[str, int, int]] = []
    orig_center = OverlayRenderer._center_text

    def spy_center(self, surface, msg, y, color, centerx=240):
        img = self.font_sm.render(msg, True, color)
        rect = img.get_rect(centerx=centerx, y=y)
        surfaces.append((msg, rect.left, rect.bottom))
        return orig_center(self, surface, msg, y, color, centerx)

    monkeypatch.setattr(OverlayRenderer, "_center_text", spy_center)

    overlay = OverlayRenderer()
    session = _ritual_session(adjacent_only=True)
    surface = pygame.Surface((640, 360), flags=pygame.SRCALPHA)
    overlay.draw_ritual(surface, session, SpriteFactory(scale=2), 10)

    assert calls == [(640, 360)]
    assert surface.get_at((1, 1))[:3] == (1, 2, 3), "backdrop must be blitted at (0,0)"
    assert any("SWAP PAIR" in msg for msg, _, _ in surfaces)
    for _, left, bottom in surfaces:
        assert left >= 0 and bottom <= 360
    pygame.quit()


def test_additive_lighting_brightens_and_empty_is_noop() -> None:
    import hashlib

    from src.render.game_app import GameApp

    def _hash(surface: pygame.Surface) -> str:
        return hashlib.sha256(pygame.image.tobytes(surface, "RGBA")).hexdigest()

    app = GameApp(headless=True)
    surface = pygame.Surface((64, 64))
    surface.fill((0, 0, 0, 255))

    before = _hash(surface)
    app._apply_lighting(surface, [])
    assert _hash(surface) == before, "empty-source lighting pass must be a no-op"

    app._apply_lighting(surface, [(32, 32, 24, (255, 168, 72))])
    centre = surface.get_at((32, 32))
    corner = surface.get_at((0, 0))
    assert sum(centre[:3]) > 300, "additive pool must brighten the source centre"
    assert centre.r >= centre.g >= centre.b, "warm firelight should stay warm"
    assert sum(corner[:3]) == 0, "the pool must not fill the whole surface"
    pygame.quit()


def test_collect_light_sources_has_expected_categories() -> None:
    from src.render.game_app import GameApp
    from src.render.sprite_factory import (
        LIGHT_WARM,
        LIGHT_WARM_PLAYER,
        MERVYN_LIGHT_RAISE_PX,
    )

    app = GameApp(master_seed=1987, headless=True)
    room = app.current_level.rooms[app.player.room_coord]
    room.decorations.append(("sconce", 100, 100))
    room.decorations.append(("brazier", 120, 140))

    sources = app._collect_light_sources(room)
    assert (
        int(app.player.x),
        int(app.player.y) - MERVYN_LIGHT_RAISE_PX,
        36,
        LIGHT_WARM_PLAYER,
    ) in sources
    assert (100, 100, 22, LIGHT_WARM) in sources, "sconce must keep warm colour/radius"
    brazier_y = int(140 + TILE / 2 - 3) - 18
    assert (120, brazier_y, 30, LIGHT_WARM) in sources, "brazier must keep warm colour/radius"
    assert all(len(s) == 4 and len(s[3]) == 3 for s in sources)
    radii = {s[2] for s in sources}
    assert 22 in radii, "sconce light source missing"
    assert 30 in radii, "brazier light source missing"
    assert sources == app._collect_light_sources(room), "light sources must be deterministic"
    pygame.quit()


def test_enemy_light_uses_small_dim_pool() -> None:
    from src.core.dungeon_gen import Minion, Warlock
    from src.render.game_app import GameApp
    from src.render.sprite_factory import (
        LIGHT_POOL_RADII,
        LIGHT_WARM_ENEMY,
        LIGHT_WARM_PLAYER,
        MERVYN_LIGHT_RAISE_PX,
    )

    app = GameApp(master_seed=1987, headless=True)
    room = app.current_level.rooms[app.player.room_coord]
    room.warlock = Warlock(
        warlock_id=1,
        name="Warlock Tier 1",
        tier=1,
        x=140.0,
        y=150.0,
        scramble_swaps=2,
        ritual_duration=16.0,
    )
    room.minions.append(
        Minion(
            minion_id=99,
            archetype="blade",
            x=160.0,
            y=150.0,
            vx=0.0,
            vy=0.0,
            hp=10.0,
            damage=1.0,
            speed=1.0,
        )
    )
    sources = app._collect_light_sources(room)
    assert (140, 150, 13, LIGHT_WARM_ENEMY) in sources, "Warlock keeps the enemy pool"
    assert (160, 150, 13, LIGHT_WARM_ENEMY) in sources, "minion keeps the enemy pool"
    assert LIGHT_POOL_RADII["enemy"] == 13
    assert (
        int(app.player.x),
        int(app.player.y) - MERVYN_LIGHT_RAISE_PX,
        36,
        LIGHT_WARM_PLAYER,
    ) in sources
    pygame.quit()


def test_shadow_offset_flickers_away_from_nearest_fire(monkeypatch) -> None:
    import math

    app = GameApp(master_seed=1987, headless=True)
    room = app.current_level.rooms[app.player.room_coord]
    monkeypatch.setattr(app, "_fire_positions", lambda _room: [(100.0, 100.0)])
    lengths = set()
    for ticks in range(12):
        app.ticks = ticks
        ox, oy = app._shadow_offset(130.0, 100.0, room)
        assert ox > 0 and oy == 0, "offset must point away from the fire"
        length = math.hypot(ox, oy)
        assert 3 <= length <= 6, f"offset length {length} out of range"
        lengths.add(round(length))
    assert len(lengths) > 1, "flicker should vary the offset length across ticks"

    monkeypatch.setattr(app, "_fire_positions", lambda _room: [])
    assert app._shadow_offset(130.0, 100.0, room) == (0, 0)
    pygame.quit()


def test_render_passes_directional_shadow_offsets(monkeypatch) -> None:
    from src.render.game_app import GameApp

    calls: list[tuple[int, int]] = []
    orig = GameApp._blit_ground_shadow

    def spy(self, cx, cy, w, h, offset=(0, 0)):
        calls.append(offset)
        return orig(self, cx, cy, w, h, offset)

    monkeypatch.setattr(GameApp, "_blit_ground_shadow", spy)
    app = GameApp(master_seed=1987, headless=True)
    room = app.current_level.rooms[app.player.room_coord]
    room.decorations.append(("chest", 200, 160))
    app.ticks = 11
    app.render()
    assert calls, "render must request contact shadows"
    assert any(offset != (0, 0) for offset in calls), "shadows need fire directionality"
    pygame.quit()


def test_player_warlock_and_minion_blit_with_foot_anchor(monkeypatch) -> None:
    from src.core.dungeon_gen import Minion, Warlock
    from src.render.game_app import ENTITY_FOOT_OFFSET, GameApp

    calls: list[float] = []
    orig = GameApp._entity_foot_y

    def spy(self, feet_y):
        calls.append(feet_y)
        return orig(self, feet_y)

    monkeypatch.setattr(GameApp, "_entity_foot_y", spy)

    app = GameApp(master_seed=1987, headless=True)
    room = app.current_level.rooms[app.player.room_coord]
    room.warlock = Warlock(
        warlock_id=1,
        name="Warlock Tier 1",
        tier=1,
        x=140.0,
        y=150.0,
        scramble_swaps=2,
        ritual_duration=16.0,
    )
    room.minions.append(
        Minion(
            minion_id=99,
            archetype="blade",
            x=160.0,
            y=150.0,
            vx=0.0,
            vy=0.0,
            hp=10.0,
            damage=1.0,
            speed=1.0,
        )
    )
    app.render()
    assert app.player.y in calls
    assert 150.0 in calls
    assert app._entity_foot_y(100.0) == int(100.0 + ENTITY_FOOT_OFFSET)
    pygame.quit()


def test_shadow_geometry_straddles_feet_and_offsets_cast() -> None:
    app = GameApp(master_seed=1987, headless=True)
    for w in (16, 30, 48):
        rect, cast_center, angle = app._shadow_geometry(123.7, 100.0, w, (4, 0))
        assert rect.top < 100, f"contact shadow floats above the feet for w={w}"
        assert rect.bottom > 100, f"contact shadow floats below the feet for w={w}"
        assert rect.centerx == 123, "contact shadow must centre on the entity x"
        assert cast_center is not None
        assert cast_center[0] > 123 and cast_center[1] == 100
        assert angle == 0.0

        centred, no_cast, _ = app._shadow_geometry(123.7, 100.0, w, (0, 0))
        assert no_cast is None, "a centred contact shadow needs no cast layer"
        assert centred.top < 100 and centred.bottom > 100 and centred.centerx == 123

    _, up_cast, _ = app._shadow_geometry(100.0, 100.0, 30, (0, -5))
    assert up_cast is not None and up_cast[1] < 100, "cast must follow the away vector"
    pygame.quit()


def test_render_anchors_entity_shadows_at_foot_line(monkeypatch) -> None:
    from src.core.dungeon_gen import Minion, Warlock
    from src.render.game_app import GameApp

    calls: list[tuple[float, float]] = []
    orig = GameApp._blit_ground_shadow

    def spy(self, cx, cy, w, h, offset=(0, 0)):
        calls.append((cx, cy))
        return orig(self, cx, cy, w, h, offset)

    monkeypatch.setattr(GameApp, "_blit_ground_shadow", spy)
    app = GameApp(master_seed=1987, headless=True)
    room = app.current_level.rooms[app.player.room_coord]
    room.minions.clear()
    room.warlock = Warlock(
        warlock_id=1,
        name="Warlock Tier 1",
        tier=1,
        x=140.0,
        y=150.0,
        scramble_swaps=2,
        ritual_duration=16.0,
    )
    room.minions.append(
        Minion(
            minion_id=99,
            archetype="blade",
            x=160.0,
            y=150.0,
            vx=0.0,
            vy=0.0,
            hp=10.0,
            damage=1.0,
            speed=1.0,
        )
    )
    app.render()
    assert (160.0, app._entity_foot_y(150.0)) in calls, "minion shadow at foot line"
    assert (140.0, app._entity_foot_y(150.0)) in calls, "warlock shadow at foot line"
    assert any(cx == app.player.x for cx, _ in calls), (
        "player shadow must still be drawn"
    )
    pygame.quit()


def test_mervyn_shadow_anchored_at_lowest_opaque_row(monkeypatch) -> None:
    from src.render.game_app import GameApp
    from src.render.sprite_factory import lowest_opaque_row

    calls: list[tuple[float, float]] = []
    orig = GameApp._blit_ground_shadow

    def spy(self, cx, cy, w, h, offset=(0, 0)):
        calls.append((cx, cy))
        return orig(self, cx, cy, w, h, offset)

    monkeypatch.setattr(GameApp, "_blit_ground_shadow", spy)
    app = GameApp(master_seed=1987, headless=True)
    room = app.current_level.rooms[app.player.room_coord]
    room.decorations.clear()
    room.minions.clear()
    room.generators.clear()
    room.warlock = None

    frame = pygame.Surface((20, 20), pygame.SRCALPHA)
    foot_row = 13
    frame.set_at((5, foot_row), (200, 120, 60, 255))
    assert lowest_opaque_row(frame) == foot_row
    monkeypatch.setattr(
        type(app.sprites),
        "get_mervyn_dungeon_frames",
        lambda _self, **_kwargs: [frame, frame, frame, frame],
    )

    app.render()
    expected = app._entity_foot_y(app.player.y) - frame.get_height() + foot_row
    assert (app.player.x, expected) in calls, "player shadow must sit on the drawn foot row"
    assert expected < app._entity_foot_y(app.player.y), (
        "bottom sprite padding must not push the shadow below the feet"
    )
    pygame.quit()


def test_dungeon_shadows_use_contact_and_cast_builders(monkeypatch) -> None:
    from src.render.game_app import GameApp
    from src.render.sprite_factory import SpriteFactory

    counts = {"ground": 0, "contact": 0, "cast": 0}
    orig_g = SpriteFactory.build_ground_shadow
    orig_c = SpriteFactory.build_contact_shadow
    orig_k = SpriteFactory.build_cast_shadow

    def spy_g(self, *a, **k):
        counts["ground"] += 1
        return orig_g(self, *a, **k)

    def spy_c(self, *a, **k):
        counts["contact"] += 1
        return orig_c(self, *a, **k)

    def spy_k(self, *a, **k):
        counts["cast"] += 1
        return orig_k(self, *a, **k)

    monkeypatch.setattr(SpriteFactory, "build_ground_shadow", spy_g)
    monkeypatch.setattr(SpriteFactory, "build_contact_shadow", spy_c)
    monkeypatch.setattr(SpriteFactory, "build_cast_shadow", spy_k)

    offsets: list[tuple[int, int]] = []
    orig = GameApp._blit_ground_shadow

    def spy(self, cx, cy, w, h, offset=(0, 0)):
        offsets.append(offset)
        return orig(self, cx, cy, w, h, offset)

    monkeypatch.setattr(GameApp, "_blit_ground_shadow", spy)
    app = GameApp(master_seed=1987, headless=True)
    room = app.current_level.rooms[app.player.room_coord]
    room.minions.clear()
    room.generators.clear()
    room.warlock = None
    room.decorations.append(("chest", 200, 160))
    app.ticks = 11
    app.render()

    assert counts["ground"] == 0, "dungeon entities must not use build_ground_shadow"
    assert counts["contact"] == len(offsets), "one contact builder per shadow"
    assert counts["cast"] == sum(1 for o in offsets if o != (0, 0)), (
        "one cast builder per lit entity/prop"
    )
    assert offsets and counts["contact"] >= 1
    pygame.quit()


def test_ritual_braziers_centred_in_four_niches(monkeypatch) -> None:
    from src.render.overlay_renderer import OverlayRenderer
    from src.render.sprite_factory import (
        RITUAL_NICHE_CY,
        RITUAL_NICHE_INNER_CY,
        RITUAL_NICHE_XS,
        SpriteFactory,
        ritual_niche_cy,
    )

    pygame.init()
    frames: list[int] = []
    brazier_surfaces: list[pygame.Surface] = []
    orig_brazier = SpriteFactory.build_ritual_brazier

    def spy_brazier(self, frame=0):
        frames.append(frame)
        surf = orig_brazier(self, frame)
        brazier_surfaces.append(surf)
        return surf

    monkeypatch.setattr(SpriteFactory, "build_ritual_brazier", spy_brazier)

    class RecordingSurface(pygame.Surface):
        def __init__(self) -> None:
            super().__init__((640, 360), pygame.SRCALPHA)
            self.records: list[tuple[pygame.Surface, pygame.Rect]] = []

        def blit(self, source, dest, area=None, special_flags=0):
            if isinstance(source, pygame.Surface):
                rect = dest if isinstance(dest, pygame.Rect) else pygame.Rect(dest, (0, 0))
                self.records.append((source, rect.copy()))
            return super().blit(source, dest, area, special_flags)

    overlay = OverlayRenderer()
    session = _ritual_session(adjacent_only=True)
    surface = RecordingSurface()
    overlay.draw_ritual(surface, session, SpriteFactory(scale=2), 24)

    assert len(frames) == 4, "draw_ritual must build one brazier per niche"
    assert all(0 <= f < 3 for f in frames)

    brazier_ids = {id(s) for s in brazier_surfaces}
    placed = [rect for src, rect in surface.records if id(src) in brazier_ids]
    assert len(placed) == 4, "exactly four brazier blits expected"
    xs = sorted(rect.centerx for rect in placed)
    assert xs == sorted(RITUAL_NICHE_XS), "braziers must centre on the niche xs"
    assert 60 not in xs and 580 not in xs, "no free-standing braziers remain"
    niches = {
        bx: pygame.Rect(bx - 20, ritual_niche_cy(bx) - 28, 40, 56)
        for bx in RITUAL_NICHE_XS
    }
    bolt_y = 196
    for rect in placed:
        cy = ritual_niche_cy(rect.centerx)
        assert rect.bottom == cy + 23
        niche = niches[rect.centerx]
        assert niche.contains(rect), "brazier must sit fully inside its niche"
        assert rect.width + 8 <= niche.width, "niche must hold brazier width with margin"
        assert rect.height + 8 <= niche.height, "niche must hold brazier height with margin"
        assert 0 <= rect.left and rect.right <= 640, "brazier must stay on-screen"
        if cy == RITUAL_NICHE_INNER_CY:
            assert cy < RITUAL_NICHE_CY
            assert rect.bottom <= bolt_y - 30, "inner brazier must clear the bolt spine"
        else:
            assert rect.bottom == RITUAL_NICHE_CY + 23
    pygame.quit()


def test_ritual_overlay_uses_combatants_beam_orb_and_header(monkeypatch) -> None:
    from src.render.overlay_renderer import OverlayRenderer
    from src.render.sprite_factory import SpriteFactory

    pygame.init()
    counts = {"combatant": 0, "beam": 0, "orb": 0, "shadow": 0}
    orig_c = SpriteFactory.build_ritual_combatant
    orig_b = SpriteFactory.build_ritual_beam
    orig_o = SpriteFactory.build_clash_orb
    orig_s = SpriteFactory.build_ground_shadow

    def spy_c(self, *a, **k):
        counts["combatant"] += 1
        return orig_c(self, *a, **k)

    def spy_b(self, *a, **k):
        counts["beam"] += 1
        return orig_b(self, *a, **k)

    def spy_o(self, *a, **k):
        counts["orb"] += 1
        return orig_o(self, *a, **k)

    def spy_s(self, *a, **k):
        counts["shadow"] += 1
        return orig_s(self, *a, **k)

    monkeypatch.setattr(SpriteFactory, "build_ritual_combatant", spy_c)
    monkeypatch.setattr(SpriteFactory, "build_ritual_beam", spy_b)
    monkeypatch.setattr(SpriteFactory, "build_clash_orb", spy_o)
    monkeypatch.setattr(SpriteFactory, "build_ground_shadow", spy_s)

    overlay = OverlayRenderer()
    session = _ritual_session(adjacent_only=True)
    surface = pygame.Surface((640, 360), flags=pygame.SRCALPHA)
    overlay.draw_ritual(surface, session, SpriteFactory(scale=2), 24)

    assert counts["combatant"] == 2, "both duelists should be drawn at 3x"
    assert counts["beam"] == 1
    assert counts["orb"] == 1
    assert counts["shadow"] >= 2, "each combatant needs a contact shadow"
    header = overlay._ritual_header_text(session)
    assert "WARLOCK TIER 2" in header and "NORMAL" in header
    pygame.quit()


def test_sound_constants() -> None:
    from src.core.difficulty import MUSIC_SUITES
    from src.render import sound_fx

    assert sound_fx.SAMPLE_RATE == 22050
    assert sound_fx.STYLES == ("chiptune", "metal")
    assert sound_fx.TRACKS == ("title", "dungeon", "ritual")
    assert len(sound_fx.SFX_NAMES) == 11
    assert MUSIC_SUITES == ("GOLDBERG", "BACH_TOCCATA", "MOUNTAIN_KING")
    assert sound_fx.SUITES == MUSIC_SUITES
    assert sound_fx.DEFAULT_SUITE == "GOLDBERG"


def test_suite_arrangement_and_four_key_cache() -> None:
    from src.render import sound_fx

    for track in sound_fx.TRACKS:
        assert sound_fx.suite_arrangement("GOLDBERG", track) == (
            sound_fx.goldberg_arrangement(track)
        )

    rate = TRACK_TEST_RATE
    default = sound_fx.synth_track("chiptune", "title", rate)
    explicit = sound_fx.synth_track("chiptune", "title", rate, suite="GOLDBERG")
    key = (sound_fx.DEFAULT_SUITE, "chiptune", "title", rate)
    assert key in sound_fx._TRACK_CACHE, "memory cache key must be a 4-tuple"
    assert default is explicit, "repeated calls must return the same cached object"

    other = sound_fx.synth_track("chiptune", "title", rate, suite="MOUNTAIN_KING")
    assert ("MOUNTAIN_KING", "chiptune", "title", rate) in sound_fx._TRACK_CACHE
    assert other is not default, "a distinct suite must be a distinct cache entry"


def test_sound_tracks_are_int16_deterministic_and_seamless() -> None:
    import array

    from src.render import sound_fx

    rate = TRACK_TEST_RATE
    for style in sound_fx.STYLES:
        for track in sound_fx.TRACKS:
            samples = sound_fx.synth_track(style, track, rate)
            again = sound_fx.synth_track(style, track, rate)
            assert isinstance(samples, array.array)
            assert samples.typecode == "h"
            assert len(samples) > rate
            assert samples.tobytes() == again.tobytes()
            assert abs(samples[0]) <= 600
            assert abs(samples[-1]) <= 600

    for style, track in (("chiptune", "ritual"), ("metal", "title")):
        key = (sound_fx.DEFAULT_SUITE, style, track, rate)
        warm = sound_fx.synth_track(style, track, rate)
        sound_fx._TRACK_CACHE.pop(key, None)
        try:
            rebuilt = sound_fx.synth_track(style, track, rate)
        finally:
            sound_fx._TRACK_CACHE[key] = warm
        assert warm.tobytes() == rebuilt.tobytes()


def test_metal_tracks_are_128_bar_multisection() -> None:
    import hashlib
    import itertools

    from src.render import sound_fx

    assert sound_fx.METAL_BARS == 128
    assert sound_fx.METAL_BEATS_PER_BAR == 4
    assert sound_fx.MOVEMENT_BARS == 16
    assert sound_fx.MOVEMENT_BEATS == 64
    assert len(sound_fx.MOVEMENTS) == 8
    assert sound_fx.METAL_TEMPOS == {"title": 138, "dungeon": 152, "ritual": 188}
    assert sound_fx.METAL_SYNTH_RATE_CAP == 11025

    for track in sound_fx.TRACKS:
        samples = sound_fx.synth_track("metal", track, TRACK_TEST_RATE)
        expected = int(
            sound_fx.METAL_BARS
            * sound_fx.METAL_BEATS_PER_BAR
            * (60 / sound_fx.METAL_TEMPOS[track])
            * TRACK_TEST_RATE
        )
        assert len(samples) == expected
        offsets = sound_fx.metal_section_offsets(
            TRACK_TEST_RATE, sound_fx.METAL_TEMPOS[track]
        )
        assert len(offsets) == len(sound_fx.MOVEMENTS)
        assert offsets[0] == 0
        assert all(a < b for a, b in itertools.pairwise(offsets))
        bounds = offsets + [len(samples)]
        hashes = [
            hashlib.sha1(samples[bounds[i] : bounds[i + 1]].tobytes()).hexdigest()
            for i in range(len(offsets))
        ]
        assert len(set(hashes)) == 8, f"{track} movements must differ"


def test_goldberg_arrangement_structure() -> None:
    from src.render import sound_fx

    assert sound_fx.GOLDBERG_ARIA_BASS == (43, 42, 40, 38, 35, 36, 38, 43)
    assert list(sound_fx.MOVEMENTS) == [f"M{i}" for i in range(1, 9)]
    for track in sound_fx.TRACKS:
        arrangement = sound_fx.goldberg_arrangement(track)
        assert set(arrangement) == set(sound_fx.MOVEMENTS)
        for movement in sound_fx.MOVEMENTS:
            data = arrangement[movement]
            assert len(data["roots"]) == 64
            assert len(data["leads"]) == 128
            assert len(data["bass"]) == 16
            assert len(data["counter"]) == 128
            assert isinstance(data["variation"], str)
            assert isinstance(data["name"], str)
            assert isinstance(data["texture"], str)
            for flag in ("twin", "climax", "arpeggio", "fill"):
                assert isinstance(data[flag], bool)


def test_goldberg_title_dungeon_ritual_material() -> None:
    import itertools

    from src.render import sound_fx

    title = sound_fx.goldberg_arrangement("title")
    aria = list(sound_fx.GOLDBERG_ARIA_BASS) * 2
    for movement in ("M1", "M8"):
        assert list(title[movement]["bass"]) == aria, (
            "the Aria and its da capo must carry the ground bass"
        )
    for movement in sound_fx.MOVEMENTS:
        assert title[movement]["twin"] is False

    dungeon = sound_fx.goldberg_arrangement("dungeon")
    bass_arrays = {tuple(dungeon[m]["bass"]) for m in sound_fx.MOVEMENTS}
    assert len(bass_arrays) == 8, "dungeon movements must use distinct bass material"
    for movement in sound_fx.MOVEMENTS:
        leads = dungeon[movement]["leads"]
        assert len(set(leads)) >= 8, "dungeon needs scalar sixteenth-run pitch variety"
        steps = [abs(b - a) for a, b in itertools.pairwise(leads)]
        assert sum(1 for step in steps if step <= 2) >= len(steps) * 0.75

    ritual = sound_fx.goldberg_arrangement("ritual")
    for movement in sound_fx.MOVEMENTS:
        if ritual[movement]["twin"]:
            assert len(set(ritual[movement]["leads"])) >= 12, (
                "ritual twin leads need a fast scalar run of distinct pitches"
            )
    assert ritual["M8"]["twin"] is True
    assert ritual["M8"]["climax"] is True


def test_metal_rate_cap_resamples_to_requested_length(monkeypatch) -> None:
    from src.render import sound_fx

    seen_rates: list[int] = []

    def cheap_section(section, roots, leads, beat, sample_rate, drive, **kwargs):
        seen_rates.append(int(sample_rate))
        return []

    monkeypatch.setattr(sound_fx, "_metal_section", cheap_section)
    monkeypatch.setattr(sound_fx, "_fit", lambda samples, length: [])
    monkeypatch.setattr(
        sound_fx, "_apply_movement_dynamics", lambda buffer, *a, **k: buffer
    )
    monkeypatch.setattr(sound_fx, "_crash", lambda *a, **k: [])
    targets = cheap_resample_spy(monkeypatch)
    key = (sound_fx.DEFAULT_SUITE, "metal", "title", sound_fx.SAMPLE_RATE)
    sound_fx._TRACK_CACHE.pop(key, None)
    try:
        assert sound_fx.METAL_SYNTH_RATE_CAP < sound_fx.SAMPLE_RATE
        samples = sound_fx.synth_track("metal", "title", sound_fx.SAMPLE_RATE)
        expected = int(
            sound_fx.METAL_BARS
            * sound_fx.METAL_BEATS_PER_BAR
            * (60 / sound_fx.METAL_TEMPOS["title"])
            * sound_fx.SAMPLE_RATE
        )
        assert len(samples) == expected
        assert targets == [expected], (
            "metal must resample the capped buffer to the requested length"
        )
        assert seen_rates == [sound_fx.METAL_SYNTH_RATE_CAP] * len(
            sound_fx.MOVEMENTS
        ), "metal must synthesize at the capped rate, then resample"
    finally:
        sound_fx._TRACK_CACHE.pop(key, None)


def test_metal_palm_mute_has_lower_tail_rms() -> None:
    import math

    from src.render import sound_fx

    beat = 60 / sound_fx.METAL_TEMPOS["title"]
    open_chord = sound_fx._power_chord(38, beat, sound_fx.SAMPLE_RATE, palm_muted=False)
    muted = sound_fx._power_chord(38, beat, sound_fx.SAMPLE_RATE, palm_muted=True)
    assert len(open_chord) == len(muted)

    def tail_rms(samples: list[int]) -> float:
        tail = samples[int(len(samples) * 0.75) :]
        return math.sqrt(sum(value * value for value in tail) / len(tail))

    assert tail_rms(muted) < tail_rms(open_chord)


def test_metal_section_layers_and_climax_twin_flags(monkeypatch) -> None:
    from src.render import sound_fx

    sample_rate = TRACK_TEST_RATE
    beat = 60.0 / sound_fx.METAL_TEMPOS["title"]
    roots = [38, 38, 41, 43] * 4
    leads = [74, 76, 77, 79, 81, 79, 77, 76] * 4
    counter = [62, 64, 65, 67, 65, 64, 62, 60] * 4

    layer_names = (
        "_power_chord",
        "_detuned_lead",
        "_slide_lead",
        "_counter_melody",
        "_gallop_bass",
        "_chord_rhythm",
        "_metal_drums",
        "_arpeggio",
    )
    originals = {name: getattr(sound_fx, name) for name in layer_names}
    original_tone = sound_fx._tone
    voices: set[str] = set()
    arpeggio_roots: list[list[float]] = []
    arpeggio_audio: list[int] = []
    tone_calls = {"plain": 0, "climax": 0}
    current = {"phase": "plain"}

    def wrap(name):
        def wrapper(*args, **kwargs):
            voices.add(name)
            if name == "_arpeggio":
                arpeggio_roots.append(list(args[0]))
                audio = originals[name](*args, **kwargs)
                arpeggio_audio.extend(audio)
                return audio
            return originals[name](*args, **kwargs)

        return wrapper

    def tone_wrapper(frequencies, *args, **kwargs):
        tone_calls[current["phase"]] += 1
        return original_tone(frequencies, *args, **kwargs)

    for name in layer_names:
        monkeypatch.setattr(sound_fx, name, wrap(name))
    monkeypatch.setattr(sound_fx, "_tone", tone_wrapper)

    sound_fx._metal_section(
        "M1",
        roots,
        leads,
        beat,
        sample_rate,
        1.8,
        counter_notes=counter,
    )
    plain_voices = set(voices)
    plain_tones = tone_calls["plain"]
    voices.clear()

    current["phase"] = "climax"
    sound_fx._metal_section(
        "M8",
        roots,
        leads,
        beat,
        sample_rate,
        1.8,
        counter_notes=counter,
        twin_lead=True,
        climax=True,
    )
    climax_tones = tone_calls["climax"]

    assert {
        "_power_chord",
        "_detuned_lead",
        "_counter_melody",
        "_gallop_bass",
        "_chord_rhythm",
        "_metal_drums",
    } <= plain_voices
    assert "_slide_lead" not in plain_voices
    assert "_arpeggio" not in plain_voices
    assert "_slide_lead" in voices, "the climax must use the slide lead"
    assert "_arpeggio" in voices, "the climax must add the arpeggio"
    assert arpeggio_roots and arpeggio_roots[0] == roots[:: sound_fx.METAL_BEATS_PER_BAR]
    assert any(value != 0 for value in arpeggio_audio)
    assert climax_tones > plain_tones, "the climax must be denser than a plain movement"


def test_metal_drums_sixteenth_grid_and_four_bar_fill(monkeypatch) -> None:
    import math

    from src.render import sound_fx

    sample_rate = TRACK_TEST_RATE
    beat = 60.0 / sound_fx.METAL_TEMPOS["ritual"]
    bar_beats = sound_fx.METAL_BEATS_PER_BAR
    beats = bar_beats * 4

    starts: list[int] = []
    original_overlay = sound_fx._overlay

    def spy(dst, start, src):
        starts.append(start)
        return original_overlay(dst, start, src)

    monkeypatch.setattr(sound_fx, "_overlay", spy)
    filled = sound_fx._metal_drums(beats, beat, sample_rate, fill=True, seed=13)
    monkeypatch.setattr(sound_fx, "_overlay", original_overlay)
    again = sound_fx._metal_drums(beats, beat, sample_rate, fill=True, seed=13)
    plain = sound_fx._metal_drums(beats, beat, sample_rate, fill=False, seed=13)

    assert filled == again, "metal drums must be deterministic"
    assert any(value != 0 for value in filled)
    sixteenth = int(beat * 0.25 * sample_rate)
    assert sixteenth in set(starts), "metal kit must land on sixteenth-note subdivisions"
    assert len(set(starts)) >= beats * 4, "four bars need a full sixteenth grid"

    bar_len = int(bar_beats * beat * sample_rate)
    tail = filled[-bar_len:]
    plain_tail = plain[-bar_len:]

    def rms(segment: list[int]) -> float:
        return math.sqrt(sum(value * value for value in segment) / len(segment))

    assert len(filled) == len(plain)
    assert rms(tail) > rms(plain_tail), "the fill must add energy over the final bar"


def test_metal_tracks_byte_deterministic_across_cache_clears() -> None:
    from src.render import sound_fx

    for track in sound_fx.TRACKS:
        key = (sound_fx.DEFAULT_SUITE, "metal", track, CACHE_CLEAR_RATE)
        warm = sound_fx.synth_track("metal", track, CACHE_CLEAR_RATE)
        sound_fx._TRACK_CACHE.pop(key, None)
        try:
            rebuilt = sound_fx.synth_track("metal", track, CACHE_CLEAR_RATE)
        finally:
            sound_fx._TRACK_CACHE[key] = warm
        expected = int(
            sound_fx.METAL_BARS
            * sound_fx.METAL_BEATS_PER_BAR
            * (60 / sound_fx.METAL_TEMPOS[track])
            * CACHE_CLEAR_RATE
        )
        assert len(rebuilt) == expected
        assert warm.tobytes() == rebuilt.tobytes()


def test_metal_track_bar_dynamics_vary() -> None:
    import math

    from src.render import sound_fx

    samples = sound_fx.synth_track("metal", "dungeon", TRACK_TEST_RATE)
    beat = 60.0 / sound_fx.METAL_TEMPOS["dungeon"]
    bar_len = int(sound_fx.METAL_BEATS_PER_BAR * beat * TRACK_TEST_RATE)
    levels = []
    for bar in range(sound_fx.METAL_BARS):
        segment = samples[bar * bar_len : (bar + 1) * bar_len]
        levels.append(math.sqrt(sum(value * value for value in segment) / len(segment)))
    assert max(levels) > min(levels) * 1.15, "per-bar RMS must vary with the dynamics curve"


def test_crash_is_deterministic_and_long() -> None:
    from src.render import sound_fx

    crash = sound_fx._crash(sound_fx.SAMPLE_RATE)
    assert crash == sound_fx._crash(sound_fx.SAMPLE_RATE)
    assert len(crash) >= int(0.3 * sound_fx.SAMPLE_RATE)
    assert any(abs(value) > 1000 for value in crash)


def test_crash_is_overlaid_at_section_boundaries(monkeypatch) -> None:
    from src.render import sound_fx

    rate = TRACK_TEST_RATE
    key = (sound_fx.DEFAULT_SUITE, "metal", "dungeon", rate)
    warm = sound_fx.synth_track("metal", "dungeon", rate)
    with_crash = list(warm)
    sound_fx._TRACK_CACHE.pop(key, None)
    silence = [0] * int(0.45 * rate)
    monkeypatch.setattr(sound_fx, "_crash", lambda *args, **kwargs: silence)
    try:
        without_crash = list(sound_fx.synth_track("metal", "dungeon", rate))
    finally:
        sound_fx._TRACK_CACHE[key] = warm

    offsets = sound_fx.metal_section_offsets(
        rate, sound_fx.METAL_TEMPOS["dungeon"]
    )
    for offset in offsets:
        window = 300
        assert with_crash[offset : offset + window] != without_crash[offset : offset + window]


def test_chiptune_tracks_are_unaffected_by_metal_constants() -> None:
    from src.render import sound_fx

    rate = TRACK_TEST_RATE
    for track in sound_fx.TRACKS:
        samples = sound_fx.synth_track("chiptune", track, rate)
        assert samples.tobytes() == sound_fx.synth_track("chiptune", track, rate).tobytes()
        expected = int(
            sound_fx.CHIPTUNE_BARS
            * sound_fx.CHIPTUNE_BEATS_PER_BAR
            * (60 / sound_fx.CHIPTUNE_TEMPOS[track])
            * rate
        )
        assert len(samples) == expected
        assert len(samples) != len(sound_fx.synth_track("metal", track, rate))


def test_polyphonic_style_voices_and_percussion_grid() -> None:
    from src.render import sound_fx

    assert sound_fx.PERCUSSION_SUBDIVISION == 16
    assert sound_fx.CHIPTUNE_BARS == 128
    assert sound_fx.CHIPTUNE_BEATS_PER_BAR == 4
    assert sound_fx.MOVEMENT_BARS == 16
    assert sound_fx.CHIPTUNE_SYNTH_RATE_CAP == 11025
    assert sound_fx.CHIPTUNE_BARS // len(sound_fx.MOVEMENTS) == sound_fx.MOVEMENT_BARS
    assert len(sound_fx.MOVEMENTS) == 8
    for style in ("chiptune", "metal"):
        voices = sound_fx.STYLE_VOICES[style]
        assert len(set(voices)) >= 4, f"{style} needs at least four independent voices"
        for layer in ("lead", "counter", "bass", "rhythm"):
            assert layer in voices, f"{style} is missing the {layer} layer"


def test_chiptune_tracks_are_128_bar_sections() -> None:
    import hashlib
    import itertools

    from src.render import sound_fx

    for track in sound_fx.TRACKS:
        samples = sound_fx.synth_track("chiptune", track, TRACK_TEST_RATE)
        expected = int(
            sound_fx.CHIPTUNE_BARS
            * sound_fx.CHIPTUNE_BEATS_PER_BAR
            * (60 / sound_fx.CHIPTUNE_TEMPOS[track])
            * TRACK_TEST_RATE
        )
        assert len(samples) == expected
        offsets = sound_fx.track_section_offsets(
            "chiptune", track, TRACK_TEST_RATE
        )
        assert len(offsets) == len(sound_fx.MOVEMENTS)
        assert offsets[0] == 0
        assert all(a < b for a, b in itertools.pairwise(offsets))
        movement_len = int(
            sound_fx.MOVEMENT_BARS
            * sound_fx.CHIPTUNE_BEATS_PER_BAR
            * (60 / sound_fx.CHIPTUNE_TEMPOS[track])
            * TRACK_TEST_RATE
        )
        assert all(b - a == movement_len for a, b in itertools.pairwise(offsets))
        bounds = offsets + [len(samples)]
        hashes = [
            hashlib.sha1(samples[bounds[i] : bounds[i + 1]].tobytes()).hexdigest()
            for i in range(len(sound_fx.MOVEMENTS))
        ]
        assert len(set(hashes)) == 8, f"{track} movements must differ"


def test_chiptune_suite_uses_shared_goldberg_movements(monkeypatch) -> None:
    from src.render import sound_fx

    records: list[tuple[object, dict, str, int]] = []

    def cheap_section(movement, data, beat, sample_rate, *, track, seed):
        records.append((movement, data, track, seed))
        return [0] * 16

    monkeypatch.setattr(sound_fx, "_chiptune_section", cheap_section)

    for track in sound_fx.TRACKS:
        records.clear()
        arrangement = sound_fx.goldberg_arrangement(track)
        sound_fx._chiptune_suite(track, TRACK_TEST_RATE)
        assert [row[0] for row in records] == list(sound_fx.MOVEMENTS), (
            f"{track} must render all eight movements once"
        )
        assert all(row[2] == track for row in records)
        for movement, data, _track, _seed in records:
            expected = arrangement[movement]
            assert data["bass"] == expected["bass"]
            assert data["leads"] == expected["leads"]
            assert data["counter"] == expected["counter"]
            assert data["twin"] is expected["twin"]

    title = sound_fx.goldberg_arrangement("title")
    for movement in ("M1", "M8"):
        assert list(title[movement]["bass"]) == list(sound_fx.GOLDBERG_ARIA_BASS) * 2

    dungeon = sound_fx.goldberg_arrangement("dungeon")
    assert len({tuple(dungeon[m]["bass"]) for m in sound_fx.MOVEMENTS}) == 8, (
        "dungeon movements must use distinct bass material"
    )
    for movement in sound_fx.MOVEMENTS:
        assert len(set(dungeon[movement]["leads"])) >= 8, (
            "dungeon needs scalar sixteenth-run pitch variety"
        )

    ritual = sound_fx.goldberg_arrangement("ritual")
    assert ritual["M8"]["twin"] is True
    assert ritual["M8"]["climax"] is True
    assert len({tuple(ritual[m]["bass"]) for m in sound_fx.MOVEMENTS}) == 8


def test_chiptune_rate_cap_resamples_to_requested_length(monkeypatch) -> None:
    from src.render import sound_fx

    seen_rates: list[int] = []

    def cheap_section(section, data, beat, sample_rate, *, track, seed):
        seen_rates.append(int(sample_rate))
        return []

    monkeypatch.setattr(sound_fx, "_chiptune_section", cheap_section)
    monkeypatch.setattr(sound_fx, "_fit", lambda samples, length: [])
    monkeypatch.setattr(
        sound_fx, "_apply_movement_dynamics", lambda buffer, *a, **k: buffer
    )
    targets = cheap_resample_spy(monkeypatch)
    key = (sound_fx.DEFAULT_SUITE, "chiptune", "title", sound_fx.SAMPLE_RATE)
    sound_fx._TRACK_CACHE.pop(key, None)
    try:
        assert sound_fx.CHIPTUNE_SYNTH_RATE_CAP < sound_fx.SAMPLE_RATE
        samples = sound_fx.synth_track("chiptune", "title", sound_fx.SAMPLE_RATE)
        expected = int(
            sound_fx.CHIPTUNE_BARS
            * sound_fx.CHIPTUNE_BEATS_PER_BAR
            * (60 / sound_fx.CHIPTUNE_TEMPOS["title"])
            * sound_fx.SAMPLE_RATE
        )
        assert len(samples) == expected
        assert targets == [expected], (
            "chiptune must resample the capped buffer to the requested length"
        )
        assert seen_rates == [sound_fx.CHIPTUNE_SYNTH_RATE_CAP] * len(
            sound_fx.MOVEMENTS
        ), "chiptune must synthesize at the capped rate, then resample"
    finally:
        sound_fx._TRACK_CACHE.pop(key, None)


def test_chiptune_sections_use_harpsichord_triangle_and_percussion(monkeypatch) -> None:
    from src.render import sound_fx

    sample_rate = TRACK_TEST_RATE
    beat = 60.0 / sound_fx.CHIPTUNE_TEMPOS["title"]
    voices: set[str] = set()
    tone_calls: list[dict] = []

    originals = {
        name: getattr(sound_fx, name)
        for name in ("_harpsichord", "_triangle_bass", "_percussion")
    }
    original_tone = sound_fx._tone

    def wrap(name):
        def wrapper(*args, **kwargs):
            voices.add(name)
            return originals[name](*args, **kwargs)

        return wrapper

    def tone_spy(freqs, duration, sample_rate_, **kwargs):
        tone_calls.append(kwargs)
        return original_tone(freqs, duration, sample_rate_, **kwargs)

    for name in originals:
        monkeypatch.setattr(sound_fx, name, wrap(name))
    monkeypatch.setattr(sound_fx, "_tone", tone_spy)

    for track in sound_fx.TRACKS:
        sound_fx._chiptune_section(
            "M1",
            sound_fx.goldberg_arrangement(track)["M1"],
            beat,
            sample_rate,
            track=track,
            seed=1,
        )

    assert {"_harpsichord", "_triangle_bass", "_percussion"} <= voices
    pulses = [c for c in tone_calls if c.get("waveform", "pulse") == "pulse"]
    assert pulses
    assert {c.get("duty", 0.5) for c in pulses} <= {0.125, 0.25}
    assert all(c.get("decay", 0.0) > 0 for c in pulses)
    triangles = [c for c in tone_calls if c.get("waveform") == "triangle"]
    assert triangles
    assert not any(
        c.get("waveform", "pulse") == "pulse" and c.get("duty", 0.5) == 0.5
        for c in tone_calls
    )


def test_chiptune_removes_16bar_helpers_and_keeps_cache_semantics() -> None:
    from src.render import sound_fx

    assert not hasattr(sound_fx, "_chiptune_arrangement")
    assert not hasattr(sound_fx, "_chiptune_16bar")
    assert not hasattr(sound_fx, "_chiptune_32bar")
    assert hasattr(sound_fx, "_chiptune_suite")

    key = (sound_fx.DEFAULT_SUITE, "chiptune", "dungeon", TRACK_TEST_RATE)
    first = sound_fx.synth_track("chiptune", "dungeon", TRACK_TEST_RATE)
    assert key in sound_fx._TRACK_CACHE
    second = sound_fx.synth_track("chiptune", "dungeon", TRACK_TEST_RATE)
    assert first is second


def test_percussion_helper_is_sixteenth_grid_and_deterministic(monkeypatch) -> None:
    from src.render import sound_fx

    sample_rate = TRACK_TEST_RATE
    beat = 60.0 / sound_fx.CHIPTUNE_TEMPOS["dungeon"]
    starts: list[int] = []
    original_overlay = sound_fx._overlay

    def spy(dst, start, src):
        starts.append(start)
        return original_overlay(dst, start, src)

    monkeypatch.setattr(sound_fx, "_overlay", spy)
    first = sound_fx._percussion(4, beat, sample_rate, subdivision=16, seed=11)
    monkeypatch.setattr(sound_fx, "_overlay", original_overlay)
    second = sound_fx._percussion(4, beat, sample_rate, subdivision=16, seed=11)

    assert first == second
    assert any(value != 0 for value in first)
    sixteenth = int(beat * 0.25 * sample_rate)
    assert sixteenth in set(starts), "percussion must land on sixteenth-note subdivisions"
    assert len(set(starts)) >= 16, "a four-beat bar needs sixteen grid events"


def test_arpeggio_helper_spans_two_octaves(monkeypatch) -> None:
    import math

    from src.render import sound_fx

    freqs: list[float] = []
    original_tone = sound_fx._tone

    def spy(frequencies, *args, **kwargs):
        freqs.extend(frequencies)
        return original_tone(frequencies, *args, **kwargs)

    beat = 60.0 / sound_fx.CHIPTUNE_TEMPOS["ritual"]
    monkeypatch.setattr(sound_fx, "_tone", spy)
    first = sound_fx._arpeggio([45, 48], beat, DETAIL_RATE)
    monkeypatch.setattr(sound_fx, "_tone", original_tone)
    second = sound_fx._arpeggio([45, 48], beat, DETAIL_RATE)

    assert first == second
    assert first
    midis = {round(69 + 12 * math.log2(freq / 440.0)) for freq in freqs}
    assert len(midis) >= 8, "the climax arpeggio must span at least two octaves"


def test_movement_counters_independent_and_distinct() -> None:
    from src.render import sound_fx

    for track in sound_fx.TRACKS:
        arrangement = sound_fx.goldberg_arrangement(track)
        counters = [tuple(arrangement[m]["counter"]) for m in sound_fx.MOVEMENTS]
        assert len(set(counters)) == 8, f"{track} counters must be pairwise distinct"
        for movement in sound_fx.MOVEMENTS:
            data = arrangement[movement]
            assert list(data["counter"]) != list(data["leads"]), (
                f"{track} {movement} counter must be independent of the lead"
            )


def test_baroque_ornament_lead_variants(monkeypatch) -> None:
    from src.render import sound_fx

    counts = {"tone": 0, "sweep": 0}
    sweep_durations: list[float] = []
    original_tone = sound_fx._tone
    original_sweep = sound_fx._sweep

    def tone_spy(*args, **kwargs):
        counts["tone"] += 1
        return original_tone(*args, **kwargs)

    def sweep_spy(f_start, f_end, duration, *args, **kwargs):
        counts["sweep"] += 1
        sweep_durations.append(duration)
        return original_sweep(f_start, f_end, duration, *args, **kwargs)

    monkeypatch.setattr(sound_fx, "_tone", tone_spy)
    monkeypatch.setattr(sound_fx, "_sweep", sweep_spy)

    midis = [69, 71, 72]
    events: dict[str, int] = {}
    for ornament in ("none", "mordent", "turn", "grace"):
        counts["tone"] = counts["sweep"] = 0
        first = sound_fx._baroque_ornament_lead(
            midis, 0.1, DETAIL_RATE, ornament=ornament
        )
        events[ornament] = counts["tone"] + counts["sweep"]
        second = sound_fx._baroque_ornament_lead(
            midis, 0.1, DETAIL_RATE, ornament=ornament
        )
        assert first == second, f"{ornament} ornaments must be deterministic"
        assert first, f"{ornament} must render audio"

    assert events["none"] == len(midis)
    assert events["mordent"] > events["none"]
    assert events["turn"] > events["mordent"]
    assert events["grace"] > events["none"]
    assert sweep_durations and all(d <= 0.05 for d in sweep_durations), (
        "grace slides must stay short even at low sample rates"
    )


def test_baroque_ornament_lead_notes_fit_duration() -> None:
    from src.render import sound_fx

    midis = [60, 62, 64, 65, 67]
    for ornament in ("none", "grace", "mordent", "turn"):
        for duration in (0.1, 0.25, 0.04):
            audio = sound_fx._baroque_ornament_lead(
                midis, duration, DETAIL_RATE, ornament=ornament
            )
            assert len(audio) == len(midis) * int(duration * DETAIL_RATE), (
                f"{ornament} ornament must budget notes inside their duration"
            )


def test_movement_sections_fit_slot_length() -> None:
    from src.render import sound_fx

    rate = TRACK_TEST_RATE
    for track in sound_fx.TRACKS:
        beat = 60.0 / sound_fx.CHIPTUNE_TEMPOS[track]
        slot = int(
            sound_fx.MOVEMENT_BARS * sound_fx.CHIPTUNE_BEATS_PER_BAR * beat * rate
        )
        arrangement = sound_fx.goldberg_arrangement(track)
        for movement in sound_fx.MOVEMENTS:
            audio = sound_fx._chiptune_section(
                movement, arrangement[movement], beat, rate, track=track, seed=1
            )
            assert len(audio) == slot, (
                f"chiptune {track} {movement} section must fit its slot"
            )

        metal_beat = 60.0 / sound_fx.METAL_TEMPOS[track]
        metal_slot = int(
            sound_fx.MOVEMENT_BARS * sound_fx.METAL_BEATS_PER_BAR * metal_beat * rate
        )
        for index, movement in enumerate(sound_fx.MOVEMENTS):
            data = arrangement[movement]
            audio = sound_fx._metal_section(
                movement,
                data["roots"],
                data["leads"],
                metal_beat,
                rate,
                1.8,
                counter_notes=data["counter"],
                bass_notes=data["bass"] if track == "title" else None,
                twin_lead=bool(data["twin"]),
                climax=bool(data["climax"]),
                fill=bool(data["fill"]),
                clean_arpeggio=(track == "title" or bool(data["arpeggio"])),
                palm_mute=(track == "dungeon"),
                seed=900 + index * 37,
                texture=str(data["texture"]),
                full_band_from_bar=int(data["full_band_from_bar"]),
            )
            assert len(audio) == metal_slot, (
                f"metal {track} {movement} section must fit its slot"
            )


def test_ornamented_movements_emit_extra_events(monkeypatch) -> None:
    from src.render import sound_fx

    counts = {"plain": 0, "ornate": 0}
    phase = {"name": "plain"}
    original_tone = sound_fx._tone
    original_sweep = sound_fx._sweep

    def tone_spy(freqs, duration, sample_rate, **kwargs):
        if kwargs.get("waveform", "pulse") == "pulse":
            counts[phase["name"]] += 1
        return original_tone(freqs, duration, sample_rate, **kwargs)

    def sweep_spy(f_start, f_end, duration, sample_rate, waveform="pulse", **kwargs):
        if waveform == "pulse":
            counts[phase["name"]] += 1
        return original_sweep(
            f_start, f_end, duration, sample_rate, waveform=waveform, **kwargs
        )

    monkeypatch.setattr(sound_fx, "_tone", tone_spy)
    monkeypatch.setattr(sound_fx, "_sweep", sweep_spy)

    title = sound_fx.goldberg_arrangement("title")
    beat = 60.0 / sound_fx.CHIPTUNE_TEMPOS["title"]
    counts["plain"] = 0
    phase["name"] = "plain"
    sound_fx._chiptune_section(
        "M1", title["M1"], beat, TRACK_TEST_RATE, track="title", seed=1
    )
    plain_chip = counts["plain"]
    phase["name"] = "ornate"
    counts["ornate"] = 0
    ornate_chip = sound_fx._chiptune_section(
        "M5", title["M5"], beat, TRACK_TEST_RATE, track="title", seed=1
    )
    ornate_chip_events = counts["ornate"]
    counts["ornate"] = 0
    again = sound_fx._chiptune_section(
        "M5", title["M5"], beat, TRACK_TEST_RATE, track="title", seed=1
    )
    assert ornate_chip_events > plain_chip, "ornate chiptune movements add grace events"
    assert counts["ornate"] == ornate_chip_events, (
        "ornamented chiptune sections must be deterministic"
    )
    assert ornate_chip == again, "ornamented sections must be deterministic"

    counts["ornate"] = 0
    counts["plain"] = 0
    phase["name"] = "plain"
    sound_fx._metal_section(
        "M1",
        title["M1"]["roots"],
        title["M1"]["leads"],
        beat,
        TRACK_TEST_RATE,
        1.8,
        counter_notes=title["M1"]["counter"],
        texture="eighths",
    )
    plain_metal = counts["plain"]
    counts["ornate"] = 0
    phase["name"] = "ornate"
    sound_fx._metal_section(
        "M5",
        title["M5"]["roots"],
        title["M5"]["leads"],
        beat,
        TRACK_TEST_RATE,
        1.8,
        counter_notes=title["M5"]["counter"],
        texture="ornate",
    )
    assert counts["ornate"] > plain_metal, "ornate metal movements add grace events"


def test_title_aria_sparse_intro_has_fewer_parts_than_full_band(monkeypatch) -> None:
    from src.render import sound_fx

    title = sound_fx.goldberg_arrangement("title")
    assert title["M1"]["full_band_from_bar"] == 8
    for movement in ("M2", "M3", "M4", "M5", "M6", "M7", "M8"):
        assert title[movement]["full_band_from_bar"] == 0

    original_stack = sound_fx._stack_parts
    part_counts: list[int] = []

    def stack_spy(parts):
        part_counts.append(len(parts))
        return original_stack(parts)

    monkeypatch.setattr(sound_fx, "_stack_parts", stack_spy)

    chip_beat = 60.0 / sound_fx.CHIPTUNE_TEMPOS["title"]
    part_counts.clear()
    sound_fx._chiptune_section(
        "M1", title["M1"], chip_beat, TRACK_TEST_RATE, track="title", seed=1
    )
    assert len(part_counts) == 2, "the sparse intro must split the movement in two"
    chip_intro, chip_full = part_counts
    assert chip_intro == 2, "bars 1-8 are lead plus quiet bass only"
    assert chip_full > chip_intro, "bars 9-16 add the counter/percussion stack"

    metal_beat = 60.0 / sound_fx.METAL_TEMPOS["title"]
    part_counts.clear()
    sound_fx._metal_section(
        "M1",
        title["M1"]["roots"],
        title["M1"]["leads"],
        metal_beat,
        TRACK_TEST_RATE,
        1.8,
        counter_notes=title["M1"]["counter"],
        bass_notes=title["M1"]["bass"],
        clean_arpeggio=True,
        full_band_from_bar=title["M1"]["full_band_from_bar"],
    )
    assert len(part_counts) == 2
    metal_intro, metal_full = part_counts
    assert metal_intro == 2, "bars 1-8 are lead plus quiet bass only"
    assert metal_full > metal_intro, "bars 9-16 restore the full band"

    part_counts.clear()
    sound_fx._chiptune_section(
        "M5", title["M5"], chip_beat, TRACK_TEST_RATE, track="title", seed=1
    )
    assert part_counts == [4], "non-Aria movements render the full stack in one pass"
    part_counts.clear()
    sound_fx._metal_section(
        "M5",
        title["M5"]["roots"],
        title["M5"]["leads"],
        metal_beat,
        TRACK_TEST_RATE,
        1.8,
        counter_notes=title["M5"]["counter"],
        bass_notes=title["M5"]["bass"],
        clean_arpeggio=True,
        full_band_from_bar=title["M5"]["full_band_from_bar"],
    )
    assert part_counts == [7], "non-Aria movements render one full-band pass"


def test_every_movement_carries_baroque_ornament(monkeypatch) -> None:
    from src.render import sound_fx

    ornaments = {"grace", "mordent", "turn"}
    for track in sound_fx.TRACKS:
        arrangement = sound_fx.goldberg_arrangement(track)
        for movement in sound_fx.MOVEMENTS:
            texture = arrangement[movement]["texture"]
            assert sound_fx._movement_ornament(texture) in ornaments, (
                f"{track} {movement} ({texture}) has no baroque ornament"
            )

    def stub(*_args, **_kwargs):
        return [0] * 8

    for name in (
        "_triangle_bass",
        "_harpsichord",
        "_percussion",
        "_power_chord",
        "_slide_lead",
        "_detuned_lead",
        "_counter_melody",
        "_electric_bass",
        "_gallop_bass",
        "_chord_rhythm",
        "_metal_drums",
        "_arpeggio",
    ):
        monkeypatch.setattr(sound_fx, name, stub)

    hits: list[str] = []

    def mark(name):
        def recorder(*_args, **_kwargs):
            hits.append(name)
            return [0] * 8

        return recorder

    monkeypatch.setattr(sound_fx, "_baroque_ornament_lead", mark("per-note"))
    monkeypatch.setattr(sound_fx, "_ornament_flourish", mark("flourish"))

    for track in sound_fx.TRACKS:
        arrangement = sound_fx.goldberg_arrangement(track)
        chip_beat = 60.0 / sound_fx.CHIPTUNE_TEMPOS[track]
        metal_beat = 60.0 / sound_fx.METAL_TEMPOS[track]
        for movement in sound_fx.MOVEMENTS:
            data = arrangement[movement]
            hits.clear()
            sound_fx._chiptune_section(
                movement, data, chip_beat, TRACK_TEST_RATE, track=track, seed=1
            )
            assert hits, f"{track} {movement} chiptune emits no ornament"

            hits.clear()
            sound_fx._metal_section(
                movement,
                data["roots"],
                data["leads"],
                metal_beat,
                TRACK_TEST_RATE,
                1.8,
                counter_notes=data["counter"],
                bass_notes=data["bass"] if track == "title" else None,
                twin_lead=bool(data["twin"]),
                climax=bool(data["climax"]),
                fill=bool(data["fill"]),
                clean_arpeggio=(track == "title" or bool(data["arpeggio"])),
                texture=str(data["texture"]),
                full_band_from_bar=int(data["full_band_from_bar"]),
            )
            assert hits, f"{track} {movement} metal emits no ornament"


def test_counter_voice_contributes_both_styles(monkeypatch) -> None:
    from src.render import sound_fx

    chip_counter: list[list[float]] = []
    original_harpsichord = sound_fx._harpsichord

    def chip_spy(midis, duration, sample_rate, **kwargs):
        if kwargs.get("volume") == 0.12:
            chip_counter.append(list(midis))
        return original_harpsichord(midis, duration, sample_rate, **kwargs)

    monkeypatch.setattr(sound_fx, "_harpsichord", chip_spy)
    sound_fx._chiptune_suite("title", TRACK_TEST_RATE)
    assert len(chip_counter) == 8, "one counter voice per chiptune movement"

    metal_counter: list[list[float]] = []
    original_counter = sound_fx._counter_melody

    def metal_spy(midis, duration, sample_rate, **kwargs):
        metal_counter.append([float(midi) for midi in midis])
        return original_counter(midis, duration, sample_rate, **kwargs)

    monkeypatch.setattr(sound_fx, "_counter_melody", metal_spy)
    arrangement = sound_fx.goldberg_arrangement("title")
    sound_fx._metal_suite("title", arrangement, 1.8, TRACK_TEST_RATE)
    assert len(metal_counter) == 8, "one counter voice per metal movement"
    for movement, line in zip(sound_fx.MOVEMENTS, metal_counter):
        assert line != list(arrangement[movement]["leads"]), (
            f"metal counter for {movement} must be independent of the lead"
        )


def test_movement_dynamics_distinct_rms() -> None:
    import math

    from src.render import sound_fx

    rate = TRACK_TEST_RATE
    bars = sound_fx.MOVEMENT_BARS * len(sound_fx.MOVEMENTS)
    for tempos in (sound_fx.CHIPTUNE_TEMPOS, sound_fx.METAL_TEMPOS):
        for track in sound_fx.TRACKS:
            beat = 60.0 / tempos[track]
            bar_len = int(sound_fx.CHIPTUNE_BEATS_PER_BAR * beat * rate)
            signal = [9000] * (bar_len * bars)
            out = sound_fx._apply_movement_dynamics(
                signal, bars, beat, rate, gains=sound_fx._MOVEMENT_GAINS[track]
            )
            span = bar_len * sound_fx.MOVEMENT_BARS
            levels = []
            for index in range(len(sound_fx.MOVEMENTS)):
                segment = out[index * span : (index + 1) * span]
                levels.append(
                    math.sqrt(sum(value * value for value in segment) / len(segment))
                )
            assert max(levels) > min(levels) * 1.15, (
                f"{track} movement dynamics need a quiet-to-loud arc"
            )
            assert len(set(levels)) == 8, "every movement gain must be distinct"


def test_apply_bar_dynamics_follows_gain_curve() -> None:
    import math

    from src.render import sound_fx

    sample_rate = TRACK_TEST_RATE
    beat = 60.0 / sound_fx.CHIPTUNE_TEMPOS["title"]
    bars = 4
    bar_len = int(beat * sound_fx.CHIPTUNE_BEATS_PER_BAR * sample_rate)
    signal = [8000] * (bar_len * bars)
    gains = [0.25, 0.5, 0.75, 1.0]
    out = sound_fx._apply_bar_dynamics(
        signal, bars, beat, sample_rate, gains=gains
    )
    for bar, gain in enumerate(gains):
        segment = out[bar * bar_len : (bar + 1) * bar_len]
        rms = math.sqrt(sum(value * value for value in segment) / len(segment))
        assert abs(rms - 8000 * gain) <= 8000 * 0.01


def test_sound_sfx_are_int16_deterministic() -> None:
    import array

    from src.render import sound_fx

    for name in sorted(sound_fx.SFX_NAMES):
        samples = sound_fx.synth_sfx(name)
        again = sound_fx.synth_sfx(name)
        assert isinstance(samples, array.array)
        assert samples.typecode == "h"
        assert len(samples) > 0
        assert samples.tobytes() == again.tobytes()

    sound_fx._SFX_CACHE.clear()
    first = sound_fx.synth_sfx("ritual_win", 8000)
    sound_fx._SFX_CACHE.clear()
    second = sound_fx.synth_sfx("ritual_win", 8000)
    assert first.tobytes() == second.tobytes()


def test_sound_manager_disabled_when_mixer_init_fails(monkeypatch) -> None:
    from src.render import sound_fx

    pygame.mixer.quit()

    def boom(*args, **kwargs):
        raise pygame.error("no audio device")

    monkeypatch.setattr(pygame.mixer, "init", boom)
    manager = sound_fx.SoundFX()
    manager.init()
    assert manager.enabled is False
    manager.play_track("title")
    assert manager.current_track == "title"
    manager.play_sfx("spell_cast")
    manager.stop_track()
    assert manager.current_track is None
    pygame.mixer.quit()


def test_sound_manager_dummy_mixer_and_track_cache(monkeypatch) -> None:
    from src.render import sound_fx

    pygame.mixer.quit()
    manager = sound_fx.SoundFX(style="chiptune")
    manager.init()
    assert manager.enabled is True
    assert pygame.mixer.get_init() == (sound_fx.SAMPLE_RATE, -16, 1)

    builds = {"count": 0}

    def spy(suite, style, track, sample_rate):
        import array

        builds["count"] += 1
        return array.array("h", [1, 2, 3, 4])

    monkeypatch.setattr(sound_fx, "_build_track", spy)
    warm_keys = [
        (sound_fx.DEFAULT_SUITE, "chiptune", "title", TRACK_TEST_RATE),
        (sound_fx.DEFAULT_SUITE, "chiptune", "dungeon", TRACK_TEST_RATE),
    ]
    warm = {key: sound_fx._TRACK_CACHE.pop(key, None) for key in warm_keys}
    try:
        manager.play_track("title")
        manager.play_track("dungeon")
        assert builds["count"] == 2
    finally:
        for key, value in warm.items():
            if value is not None:
                sound_fx._TRACK_CACHE[key] = value
            else:
                sound_fx._TRACK_CACHE.pop(key, None)

    key = (sound_fx.DEFAULT_SUITE, "metal", "ritual", CACHE_CLEAR_RATE)
    saved = sound_fx._TRACK_CACHE.pop(key, None)
    try:
        first = sound_fx.synth_track("metal", "ritual", CACHE_CLEAR_RATE)
        second = sound_fx.synth_track("metal", "ritual", CACHE_CLEAR_RATE)
        assert first.tobytes() == second.tobytes()
        assert builds["count"] == 3
    finally:
        if saved is not None:
            sound_fx._TRACK_CACHE[key] = saved
        else:
            sound_fx._TRACK_CACHE.pop(key, None)
    pygame.mixer.quit()


def test_sound_manager_controls_record_state() -> None:
    from src.render import sound_fx

    pygame.mixer.quit()
    manager = sound_fx.SoundFX(muted=True)
    manager.init()
    manager.play_track("title")
    assert manager.current_track == "title"
    manager.play_track("dungeon")
    assert manager.current_track == "dungeon"

    first_style = manager.style
    other_style = manager.cycle_style()
    assert other_style != first_style
    assert manager.style == other_style

    manager.play_track("ritual")
    assert manager.current_track == "ritual"
    manager.stop_track()
    assert manager.current_track is None
    assert manager.toggle_mute() is False
    assert manager.muted is False
    assert manager.toggle_mute() is True
    assert manager.muted is True
    pygame.mixer.quit()


def test_sound_no_file_reads(monkeypatch) -> None:
    import builtins

    from src.render import sound_fx

    sound_fx._SFX_CACHE.clear()

    def forbidden(*args, **kwargs):
        raise AssertionError("synthesis must not read files")

    monkeypatch.setattr(builtins, "open", forbidden)
    assert len(sound_fx.synth_sfx("hit_enemy", DETAIL_RATE)) > 0
    key = (sound_fx.DEFAULT_SUITE, "metal", "title", TRACK_TEST_RATE)
    saved = sound_fx._TRACK_CACHE.pop(key, None)
    try:
        assert len(sound_fx.synth_track("metal", "title", TRACK_TEST_RATE)) > 0
    finally:
        if saved is not None:
            sound_fx._TRACK_CACHE[key] = saved


def test_sound_manager_sound_construction_error_is_safe(monkeypatch) -> None:
    from src.render import sound_fx

    pygame.mixer.quit()
    manager = sound_fx.SoundFX()
    manager.init()
    assert manager.enabled is True

    def boom(*args, **kwargs):
        raise pygame.error("sound device lost")

    monkeypatch.setattr(pygame.mixer, "Sound", boom)
    broken = sound_fx.SoundFX()
    broken.init()
    assert broken.enabled is False
    broken.play_track("title")
    assert broken.current_track == "title"
    broken.play_sfx("spell_cast")
    broken.stop_track()
    assert broken.current_track is None
    pygame.mixer.quit()


class _NoKeys:
    def __getitem__(self, key):
        return False


class _FontSpy:
    def __init__(self, font):
        self._font = font
        self.by_id: dict[int, str] = {}
        self._keep: list[pygame.Surface] = []

    def render(self, text, antialias=True, color=(0, 0, 0), background=None):
        surface = self._font.render(text, antialias, color, background)
        self._keep.append(surface)
        self.by_id[id(surface)] = text
        return surface


class _RecordingSurface(pygame.Surface):
    def __init__(self) -> None:
        super().__init__((640, 360))
        self.records: list[tuple[int, pygame.Rect]] = []

    def blit(self, source, dest, area=None, special_flags=0):
        rect = dest if isinstance(dest, pygame.Rect) else pygame.Rect(dest, (0, 0))
        if isinstance(source, pygame.Surface):
            self.records.append((id(source), rect.copy()))
        return super().blit(source, dest, area, special_flags)


def _record_sfx(monkeypatch, app) -> list[str]:
    played: list[str] = []
    monkeypatch.setattr(app.sound, "play_sfx", played.append)
    return played


def _explore_step(app, monkeypatch, events) -> None:
    import src.render.game_app as game_app_module

    monkeypatch.setattr(game_app_module, "step_room_simulation", lambda **kwargs: events)
    monkeypatch.setattr(pygame.key, "get_pressed", lambda: _NoKeys())
    app.step(1.0 / 60.0)


def test_game_app_sound_track_syncs_with_mode() -> None:
    app = GameApp(master_seed=1987, headless=True, start_on_title=True)
    assert app.sound.current_track == "title"

    app.mode = "EXPLORE"
    app.step(1.0 / 60.0)
    assert app.sound.current_track == "dungeon"

    app.mode = "RITUAL"
    app.ritual = None
    app.step(1.0 / 60.0)
    assert app.sound.current_track == "ritual"
    pygame.quit()


def test_game_app_headless_sound_muted_by_default() -> None:
    app = GameApp(master_seed=1987, headless=True, start_on_title=True)
    assert app.sound.muted is True
    pygame.quit()


def test_game_app_title_and_explore_controls() -> None:
    app = GameApp(master_seed=1987, headless=True, start_on_title=True)
    assert app.sound.muted is True

    start_style = app.sound.style
    app.handle_event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_t, unicode="t"))
    assert app.sound.style != start_style
    assert app.sound.current_track == "title"
    app.handle_event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_t, unicode="t"))
    assert app.sound.style == start_style

    app.sound.stop_track()
    app.handle_event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_s, unicode="s"))
    assert app.sound.muted is False
    app.handle_event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_s, unicode="s"))
    assert app.sound.muted is True

    app.handle_event(
        pygame.event.Event(pygame.KEYDOWN, key=pygame.K_RETURN, unicode="\r")
    )
    app._sync_audio_track()
    assert app.sound.current_track == "dungeon"

    style_before = app.sound.style
    app.handle_event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_t, unicode="t"))
    assert app.sound.style != style_before
    assert app.sound.current_track == "dungeon"

    muted_before = app.sound.muted
    app.sound.stop_track()
    app.handle_event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_s, unicode="s"))
    assert app.sound.muted is not muted_before
    pygame.quit()


def test_game_app_title_shows_distinct_style_and_sound_rows() -> None:
    app = GameApp(master_seed=1987, headless=True, start_on_title=True)
    font = _FontSpy(app.font_sm)
    app.font_sm = font
    screen = _RecordingSurface()
    app.screen = screen
    app._render_title_screen()

    footer = app.menu.title_footer_rect
    assert footer is not None, "draw_title must expose the footer rect"
    tokens = ("MUSIC SUITE", "MUSIC STYLE", "SOUND", "SEED", "[UP/DOWN]")
    found: dict[str, pygame.Rect] = {}
    for source_id, rect in screen.records:
        if not footer.contains(rect):
            continue
        text = font.by_id.get(source_id)
        if not text:
            continue
        for token in tokens:
            if token in text:
                found.setdefault(token, rect)

    for token in tokens:
        assert token in found, f"title footer must show {token!r}"
    for token, rect in found.items():
        assert footer.contains(rect), f"{token!r} must stay inside the footer strip"
        for button in app.menu.title_button_rects.values():
            assert not rect.colliderect(button), f"{token!r} must not overlap a button"
    pygame.quit()


def test_game_app_about_renders_credits_and_returns_home() -> None:
    class AboutRecordingSurface(_RecordingSurface):
        def blit(self, source, dest, area=None, special_flags=0):
            if isinstance(source, pygame.Surface):
                rect = dest if isinstance(dest, pygame.Rect) else pygame.Rect(dest, source.get_size())
                self.records.append((id(source), rect.copy()))
            return pygame.Surface.blit(self, source, dest, area, special_flags)

    app = GameApp(master_seed=1987, headless=True, start_on_title=True)
    try:
        spies = {
            "font_lg": _FontSpy(app.menu.font_lg),
            "font_md": _FontSpy(app.menu.font_md),
            "font_sm": _FontSpy(app.menu.font_sm),
        }
        for name, spy in spies.items():
            setattr(app.menu, name, spy)
        screen = AboutRecordingSurface()
        app.screen = screen

        app._activate_title_action("about")
        assert app.mode == "ABOUT"
        app.render()

        rendered: dict[str, pygame.Rect] = {}
        for source_id, rect in screen.records:
            for spy in spies.values():
                text = spy.by_id.get(source_id)
                if text:
                    rendered[text] = rect
                    break

        tokens = (
            "RANARAMA REMAKE",
            "v1.0.0",
            "GRAFTGOLD",
            "HEWSON",
            "BWV 988",
            "BWV 565",
            "BWV 582",
            "MOUNTAIN KING",
            "PYGAME-CE",
            "PROCEDURAL",
            "DETERMINISTIC",
            "MICHALIS SOFOPOULOS",
            "2026",
        )
        for token in tokens:
            assert any(token in text for text in rendered), f"about must render {token!r}"
        for text, rect in rendered.items():
            assert 0 <= rect.left and rect.right <= 640, f"{text!r} must stay on-screen"
            assert 0 <= rect.top and rect.bottom <= 360, f"{text!r} must stay on-screen"

        app.handle_event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_ESCAPE))
        assert app.mode == "TITLE"
    finally:
        pygame.quit()


def test_game_app_fire_plays_spell_cast(monkeypatch) -> None:
    from src.systems.combat_sim import SimEvents

    app = GameApp(master_seed=1987, headless=True)
    app.mode = "EXPLORE"
    played = _record_sfx(monkeypatch, app)
    _explore_step(app, monkeypatch, SimEvents(fired=True))
    assert "spell_cast" in played
    pygame.quit()


def test_game_app_effect_cast_plays_spell_cast(monkeypatch) -> None:
    app = GameApp(master_seed=1987, headless=True)
    played = _record_sfx(monkeypatch, app)
    app.handle_event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_x, unicode="x"))
    assert played == ["spell_cast"]
    pygame.quit()


def test_game_app_pickups_play_pickup_item(monkeypatch) -> None:
    from src.systems.combat_sim import SimEvents

    app = GameApp(master_seed=1987, headless=True)
    app.mode = "EXPLORE"
    played = _record_sfx(monkeypatch, app)
    _explore_step(app, monkeypatch, SimEvents(energy_gained=5.0, runes_collected=["RED"]))
    assert played.count("pickup_item") == 2
    pygame.quit()


def test_game_app_glyph_activation_plays_glyph_activate(monkeypatch) -> None:
    app = GameApp(master_seed=1987, headless=True)
    room = app.current_level.rooms[app.player.room_coord]
    assert room.glyphs, "spawn room should hold glyphs"
    glyph = room.glyphs[0]
    app.player.x = glyph.x
    app.player.y = glyph.y
    played = _record_sfx(monkeypatch, app)
    app.handle_event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_e, unicode="e"))
    assert "glyph_activate" in played
    pygame.quit()


def test_game_app_nonlethal_hit_plays_hit_enemy(monkeypatch) -> None:
    from src.core.dungeon_gen import Minion
    from src.systems.combat_sim import SimEvents

    app = GameApp(master_seed=1987, headless=True)
    app.mode = "EXPLORE"
    room = app.current_level.rooms[app.player.room_coord]
    room.minions.clear()
    minion = Minion(
        minion_id=9001,
        archetype="blob",
        x=100.0,
        y=100.0,
        vx=0.0,
        vy=0.0,
        hp=50.0,
        damage=0.0,
        speed=0.0,
    )
    room.minions.append(minion)
    app._refresh_hit_flash(room)
    minion.hp -= 10.0

    played = _record_sfx(monkeypatch, app)
    _explore_step(app, monkeypatch, SimEvents())
    assert "hit_enemy" in played
    assert "enemy_defeat" not in played
    pygame.quit()


def test_game_app_minion_kill_plays_enemy_defeat_not_hit(monkeypatch) -> None:
    from src.systems.combat_sim import SimEvents

    app = GameApp(master_seed=1987, headless=True)
    app.mode = "EXPLORE"
    room = app.current_level.rooms[app.player.room_coord]
    room.minions.clear()
    app._refresh_hit_flash(room)

    played = _record_sfx(monkeypatch, app)
    _explore_step(app, monkeypatch, SimEvents(minions_killed=1))
    assert "enemy_defeat" in played
    assert "hit_enemy" not in played
    pygame.quit()


def test_game_app_nest_destruction_plays_enemy_defeat(monkeypatch) -> None:
    from src.systems.combat_sim import SimEvents

    app = GameApp(master_seed=1987, headless=True)
    app.mode = "EXPLORE"
    room = app.current_level.rooms[app.player.room_coord]
    room.generators.clear()
    app._refresh_hit_flash(room)

    played = _record_sfx(monkeypatch, app)
    _explore_step(app, monkeypatch, SimEvents(nests_destroyed=1))
    assert "enemy_defeat" in played
    pygame.quit()


def test_game_app_player_damage_plays_player_hurt(tmp_path, monkeypatch) -> None:
    from src.systems.combat_sim import SimEvents

    app = GameApp(
        master_seed=1987,
        headless=True,
        save_path=tmp_path / "save.json",
        scores_path=tmp_path / "scores.json",
    )
    app.mode = "EXPLORE"
    played = _record_sfx(monkeypatch, app)
    _explore_step(app, monkeypatch, SimEvents(damage_taken=7.0))
    assert "player_hurt" in played
    pygame.quit()


def _ritual_app(adjacent_only: bool, seed: int = 5, scores_path=None):
    import random

    from src.core.dungeon_gen import Warlock
    from src.systems.ritual_combat import RitualSession

    kwargs = {}
    if scores_path is not None:
        kwargs["scores_path"] = scores_path
    app = GameApp(master_seed=1987, headless=True, **kwargs)
    warlock = Warlock(
        warlock_id=1,
        name="Warlock Tier 2",
        tier=2,
        x=200.0,
        y=160.0,
        scramble_swaps=4,
        ritual_duration=16.0,
    )
    session = RitualSession.start(warlock, random.Random(seed), adjacent_only=adjacent_only)
    app.ritual = session
    app.mode = "RITUAL"
    return app, session


def test_game_app_ritual_selection_plays_lock_then_swap(monkeypatch) -> None:
    app, session = _ritual_app(adjacent_only=False)
    session.slots = list("ABCDEFGH")
    session.selected_index = None
    session.cursor_index = 0
    played = _record_sfx(monkeypatch, app)

    app.handle_event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_e, unicode="e"))
    assert played == ["ritual_lock"]

    session.cursor_index = 1
    app.handle_event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_e, unicode="e"))
    assert played[-1] == "ritual_swap"
    pygame.quit()


def test_game_app_ritual_win_plays_ritual_win(monkeypatch) -> None:
    app, _session = _ritual_app(adjacent_only=True)
    played = _record_sfx(monkeypatch, app)
    app._resolve_ritual_win()
    assert "ritual_win" in played
    pygame.quit()


def test_game_app_ritual_loss_plays_ritual_lose(tmp_path, monkeypatch) -> None:
    app, session = _ritual_app(
        adjacent_only=True, scores_path=tmp_path / "scores.json"
    )
    session.slots = list("ABCDEFGH")
    session.time_remaining = 0.0
    played = _record_sfx(monkeypatch, app)
    app.step(1.0 / 60.0)
    assert "ritual_lose" in played
    pygame.quit()


def test_karplus_strong_deterministic_periodic_and_palm_muted() -> None:
    import math

    from src.render import sound_fx

    sample_rate = DETAIL_RATE
    freq = 220.0
    duration = 0.25
    first = sound_fx._karplus_strong(freq, duration, sample_rate, seed=3)
    again = sound_fx._karplus_strong(freq, duration, sample_rate, seed=3)
    assert first == again, "Karplus-Strong must be deterministic"
    assert len(first) == int(duration * sample_rate)
    assert all(isinstance(value, int) for value in first)
    assert any(value != 0 for value in first)

    segment = first[len(first) // 4 : 3 * len(first) // 4]
    lag = round(sample_rate / freq)
    mean = sum(segment) / len(segment)
    centred = [value - mean for value in segment]
    numerator = sum(centred[i] * centred[i + lag] for i in range(len(centred) - lag))
    energy_a = sum(value * value for value in centred)
    energy_b = sum(centred[i + lag] ** 2 for i in range(len(centred) - lag))
    correlation = numerator / math.sqrt(energy_a * energy_b)
    assert correlation > 0.6, f"plucked string should ring at its period, got {correlation:.3f}"

    def tail_rms(samples: list[int]) -> float:
        tail = samples[int(len(samples) * 0.75) :]
        return math.sqrt(sum(value * value for value in tail) / len(tail))

    sustained = sound_fx._karplus_strong(freq, duration, sample_rate, seed=5)
    muted = sound_fx._karplus_strong(freq, duration, sample_rate, seed=5, muted=True)
    assert tail_rms(muted) < tail_rms(sustained), "palm-muted tail must decay faster"


def test_cabinet_lpf_and_tube_overdrive() -> None:
    import math

    from src.render import sound_fx

    sample_rate = DETAIL_RATE
    tone = sound_fx._tone([440.0], 0.2, sample_rate, "saw", volume=0.6)

    def mean_abs_diff(samples: list[int]) -> float:
        return sum(abs(samples[i] - samples[i - 1]) for i in range(1, len(samples))) / (
            len(samples) - 1
        )

    def crest_factor(samples: list[int]) -> float:
        rms = math.sqrt(sum(value * value for value in samples) / len(samples))
        return max(abs(value) for value in samples) / rms

    filtered = sound_fx._cabinet_lpf(tone, sample_rate, cutoff_hz=800.0)
    assert filtered == sound_fx._cabinet_lpf(tone, sample_rate, cutoff_hz=800.0)
    assert mean_abs_diff(filtered) < mean_abs_diff(tone), "cabinet LPF must remove highs"
    clamped = sound_fx._cabinet_lpf(tone, sample_rate, cutoff_hz=1e6)
    assert clamped == sound_fx._cabinet_lpf(tone, sample_rate, cutoff_hz=0.45 * sample_rate)

    driven = sound_fx._tube_overdrive(tone, drive=3.0)
    assert driven == sound_fx._tube_overdrive(tone, drive=3.0)
    assert all(-32768 <= value <= 32767 for value in driven)
    assert crest_factor(driven) < crest_factor(tone), "valve gain must shave peaks"


def test_electric_guitar_and_bass_low_band() -> None:
    import math

    from src.render import sound_fx

    sample_rate = DETAIL_RATE
    duration = 0.25
    note = 45

    guitar = sound_fx._electric_guitar([note], duration, sample_rate, seed=2)
    guitar_again = sound_fx._electric_guitar([note], duration, sample_rate, seed=2)
    bass = sound_fx._electric_bass([note], duration, sample_rate, seed=2)
    bass_again = sound_fx._electric_bass([note], duration, sample_rate, seed=2)

    assert guitar == guitar_again and bass == bass_again, "voices must be deterministic"
    assert guitar and bass, "voices must render audio"
    assert all(isinstance(value, int) for value in guitar + bass)
    assert len(guitar) == len(bass) == int(duration * sample_rate)

    def rms(samples: list[int]) -> float:
        return math.sqrt(sum(value * value for value in samples) / len(samples))

    def low_band_ratio(samples: list[int]) -> float:
        low = sound_fx._cabinet_lpf(samples, sample_rate, cutoff_hz=220.0)
        return rms(low) / (rms(samples) or 1.0)

    assert low_band_ratio(bass) > low_band_ratio(guitar), (
        "bass must carry more low-band energy than guitar at the same note"
    )


def test_metal_drums_voice_events_and_determinism(monkeypatch) -> None:
    from src.render import sound_fx

    sample_rate = TRACK_TEST_RATE
    beat = 60.0 / sound_fx.METAL_TEMPOS["ritual"]
    beats = sound_fx.METAL_BEATS_PER_BAR * 4
    steps = beats * 4

    calls = {"kick": 0, "snare": 0, "hat": 0}
    originals = {
        name: getattr(sound_fx, name)
        for name in ("_metal_kick", "_metal_snare", "_metal_hat")
    }

    def wrap(name, key):
        def wrapper(*args, **kwargs):
            calls[key] += 1
            return originals[name](*args, **kwargs)

        return wrapper

    monkeypatch.setattr(sound_fx, "_metal_kick", wrap("_metal_kick", "kick"))
    monkeypatch.setattr(sound_fx, "_metal_snare", wrap("_metal_snare", "snare"))
    monkeypatch.setattr(sound_fx, "_metal_hat", wrap("_metal_hat", "hat"))

    plain = sound_fx._metal_drums(beats, beat, sample_rate, fill=False, seed=13)
    plain_calls = dict(calls)
    again = sound_fx._metal_drums(beats, beat, sample_rate, fill=False, seed=13)
    assert plain == again, "metal drums must be deterministic"
    assert calls["kick"] == 2 * plain_calls["kick"]
    assert calls["snare"] == 2 * plain_calls["snare"]
    assert calls["hat"] == 2 * plain_calls["hat"]

    assert plain_calls["hat"] == steps, "hi-hat on every sixteenth"
    assert plain_calls["kick"] == steps // 2, "kick on every eighth"
    assert plain_calls["snare"] == steps // 8, "snare on the backbeat"
    assert any(value != 0 for value in plain)

    calls.update(kick=0, snare=0, hat=0)
    filled = sound_fx._metal_drums(beats, beat, sample_rate, fill=True, seed=13)
    assert calls["snare"] > plain_calls["snare"], "fill must add snare/tom hits"
    assert calls["kick"] == plain_calls["kick"] and calls["hat"] == plain_calls["hat"]
    assert len(filled) == len(plain)

    sixteenth = int(beat * 0.25 * sample_rate)
    starts: list[int] = []
    original_overlay = sound_fx._overlay

    def spy(dst, start, src):
        starts.append(start)
        return original_overlay(dst, start, src)

    monkeypatch.setattr(sound_fx, "_overlay", spy)
    sound_fx._metal_drums(beats, beat, sample_rate, fill=True, seed=13)
    monkeypatch.setattr(sound_fx, "_overlay", original_overlay)
    assert sixteenth in set(starts)
    assert len(set(starts)) == steps, "four bars need a full sixteenth grid"


def test_karplus_cabinet_presence_and_tube_shaping() -> None:
    import math

    from src.render import sound_fx

    sample_rate = DETAIL_RATE
    freq = 220.0
    duration = 0.2

    first = sound_fx._karplus_strong(freq, duration, sample_rate, seed=3)
    again = sound_fx._karplus_strong(freq, duration, sample_rate, seed=3)
    assert first == again, "Karplus-Strong must be deterministic"

    segment = first[len(first) // 4 : 3 * len(first) // 4]
    lag = round(sample_rate / freq)
    mean = sum(segment) / len(segment)
    centred = [value - mean for value in segment]
    numerator = sum(centred[i] * centred[i + lag] for i in range(len(centred) - lag))
    energy_a = sum(value * value for value in centred)
    energy_b = sum(centred[i + lag] ** 2 for i in range(len(centred) - lag))
    correlation = numerator / math.sqrt(energy_a * energy_b)
    assert correlation > 0.5, f"plucked string must ring at its period, got {correlation:.3f}"

    def mean_abs_diff(samples: list[int]) -> float:
        return sum(abs(samples[i] - samples[i - 1]) for i in range(1, len(samples))) / (
            len(samples) - 1
        )

    def crest_factor(samples: list[int]) -> float:
        rms = math.sqrt(sum(value * value for value in samples) / len(samples))
        return max(abs(value) for value in samples) / rms

    high_tone = sound_fx._tone([1800.0, 2400.0], 0.2, sample_rate, "saw", volume=0.6)
    cabinet = sound_fx._cabinet_lpf(high_tone, sample_rate, cutoff_hz=800.0)
    assert cabinet == sound_fx._cabinet_lpf(high_tone, sample_rate, cutoff_hz=800.0)
    assert mean_abs_diff(cabinet) < mean_abs_diff(high_tone), (
        "cabinet low-pass must attenuate high-frequency content"
    )

    driven = sound_fx._tube_overdrive(high_tone, drive=3.0)
    assert driven == sound_fx._tube_overdrive(high_tone, drive=3.0)
    assert crest_factor(driven) < crest_factor(high_tone), (
        "valve gain must compress peaks"
    )

    def tail_rms(samples: list[int]) -> float:
        tail = samples[int(len(samples) * 0.75) :]
        return math.sqrt(sum(value * value for value in tail) / len(tail))

    sustained = sound_fx._karplus_strong(freq, duration, sample_rate, seed=5)
    muted = sound_fx._karplus_strong(
        freq, duration, sample_rate, seed=5, muted=True
    )
    assert tail_rms(muted) < tail_rms(sustained), "palm-mute must decay faster"


def test_goldberg_128_bar_tracks_title_dungeon_ritual() -> None:
    import hashlib
    import itertools

    from src.render import sound_fx

    rate = TRACK_TEST_RATE
    for track in sound_fx.TRACKS:
        samples = sound_fx.synth_track("metal", track, rate)
        expected = int(
            sound_fx.METAL_BARS
            * sound_fx.METAL_BEATS_PER_BAR
            * (60 / sound_fx.METAL_TEMPOS[track])
            * rate
        )
        assert len(samples) == expected, f"{track} must render exactly 128 bars"

        offsets = sound_fx.metal_section_offsets(
            rate, sound_fx.METAL_TEMPOS[track]
        )
        assert len(offsets) == len(sound_fx.MOVEMENTS) == 8
        assert offsets[0] == 0
        assert all(a < b for a, b in itertools.pairwise(offsets))
        bounds = offsets + [len(samples)]
        hashes = [
            hashlib.sha1(samples[bounds[i] : bounds[i + 1]].tobytes()).hexdigest()
            for i in range(len(sound_fx.MOVEMENTS))
        ]
        assert len(set(hashes)) == 8, f"{track} movements must be distinct"

    title = sound_fx.goldberg_arrangement("title")
    aria = list(sound_fx.GOLDBERG_ARIA_BASS) * 2
    for movement in ("M1", "M8"):
        assert list(title[movement]["bass"]) == aria, (
            "title must carry the Aria ground bass on the framing movements"
        )

    ritual = sound_fx.goldberg_arrangement("ritual")
    for movement in sound_fx.MOVEMENTS:
        if ritual[movement]["twin"]:
            assert len(set(ritual[movement]["leads"])) >= 12, (
                "ritual twin leads need a fast scalar run of distinct pitches"
            )
    assert ritual["M8"]["twin"] is True
    assert ritual["M8"]["climax"] is True

    dungeon = sound_fx.goldberg_arrangement("dungeon")
    for movement in sound_fx.MOVEMENTS:
        leads = dungeon[movement]["leads"]
        assert len(set(leads)) >= 8, "dungeon needs scalar sixteenth-run pitch variety"
        steps = [abs(b - a) for a, b in itertools.pairwise(leads)]
        assert sum(1 for step in steps if step <= 2) >= len(steps) * 0.75, (
            "dungeon leads must move mostly by step for sixteenth-note density"
        )


def test_metal_sound_manager_dummy_audio_safe() -> None:
    from src.render import sound_fx

    pygame.mixer.quit()
    manager = sound_fx.SoundFX(style="metal")
    manager.init()
    try:
        assert manager.enabled is True
        manager.play_sfx("spell_cast")
        manager.play_sfx("ritual_win")

        short = sound_fx.synth_track("metal", "title", TRACK_TEST_RATE)[:2000]
        sound = manager._to_sound(short)
        assert sound.get_length() > 0.0
    finally:
        pygame.mixer.quit()


def test_metal_snare_has_late_room_tail() -> None:
    import math

    from src.render import sound_fx

    sample_rate = DETAIL_RATE
    snare = sound_fx._metal_snare(sample_rate, seed=7)
    assert len(snare) >= int(0.20 * sample_rate), "snare must extend past the body"
    assert snare == sound_fx._metal_snare(sample_rate, seed=7), (
        "snare must be deterministic by seed"
    )

    window = snare[int(0.08 * sample_rate) : int(0.14 * sample_rate)]
    rms = math.sqrt(sum(value * value for value in window) / len(window))
    assert rms > 50.0, "metal snare must carry a room tail past 60 ms"


def test_metal_section_palm_mute_and_clean_arpeggio_keywords(monkeypatch) -> None:
    from src.render import sound_fx

    sample_rate = TRACK_TEST_RATE
    beat = 60.0 / sound_fx.METAL_TEMPOS["title"]
    roots = [38, 38, 41, 43] * 4
    leads = [74, 76, 77, 79, 81, 79, 77, 76] * 4
    counter = [62, 64, 65, 67, 65, 64, 62, 60] * 4

    palms: list[bool] = []
    arps: list[list[float]] = []

    def cheap_power(root, duration, sr, drive=1.8, *, palm_muted=False):
        palms.append(palm_muted)
        return [0]

    def cheap_arp(bar_roots, beat_, sr, **kwargs):
        arps.append(list(bar_roots))
        return [0]

    def cheap(*args, **kwargs):
        return [0]

    for name in (
        "_detuned_lead",
        "_slide_lead",
        "_counter_melody",
        "_gallop_bass",
        "_chord_rhythm",
        "_metal_drums",
    ):
        monkeypatch.setattr(sound_fx, name, cheap)
    monkeypatch.setattr(sound_fx, "_power_chord", cheap_power)
    monkeypatch.setattr(sound_fx, "_arpeggio", cheap_arp)

    sound_fx._metal_section(
        "M1",
        roots,
        leads,
        beat,
        sample_rate,
        1.8,
        counter_notes=counter,
        palm_mute=True,
        clean_arpeggio=True,
    )
    assert palms and all(palms), "flagged palm-muted movements must mute every chord"
    assert len(arps) == 1 and arps[0] == roots[:: sound_fx.METAL_BEATS_PER_BAR], (
        "a clean-arpeggio movement must mix exactly one arpeggio over the bar roots"
    )

    palms.clear()
    arps.clear()
    sound_fx._metal_section(
        "M1",
        roots,
        leads,
        beat,
        sample_rate,
        1.8,
        counter_notes=counter,
    )
    assert palms and not any(palms), "metal power chords are open by default"
    assert not arps, "the arpeggio is opt-in via clean_arpeggio or climax"


def test_metal_suite_wires_palm_mute_and_clean_arpeggio(monkeypatch) -> None:
    from src.render import sound_fx

    records: list[tuple[str, object, object, object]] = []

    def cheap_section(movement, roots, leads, beat, sample_rate, drive, **kwargs):
        records.append(
            (
                movement,
                kwargs.get("palm_mute"),
                kwargs.get("clean_arpeggio"),
                kwargs.get("bass_notes"),
            )
        )
        return [0] * 8

    monkeypatch.setattr(sound_fx, "_metal_section", cheap_section)

    for track, palm, clean, explicit_bass in (
        ("title", False, True, True),
        ("dungeon", True, False, False),
    ):
        records.clear()
        arrangement = sound_fx.goldberg_arrangement(track)
        sound_fx._metal_suite(track, arrangement, 1.8, TRACK_TEST_RATE)
        assert [row[0] for row in records] == list(sound_fx.MOVEMENTS)
        assert all(row[1] is palm for row in records), (
            f"{track} palm_mute must apply to every movement"
        )
        assert all(row[2] is clean for row in records), (
            f"{track} clean_arpeggio must apply to every movement"
        )
        assert all((row[3] is not None) is explicit_bass for row in records), (
            "only the title uses explicit bass notes; dungeon/ritual keep the gallop"
        )


def test_tone_decay_lowers_tail_rms_and_zero_is_unchanged() -> None:
    import math

    from src.render import sound_fx

    def tail_rms(samples: list[int]) -> float:
        tail = samples[int(len(samples) * 0.75) :]
        return math.sqrt(sum(value * value for value in tail) / len(tail))

    freqs = [sound_fx._hz(69)]
    plain = sound_fx._tone(freqs, 0.25, DETAIL_RATE)
    explicit_zero = sound_fx._tone(freqs, 0.25, DETAIL_RATE, decay=0.0)
    decayed = sound_fx._tone(freqs, 0.25, DETAIL_RATE, decay=0.12)

    assert plain == explicit_zero, "default and explicit decay=0 must be byte-identical"
    assert tail_rms(decayed) < tail_rms(plain), "decay must lower the tail RMS"


def test_harpsichord_uses_two_narrow_pulses_with_decay(monkeypatch) -> None:
    from src.render import sound_fx

    calls: list[dict] = []
    original = sound_fx._tone

    def spy(freqs, duration, sample_rate, **kwargs):
        calls.append(kwargs)
        return original(freqs, duration, sample_rate, **kwargs)

    monkeypatch.setattr(sound_fx, "_tone", spy)
    first = sound_fx._harpsichord([69], 0.25, DETAIL_RATE)
    monkeypatch.setattr(sound_fx, "_tone", original)
    second = sound_fx._harpsichord([69], 0.25, DETAIL_RATE)

    pulse = [c for c in calls if c.get("waveform") == "pulse"]
    assert len(pulse) == 2
    assert [c.get("duty") for c in pulse] == [0.125, 0.25]
    assert all(c.get("decay", 0.0) > 0 for c in pulse)
    assert first == second, "harpsichord must be deterministic"


def test_triangle_bass_one_triangle_per_aria_note(monkeypatch) -> None:
    import math

    from src.render import sound_fx

    calls: list[dict] = []
    original = sound_fx._tone

    def spy(freqs, duration, sample_rate, **kwargs):
        calls.append({"freqs": list(freqs), **kwargs})
        return original(freqs, duration, sample_rate, **kwargs)

    monkeypatch.setattr(sound_fx, "_tone", spy)
    sound_fx._triangle_bass(list(sound_fx.GOLDBERG_ARIA_BASS), 60 / 150, DETAIL_RATE)
    monkeypatch.setattr(sound_fx, "_tone", original)

    assert len(calls) == len(sound_fx.GOLDBERG_ARIA_BASS) == 8
    assert all(c.get("waveform") == "triangle" for c in calls)
    assert not any(c.get("waveform") == "pulse" for c in calls)
    recovered = [round(69 + 12 * math.log2(c["freqs"][0] / 440.0)) for c in calls]
    assert recovered == list(sound_fx.GOLDBERG_ARIA_BASS)


def test_chiptune_section_dual_pulse_triangle_and_decay(monkeypatch) -> None:
    from src.render import sound_fx

    beat = 60.0 / sound_fx.CHIPTUNE_TEMPOS["title"]
    calls: list[dict] = []
    original_tone = sound_fx._tone

    def spy(freqs, duration, sample_rate, **kwargs):
        calls.append(kwargs)
        return original_tone(freqs, duration, sample_rate, **kwargs)

    monkeypatch.setattr(sound_fx, "_tone", spy)
    try:
        audio = sound_fx._chiptune_section(
            "M1",
            sound_fx.goldberg_arrangement("title")["M1"],
            beat,
            TRACK_TEST_RATE,
            track="title",
            seed=1,
        )
    finally:
        monkeypatch.setattr(sound_fx, "_tone", original_tone)

    assert audio
    pulses = [c for c in calls if c.get("waveform", "pulse") == "pulse"]
    triangles = [c for c in calls if c.get("waveform") == "triangle"]

    assert {c.get("duty") for c in pulses} == {0.125, 0.25}
    assert all(c.get("decay", 0.0) > 0 for c in pulses)
    assert triangles
    assert all(c.get("decay", 0.0) == 0 for c in triangles)
    assert not any(c.get("duty", 0.5) == 0.5 for c in pulses)


def test_chiptune_sound_manager_dummy_audio_safe() -> None:
    from src.render import sound_fx

    pygame.mixer.quit()
    manager = sound_fx.SoundFX(style="chiptune")
    manager.init()
    try:
        assert manager.enabled is True
        manager.play_sfx("spell_cast")
        manager.play_sfx("ritual_win")

        short = sound_fx.synth_track("chiptune", "title", TRACK_TEST_RATE)[:2000]
        sound = manager._to_sound(short)
        assert sound.get_length() > 0.0
    finally:
        pygame.mixer.quit()


def test_both_styles_128bar_goldberg_suite(monkeypatch) -> None:
    from src.render import sound_fx

    chip_records: list[tuple[str, dict]] = []
    metal_records: list[tuple[str, list, list, object, object]] = []

    def cheap_chip(movement, data, beat, sample_rate, *, track, seed):
        chip_records.append((movement, data))
        return [0] * 16

    def cheap_metal(movement, roots, leads, beat, sample_rate, drive, **kwargs):
        metal_records.append(
            (
                movement,
                list(roots),
                list(leads),
                kwargs.get("bass_notes"),
                kwargs.get("twin_lead"),
            )
        )
        return [0] * 8

    monkeypatch.setattr(sound_fx, "_chiptune_section", cheap_chip)
    monkeypatch.setattr(sound_fx, "_metal_section", cheap_metal)

    for track in sound_fx.TRACKS:
        arrangement = sound_fx.goldberg_arrangement(track)

        chip_records.clear()
        sound_fx._chiptune_suite(track, TRACK_TEST_RATE)
        assert [row[0] for row in chip_records] == list(sound_fx.MOVEMENTS)
        for movement, data in chip_records:
            expected = arrangement[movement]
            assert list(data["bass"]) == list(expected["bass"])
            assert list(data["leads"]) == list(expected["leads"])
            assert list(data["counter"]) == list(expected["counter"])
            assert bool(data["twin"]) is bool(expected["twin"])

        metal_records.clear()
        sound_fx._metal_suite(track, arrangement, 1.8, TRACK_TEST_RATE)
        assert [row[0] for row in metal_records] == list(sound_fx.MOVEMENTS)
        for movement, roots, leads, bass_notes, twin in metal_records:
            expected = arrangement[movement]
            assert roots == list(expected["roots"])
            assert leads == list(expected["leads"])
            assert bool(twin) is bool(expected["twin"])
            if track == "title":
                assert list(bass_notes) == list(expected["bass"])
            else:
                assert bass_notes is None

    title = sound_fx.goldberg_arrangement("title")
    aria = list(sound_fx.GOLDBERG_ARIA_BASS) * 2
    for movement in ("M1", "M8"):
        assert list(title[movement]["bass"]) == aria, (
            "title must carry the Aria ground bass on the framing movements"
        )

    dungeon = sound_fx.goldberg_arrangement("dungeon")
    for movement in sound_fx.MOVEMENTS:
        leads = dungeon[movement]["leads"]
        assert len(leads) == 128, "dungeon needs sixteenth-density lead runs"
        assert len(set(leads)) >= 8, "dungeon needs scalar pitch variety"

    ritual = sound_fx.goldberg_arrangement("ritual")
    for movement in sound_fx.MOVEMENTS:
        if ritual[movement]["twin"]:
            assert len(set(ritual[movement]["leads"])) >= 12, (
                "ritual twin leads need a fast scalar run of distinct pitches"
            )
    assert ritual["M8"]["twin"] is True
    assert ritual["M8"]["climax"] is True


def test_128bar_suite_lengths_both_styles() -> None:
    from src.render import sound_fx

    rate = TRACK_TEST_RATE
    procedures = (
        (
            "chiptune",
            sound_fx.CHIPTUNE_BARS,
            sound_fx.CHIPTUNE_BEATS_PER_BAR,
            sound_fx.CHIPTUNE_TEMPOS,
        ),
        (
            "metal",
            sound_fx.METAL_BARS,
            sound_fx.METAL_BEATS_PER_BAR,
            sound_fx.METAL_TEMPOS,
        ),
    )
    for style, bars, beats_per_bar, tempos in procedures:
        for track in sound_fx.TRACKS:
            samples = sound_fx.synth_track(style, track, rate)
            expected = int(bars * beats_per_bar * (60 / tempos[track]) * rate)
            assert len(samples) == expected, f"{style}/{track} must render 128 bars"


def test_eight_distinct_movements() -> None:
    import hashlib
    import itertools

    from src.render import sound_fx

    rate = TRACK_TEST_RATE
    tempo_maps = {
        "chiptune": (sound_fx.CHIPTUNE_BEATS_PER_BAR, sound_fx.CHIPTUNE_TEMPOS),
        "metal": (sound_fx.METAL_BEATS_PER_BAR, sound_fx.METAL_TEMPOS),
    }
    for style in sound_fx.STYLES:
        beats_per_bar, tempos = tempo_maps[style]
        for track in sound_fx.TRACKS:
            samples = sound_fx.synth_track(style, track, rate)
            offsets = sound_fx.track_section_offsets(style, track, rate)
            assert len(offsets) == len(sound_fx.MOVEMENTS) == 8
            assert offsets[0] == 0
            assert all(a < b for a, b in itertools.pairwise(offsets))
            movement_len = int(
                sound_fx.MOVEMENT_BARS
                * beats_per_bar
                * (60 / tempos[track])
                * rate
            )
            assert all(b - a == movement_len for a, b in itertools.pairwise(offsets)), (
                "each movement must span exactly 16 bars"
            )
            bounds = offsets + [len(samples)]
            hashes = [
                hashlib.sha1(samples[bounds[i] : bounds[i + 1]].tobytes()).hexdigest()
                for i in range(len(offsets))
            ]
            assert len(set(hashes)) == 8, f"{style}/{track} movements must differ"


def test_movements_have_unique_lead_bass_counter() -> None:
    from src.render import sound_fx

    aria = list(sound_fx.GOLDBERG_ARIA_BASS) * 2
    title = sound_fx.goldberg_arrangement("title")
    for movement in ("M1", "M8"):
        assert list(title[movement]["bass"]) == aria

    for track in sound_fx.TRACKS:
        arrangement = sound_fx.goldberg_arrangement(track)
        for movement in sound_fx.MOVEMENTS:
            data = arrangement[movement]
            assert data["counter"] != data["leads"], (
                f"{track}/{movement} counter must be independent of the lead"
            )
        if track == "title":
            assert len({tuple(arrangement[m]["leads"]) for m in sound_fx.MOVEMENTS}) == 8
            assert (
                len({tuple(arrangement[m]["counter"]) for m in sound_fx.MOVEMENTS})
                == 8
            )
            non_aria = {
                tuple(arrangement[m]["bass"])
                for m in ("M2", "M3", "M4", "M5", "M6", "M7")
            }
            assert len(non_aria) == 6, "title variations must use distinct basses"
            assert tuple(aria) not in non_aria, "only M1/M8 carry the Aria bass"
        else:
            for key in ("leads", "bass", "counter"):
                distinct = {tuple(arrangement[m][key]) for m in sound_fx.MOVEMENTS}
                assert len(distinct) == 8, f"{track} movements need 8 distinct {key}"


def test_movement_rms_distinct() -> None:
    import math

    from src.render import sound_fx

    rate = TRACK_TEST_RATE
    for style in sound_fx.STYLES:
        for track in sound_fx.TRACKS:
            samples = sound_fx.synth_track(style, track, rate)
            offsets = sound_fx.track_section_offsets(style, track, rate)
            bounds = offsets + [len(samples)]
            levels = []
            for index in range(len(offsets)):
                segment = samples[bounds[index] : bounds[index + 1]]
                levels.append(
                    math.sqrt(sum(value * value for value in segment) / len(segment))
                )
            assert len(levels) == 8
            assert max(levels) > min(levels) * 1.15, (
                f"{style}/{track} movement RMS must vary"
            )


def test_track_cache_is_lazy_per_track(monkeypatch) -> None:
    import array

    from src.render import sound_fx

    builds: list[tuple[str, str, str, int]] = []

    def spy(suite, style, track, sample_rate):
        builds.append((suite, style, track, sample_rate))
        return array.array("h", [1, 2, 3, 4])

    monkeypatch.setattr(sound_fx, "_build_track", spy)
    saved = dict(sound_fx._TRACK_CACHE)
    sound_fx._TRACK_CACHE.clear()
    key_a = (sound_fx.DEFAULT_SUITE, "chiptune", "title", TRACK_TEST_RATE)
    key_b = (sound_fx.DEFAULT_SUITE, "metal", "ritual", TRACK_TEST_RATE)
    try:
        sound_fx.synth_track(key_a[1], key_a[2], key_a[3])
        assert len(sound_fx._TRACK_CACHE) == 1
        assert set(sound_fx._TRACK_CACHE) == {key_a}
        assert builds == [key_a]

        sound_fx.synth_track(key_b[1], key_b[2], key_b[3])
        assert len(sound_fx._TRACK_CACHE) == 2
        assert builds == [key_a, key_b]

        sound_fx.synth_track(key_a[1], key_a[2], key_a[3])
        assert len(builds) == 2, "a cache hit must not rebuild the track"
        assert len(sound_fx._TRACK_CACHE) == 2
    finally:
        sound_fx._TRACK_CACHE.clear()
        sound_fx._TRACK_CACHE.update(saved)


def test_dummy_audio_deterministic_both_styles() -> None:
    from src.render import sound_fx

    rate = TRACK_TEST_RATE
    for style in sound_fx.STYLES:
        pygame.mixer.quit()
        manager = sound_fx.SoundFX(style=style)
        manager.init()
        try:
            assert manager.enabled is True
            manager.play_sfx("spell_cast")
            manager.play_sfx("ritual_win")

            for track in sound_fx.TRACKS:
                key = (sound_fx.DEFAULT_SUITE, style, track, CACHE_CLEAR_RATE)
                warm = sound_fx.synth_track(style, track, rate)
                sound_fx._TRACK_CACHE.pop(key, None)
                try:
                    rebuilt = sound_fx.synth_track(style, track, rate)
                finally:
                    sound_fx._TRACK_CACHE[key] = warm
                assert warm.tobytes() == rebuilt.tobytes(), (
                    f"{style}/{track} cache-clear render must be byte-identical"
                )

            short = sound_fx.synth_track(style, "title", rate)[:2000]
            sound = manager._to_sound(short)
            assert sound.get_length() > 0.0
        finally:
            pygame.mixer.quit()


def _dirty_transient(app) -> None:
    app.projectiles = [object()]
    app.ritual = object()
    app.particles = [object()]
    app.popups = [object()]
    app._minion_hp = {1: 5.0}
    app._gen_hp = {2: 7.0}
    app._minion_hit_until = {1: 99}
    app._gen_hit_until = {2: 99}
    app.muzzle_flash_until = 42
    app.player_moving = True
    app.facing = "N"
    app.status_banner = "STALE"
    app.status_timer = 3.0
    app.sorcery_cat_idx = 2
    app.sorcery_tier_idx = 5
    app.travel_sel_idx = 1


def _assert_transient_cleared(app) -> None:
    assert app.projectiles == []
    assert app.ritual is None
    assert app.particles == []
    assert app.popups == []
    assert app._minion_hp == {}
    assert app._gen_hp == {}
    assert app._minion_hit_until == {}
    assert app._gen_hit_until == {}
    assert app.muzzle_flash_until == 0
    assert app.player_moving is False
    assert app.sorcery_cat_idx == 0
    assert app.sorcery_tier_idx == 0
    assert app.travel_sel_idx == 0


def test_new_game_clears_transient_state_but_keeps_preferences(tmp_path) -> None:
    app = GameApp(headless=True, start_on_title=True, save_path=tmp_path / "save.json")
    app.ritual_mode = "easy"
    app.sound.set_style("metal")
    _dirty_transient(app)

    app.handle_event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_RETURN, unicode="\r"))

    assert app.mode == "EXPLORE"
    _assert_transient_cleared(app)
    assert app.status_banner == ""
    assert app.status_timer == 0.0
    assert app.ritual_mode == "easy"
    assert app.sound.style == "metal"
    pygame.quit()


def test_load_clears_transient_state_reseeds_and_syncs_audio(tmp_path) -> None:
    import random

    save_path = tmp_path / "save.json"
    source = GameApp(headless=True, save_path=save_path)
    source.ritual_mode = "easy"
    source.mode = "SORCERY"
    source.handle_event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_F5, unicode=""))
    master_seed = source.master_seed

    loaded = GameApp(headless=True, start_on_title=True, save_path=save_path)
    _dirty_transient(loaded)
    loaded.rng.random()
    loaded.fx_rng.random()

    loaded.handle_event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_F9, unicode=""))

    assert loaded.mode == "EXPLORE"
    assert loaded.ritual_mode == "easy"
    assert loaded.sound.current_track == "dungeon"
    _assert_transient_cleared(loaded)
    assert loaded.facing == "N"
    assert loaded.rng.random() == random.Random(master_seed).random()
    assert loaded.fx_rng.random() == random.Random(
        (master_seed * 7919 + 13) & 0x7FFFFFFF
    ).random()
    pygame.quit()


def test_load_corrupt_save_returns_false_and_leaves_run_untouched(tmp_path) -> None:
    save_path = tmp_path / "save.json"
    app = GameApp(headless=True, start_on_title=True, save_path=save_path)
    app.player.score = 777
    app.master_seed = 123
    _dirty_transient(app)
    before_state = (app.master_seed, app.player.score, len(app.particles))
    save_path.write_text("{not json", encoding="utf-8")

    assert app._load_saved_run() is False

    assert app.mode == "TITLE"
    assert app.status_banner
    assert (app.master_seed, app.player.score, len(app.particles)) == before_state
    pygame.quit()


def test_load_missing_save_from_title_stays_on_title(tmp_path) -> None:
    app = GameApp(
        headless=True, start_on_title=True, save_path=tmp_path / "missing.json"
    )
    app.handle_event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_F9, unicode=""))
    assert app.mode == "TITLE"
    assert app.status_banner
    pygame.quit()


def test_return_to_title_from_game_over_clears_fx(tmp_path) -> None:
    app = GameApp(headless=True, save_path=tmp_path / "save.json")
    app.mode = "GAME_OVER"
    _dirty_transient(app)

    app.handle_event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_RETURN, unicode="\r"))

    assert app.mode == "TITLE"
    assert app.particles == []
    assert app.popups == []
    assert app._minion_hit_until == {}
    assert app._gen_hit_until == {}
    pygame.quit()


def _ritual_warlock():
    from src.core.dungeon_gen import Warlock

    return Warlock(
        warlock_id=1,
        name="Warlock Tier 1",
        tier=1,
        x=200.0,
        y=160.0,
        scramble_swaps=4,
        ritual_duration=16.0,
    )


def test_ritual_entry_clears_projectiles(monkeypatch) -> None:
    from src.render import game_app as game_app_module
    from src.systems.combat_sim import Projectile, SimEvents
    from src.systems.ritual_combat import RitualSession

    app = GameApp(master_seed=1987, headless=True)
    app.mode = "EXPLORE"
    app.projectiles.append(
        Projectile(x=10.0, y=10.0, vx=0.0, vy=0.0, damage=1.0, remaining_range=100.0)
    )
    monkeypatch.setattr(
        game_app_module,
        "step_room_simulation",
        lambda **_kwargs: SimEvents(triggered_warlock=_ritual_warlock()),
    )

    app.step(1.0 / 60.0)

    assert app.mode == "RITUAL"
    assert isinstance(app.ritual, RitualSession)
    assert app.projectiles == []


def test_ritual_win_clears_state_and_projectiles() -> None:
    import random

    from src.systems.combat_sim import Projectile
    from src.systems.ritual_combat import TARGET_WORD, RitualSession

    app = GameApp(master_seed=1987, headless=True)
    app.ritual = RitualSession.start(_ritual_warlock(), random.Random(7))
    app.mode = "RITUAL"
    app.ritual.slots = list(TARGET_WORD)
    app.ritual.time_remaining = 0.0
    app.projectiles.append(
        Projectile(x=10.0, y=10.0, vx=0.0, vy=0.0, damage=1.0, remaining_range=100.0)
    )

    app.step(0.0)

    assert app.ritual is None
    assert app.projectiles == []
    assert app.mode in ("EXPLORE", "VICTORY")
    pygame.quit()


def test_ritual_loss_clears_state_and_projectiles(tmp_path) -> None:
    import random

    from src.systems.combat_sim import Projectile
    from src.systems.ritual_combat import RitualSession

    app = GameApp(
        master_seed=1987,
        headless=True,
        save_path=tmp_path / "save.json",
        scores_path=tmp_path / "scores.json",
    )
    app.ritual = RitualSession.start(_ritual_warlock(), random.Random(7))
    app.ritual.slots = ["Z"] * len(app.ritual.slots)
    app.ritual.time_remaining = 0.0
    app.mode = "RITUAL"
    app.projectiles.append(
        Projectile(x=10.0, y=10.0, vx=0.0, vy=0.0, damage=1.0, remaining_range=100.0)
    )

    app.step(0.01)

    assert app.ritual is None
    assert app.projectiles == []
    assert app.mode in ("EXPLORE", "GAME_OVER")
    pygame.quit()


def test_frame_dt_clamp_direct_callers() -> None:
    app = GameApp(master_seed=1987, headless=True)
    assert app.MAX_FRAME_DT == 0.05
    assert app.last_dt == 0.0

    app.step(5.0)
    assert app.last_dt == 0.05, "large dt must clamp to MAX_FRAME_DT"
    assert app._clamp_dt(5.0) == 0.05
    assert app._clamp_dt(0.016) == 0.016

    app.step(-1.0)
    assert app.last_dt == 0.0, "negative dt must clamp to zero"
    assert app._clamp_dt(-1.0) == 0.0
    pygame.quit()


def test_frame_dt_clamp_bounds_advancement(monkeypatch) -> None:
    app = GameApp(master_seed=1987, headless=True)
    app.status_timer = 10.0
    start_x = app.player.x

    pressed = {pygame.K_RIGHT: True}

    def fake_pressed():
        return type("Keys", (), {"__getitem__": lambda _self, key: pressed.get(key, False)})()

    monkeypatch.setattr(pygame.key, "get_pressed", fake_pressed)

    app.step(5.0)

    max_displacement = (
        app.player.speed * app.player.speed_multiplier * app.MAX_FRAME_DT + 1e-6
    )
    assert app.player.x - start_x <= max_displacement, "large dt must not over-advance player"
    assert app.status_timer >= 0.0, "status_timer must never go negative"
    assert app.status_timer >= 10.0 - app.MAX_FRAME_DT - 1e-6, (
        "a clamped step must only advance timers by at most MAX_FRAME_DT"
    )
    pygame.quit()


def test_run_uses_clock_tick_once_per_frame(monkeypatch) -> None:
    app = GameApp(master_seed=1987, headless=True)

    ticks: list[int] = []
    steps: list[float] = []

    def fake_tick(framerate=0):
        ticks.append(framerate)
        return 1000

    app.clock = type("Clock", (), {"tick": staticmethod(fake_tick)})()

    original_step = app.step

    def spy_step(dt):
        steps.append(dt)
        original_step(dt)
        app.running = False

    monkeypatch.setattr(app, "step", spy_step)

    app.run()

    assert ticks == [60], "run must call clock.tick(60) exactly once per frame"
    assert len(steps) == len(ticks) == 1, "step must be called once per frame with real elapsed time"
    assert steps == [1.0], "step must receive real elapsed seconds from clock.tick"
    pygame.quit()


def test_soundfx_reserves_music_channel_and_loop_uses_it(monkeypatch) -> None:
    from src.render import sound_fx

    reserved: list[int] = []
    original_reserved = pygame.mixer.set_reserved

    def spy_reserved(count):
        reserved.append(count)
        return original_reserved(count)

    monkeypatch.setattr(pygame.mixer, "set_reserved", spy_reserved)
    samples = sound_fx.synth_track("chiptune", "title", TRACK_TEST_RATE)[:2000]
    monkeypatch.setattr(sound_fx, "synth_track", lambda *args, **kwargs: samples)

    pygame.mixer.quit()
    manager = sound_fx.SoundFX(style="chiptune")
    manager.init()
    try:
        assert manager.enabled is True
        assert reserved == [1], "init must reserve exactly one mixer channel"
        assert manager._music_channel is not None
        assert manager.music_channel_busy is False

        manager.play_track("title")
        assert manager._playing is not None
        assert manager._music_channel.get_busy(), "loop must play on channel 0"
        assert manager.music_channel_busy is True

        manager._stop_loop()
        assert manager._playing is None
        assert not manager._music_channel.get_busy()
        assert manager.music_channel_busy is False
    finally:
        manager.stop_track()
        pygame.mixer.quit()


def test_rapid_style_and_mute_events_keep_mode_track(monkeypatch) -> None:
    from src.render import sound_fx

    samples = sound_fx.synth_track("chiptune", "title", TRACK_TEST_RATE)[:2000]
    monkeypatch.setattr(sound_fx, "synth_track", lambda *args, **kwargs: samples)

    app = GameApp(master_seed=1987, headless=True, start_on_title=True)
    app.sound.set_muted(False)
    try:
        for _ in range(60):
            app.handle_event(
                pygame.event.Event(pygame.KEYDOWN, key=pygame.K_t, unicode="t")
            )
            app.handle_event(
                pygame.event.Event(pygame.KEYDOWN, key=pygame.K_s, unicode="s")
            )

        assert app.sound.muted is False
        for mode, track in (
            ("TITLE", "title"),
            ("EXPLORE", "dungeon"),
            ("RITUAL", "ritual"),
            ("TITLE", "title"),
        ):
            app.mode = mode
            app._sync_audio_track()
            assert app.sound.current_track == track
            assert app.sound.music_channel_busy is True, f"{mode} music never started"
    finally:
        app.sound.stop_track()
        pygame.quit()


def test_soundfx_mute_toggles_stop_loop_without_extra_loops(monkeypatch) -> None:
    from src.render import sound_fx

    samples = sound_fx.synth_track("chiptune", "title", TRACK_TEST_RATE)[:2000]
    monkeypatch.setattr(sound_fx, "synth_track", lambda *args, **kwargs: samples)

    pygame.mixer.quit()
    manager = sound_fx.SoundFX()
    manager.init()
    try:
        manager.set_muted(False)
        manager.play_track("title")
        assert manager.music_channel_busy is True

        manager.set_muted(True)
        assert manager._playing is None
        assert manager.music_channel_busy is False

        for _ in range(10):
            manager.set_muted(True)
            assert manager.music_channel_busy is False
            assert manager._playing is None

        for _ in range(5):
            manager.set_muted(False)
            assert manager.music_channel_busy is True
            manager.set_muted(True)
            assert manager.music_channel_busy is False
            assert manager._playing is None

        assert manager.muted is True
    finally:
        manager.stop_track()
        pygame.mixer.quit()


def test_soundfx_unavailable_mixer_records_state_without_raising(monkeypatch) -> None:
    from src.render import sound_fx

    pygame.mixer.quit()
    monkeypatch.setattr(pygame, "get_init", lambda: True)
    monkeypatch.setattr(pygame.mixer, "get_init", lambda: None)

    def no_audio(*args, **kwargs):
        raise pygame.error("no audio device")

    monkeypatch.setattr(pygame.mixer, "init", no_audio)

    manager = sound_fx.SoundFX(style="chiptune")
    manager.init()
    assert manager.enabled is False
    assert manager._music_channel is None
    assert manager.music_channel_busy is False

    manager.play_track("dungeon")
    assert manager.current_track == "dungeon"
    manager.cycle_style()
    assert manager.style == "metal"

    manager.set_muted(False)
    manager.play_track("ritual")
    manager.set_muted(True)
    manager.play_track(None)
    manager.play_sfx("spell_cast")
    manager.stop_track()

    assert manager.current_track is None
    assert manager.music_channel_busy is False
    pygame.mixer.quit()


@pytest.fixture()
def _fresh_track_cache():
    from src.render import sound_fx

    saved = dict(sound_fx._TRACK_CACHE)
    sound_fx._TRACK_CACHE.clear()
    try:
        yield sound_fx
    finally:
        sound_fx._TRACK_CACHE.clear()
        sound_fx._TRACK_CACHE.update(saved)


def _counting_build(monkeypatch, sound_fx, delay=0.0):
    import array
    import threading
    import time

    lock = threading.Lock()
    builds: list[tuple[str, str, str, int]] = []

    def fake_build(suite, style, track, sample_rate):
        if delay:
            time.sleep(delay)
        with lock:
            builds.append((suite, style, track, sample_rate))
        return array.array("h", [1, 2, 3, 4])

    monkeypatch.setattr(sound_fx, "_build_track", fake_build)
    return builds


def test_preload_track_no_duplicate_synthesis(monkeypatch, _fresh_track_cache) -> None:
    import threading

    sound_fx = _fresh_track_cache
    builds = _counting_build(monkeypatch, sound_fx, delay=0.05)
    n_threads = 4
    barrier = threading.Barrier(n_threads)
    errors: list[BaseException] = []
    results: list[object] = []
    results_lock = threading.Lock()

    def worker() -> None:
        try:
            barrier.wait()
            samples = sound_fx.preload_track("chiptune", "title", 2000, cache_dir=None)
            with results_lock:
                results.append(samples)
        except BaseException as exc:  # noqa: BLE001 - surfaced by the assert below
            errors.append(exc)

    threads = [threading.Thread(target=worker) for _ in range(n_threads)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=10)

    assert errors == []
    assert all(not thread.is_alive() for thread in threads)
    assert len(builds) == 1, builds
    assert len(results) == n_threads
    assert len({id(samples) for samples in results}) == 1


def test_preload_all_tracks_thread_safe(monkeypatch, _fresh_track_cache) -> None:
    import threading

    sound_fx = _fresh_track_cache
    builds = _counting_build(monkeypatch, sound_fx)
    barrier = threading.Barrier(2)
    errors: list[BaseException] = []

    def runner() -> None:
        try:
            barrier.wait()
            sound_fx.preload_all_tracks(sample_rate=2000, cache_dir=None)
        except BaseException as exc:  # noqa: BLE001 - surfaced by the assert below
            errors.append(exc)

    threads = [threading.Thread(target=runner) for _ in range(2)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=10)

    assert errors == []
    assert all(not thread.is_alive() for thread in threads)
    assert len(builds) == 18, builds
    assert len({(suite, style, track) for suite, style, track, _ in builds}) == 18
    assert len(sound_fx._TRACK_CACHE) == 18
    assert set(sound_fx._TRACK_CACHE) == {
        (suite, style, track, 2000)
        for suite in sound_fx.SUITES
        for style in sound_fx.STYLES
        for track in sound_fx.TRACKS
    }


def test_preload_disk_cache_hit(monkeypatch, tmp_path, _fresh_track_cache) -> None:
    sound_fx = _fresh_track_cache
    builds = _counting_build(monkeypatch, sound_fx)

    first = sound_fx.preload_all_tracks(sample_rate=2000, cache_dir=tmp_path)
    assert len(first) == 18
    assert len(builds) == 18
    assert len(list(tmp_path.glob("*.pcm"))) == 18
    assert len(list(tmp_path.glob("*.json"))) == 18
    assert len(list(tmp_path.glob("*.tmp"))) == 0

    sound_fx._TRACK_CACHE.clear()
    builds.clear()
    second = sound_fx.preload_all_tracks(sample_rate=2000, cache_dir=tmp_path)

    assert len(second) == 18
    assert builds == []
    assert len(sound_fx._TRACK_CACHE) == 18
    assert set(sound_fx._TRACK_CACHE) == {
        (suite, style, track, 2000)
        for suite in sound_fx.SUITES
        for style in sound_fx.STYLES
        for track in sound_fx.TRACKS
    }


def test_preload_disk_cache_miss_and_corrupt_fallback(
    monkeypatch, tmp_path, _fresh_track_cache
) -> None:
    import json

    sound_fx = _fresh_track_cache
    builds = _counting_build(monkeypatch, sound_fx)

    assert len(sound_fx.preload_all_tracks(sample_rate=2000, cache_dir=tmp_path)) == 18
    assert len(builds) == 18

    broken = ("MOUNTAIN_KING", "chiptune", "title", 2000)
    pcm_path, header_path = sound_fx._disk_entry_paths(*broken, tmp_path)
    pcm_path.write_bytes(b"corrupt")
    header_path.write_text("{not valid json", encoding="utf-8")

    sound_fx._TRACK_CACHE.clear()
    builds.clear()
    completed = sound_fx.preload_all_tracks(sample_rate=2000, cache_dir=tmp_path)

    assert len(completed) == 18
    assert builds == [broken]
    assert len(sound_fx._TRACK_CACHE) == 18
    assert pcm_path.exists() and header_path.exists()

    header = json.loads(header_path.read_text(encoding="utf-8"))
    assert header["suite"] == "MOUNTAIN_KING", "disk header must record the suite"

    header["suite"] = "GOLDBERG"
    header_path.write_text(json.dumps(header), encoding="utf-8")
    sound_fx._TRACK_CACHE.clear()
    builds.clear()
    assert len(sound_fx.preload_all_tracks(sample_rate=2000, cache_dir=tmp_path)) == 18
    assert builds == [broken], "a suite mismatch must rebuild only that key"


def test_preload_priority_and_none_cache_dir(
    monkeypatch, tmp_path, _fresh_track_cache
) -> None:
    sound_fx = _fresh_track_cache
    _counting_build(monkeypatch, sound_fx)

    sound_fx.preload_all_tracks(sample_rate=2000, cache_dir=None)
    assert list(tmp_path.iterdir()) == []

    sound_fx._TRACK_CACHE.clear()
    with_tuple = sound_fx.preload_all_tracks(
        sample_rate=2000, cache_dir=tmp_path, priority=("metal", "ritual")
    )
    assert with_tuple[0] == ("GOLDBERG", "metal", "ritual", 2000)

    sound_fx._TRACK_CACHE.clear()
    with_suite_tuple = sound_fx.preload_all_tracks(
        sample_rate=2000,
        cache_dir=tmp_path,
        priority=("MOUNTAIN_KING", "metal", "ritual"),
    )
    assert with_suite_tuple[0] == ("MOUNTAIN_KING", "metal", "ritual", 2000)

    sound_fx._TRACK_CACHE.clear()
    with_callable = sound_fx.preload_all_tracks(
        sample_rate=2000, cache_dir=tmp_path, priority=lambda: ("metal", "dungeon")
    )
    assert with_callable[0] == ("GOLDBERG", "metal", "dungeon", 2000)


def _preload_app(tmp_path):
    return GameApp(
        headless=True,
        start_on_title=True,
        preload_audio=True,
        audio_sample_rate=TRACK_TEST_RATE,
        audio_cache_dir=tmp_path,
        save_path=tmp_path / "save.json",
    )


def test_game_app_preload_audio_starts_one_daemon_and_fills_cache(
    monkeypatch, tmp_path, _fresh_track_cache
) -> None:
    import threading
    import time

    sound_fx = _fresh_track_cache
    _counting_build(monkeypatch, sound_fx)
    started = time.monotonic()
    app = _preload_app(tmp_path)
    elapsed = time.monotonic() - started
    thread = app._preload_thread
    try:
        assert isinstance(thread, threading.Thread), "preload_audio must start a thread"
        assert thread.daemon is True, "the preloader must not block interpreter exit"
        assert thread.name == "audio-preload"
        assert sum(1 for t in threading.enumerate() if t.name == "audio-preload") <= 1
        assert elapsed < 10.0, f"startup blocked for {elapsed:.1f}s waiting on preload"

        thread.join(timeout=60)
        assert not thread.is_alive(), "preloader did not finish within the timeout"
        expected = {
            (suite, style, track, TRACK_TEST_RATE)
            for suite in sound_fx.SUITES
            for style in sound_fx.STYLES
            for track in sound_fx.TRACKS
        }
        assert expected <= set(sound_fx._TRACK_CACHE), (
            "preloader must warm all eighteen keys"
        )
    finally:
        if thread is not None and thread.is_alive():
            thread.join(timeout=60)
        app.sound.stop_track()
        pygame.quit()


def test_game_app_preload_toggle_events_do_not_block_or_drop(
    monkeypatch, tmp_path, _fresh_track_cache
) -> None:
    import itertools

    sound_fx = _fresh_track_cache
    _counting_build(monkeypatch, sound_fx)
    app = _preload_app(tmp_path)
    thread = app._preload_thread
    try:
        start_style = app.sound.style
        styles: list[str] = []
        for _ in range(20):
            app.handle_event(
                pygame.event.Event(pygame.KEYDOWN, key=pygame.K_t, unicode="t")
            )
            styles.append(app.sound.style)
            app.handle_event(
                pygame.event.Event(pygame.KEYDOWN, key=pygame.K_s, unicode="s")
            )

        assert len(styles) == 20, "every [T] event must be handled"
        assert all(a != b for a, b in itertools.pairwise(styles)), (
            "[T] must alternate the style on every press"
        )
        assert styles[-1] == start_style, "an even number of [T] presses must round-trip"

        for mode, track in (
            ("TITLE", "title"),
            ("EXPLORE", "dungeon"),
            ("RITUAL", "ritual"),
        ):
            app.mode = mode
            app._sync_audio_track()
            assert app.sound.current_track == track, f"{mode} must map to {track}"

        assert thread is not None
        thread.join(timeout=60)
        assert not thread.is_alive()
        assert len(sound_fx._TRACK_CACHE) >= 18
    finally:
        if thread is not None and thread.is_alive():
            thread.join(timeout=60)
        app.sound.stop_track()
        pygame.quit()


def test_game_app_deferred_track_sound_waits_for_cache(
    monkeypatch, tmp_path, _fresh_track_cache
) -> None:
    sound_fx = _fresh_track_cache
    _counting_build(monkeypatch, sound_fx)
    app = _preload_app(tmp_path)
    thread = app._preload_thread
    try:
        assert thread is not None
        thread.join(timeout=60)
        assert not thread.is_alive()

        key = (app.sound._suite, app.sound._style, "ritual", app.sound._track_sample_rate)
        sound_fx._TRACK_CACHE.pop(key, None)
        app.sound._track_sound.__globals__["_TRACK_CACHE"].pop(key, None)
        app.sound._track_sounds.pop((app.sound._suite, app.sound._style, "ritual"), None)

        def boom(*_args, **_kwargs):
            raise AssertionError("deferred _track_sound must not synthesize")

        monkeypatch.setattr(sound_fx, "synth_track", boom)
        app.sound._asset_dir = None
        assert app.sound._track_sound("ritual") is None, (
            "an uncached key must return None without synthesizing"
        )

        samples = sound_fx.preload_track(
            app.sound._style,
            "ritual",
            app.sound._track_sample_rate,
            cache_dir=tmp_path,
            suite=app.sound._suite,
        )
        app.sound._track_sound.__globals__["_TRACK_CACHE"][key] = samples
        sound = app.sound._track_sound("ritual")
        assert isinstance(sound, pygame.mixer.Sound), (
            "a cached key must yield a pygame.mixer.Sound"
        )
    finally:
        if thread is not None and thread.is_alive():
            thread.join(timeout=60)
        app.sound.stop_track()
        pygame.quit()


def test_game_app_headless_default_skips_preload(_fresh_track_cache) -> None:
    app = GameApp(master_seed=1987, headless=True, start_on_title=True)
    try:
        assert app._preload_thread is None, "headless default must not start a preloader"
        assert app.sound._defer_missing_tracks is False
        assert app.sound.muted is True

        for _ in range(5):
            app.step(1.0 / 60.0)
        app.render()
        assert app.ticks == 5
        assert app.mode == "TITLE"
    finally:
        pygame.quit()


def _isolated_app(tmp_path):
    return GameApp(
        headless=True,
        start_on_title=True,
        save_path=tmp_path / "save.json",
        settings_path=tmp_path / "settings.json",
        scores_path=tmp_path / "scores.json",
    )


def test_headless_practice_mode_smoke(tmp_path) -> None:
    from src.core.dungeon_gen import ActiveRuneDrop, EnergyCrystal

    app = _isolated_app(tmp_path)
    try:
        app._activate_title_action("practice")
        room = app.current_level.rooms[app.current_level.spawn_coord]
        room.active_runes.append(
            ActiveRuneDrop(rune_type="RED", x=180.0, y=200.0, vx=0.0, vy=0.0, ttl=2.0)
        )
        room.crystals.append(
            EnergyCrystal(crystal_id=99, x=260.0, y=200.0, infinite=True)
        )
        secret_dir = next(d for d in ("N", "S", "E", "W") if d not in room.doors)
        room.secret_doors.add(secret_dir)
        door = app._door_rect(secret_dir)
        app.player.x, app.player.y = door.center

        for ticks in (10, 17, 24):
            app.ticks = ticks
            app.step(1.0 / 60.0)
            app.render()

        assert app.is_practice is True
        assert app.mode in ("EXPLORE", "RITUAL")

        shimmer_calls: list[pygame.Rect] = []
        app._draw_secret_door_shimmer = lambda rect: shimmer_calls.append(rect)
        app.player.secret_doors_revealed = False
        app.render()
        assert shimmer_calls, "hidden secret doors must shimmer"
        shimmer_calls.clear()
        app.player.secret_doors_revealed = True
        app.render()
        assert shimmer_calls == [], "revealed secret doors must not shimmer"

        before = app.practice_spell_idx
        app.handle_event(
            pygame.event.Event(pygame.KEYDOWN, key=pygame.K_TAB, unicode="", mod=0)
        )
        assert app.practice_spell_idx != before
        app.render()
    finally:
        app.sound.stop_track()
        pygame.quit()


def test_headless_grimoire_and_options_smoke(tmp_path) -> None:
    from src.core.grimoire import GRIMOIRE_SECTIONS

    app = _isolated_app(tmp_path)
    try:
        app._open_grimoire("TITLE")
        for idx, section in enumerate(GRIMOIRE_SECTIONS):
            app.grimoire_section_idx = idx
            app.grimoire_entry_sel = len(section.entries) - 1
            app.render()
        app._close_grimoire()
        assert app.mode == "TITLE"

        app._open_options("TITLE")
        app.render()
        app.option_sel = 8
        app.handle_event(
            pygame.event.Event(pygame.KEYDOWN, key=pygame.K_RIGHT, unicode="", mod=0)
        )
        assert app.settings.display_mode == "2X"

        app.option_sel = 9
        app.handle_event(
            pygame.event.Event(pygame.KEYDOWN, key=pygame.K_RETURN, unicode="\r", mod=0)
        )
        assert app.reset_scores_confirm is True
        app.render()
        app.handle_event(
            pygame.event.Event(pygame.KEYDOWN, key=pygame.K_ESCAPE, unicode="", mod=0)
        )
        assert app.reset_scores_confirm is False

        app._open_scoreboard("TITLE")
        app.render()
    finally:
        app.sound.stop_track()
        pygame.quit()
