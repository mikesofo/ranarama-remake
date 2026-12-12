from __future__ import annotations

import random
from pathlib import Path
from types import SimpleNamespace

import pygame
import pytest

from src.core.aura import AuraState, determine_aura, matching_tier
from src.core.dungeon_gen import generate_dungeon_level
from src.core.energy_system import EnergyLoadoutState
from src.render.game_app import GameApp
from src.systems.combat_sim import PlayerSimState, step_room_simulation

CATEGORIES = ("power", "offensive", "defensive", "effect")


def _spells_at(tier: int) -> tuple[dict, dict]:
    spells_db = {
        f"{cat}_spell": {"category": cat, "tier": tier} for cat in CATEGORIES
    }
    equipped = {cat: f"{cat}_spell" for cat in CATEGORIES}
    return spells_db, equipped


def test_matching_tier_detects_equal_nonzero_tiers() -> None:
    spells_db, equipped = _spells_at(3)
    assert matching_tier(equipped, spells_db) == 3
    assert matching_tier({}, spells_db) == 0


def test_determine_aura_tier_one_formula() -> None:
    spells_db, equipped = _spells_at(1)
    aura = determine_aura(SimpleNamespace(equipped=equipped, spells_db=spells_db))
    assert aura == AuraState(
        active=True, tier=1, speed_multiplier=1.10, drain_multiplier=0.85
    )


def test_determine_aura_scales_with_tier_and_caps_at_eight() -> None:
    spells_db, equipped = _spells_at(5)
    aura = determine_aura(SimpleNamespace(equipped=equipped, spells_db=spells_db))
    assert aura.active is True
    assert aura.tier == 5
    assert aura.speed_multiplier == pytest.approx(1.14)
    assert aura.drain_multiplier == pytest.approx(0.81)

    spells_db, equipped = _spells_at(10)
    capped = determine_aura(SimpleNamespace(equipped=equipped, spells_db=spells_db))
    assert capped.active is True
    assert capped.tier == 8
    assert capped.speed_multiplier == pytest.approx(1.17)
    assert capped.drain_multiplier == pytest.approx(0.78)


def test_aura_inactive_on_mismatch_missing_or_unknown() -> None:
    inactive = AuraState()

    spells_db, equipped = _spells_at(2)
    spells_db[equipped["effect"]] = {"category": "effect", "tier": 3}
    assert matching_tier(equipped, spells_db) == 0
    assert determine_aura(SimpleNamespace(equipped=equipped, spells_db=spells_db)) == inactive

    spells_db, equipped = _spells_at(2)
    del equipped["effect"]
    assert matching_tier(equipped, spells_db) == 0
    assert determine_aura(SimpleNamespace(equipped=equipped, spells_db=spells_db)) == inactive

    spells_db, equipped = _spells_at(2)
    equipped["power"] = "missing_spell"
    assert determine_aura(SimpleNamespace(equipped=equipped, spells_db=spells_db)) == inactive

    spells_db, equipped = _spells_at(0)
    assert matching_tier(equipped, spells_db) == 0
    assert determine_aura(SimpleNamespace(equipped=equipped, spells_db=spells_db)) == inactive


def test_tier_one_aura_drains_fifteen_percent_slower(spells_db: dict) -> None:
    state = EnergyLoadoutState(spells_db=spells_db)
    base_rate = state.effective_drain_per_sec
    aura = determine_aura(state)
    assert aura.drain_multiplier == pytest.approx(0.85)

    state.drain_multiplier = aura.drain_multiplier
    assert state.effective_drain_per_sec == pytest.approx(base_rate * 0.85)

    before = state.current_energy
    state.tick_passive(1.0)
    assert before - state.current_energy == pytest.approx(base_rate * 0.85)


def test_combat_sim_moves_ten_percent_farther() -> None:
    level = generate_dungeon_level(level_index=0, master_seed=12)
    base = PlayerSimState(room_coord=level.spawn_coord)
    boosted = PlayerSimState(room_coord=level.spawn_coord, speed_multiplier=1.10)

    base_start = base.x
    step_room_simulation(
        level, base, [], 1.0, 0.0, False, {"tier": 1}, random.Random(1), 0.02
    )
    base_dist = base.x - base_start

    boosted_start = boosted.x
    step_room_simulation(
        level, boosted, [], 1.0, 0.0, False, {"tier": 1}, random.Random(1), 0.02
    )
    boosted_dist = boosted.x - boosted_start

    assert base_dist > 0.0
    assert boosted_dist == pytest.approx(base_dist * 1.10)


def _make_app(tmp_path: Path) -> GameApp:
    return GameApp(
        headless=True,
        start_on_title=False,
        save_path=tmp_path / "save.json",
        settings_path=tmp_path / "settings.json",
        scores_path=tmp_path / "scores.json",
    )


def test_game_app_recomputes_aura_idempotently_and_resets(tmp_path: Path) -> None:
    app = _make_app(tmp_path)
    try:
        assert app.aura.active is True
        assert app.aura.tier == 1
        assert app.player.speed_multiplier == pytest.approx(1.10)
        assert app.loadout.drain_multiplier == pytest.approx(0.85)

        app.step(0.016)
        first = (app.aura, app.player.speed_multiplier, app.loadout.drain_multiplier)
        app.step(0.016)
        assert app.aura == first[0]
        assert app.player.speed_multiplier == pytest.approx(first[1])
        assert app.loadout.drain_multiplier == pytest.approx(first[2])

        app.loadout.equip_spell("eff_2_see")
        app.step(0.016)
        assert app.aura.active is False
        assert app.player.speed_multiplier == 1.0
        assert app.loadout.drain_multiplier == 1.0
    finally:
        app.sound.stop_track()
        pygame.quit()


def test_aura_module_has_no_pygame_dependency() -> None:
    source = (Path(__file__).resolve().parents[1] / "src/core/aura.py").read_text(
        encoding="utf-8"
    )
    assert "pygame" not in source
