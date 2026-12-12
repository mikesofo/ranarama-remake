from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from src.core import paths
from src.core.difficulty import (
    DIFFICULTY_DEFAULT,
    normalize_difficulty,
    tier_for,
)
from src.core.dungeon_gen import DungeonLevel, generate_dungeon_level
from src.core.energy_system import EnergyLoadoutState
from src.systems.combat_sim import PlayerSimState
from src.systems.ritual_combat import normalize_ritual_mode

DEFAULT_SAVE_PATH = paths.default_save_path()

SAVE_SCHEMA_VERSION = 3
_SUPPORTED_SCHEMA_VERSIONS = (2, SAVE_SCHEMA_VERSION)


class SaveGameError(Exception):
    """Raised when a save slot cannot be read, parsed, or validated."""


def serialize_run_state(
    master_seed: int,
    current_level_idx: int,
    levels: dict[int, DungeonLevel],
    player: PlayerSimState,
    loadout: EnergyLoadoutState,
    ritual_mode: str = "normal",
    difficulty: str = DIFFICULTY_DEFAULT,
) -> dict[str, Any]:
    """Serializes the complete active game run into a JSON-compatible dictionary."""
    levels_payload: dict[str, Any] = {}
    for lvl_idx, lvl in levels.items():
        rooms_payload: dict[str, Any] = {}
        for (gx, gy), room in lvl.rooms.items():
            key = f"{gx},{gy}"
            rooms_payload[key] = {
                "explored": room.explored,
                "visited": room.explored,
                "warlock_defeated": room.warlock.defeated if room.warlock is not None else None,
                "dead_generators": [g.gen_id for g in room.generators if not g.alive],
                "collected_crystals": [c.crystal_id for c in room.crystals if c.collected],
                "used_glyphs": [idx for idx, gl in enumerate(room.glyphs) if gl.used],
            }
        levels_payload[str(lvl_idx)] = rooms_payload

    return {
        "schema_version": SAVE_SCHEMA_VERSION,
        "master_seed": master_seed,
        "current_level_idx": current_level_idx,
        "ritual_mode": normalize_ritual_mode(ritual_mode),
        "difficulty": normalize_difficulty(difficulty),
        "player": {
            "room_coord": list(player.room_coord),
            "x": player.x,
            "y": player.y,
            "facing_x": player.facing_x,
            "facing_y": player.facing_y,
            "secret_doors_revealed": player.secret_doors_revealed,
            "runes": dict(player.runes),
            "score": player.score,
        },
        "loadout": {
            "equipped": dict(loadout.equipped),
            "unlocked": sorted(loadout.unlocked),
            "current_energy": loadout.current_energy,
            "max_energy": loadout.max_energy,
        },
        "levels": levels_payload,
    }


def save_game_to_file(
    path: Path,
    master_seed: int,
    current_level_idx: int,
    levels: dict[int, DungeonLevel],
    player: PlayerSimState,
    loadout: EnergyLoadoutState,
    ritual_mode: str = "normal",
    difficulty: str = DIFFICULTY_DEFAULT,
    is_practice: bool = False,
) -> None:
    if is_practice:
        return
    payload = serialize_run_state(
        master_seed,
        current_level_idx,
        levels,
        player,
        loadout,
        ritual_mode,
        difficulty,
    )
    path.write_text(json.dumps(payload, indent=2), encoding="utf-8")


