from __future__ import annotations

from dataclasses import dataclass

from src.core.dungeon_gen import DIR_DELTA

_DIR_ORDER: dict[str, int] = {"N": 0, "S": 1, "E": 2, "W": 3}


@dataclass(frozen=True, slots=True)
class MinimapRoom:
    coord: tuple[int, int]
    visited: bool
    cleared_warlock: bool
    current: bool
    unvisited_exit_dirs: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class MinimapView:
    level_index: int
    grid_w: int
    grid_h: int
    rooms: tuple[MinimapRoom, ...]
    travel_glyphs: tuple[tuple[float, float], ...]


def _unvisited_exit_dirs(level, room) -> tuple[str, ...]:
    dirs: list[str] = []
    cx, cy = room.coord
    for direction in room.doors:
        dx, dy = DIR_DELTA[direction]
        neighbour = level.rooms.get((cx + dx, cy + dy))
        if neighbour is not None and not neighbour.explored:
            dirs.append(direction)
    dirs.sort(key=lambda d: _DIR_ORDER.get(d, len(_DIR_ORDER)))
    return tuple(dirs)


def build_minimap(level, current_coord: tuple[int, int]) -> MinimapView:
    """Builds a pure, deterministic view of the rooms the player has explored."""
    rooms: list[MinimapRoom] = []
    travel_glyphs: list[tuple[float, float]] = []
    for coord in sorted(level.rooms):
        room = level.rooms[coord]
        if not room.explored:
            continue
        cleared = room.warlock is not None and room.warlock.defeated
        rooms.append(
            MinimapRoom(
                coord=coord,
                visited=True,
                cleared_warlock=cleared,
                current=coord == current_coord,
                unvisited_exit_dirs=_unvisited_exit_dirs(level, room),
            )
        )
        for glyph in room.glyphs:
            if glyph.glyph_type == "TRAVEL":
                travel_glyphs.append((glyph.x, glyph.y))

    return MinimapView(
        level_index=level.level_index,
        grid_w=level.grid_w,
        grid_h=level.grid_h,
        rooms=tuple(rooms),
        travel_glyphs=tuple(sorted(travel_glyphs)),
    )
