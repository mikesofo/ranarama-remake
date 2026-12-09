from __future__ import annotations

import random
from collections import deque
from dataclasses import dataclass, field
from typing import Literal

Direction = Literal["N", "S", "E", "W"]
GlyphType = Literal["SORCERY", "POWER", "SEEING", "TRAVEL"]
RuneType = Literal["RED", "BLUE", "GREEN", "GOLD"]

OPPOSITE_DIR: dict[Direction, Direction] = {"N": "S", "S": "N", "E": "W", "W": "E"}
DIR_DELTA: dict[Direction, tuple[int, int]] = {
    "N": (0, -1),
    "S": (0, 1),
    "E": (1, 0),
    "W": (-1, 0),
}

PLAYFIELD_W = 480.0
PLAYFIELD_H = 360.0
WALL_MARGIN = 24.0


@dataclass(slots=True)
class FloorGlyph:
    glyph_type: GlyphType
    x: float
    y: float
    used: bool = False


@dataclass(slots=True)
class EnergyCrystal:
    crystal_id: int
    x: float
    y: float
    energy_value: float = 35.0
    collected: bool = False


@dataclass(slots=True)
class WeaponGenerator:
    gen_id: int
    x: float
    y: float
    hp: float
    max_hp: float
    spawn_archetype: str = "skull"
    spawn_interval: float = 4.0
    spawn_timer: float = 2.0
    alive: bool = True


@dataclass(slots=True)
class Minion:
    minion_id: int
    archetype: str
    x: float
    y: float
    vx: float
    vy: float
    hp: float
    damage: float
    speed: float
    alive: bool = True


@dataclass(slots=True)
class Warlock:
    warlock_id: int
    name: str
    tier: int
    x: float
    y: float
    scramble_swaps: int
    ritual_duration: float
    defeated: bool = False


@dataclass(slots=True)
class ActiveRuneDrop:
    rune_type: RuneType
    x: float
    y: float
    vx: float
    vy: float
    ttl: float = 10.0
    collected: bool = False


@dataclass(slots=True)
class RoomState:
    coord: tuple[int, int]
    doors: set[Direction] = field(default_factory=set)
    secret_doors: set[Direction] = field(default_factory=set)
    explored: bool = False
    glyphs: list[FloorGlyph] = field(default_factory=list)
    crystals: list[EnergyCrystal] = field(default_factory=list)
    generators: list[WeaponGenerator] = field(default_factory=list)
    minions: list[Minion] = field(default_factory=list)
    warlock: Warlock | None = None
    active_runes: list[ActiveRuneDrop] = field(default_factory=list)


@dataclass(slots=True)
class DungeonLevel:
    level_index: int
    grid_w: int
    grid_h: int
    spawn_coord: tuple[int, int]
    rooms: dict[tuple[int, int], RoomState]

    @property
    def remaining_warlocks(self) -> int:
        return sum(
            1
            for r in self.rooms.values()
            if r.warlock is not None and not r.warlock.defeated
        )


