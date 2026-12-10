from __future__ import annotations

import pygame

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