def restore_run_state(
    payload: dict[str, Any],
    spells_db: dict[str, dict[str, Any]],
    level_configs: list[dict[str, Any]],
) -> tuple[
    int,
    int,
    dict[int, DungeonLevel],
    PlayerSimState,
    EnergyLoadoutState,
    str,
    str,
]:
    """Rebuilds levels, player state, and spell loadout from a saved dictionary.

    Raises ``SaveGameError`` for any structural or type-level problem so callers
    never see raw ``KeyError``/``ValueError``/``JSONDecodeError`` from a slot.
    """
    try:
        if not isinstance(payload, dict):
            raise SaveGameError("save data is not a JSON object")
        if payload.get("schema_version") not in _SUPPORTED_SCHEMA_VERSIONS:
            raise SaveGameError("unsupported save schema version")

        difficulty = normalize_difficulty(payload.get("difficulty"))

        required = ("master_seed", "current_level_idx", "levels", "player", "loadout")
        for key in required:
            if key not in payload:
                raise SaveGameError(f"missing required save key: {key}")

        master_seed = int(payload["master_seed"])
        current_level_idx = int(payload["current_level_idx"])

        levels: dict[int, DungeonLevel] = {
            cfg["level_index"]: generate_dungeon_level(
                level_index=cfg["level_index"],
                master_seed=master_seed,
                grid_w=cfg["grid_w"],
                grid_h=cfg["grid_h"],
            )
            for cfg in level_configs
        }
        if current_level_idx not in levels:
            raise SaveGameError("current_level_idx is out of range")

        levels_data = payload["levels"]
        if not isinstance(levels_data, dict):
            raise SaveGameError("save 'levels' must be an object")
        for lvl_idx, lvl in levels.items():
            rooms_data = levels_data.get(str(lvl_idx), {})
            if not isinstance(rooms_data, dict):
                raise SaveGameError("save 'levels' entry must be an object")
            for (gx, gy), room in lvl.rooms.items():
                rdata = rooms_data.get(f"{gx},{gy}")
                if rdata is None:
                    continue
                if not isinstance(rdata, dict):
                    raise SaveGameError("save room entry must be an object")
                room.explored = bool(rdata.get("visited", rdata["explored"]))
                if room.warlock is not None and rdata["warlock_defeated"] is not None:
                    room.warlock.defeated = bool(rdata["warlock_defeated"])
                dead_gens = set(rdata.get("dead_generators", []))
                for gen in room.generators:
                    if gen.gen_id in dead_gens:
                        gen.alive = False
                        gen.hp = 0.0
                collected_cryst = set(rdata.get("collected_crystals", []))
                for cryst in room.crystals:
                    if cryst.crystal_id in collected_cryst:
                        cryst.collected = True
                used_glyphs = set(rdata.get("used_glyphs", []))
                for idx, gl in enumerate(room.glyphs):
                    if idx in used_glyphs:
                        gl.used = True

        pdata = payload["player"]
        if not isinstance(pdata, dict):
            raise SaveGameError("save 'player' must be an object")
        for key in ("room_coord", "x", "y", "runes", "score"):
            if key not in pdata:
                raise SaveGameError(f"missing required player key: {key}")
        room_coord = pdata["room_coord"]
        if not isinstance(room_coord, (list, tuple)) or len(room_coord) != 2:
            raise SaveGameError("player room_coord must be a pair")
        rx, ry = room_coord
        room_coord_t = (int(rx), int(ry))
        if room_coord_t not in levels[current_level_idx].rooms:
            raise SaveGameError("player room_coord is not in the current level")
        if not isinstance(pdata["runes"], dict):
            raise SaveGameError("player runes must be an object")
        player = PlayerSimState(
            room_coord=room_coord_t,
            x=float(pdata["x"]),
            y=float(pdata["y"]),
            facing_x=float(pdata.get("facing_x", 0.0)),
            facing_y=float(pdata.get("facing_y", -1.0)),
            secret_doors_revealed=bool(pdata.get("secret_doors_revealed", False)),
            runes={k: int(v) for k, v in pdata["runes"].items()},
            score=int(pdata["score"]),
        )

        ldata = payload["loadout"]
        if not isinstance(ldata, dict):
            raise SaveGameError("save 'loadout' must be an object")
        for key in ("equipped", "unlocked", "current_energy", "max_energy"):
            if key not in ldata:
                raise SaveGameError(f"missing required loadout key: {key}")
        loadout = EnergyLoadoutState(
            spells_db=spells_db,
            equipped=dict(ldata["equipped"]),
            unlocked=set(ldata["unlocked"]),
            health_multiplier=tier_for(difficulty).health_multiplier,
        )
        loadout.max_energy = float(ldata["max_energy"])
        loadout.current_energy = float(ldata["current_energy"])

        ritual_mode = normalize_ritual_mode(payload.get("ritual_mode"))
    except SaveGameError:
        raise
    except (KeyError, IndexError, TypeError, ValueError, AttributeError) as exc:
        raise SaveGameError(f"invalid save data: {exc}") from exc

    return (
        master_seed,
        current_level_idx,
        levels,
        player,
        loadout,
        ritual_mode,
        difficulty,
    )


def load_game_from_file(
    path: Path,
    spells_db: dict[str, dict[str, Any]],
    level_configs: list[dict[str, Any]],
) -> tuple[
    int,
    int,
    dict[int, DungeonLevel],
    PlayerSimState,
    EnergyLoadoutState,
    str,
    str,
]:
    try:
        text = path.read_text(encoding="utf-8")
        payload = json.loads(text)
    except (OSError, ValueError) as exc:
        raise SaveGameError(f"could not read save file: {exc}") from exc
    return restore_run_state(payload, spells_db, level_configs)
