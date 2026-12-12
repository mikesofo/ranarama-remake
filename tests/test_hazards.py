from __future__ import annotations

import pygame
import pytest

from src.core import dungeon_gen as dg
from src.core.dungeon_gen import CursedSigil, generate_dungeon_level
from src.core.hazards import (
    ACTIVE,
    DORMANT,
    SIGIL_ACTIVE_SECONDS,
    SIGIL_COOLDOWN_SECONDS,
    SIGIL_DAMAGE,
    SIGIL_RADIUS,
    SIGIL_WARNING_SECONDS,
    WARNING,
    HazardEvents,
    advance_sigil,
    mitigation_multiplier,
    tick_sigils,
)
from src.systems.combat_sim import PlayerSimState


def _player_at(x: float, y: float) -> PlayerSimState:
    return PlayerSimState(room_coord=(0, 0), x=x, y=y)


def test_advance_sigil_cycles_dormant_warning_active_dormant() -> None:
    sigil = CursedSigil(x=100.0, y=100.0)
    assert (sigil.phase, sigil.timer) == (DORMANT, SIGIL_COOLDOWN_SECONDS)

    assert advance_sigil(sigil, SIGIL_COOLDOWN_SECONDS) == WARNING
    assert sigil.timer == pytest.approx(SIGIL_WARNING_SECONDS)

    assert advance_sigil(sigil, SIGIL_WARNING_SECONDS / 2.0) == WARNING
    assert sigil.timer == pytest.approx(SIGIL_WARNING_SECONDS / 2.0)

    assert advance_sigil(sigil, SIGIL_WARNING_SECONDS / 2.0) == ACTIVE
    assert sigil.timer == pytest.approx(SIGIL_ACTIVE_SECONDS)

    assert advance_sigil(sigil, SIGIL_ACTIVE_SECONDS) == DORMANT
    assert sigil.timer == pytest.approx(SIGIL_COOLDOWN_SECONDS)


def test_advance_sigil_carries_leftover_time_across_boundaries() -> None:
    sigil = CursedSigil(x=0.0, y=0.0, phase=DORMANT, timer=0.1)
    assert advance_sigil(sigil, 1.2) == ACTIVE
    assert sigil.timer == pytest.approx(SIGIL_ACTIVE_SECONDS - 0.1)


def test_warning_phase_deals_no_damage() -> None:
    sigil = CursedSigil(x=50.0, y=50.0, phase=WARNING, timer=0.3)
    player = _player_at(50.0, 50.0)
    events = tick_sigils([sigil], player, 0.2)
    assert events == HazardEvents()
    assert sigil.phase == WARNING


def test_active_pulse_damages_once_within_radius() -> None:
    sigil = CursedSigil(x=50.0, y=50.0, phase=WARNING, timer=0.0)
    player = _player_at(50.0, 50.0)

    first = tick_sigils([sigil], player, 0.05)
    assert sigil.phase == ACTIVE
    assert first.triggered == 1
    assert first.damage == pytest.approx(SIGIL_DAMAGE)

    second = tick_sigils([sigil], player, 0.05)
    assert sigil.phase == ACTIVE
    assert second == HazardEvents()


def test_out_of_radius_player_takes_no_damage() -> None:
    sigil = CursedSigil(x=50.0, y=50.0, phase=WARNING, timer=0.0)
    player = _player_at(50.0 + SIGIL_RADIUS + 1.0, 50.0)
    events = tick_sigils([sigil], player, 0.05)
    assert sigil.phase == ACTIVE
    assert events == HazardEvents()


def test_damage_multiplier_scales_pulse() -> None:
    sigil = CursedSigil(x=10.0, y=10.0, phase=WARNING, timer=0.0)
    events = tick_sigils(
        [sigil], _player_at(10.0, 10.0), 0.05, damage_multiplier=0.5
    )
    assert events.damage == pytest.approx(SIGIL_DAMAGE * 0.5)
    assert events.triggered == 1


def test_invuln_suppresses_damage_but_advances_cycle() -> None:
    sigil = CursedSigil(x=10.0, y=10.0, phase=WARNING, timer=0.0)
    events = tick_sigils(
        [sigil], _player_at(10.0, 10.0), 0.05, invuln=True
    )
    assert events == HazardEvents()
    assert sigil.phase == ACTIVE


def test_mitigation_multiplier_reduces_and_clamps() -> None:
    assert mitigation_multiplier(0, 0) == pytest.approx(1.0)
    assert mitigation_multiplier(1, 1) == pytest.approx(0.9)
    assert mitigation_multiplier(5, 5) == pytest.approx(0.5)
    assert mitigation_multiplier(20, 20) == pytest.approx(0.25)
    assert mitigation_multiplier(-3, -4) == pytest.approx(1.0)


def test_levels_zero_and_one_have_no_sigils() -> None:
    for level_index in (0, 1):
        level = generate_dungeon_level(level_index=level_index, master_seed=1987)
        assert all(not room.sigils for room in level.rooms.values())


def test_deep_levels_place_deterministic_sigils_on_reachable_floor() -> None:
    level_a = generate_dungeon_level(level_index=3, master_seed=1987)
    level_b = generate_dungeon_level(level_index=3, master_seed=1987)

    placed = 0
    for coord, room in level_a.rooms.items():
        other = level_b.rooms[coord]
        assert [(s.x, s.y, s.phase) for s in room.sigils] == [
            (s.x, s.y, s.phase) for s in other.sigils
        ]
        reach = dg.reachable_floor_cells(room)
        for sigil in room.sigils:
            placed += 1
            assert dg._cell_for_point(sigil.x, sigil.y) in reach
            assert sigil.phase == DORMANT
        assert dg.verify_room_reachability(room) is True
    assert placed > 0


def test_sigils_do_not_change_wall_rects_or_reachability() -> None:
    level = generate_dungeon_level(level_index=4, master_seed=99)
    for room in level.rooms.values():
        walls = list(room.wall_rects)
        reach = dg.reachable_floor_cells(room)
        for sigil in room.sigils:
            sigil.phase = ACTIVE
        assert room.wall_rects == walls
        assert dg.reachable_floor_cells(room) == reach
        assert dg.verify_room_reachability(room) is True


def test_gameapp_explore_applies_sigil_damage(tmp_path, monkeypatch) -> None:
    from src.render.game_app import GameApp
    from src.systems.combat_sim import SimEvents

    monkeypatch.setattr(
        "src.render.game_app.step_room_simulation", lambda **kwargs: SimEvents()
    )
    app = GameApp(
        headless=True,
        start_on_title=False,
        save_path=tmp_path / "save.json",
        settings_path=tmp_path / "settings.json",
        scores_path=tmp_path / "scores.json",
    )
    try:
        for room in app.current_level.rooms.values():
            room.sigils.clear()
        room = app.current_level.rooms[app.player.room_coord]
        room.sigils.append(
            CursedSigil(
                x=app.player.x,
                y=app.player.y,
                phase=WARNING,
                timer=0.0,
            )
        )
        app.combo.multiplier = 2.0
        before = app.loadout.current_energy

        app.step(0.05)

        assert app.loadout.current_energy < before - 5.0
        assert app.combo.multiplier == pytest.approx(1.0)
        assert app.player.invuln_timer == pytest.approx(0.65)
    finally:
        app.sound.stop_track()
        pygame.quit()
