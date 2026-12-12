"""Integration tests for the Arcane Resonance combo in the headless GameApp."""

from __future__ import annotations

import random

import pygame
import pytest

from src.core.combo import COMBO_MAX, COMBO_MIN, COMBO_STEP
from src.core.dungeon_gen import Warlock
from src.render import game_app as game_app_module
from src.render import sound_fx
from src.render.game_app import GameApp
from src.systems.combat_sim import SimEvents
from src.systems.ritual_combat import RitualSession

PANEL_COLOR = (20, 22, 32)


def _app(tmp_path) -> GameApp:
    return GameApp(
        master_seed=1987,
        headless=True,
        save_path=tmp_path / "save.json",
        settings_path=tmp_path / "settings.json",
        scores_path=tmp_path / "scores.json",
    )


def _install_sim(monkeypatch, *, kills: int = 0, damage: float = 0.0, captured=None):
    """Replace the room simulation with a deterministic event stub.

    The stub awards minion points the same way ``step_room_simulation`` does
    (``round(25 * score_multiplier)`` per kill) so the integration path from
    ``GameApp.combo`` into kill scoring is exercised end to end.
    """

    def fake(**kwargs):
        multiplier = kwargs["score_multiplier"]
        if captured is not None:
            captured.append(multiplier)
        if kills:
            kwargs["player"].score += round(25 * multiplier) * kills
        return SimEvents(minions_killed=kills, damage_taken=damage)

    monkeypatch.setattr(game_app_module, "step_room_simulation", fake)


def _hud_surface(app: GameApp, combo: float) -> pygame.Surface:
    surface = pygame.Surface((640, 360))
    surface.fill((0, 0, 0))
    app.hud.draw(
        surface,
        app.current_level,
        app.player,
        app.loadout,
        0,
        combo_multiplier=combo,
    )
    return surface


def _combo_region_has_ink(surface: pygame.Surface) -> bool:
    for x in range(488, 632, 2):
        for y in range(260, 282):
            if surface.get_at((x, y))[:3] != PANEL_COLOR:
                return True
    return False


def _zero_crossings(pcm) -> int:
    crossings = 0
    previous = pcm[0]
    for value in pcm[1:]:
        if (previous < 0 <= value) or (previous >= 0 > value):
            crossings += 1
        previous = value
    return crossings


def test_kill_streak_raises_multiplier_and_escalates_points(monkeypatch, tmp_path) -> None:
    app = _app(tmp_path)
    captured: list[float] = []
    _install_sim(monkeypatch, kills=1, captured=captured)

    awards: list[int] = []
    for _ in range(3):
        before = app.player.score
        app.step(1.0 / 60.0)
        awards.append(app.player.score - before)

    assert captured == pytest.approx(
        [COMBO_MIN, COMBO_MIN + COMBO_STEP, COMBO_MIN + 2 * COMBO_STEP]
    )
    assert app.combo.multiplier == pytest.approx(COMBO_MIN + 3 * COMBO_STEP)
    assert awards == sorted(awards) and awards[0] < awards[-1]
    pygame.quit()


def test_hud_combo_meter_appears_only_above_one(tmp_path) -> None:
    app = _app(tmp_path)

    assert not _combo_region_has_ink(_hud_surface(app, COMBO_MIN))
    assert _combo_region_has_ink(_hud_surface(app, COMBO_MAX))
    pygame.quit()


def test_damage_resets_meter_to_one_and_hides_it(monkeypatch, tmp_path) -> None:
    app = _app(tmp_path)
    _install_sim(monkeypatch, kills=2)
    for _ in range(2):
        app.step(1.0 / 60.0)
    assert app.combo.multiplier > COMBO_MIN
    assert _combo_region_has_ink(_hud_surface(app, app.combo.multiplier))

    _install_sim(monkeypatch, damage=5.0)
    app.step(1.0 / 60.0)

    assert app.combo.multiplier == pytest.approx(COMBO_MIN)
    assert not _combo_region_has_ink(_hud_surface(app, app.combo.multiplier))
    pygame.quit()


def test_banish_multiplies_points_and_steps_chain(monkeypatch, tmp_path) -> None:
    app = _app(tmp_path)
    _install_sim(monkeypatch, kills=2)
    for _ in range(2):
        app.step(1.0 / 60.0)
    assert app.combo.multiplier > COMBO_MIN
    assert app.total_remaining_warlocks > 0
    multiplier = app.combo.multiplier

    warlock = Warlock(
        warlock_id=1,
        name="Warlock Tier 2",
        tier=2,
        x=100.0,
        y=100.0,
        scramble_swaps=4,
        ritual_duration=10.0,
    )
    app.ritual = RitualSession.start(warlock, random.Random(3))
    before = app.player.score
    expected = app.combo.scaled_points(500 * warlock.tier)

    app._resolve_ritual_win()

    assert app.player.score - before == expected
    assert app.combo.multiplier == pytest.approx(min(COMBO_MAX, multiplier + COMBO_STEP))
    pygame.quit()


def test_synth_combo_step_levels_ascend_and_are_distinct() -> None:
    crossings: list[int] = []
    payloads: list[bytes] = []
    for level in range(1, 8):
        pcm = sound_fx.synth_combo_step(level)
        assert len(pcm) > 0
        crossings.append(_zero_crossings(pcm))
        payloads.append(pcm.tobytes())

    assert crossings == sorted(crossings)
    assert len(set(crossings)) == len(crossings)
    assert len(set(payloads)) == len(payloads)


def test_play_combo_step_never_raises_headless(tmp_path) -> None:
    app = _app(tmp_path)
    for level in (0, 1, 4, 7, 99):
        app.sound.play_combo_step(level)

    bare = sound_fx.SoundFX()
    bare.play_combo_step(3)
    pygame.quit()
