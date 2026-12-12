from __future__ import annotations

import copy
import json
from pathlib import Path

import pytest

from src.core.data_loader import load_levels
from src.core.dungeon_gen import generate_dungeon_level
from src.core.energy_system import EnergyLoadoutState
from src.core.save_system import (
    SAVE_SCHEMA_VERSION,
    SaveGameError,
    load_game_from_file,
    restore_run_state,
    save_game_to_file,
    serialize_run_state,
)
from src.systems.combat_sim import PlayerSimState
from src.systems.ritual_combat import RITUAL_MODE_EASY, RITUAL_MODE_NORMAL


@pytest.fixture(scope="session")
def seed_2026_levels() -> dict:
    return {
        cfg["level_index"]: generate_dungeon_level(
            level_index=cfg["level_index"],
            master_seed=2026,
            grid_w=cfg["grid_w"],
            grid_h=cfg["grid_h"],
        )
        for cfg in load_levels()
    }


def test_save_and_load_round_trip(
    tmp_path: Path, spells_db: dict, seed_2026_levels: dict
) -> None:
    level_configs = load_levels()
    seed = 2026
    levels = copy.deepcopy(seed_2026_levels)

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

    (
        r_seed,
        r_lvl_idx,
        r_levels,
        r_player,
        r_loadout,
        r_mode,
        r_difficulty,
    ) = load_game_from_file(save_path, spells_db, level_configs)

    assert r_mode == RITUAL_MODE_NORMAL
    assert r_difficulty == "WARLOCK"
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


def test_save_round_trips_ritual_mode(
    tmp_path: Path, spells_db: dict, seed_2026_levels: dict
) -> None:
    level_configs = load_levels()
    levels = copy.deepcopy(seed_2026_levels)
    loadout = EnergyLoadoutState(spells_db=spells_db)
    player = PlayerSimState(room_coord=levels[0].spawn_coord, x=100.0, y=100.0)

    save_path = tmp_path / "easy.json"
    save_game_to_file(save_path, 2026, 0, levels, player, loadout, RITUAL_MODE_EASY)
    payload = json.loads(save_path.read_text(encoding="utf-8"))
    assert payload["schema_version"] == SAVE_SCHEMA_VERSION
    assert payload["ritual_mode"] == RITUAL_MODE_EASY

    *_, mode, _difficulty = load_game_from_file(save_path, spells_db, level_configs)
    assert mode == RITUAL_MODE_EASY


def test_restore_missing_or_unknown_ritual_mode_falls_back_to_normal(
    tmp_path: Path, spells_db: dict, seed_2026_levels: dict
) -> None:
    level_configs = load_levels()
    levels = copy.deepcopy(seed_2026_levels)
    loadout = EnergyLoadoutState(spells_db=spells_db)
    player = PlayerSimState(room_coord=levels[0].spawn_coord, x=10.0, y=10.0)
    payload = serialize_run_state(2026, 0, levels, player, loadout, RITUAL_MODE_EASY)

    del payload["ritual_mode"]
    *_, mode, _difficulty = restore_run_state(payload, spells_db, level_configs)
    assert mode == RITUAL_MODE_NORMAL

    payload["ritual_mode"] = "legendary"
    *_, mode, _difficulty = restore_run_state(payload, spells_db, level_configs)
    assert mode == RITUAL_MODE_NORMAL


def _levels_for(seed: int) -> dict:
    return {
        cfg["level_index"]: generate_dungeon_level(
            level_index=cfg["level_index"],
            master_seed=seed,
            grid_w=cfg["grid_w"],
            grid_h=cfg["grid_h"],
        )
        for cfg in load_levels()
    }


def test_save_round_trips_difficulty(tmp_path: Path, spells_db: dict) -> None:
    level_configs = load_levels()
    levels = _levels_for(13)
    loadout = EnergyLoadoutState(spells_db=spells_db)
    player = PlayerSimState(room_coord=levels[0].spawn_coord, x=100.0, y=100.0)

    save_path = tmp_path / "archmage.json"
    save_game_to_file(
        save_path, 13, 0, levels, player, loadout, "normal", "archmage"
    )
    payload = json.loads(save_path.read_text(encoding="utf-8"))
    assert payload["schema_version"] == SAVE_SCHEMA_VERSION
    assert payload["difficulty"] == "ARCHMAGE"

    *_, ritual_mode, difficulty = load_game_from_file(
        save_path, spells_db, level_configs
    )
    assert ritual_mode == RITUAL_MODE_NORMAL
    assert difficulty == "ARCHMAGE"


