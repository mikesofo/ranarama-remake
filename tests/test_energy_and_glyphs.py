from __future__ import annotations

import random

from src.core.dungeon_gen import generate_dungeon_level
from src.core.energy_system import EnergyLoadoutState
from src.systems.combat_sim import PlayerSimState
from src.systems.glyph_system import (
    activate_floor_glyph,
    cast_active_effect_spell,
    craft_or_equip_spell,
)


def test_overload_drain_and_power_burnout_reverts_to_mortal(spells_db: dict) -> None:
    state = EnergyLoadoutState(spells_db=spells_db)
    base_drain = state.effective_drain_per_sec

    state.equip_spell("off_8_nova")
    assert state.drain_rating == "VAST"
    assert state.effective_drain_per_sec > base_drain * 5.0

    state.equip_spell("power_2_psychic")
    burned = state.spend_energy(999.0)
    assert burned is True
    assert state.equipped["power"] == "power_1_mortal"
    assert state.game_over is False

    fatal = state.spend_energy(999.0)
    assert fatal is True
    assert state.game_over is True


def test_sorcery_crafting_deducts_runes_and_equips(spells_db: dict) -> None:
    state = EnergyLoadoutState(spells_db=spells_db)
    player = PlayerSimState(room_coord=(2, 2))

    assert craft_or_equip_spell("power_2_psychic", state, player) is False

    player.runes = {"RED": 1, "BLUE": 2, "GREEN": 0, "GOLD": 0}
    assert craft_or_equip_spell("power_2_psychic", state, player) is True
    assert state.equipped["power"] == "power_2_psychic"
    assert player.runes == {"RED": 0, "BLUE": 0, "GREEN": 0, "GOLD": 0}


def test_glyph_of_power_and_apocalypse_effect(spells_db: dict) -> None:
    rng = random.Random(12)
    lvl = generate_dungeon_level(level_index=0, master_seed=12)
    state = EnergyLoadoutState(spells_db=spells_db)
    player = PlayerSimState(room_coord=lvl.spawn_coord)
    room = lvl.rooms[lvl.spawn_coord]

    sorcery_glyph = next(g for g in room.glyphs if g.glyph_type == "SORCERY")
    res = activate_floor_glyph(sorcery_glyph, room, player)
    assert res.handled is True
    assert res.open_overlay == "SORCERY"

    state.equip_spell("power_8_arcana")
    state.equip_spell("eff_8_apocalypse")
    msg = cast_active_effect_spell(lvl, player, state, rng)
    assert msg == "Apocalypse unleashed"
    assert all(r.explored for r in lvl.rooms.values())


def _minimal_spells_db() -> dict:
    return {
        "power_1_mortal": {
            "category": "power",
            "power_capacity": 100.0,
            "is_fatal_on_burnout": True,
        },
        "power_2_psychic": {"category": "power", "power_capacity": 200.0},
        "off_1_lap": {"category": "offensive"},
        "def_1_protect": {"category": "defensive"},
        "eff_1_find": {"category": "effect"},
    }


def test_health_multiplier_scales_power_capacity_and_burnout() -> None:
    for multiplier in (3.0, 2.0, 1.0):
        state = EnergyLoadoutState(spells_db=_minimal_spells_db(), health_multiplier=multiplier)
        assert state.max_energy == 100.0 * multiplier
        assert state.current_energy == state.max_energy

        state.equip_spell("power_2_psychic")
        assert state.max_energy == 200.0 * multiplier
        assert state.current_energy == state.max_energy

        burned = state.spend_energy(9999.0)
        assert burned is True
        assert state.equipped["power"] == "power_1_mortal"
        assert state.max_energy == 100.0 * multiplier
        assert state.current_energy == state.max_energy * 0.75
