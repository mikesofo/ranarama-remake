from __future__ import annotations

from pathlib import Path

import pygame

from src.core.dungeon_gen import DIR_DELTA, generate_dungeon_level
from src.core.minimap import build_minimap
from src.render.game_app import GameApp
from src.render.overlay_renderer import OverlayRenderer


def _app(tmp_path: Path) -> GameApp:
    return GameApp(
        master_seed=424242,
        headless=True,
        start_on_title=False,
        save_path=tmp_path / "save.json",
        scores_path=tmp_path / "scores.json",
        settings_path=tmp_path / "settings.json",
    )


def _key(app: GameApp, key: int) -> None:
    app.handle_event(pygame.event.Event(pygame.KEYDOWN, key=key, unicode=""))


def test_m_toggles_minimap_and_pauses_simulation(tmp_path: Path) -> None:
    app = _app(tmp_path)
    assert app.mode == "EXPLORE"

    _key(app, pygame.K_m)
    assert app.mode == "MINIMAP"
    assert app.minimap.level_index == app.current_level_idx
    assert any(room.current for room in app.minimap.rooms)

    player_x, player_y = app.player.x, app.player.y
    ticks = app.ticks
    for _ in range(30):
        app.step(1.0 / 60.0)
    assert app.mode == "MINIMAP"
    assert (app.player.x, app.player.y) == (player_x, player_y)
    assert app.ticks == ticks, "MINIMAP must freeze the simulation tick"

    app.render()

    _key(app, pygame.K_ESCAPE)
    assert app.mode == "EXPLORE"

    _key(app, pygame.K_m)
    assert app.mode == "MINIMAP"
    _key(app, pygame.K_m)
    assert app.mode == "EXPLORE"
    pygame.quit()


def test_overlay_and_radar_render_for_every_level(tmp_path: Path) -> None:
    app = _app(tmp_path)
    surface = pygame.Surface((640, 360))
    for index, level in app.levels.items():
        app.current_level_idx = index
        for coord in level.rooms:
            level.rooms[coord].explored = True
            view = build_minimap(level, coord)
            assert all(room.visited for room in view.rooms)
            assert any(room.current for room in view.rooms)
            app.overlays.draw_minimap(surface, view)
            app.hud.draw(
                surface, level, app.player, app.loadout, 0, minimap=view
            )
    pygame.quit()


def test_hud_radar_uses_view_and_none_keeps_legacy(
    tmp_path: Path, monkeypatch
) -> None:
    app = _app(tmp_path)
    level = app.current_level
    spawn = level.spawn_coord
    app.player.room_coord = spawn

    for direction in level.rooms[spawn].doors:
        dx, dy = DIR_DELTA[direction]
        neighbour = level.rooms.get((spawn[0] + dx, spawn[1] + dy))
        if neighbour is not None:
            neighbour.explored = True
            break

    view = build_minimap(level, spawn)
    assert any(room.current for room in view.rooms)
    assert len(view.rooms) >= 2, "need a visited neighbour for the grey cell"

    colors: list[tuple[int, ...]] = []
    original = pygame.draw.rect

    def spy(surface, color, rect, *args, **kwargs):
        try:
            colors.append(tuple(color))
        except TypeError:
            colors.append(color)
        return original(surface, color, rect, *args, **kwargs)

    monkeypatch.setattr(pygame.draw, "rect", spy)

    surface = pygame.Surface((640, 360))
    app.hud.draw(surface, level, app.player, app.loadout, 0, minimap=view)
    assert (64, 232, 236) in colors, "current room should draw cyan"
    assert (96, 104, 124) in colors, "visited neighbour should draw grey"
    assert (24, 28, 40) in colors, "minimap radar background should draw"

    colors.clear()
    app.hud.draw(surface, level, app.player, app.loadout, 0)
    assert (32, 36, 48) in colors, "None must keep the legacy flat radar"
    assert (24, 28, 40) not in colors
    pygame.quit()


def test_draw_minimap_marks_cleared_warlock_and_travel_sparkle(
    monkeypatch,
) -> None:
    pygame.init()
    level = generate_dungeon_level(
        level_index=0, master_seed=424242, grid_w=6, grid_h=6
    )
    spawn = level.spawn_coord
    warlock_coord = next(
        coord for coord, room in sorted(level.rooms.items()) if room.warlock is not None
    )
    level.rooms[warlock_coord].explored = True
    assert level.rooms[warlock_coord].warlock is not None
    level.rooms[warlock_coord].warlock.defeated = True

    travel_coord = next(
        coord
        for coord, room in sorted(level.rooms.items())
        if any(g.glyph_type == "TRAVEL" for g in room.glyphs)
    )
    level.rooms[travel_coord].explored = True

    view = build_minimap(level, spawn)
    assert any(room.cleared_warlock for room in view.rooms)
    assert view.travel_glyphs

    circles: list[tuple[int, ...]] = []
    original = pygame.draw.circle

    def spy(surface, color, center, radius, *args, **kwargs):
        circles.append(tuple(color))
        return original(surface, color, center, radius, *args, **kwargs)

    monkeypatch.setattr(pygame.draw, "circle", spy)

    surface = pygame.Surface((640, 360))
    OverlayRenderer().draw_minimap(surface, view)
    assert (248, 216, 64) in circles, "gold rune/sparkle markers should draw"
    pygame.quit()


def test_core_minimap_stays_pygame_free() -> None:
    source = (
        Path(__file__).resolve().parents[1] / "src" / "core" / "minimap.py"
    ).read_text(encoding="utf-8")
    assert "pygame" not in source
