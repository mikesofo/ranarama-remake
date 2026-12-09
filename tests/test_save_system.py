from __future__ import annotations

from pathlib import Path

from src.core.data_loader import load_levels
from src.core.dungeon_gen import generate_dungeon_level
from src.core.energy_system import EnergyLoadoutState
from src.core.save_system import load_game_from_file, save_game_to_file
from src.systems.combat_sim import PlayerSimState


def test_save_and_load_round_trip(tmp_path: Path, spells_db: dict) -> None:
    level_configs = load_levels()
    seed = 2026
    levels = {
        cfg["level_index"]: generate_dungeon_level(
            level_index=cfg["level_index"],
            master_seed=seed,
            grid_w=cfg["grid_w"],
            grid_h=cfg["grid_h"],
        )
        for cfg in level_configs
    }

    lvl0 = levels[0]
    warlock_room = next(r for r in lvl0.rooms.values() if r.warlock is not None)
    assert warlock_room.warlock is not None
    warlock_room.warlock.defeated = True
    warlock_room.explored = True

    loadout = EnergyLoadoutState(spells_db=spells_db)
    loadout.equip_spell("power_3_symbiotic")
    loadout.equip_spell("off_4_fireball")
    loadout.spend_energy(42.5)

    player = PlayerSimState(
        room_coord=warlock_room.coord,
        x=180.0,
        y=210.0,
        runes={"RED": 3, "BLUE": 1, "GREEN": 4, "GOLD": 2},
        score=4250,
    )

    save_path = tmp_path / "slot1.json"
    save_game_to_file(save_path, seed, 0, levels, player, loadout)

    r_seed, r_lvl_idx, r_levels, r_player, r_loadout = load_game_from_file(
        save_path, spells_db, level_configs
    )

    assert r_seed == seed
    assert r_lvl_idx == 0
    assert r_player.room_coord == warlock_room.coord
    assert r_player.x == 180.0
    assert r_player.y == 210.0
    assert r_player.score == 4250
    assert r_player.runes == {"RED": 3, "BLUE": 1, "GREEN": 4, "GOLD": 2}
    assert r_loadout.equipped["power"] == "power_3_symbiotic"
    assert r_loadout.equipped["offensive"] == "off_4_fireball"
    assert r_loadout.current_energy == loadout.current_energy
    assert r_levels[0].rooms[warlock_room.coord].warlock.defeated is True  # type: ignore[union-attr]