def test_v2_save_without_difficulty_loads_as_warlock(spells_db: dict) -> None:
    level_configs = load_levels()
    payload = _valid_save_payload(spells_db)
    payload["schema_version"] = 2
    payload.pop("difficulty")

    *_, difficulty = restore_run_state(payload, spells_db, level_configs)
    assert difficulty == "WARLOCK"


def test_restore_unknown_difficulty_normalizes_to_default(spells_db: dict) -> None:
    level_configs = load_levels()
    payload = _valid_save_payload(spells_db)
    payload["difficulty"] = "legendary"

    *_, difficulty = restore_run_state(payload, spells_db, level_configs)
    assert difficulty == "WARLOCK"


def test_restore_rejects_unknown_future_schema(spells_db: dict) -> None:
    level_configs = load_levels()
    payload = _valid_save_payload(spells_db)
    payload["schema_version"] = 4

    with pytest.raises(SaveGameError):
        restore_run_state(payload, spells_db, level_configs)


def test_tadpole_load_keeps_saved_energy_without_rescaling(
    spells_db: dict,
) -> None:
    level_configs = load_levels()
    payload = _valid_save_payload(spells_db)
    payload["difficulty"] = "TADPOLE"
    payload["loadout"]["max_energy"] = 250.5
    payload["loadout"]["current_energy"] = 123.5

    *_, loadout, _mode, difficulty = restore_run_state(
        payload, spells_db, level_configs
    )
    assert difficulty == "TADPOLE"
    assert loadout.health_multiplier == 3.0
    assert loadout.max_energy == 250.5
    assert loadout.current_energy == 123.5


def _valid_save_payload(spells_db: dict) -> dict:
    level_configs = load_levels()
    levels = {
        cfg["level_index"]: generate_dungeon_level(
            level_index=cfg["level_index"],
            master_seed=11,
            grid_w=cfg["grid_w"],
            grid_h=cfg["grid_h"],
        )
        for cfg in level_configs
    }
    loadout = EnergyLoadoutState(spells_db=spells_db)
    player = PlayerSimState(room_coord=levels[0].spawn_coord, x=100.0, y=100.0)
    return serialize_run_state(11, 0, levels, player, loadout)


def _write_save(path: Path, payload) -> None:
    path.write_text(json.dumps(payload), encoding="utf-8")


@pytest.mark.parametrize(
    "mutate",
    [
        lambda p: p.pop("schema_version"),
        lambda p: p.__setitem__("schema_version", SAVE_SCHEMA_VERSION + 1),
        lambda p: p.pop("player"),
        lambda p: p.pop("loadout"),
        lambda p: p.pop("levels"),
        lambda p: p["player"].pop("room_coord"),
        lambda p: p["player"].pop("runes"),
        lambda p: p["loadout"].pop("equipped"),
        lambda p: p.__setitem__("current_level_idx", 9999),
        lambda p: p["player"].__setitem__("room_coord", [9999, 9999]),
        lambda p: p["player"].__setitem__("room_coord", [0]),
        lambda p: p["player"].__setitem__("x", "not-a-number"),
    ],
)
def test_load_rejects_invalid_saves_with_save_game_error(
    tmp_path: Path, spells_db: dict, mutate
) -> None:
    payload = _valid_save_payload(spells_db)
    mutate(payload)
    save_path = tmp_path / "bad.json"
    _write_save(save_path, payload)

    with pytest.raises(SaveGameError):
        load_game_from_file(save_path, spells_db, load_levels())


def test_load_missing_file_raises_save_game_error(tmp_path: Path, spells_db: dict) -> None:
    with pytest.raises(SaveGameError):
        load_game_from_file(tmp_path / "missing.json", spells_db, load_levels())


def test_load_empty_file_raises_save_game_error(tmp_path: Path, spells_db: dict) -> None:
    save_path = tmp_path / "empty.json"
    save_path.write_text("", encoding="utf-8")
    with pytest.raises(SaveGameError):
        load_game_from_file(save_path, spells_db, load_levels())


def test_load_malformed_json_raises_save_game_error(tmp_path: Path, spells_db: dict) -> None:
    save_path = tmp_path / "malformed.json"
    save_path.write_text("{not valid json", encoding="utf-8")
    with pytest.raises(SaveGameError):
        load_game_from_file(save_path, spells_db, load_levels())


def test_load_non_object_json_raises_save_game_error(tmp_path: Path, spells_db: dict) -> None:
    save_path = tmp_path / "list.json"
    save_path.write_text("[1, 2, 3]", encoding="utf-8")
    with pytest.raises(SaveGameError):
        load_game_from_file(save_path, spells_db, load_levels())
