from __future__ import annotations

import pygame

from src.core.aura import AuraState
from src.render.game_app import GameApp


def _app(tmp_path) -> GameApp:
    return GameApp(
        master_seed=1987,
        headless=True,
        start_on_title=False,
        save_path=tmp_path / "save.json",
        settings_path=tmp_path / "settings.json",
        scores_path=tmp_path / "scores.json",
    )


def _aura_circle_radii(monkeypatch) -> list[int]:
    radii: list[int] = []
    original = pygame.draw.circle

    def spy(surface, color, center, radius, width=0):
        if len(color) == 4 and surface.get_size() == (96, 96):
            radii.append(int(radius))
        return original(surface, color, center, radius, width)

    monkeypatch.setattr(pygame.draw, "circle", spy)
    return radii


def test_active_aura_draws_pulsing_rings_and_inactive_draws_none(
    tmp_path, monkeypatch
) -> None:
    app = _app(tmp_path)
    app.mode = "EXPLORE"

    radii = _aura_circle_radii(monkeypatch)
    app.aura = AuraState(active=True, tier=3)
    app.ticks = 0
    app.render()
    first = list(radii)
    radii.clear()
    app.ticks = 10
    app.render()
    second = list(radii)

    assert len(first) == 3
    assert len(second) == 3
    assert set(first) != set(second)

    radii.clear()
    app.aura = AuraState()
    app.render()
    assert radii == []


def test_headless_render_safe_across_all_aura_tiers(tmp_path) -> None:
    app = _app(tmp_path)
    app.mode = "EXPLORE"
    for tier in range(1, 9):
        app.aura = AuraState(active=True, tier=tier)
        app.ticks = tier * 3
        app.render()


def test_hud_shows_aura_tier_only_when_active(tmp_path) -> None:
    app = _app(tmp_path)
    hud = app.hud
    surface = pygame.Surface((640, 360))
    level = app.current_level
    player = app.player
    loadout = app.loadout

    messages: list[str] = []

    def record(_surface, msg, *args) -> None:
        messages.append(msg)

    hud._text = record
    hud.draw(surface, level, player, loadout, 0)
    assert not any(msg.startswith("AURA") for msg in messages)

    messages.clear()
    hud.draw(surface, level, player, loadout, 0, aura_tier=4)
    assert "AURA T4" in messages


def test_render_wires_active_aura_tier_to_hud(tmp_path) -> None:
    app = _app(tmp_path)
    app.mode = "EXPLORE"
    messages: list[str] = []

    def record(_surface, msg, *args) -> None:
        messages.append(msg)

    app.hud._text = record
    app.aura = AuraState(active=True, tier=6)
    app.render()
    assert "AURA T6" in messages

    messages.clear()
    app.aura = AuraState()
    app.render()
    assert not any(msg.startswith("AURA") for msg in messages)
