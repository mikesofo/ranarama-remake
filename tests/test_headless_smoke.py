from __future__ import annotations

import pathlib

import pygame

from src.core.dungeon_gen import (
    GRID_ORIGIN_Y,
    PLAYFIELD_H,
    PLAYFIELD_W,
    TILE,
    Minion,
)
from src.render.game_app import GameApp


def test_headless_game_app_smoke() -> None:
    app = GameApp(master_seed=1987, headless=True)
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
    app.mode = "SORCERY"
    app.handle_event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_F5, unicode=""))
    payload = json.loads(save_path.read_text(encoding="utf-8"))
    assert payload["ritual_mode"] == "easy"

    loaded = GameApp(headless=True, start_on_title=True, save_path=save_path)
    loaded.handle_event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_F9, unicode=""))
    assert loaded.ritual_mode == "easy"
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
    save_path.write_text(json.dumps(payload), encoding="utf-8")

    loaded = GameApp(headless=True, start_on_title=True, save_path=save_path)
    loaded.handle_event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_F9, unicode=""))
    assert loaded.ritual_mode == "normal"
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

    app = GameApp(master_seed=1987, headless=True)
    room = app.current_level.rooms[app.player.room_coord]
    room.decorations.append(("sconce", 100, 100))
    room.decorations.append(("brazier", 120, 140))

    sources = app._collect_light_sources(room)
    assert (int(app.player.x), int(app.player.y), 36, (255, 168, 72)) in sources
    radii = {s[2] for s in sources}
    assert 22 in radii, "sconce light source missing"
    assert 30 in radii, "brazier light source missing"
    assert sources == app._collect_light_sources(room), "light sources must be deterministic"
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
