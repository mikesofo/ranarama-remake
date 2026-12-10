from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from src.core.dungeon_gen import DungeonLevel, generate_dungeon_level
from src.core.energy_system import EnergyLoadoutState
from src.systems.combat_sim import PlayerSimState
from src.systems.ritual_combat import normalize_ritual_mode

DEFAULT_SAVE_PATH = Path("savegame_ranarama.json")


def serialize_run_state(
    master_seed: int,
    current_level_idx: int,
    levels: dict[int, DungeonLevel],
    player: PlayerSimState,
    loadout: EnergyLoadoutState,
    ritual_mode: str = "normal",
) -> dict[str, Any]:
    """Serializes the complete active game run into a JSON-compatible dictionary."""
    levels_payload: dict[str, Any] = {}
    for lvl_idx, lvl in levels.items():
        rooms_payload: dict[str, Any] = {}
        for (gx, gy), room in lvl.rooms.items():
            key = f"{gx},{gy}"
            rooms_payload[key] = {
                "explored": room.explored,
                "warlock_defeated": room.warlock.defeated if room.warlock is not None else None,
                "dead_generators": [g.gen_id for g in room.generators if not g.alive],
                "collected_crystals": [c.crystal_id for c in room.crystals if c.collected],
                "used_glyphs": [idx for idx, gl in enumerate(room.glyphs) if gl.used],
            }
        levels_payload[str(lvl_idx)] = rooms_payload

    return {
        "schema_version": 2,
        "master_seed": master_seed,
        "current_level_idx": current_level_idx,
        "ritual_mode": normalize_ritual_mode(ritual_mode),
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
) -> None:
    payload = serialize_run_state(
        master_seed, current_level_idx, levels, player, loadout, ritual_mode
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
]:
    """Rebuilds levels, player state, and spell loadout from a saved dictionary."""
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

    levels_data: dict[str, Any] = payload["levels"]
    for lvl_idx, lvl in levels.items():
        rooms_data = levels_data.get(str(lvl_idx), {})
        for (gx, gy), room in lvl.rooms.items():
            rdata = rooms_data.get(f"{gx},{gy}")
            if rdata is None:
                continue
            room.explored = bool(rdata["explored"])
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
    rx, ry = pdata["room_coord"]
    player = PlayerSimState(
        room_coord=(int(rx), int(ry)),
        x=float(pdata["x"]),
        y=float(pdata["y"]),
        facing_x=float(pdata.get("facing_x", 0.0)),
        facing_y=float(pdata.get("facing_y", -1.0)),
        secret_doors_revealed=bool(pdata.get("secret_doors_revealed", False)),
        runes={k: int(v) for k, v in pdata["runes"].items()},  # type: ignore[misc]
        score=int(pdata["score"]),
    )

    ldata = payload["loadout"]
    loadout = EnergyLoadoutState(
        spells_db=spells_db,
        equipped=dict(ldata["equipped"]),  # type: ignore[arg-type]
        unlocked=set(ldata["unlocked"]),
    )
    loadout.max_energy = float(ldata["max_energy"])
    loadout.current_energy = float(ldata["current_energy"])

    ritual_mode = normalize_ritual_mode(payload.get("ritual_mode"))
    return master_seed, current_level_idx, levels, player, loadout, ritual_mode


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
]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    return restore_run_state(payload, spells_db, level_configs)
