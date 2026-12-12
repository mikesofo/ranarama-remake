"""PyGame-free mechanics for the Practice Chamber sandbox."""

from __future__ import annotations

from typing import TYPE_CHECKING

from src.core.dungeon_gen import (
    CENTER_CELL,
    GRID_ORIGIN_X,
    GRID_ORIGIN_Y,
    TILE,
    DungeonLevel,
    EnergyCrystal,
    FloorGlyph,
    RoomState,
    WeaponGenerator,
    cell_center,
    reachable_floor_cells,
)
from src.core.energy_system import DEFAULT_LOADOUT
from src.core.practice import PRACTICE_SPAWN_INTERVAL_MIN, practice_runes

if TYPE_CHECKING:
    from src.core.energy_system import EnergyLoadoutState
    from src.systems.combat_sim import PlayerSimState

_WHEEL_CATEGORIES: tuple[str, ...] = ("power", "offensive", "defensive", "effect")
_PRACTICE_HEAL_ENERGY = 35.0
_PRACTICE_SPAWNER_HP = 100000.0


def _cell_for_point(x: float, y: float) -> tuple[int, int]:
    return (
        int((x - GRID_ORIGIN_X) // TILE),
        int((y - GRID_ORIGIN_Y) // TILE),
    )


def _occupied_cells(room: RoomState) -> set[tuple[int, int]]:
    cells = {_cell_for_point(g.x, g.y) for g in room.glyphs}
    cells.update(_cell_for_point(c.x, c.y) for c in room.crystals)
    cells.update(_cell_for_point(g.x, g.y) for g in room.generators)
    if room.warlock is not None:
        cells.add(_cell_for_point(room.warlock.x, room.warlock.y))
    return cells


def _first_free_cell(
    reach: set[tuple[int, int]], occupied: set[tuple[int, int]]
) -> tuple[int, int] | None:
    for cell in sorted(reach):
        if cell not in occupied:
            occupied.add(cell)
            return cell
    return None


def setup_practice_room(level: DungeonLevel, spawn_coord: tuple[int, int]) -> None:
    """Dress the spawn room with a Sorcery glyph, heal pedestals and a RESET glyph."""
    room = level.rooms.get(spawn_coord)
    if room is None:
        return
    reach = reachable_floor_cells(room)
    if not reach:
        return

    room.glyphs = [g for g in room.glyphs if g.glyph_type != "SORCERY"]
    room.minions.clear()
    occupied = _occupied_cells(room)
    occupied.add(CENTER_CELL)

    col, row = CENTER_CELL
    adjacent = [
        (col + dc, row + dr)
        for dc, dr in ((1, 0), (-1, 0), (0, 1), (0, -1))
        if (col + dc, row + dr) in reach
    ]
    sorcery_cell = _first_free_cell(set(adjacent), occupied)
    if sorcery_cell is None:
        sorcery_cell = _first_free_cell(reach, occupied)
    if sorcery_cell is not None:
        gx, gy = cell_center(*sorcery_cell)
        room.glyphs.append(FloorGlyph("SORCERY", x=gx, y=gy))

    next_crystal_id = max((c.crystal_id for c in room.crystals), default=0) + 1
    for _ in range(2):
        cell = _first_free_cell(reach, occupied)
        if cell is None:
            break
        cx, cy = cell_center(*cell)
        room.crystals.append(
            EnergyCrystal(
                crystal_id=next_crystal_id,
                x=cx,
                y=cy,
                energy_value=_PRACTICE_HEAL_ENERGY,
                infinite=True,
            )
        )
        next_crystal_id += 1

    reset_cell = _first_free_cell(reach, occupied)
    if reset_cell is not None:
        rx, ry = cell_center(*reset_cell)
        room.glyphs.append(FloorGlyph("RESET", x=rx, y=ry))

    if not any(gen.alive for gen in room.generators):
        spawner_cell = _first_free_cell(reach, occupied)
        if spawner_cell is not None:
            sx, sy = cell_center(*spawner_cell)
            room.generators.append(
                WeaponGenerator(
                    gen_id=max((g.gen_id for g in room.generators), default=0) + 1,
                    x=sx,
                    y=sy,
                    hp=_PRACTICE_SPAWNER_HP,
                    max_hp=_PRACTICE_SPAWNER_HP,
                    spawn_archetype="skull",
                    spawn_interval=PRACTICE_SPAWN_INTERVAL_MIN,
                    spawn_timer=PRACTICE_SPAWN_INTERVAL_MIN,
                )
            )


def reset_practice_run(
    player: PlayerSimState, loadout: EnergyLoadoutState
) -> None:
    """Restore practice stock: 200 of every rune, baseline spells and full energy."""
    player.runes = practice_runes()
    loadout.equipped = dict(DEFAULT_LOADOUT)
    loadout.unlocked = set(DEFAULT_LOADOUT.values())
    loadout.game_over = False
    power = loadout.spells_db[DEFAULT_LOADOUT["power"]]
    loadout.max_energy = float(power["power_capacity"]) * loadout.health_multiplier
    loadout.current_energy = loadout.max_energy


def practice_spell_wheel(spells_db: dict[str, dict]) -> list[str]:
    """Flat 32-entry wheel ordered category-major, tier-minor."""
    wheel: list[str] = []
    for category in _WHEEL_CATEGORIES:
        spells = [s for s in spells_db.values() if s.get("category") == category]
        spells.sort(key=lambda spell: int(spell.get("tier", 0)))
        wheel.extend(str(spell["id"]) for spell in spells)
    return wheel


def cycle_practice_spell(
    loadout: EnergyLoadoutState,
    spells_db: dict[str, dict],
    index: int,
    delta: int,
) -> int:
    """Move ``index`` by ``delta`` around the wheel and equip that spell immediately."""
    wheel = practice_spell_wheel(spells_db)
    if not wheel:
        return 0
    new_index = (index + delta) % len(wheel)
    loadout.equip_spell(wheel[new_index])
    return new_index