def generate_dungeon_level(
    level_index: int,
    master_seed: int,
    grid_w: int = 6,
    grid_h: int = 6,
) -> DungeonLevel:
    """Deterministically builds a connected dungeon level with verified paths."""
    rng = random.Random(master_seed * 1009 + level_index * 9176)
    target_rooms = min(grid_w * grid_h, 14 + level_index * 3)

    spawn = (grid_w // 2, grid_h // 2)
    rooms: dict[tuple[int, int], RoomState] = {
        spawn: RoomState(coord=spawn, explored=True)
    }

    frontier: list[tuple[int, int]] = [spawn]
    while len(rooms) < target_rooms and frontier:
        curr = rng.choice(frontier)
        cx, cy = curr
        candidates: list[tuple[Direction, tuple[int, int]]] = []
        for d, (dx, dy) in DIR_DELTA.items():
            nx, ny = cx + dx, cy + dy
            if 0 <= nx < grid_w and 0 <= ny < grid_h and (nx, ny) not in rooms:
                candidates.append((d, (nx, ny)))

        if not candidates:
            frontier.remove(curr)
            continue

        direction, nxt = rng.choice(candidates)
        rooms[nxt] = RoomState(coord=nxt)
        rooms[curr].doors.add(direction)
        rooms[nxt].doors.add(OPPOSITE_DIR[direction])
        frontier.append(nxt)

    all_coords = list(rooms.keys())
    for cx, cy in all_coords:
        for d, (dx, dy) in DIR_DELTA.items():
            nxt = (cx + dx, cy + dy)
            if nxt in rooms and d not in rooms[(cx, cy)].doors:
                roll = rng.random()
                if roll < 0.16:
                    rooms[(cx, cy)].doors.add(d)
                    rooms[nxt].doors.add(OPPOSITE_DIR[d])
                elif roll < 0.28:
                    rooms[(cx, cy)].secret_doors.add(d)
                    rooms[nxt].secret_doors.add(OPPOSITE_DIR[d])

    rooms[spawn].glyphs.append(FloorGlyph("SORCERY", x=160.0, y=180.0))
    rooms[spawn].glyphs.append(FloorGlyph("TRAVEL", x=320.0, y=180.0))

    non_spawn = [c for c in all_coords if c != spawn]
    rng.shuffle(non_spawn)

    warlock_quota = min(len(non_spawn), 2 + level_index)
    entity_seq = 1

    for idx, coord in enumerate(non_spawn):
        room = rooms[coord]
        if idx < warlock_quota:
            tier = min(8, level_index + 1 + (idx % 2))
            room.warlock = Warlock(
                warlock_id=entity_seq,
                name=f"Warlock Tier {tier}",
                tier=tier,
                x=PLAYFIELD_W * 0.5,
                y=PLAYFIELD_H * 0.45,
                scramble_swaps=min(12, 3 + tier),
                ritual_duration=max(10.0, 22.0 - tier * 1.2),
            )
            entity_seq += 1
        elif idx == warlock_quota:
            room.glyphs.append(FloorGlyph("SEEING", x=PLAYFIELD_W * 0.5, y=PLAYFIELD_H * 0.5))
        elif idx == warlock_quota + 1:
            room.glyphs.append(FloorGlyph("SORCERY", x=PLAYFIELD_W * 0.5, y=PLAYFIELD_H * 0.5))
        else:
            if rng.random() < 0.30:
                room.glyphs.append(FloorGlyph("POWER", x=PLAYFIELD_W * 0.5, y=PLAYFIELD_H * 0.5))

        nest_count = 1 + (1 if rng.random() < 0.35 + level_index * 0.05 else 0)
        corners = [
            (96.0, 84.0),
            (PLAYFIELD_W - 96.0, 84.0),
            (96.0, PLAYFIELD_H - 84.0),
            (PLAYFIELD_W - 96.0, PLAYFIELD_H - 84.0),
        ]
        rng.shuffle(corners)
        for n_idx in range(nest_count):
            gx, gy = corners[n_idx]
            hp = 45.0 + level_index * 15.0
            room.generators.append(
                WeaponGenerator(
                    gen_id=entity_seq,
                    x=gx,
                    y=gy,
                    hp=hp,
                    max_hp=hp,
                    spawn_archetype=rng.choice(["skull", "blob", "blade"]),
                    spawn_interval=max(2.2, 4.8 - level_index * 0.25),
                    spawn_timer=rng.uniform(0.5, 2.0),
                )
            )
            entity_seq += 1

        if rng.random() < 0.65:
            room.crystals.append(
                EnergyCrystal(
                    crystal_id=entity_seq,
                    x=rng.uniform(110.0, PLAYFIELD_W - 110.0),
                    y=rng.uniform(90.0, PLAYFIELD_H - 90.0),
                    energy_value=30.0 + level_index * 5.0,
                )
            )
            entity_seq += 1

    return DungeonLevel(
        level_index=level_index,
        grid_w=grid_w,
        grid_h=grid_h,
        spawn_coord=spawn,
        rooms=rooms,
    )


def verify_level_connectivity(level: DungeonLevel) -> bool:
    """BFS check confirming every room is reachable from spawn_coord."""
    if level.spawn_coord not in level.rooms:
        return False
    visited: set[tuple[int, int]] = {level.spawn_coord}
    queue: deque[tuple[int, int]] = deque([level.spawn_coord])
    while queue:
        cx, cy = queue.popleft()
        room = level.rooms[(cx, cy)]
        for d in room.doors:
            dx, dy = DIR_DELTA[d]
            nxt = (cx + dx, cy + dy)
            if nxt in level.rooms and nxt not in visited:
                visited.add(nxt)
                queue.append(nxt)
    return len(visited) == len(level.rooms)
