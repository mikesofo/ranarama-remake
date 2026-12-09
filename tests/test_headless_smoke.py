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
