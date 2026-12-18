from __future__ import annotations

import random
from collections import deque
from dataclasses import dataclass, field
from typing import Literal

Direction = Literal["N", "S", "E", "W"]
GlyphType = Literal["SORCERY", "POWER", "SEEING", "TRAVEL", "RESET"]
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

GRID_W = 15
GRID_H = 11
TILE = 32.0
GRID_ORIGIN_X = 0.0
GRID_ORIGIN_Y = 4.0  # (PLAYFIELD_H - GRID_H * TILE) / 2
SPINE_COLS = (7, 8)
SPINE_ROWS = (5, 6)
CENTER_CELL = (7, 5)
DOOR_OPEN_CELLS: dict[Direction, tuple[tuple[int, int], ...]] = {
    "N": ((7, 0), (8, 0)),
    "S": ((7, 10), (8, 10)),
    "E": ((14, 5), (14, 6)),
    "W": ((0, 5), (0, 6)),
}

Rect = tuple[float, float, float, float]

# A decoration is ``(kind, x, y)`` in room-local playfield pixels. Kinds are a
# closed set; ``src/render`` dispatches on them. Decorations are visual-only and
# never influence ``wall_rects`` / reachability.
Decoration = tuple[str, float, float]
DECORATION_KINDS: frozenset[str] = frozenset(
    {
        # Wall-mounted fixtures (anchored on the floor-facing side of a wall).
        "sconce",
        "banner",
        "shield",
        "crest",
        "crossed_swords",
        "window_glass",
        "window_slit",
        # Floor / alcove props (anchored on a reachable cell centre).
        "brazier",
        "barrel",
        "bookshelf",
        "pedestal",
        "cauldron",
        "weapon_rack",
        "chest",
        "gargoyle",
        # Multi-tile floor rugs (anchored at the top-left corner of their footprint).
        "carpet_rug_2x2",
        "carpet_runner_h",
        "carpet_runner_v",
    }
)

# Rug footprints in room-local playfield pixels, keyed by decoration kind.
_CARPET_SIZES: dict[str, tuple[float, float]] = {
    "carpet_rug_2x2": (2 * TILE, 2 * TILE),
    "carpet_runner_h": (2 * TILE, TILE),
    "carpet_runner_v": (TILE, 2 * TILE),
}

_WALL_PROP_KINDS: tuple[str, ...] = (
    "shield",
    "crest",
    "crossed_swords",
    "window_glass",
    "window_slit",
)
_FLOOR_PROP_KINDS: tuple[str, ...] = ("cauldron", "weapon_rack", "chest", "gargoyle")
_MAX_DECORATIONS = 16

# Fixed quadrant features (col, row, width, height) so every room always has at
# least one chamber, pillar and alcove regardless of the seed.
_CHAMBERS: tuple[tuple[int, int, int, int], ...] = (
    (2, 1, 3, 3),
    (10, 1, 3, 3),
    (2, 7, 3, 3),
    (10, 7, 3, 3),
)
_BRANCHES: tuple[tuple[int, int, int, int], ...] = (
    (5, 1, 2, 2),
    (9, 1, 1, 2),
    (5, 8, 2, 2),
    (9, 8, 1, 2),
)
_PILLARS: tuple[tuple[int, int], ...] = ((3, 2), (11, 2), (3, 8), (11, 8))
_ALCOVES: tuple[tuple[int, int], ...] = ((1, 2), (13, 2), (1, 8), (13, 8))

_CHAMBER_CELLS: frozenset[tuple[int, int]] = frozenset(
    (c, r)
    for c0, r0, w, h in _CHAMBERS
    for r in range(r0, r0 + h)
    for c in range(c0, c0 + w)
)
_ALCOVE_CELLS: frozenset[tuple[int, int]] = frozenset(_ALCOVES)


@dataclass(slots=True)
class CursedSigil:
    x: float
    y: float
    phase: str = "DORMANT"
    timer: float = 3.6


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
    infinite: bool = False
    cooldown: float = 0.0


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
    attack_cooldown: float = 1.4


@dataclass(slots=True)
class EnemyProjectile:
    x: float
    y: float
    vx: float
    vy: float
    damage: float
    remaining_range: float
    alive: bool = True
    kind: str = "arrow"
    bounces_left: int = 0
    turn_rate: float = 0.0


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
    kind: str = "WIZARD"
    attack_cooldown: float = 1.6
    cast_telegraph: float = 0.0
    move_timer: float = 0.0
    move_dir_x: float = 0.0
    move_dir_y: float = 0.0


@dataclass(slots=True)
class ActiveRuneDrop:
    rune_type: RuneType
    x: float
    y: float
    vx: float
    vy: float
    ttl: float = 10.0
    collected: bool = False
    spell_id: str | None = None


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
    enemy_projectiles: list[EnemyProjectile] = field(default_factory=list)
    wall_rects: list[Rect] = field(default_factory=list)
    decorations: list[Decoration] = field(default_factory=list)
    sigils: list[CursedSigil] = field(default_factory=list)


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


def cell_center(col: int, row: int) -> tuple[float, float]:
    """Return the pixel centre of grid cell ``(col, row)`` in room-local space."""
    return (
        GRID_ORIGIN_X + col * TILE + TILE / 2.0,
        GRID_ORIGIN_Y + row * TILE + TILE / 2.0,
    )


def _cell_for_point(x: float, y: float) -> tuple[int, int]:
    col = int((x - GRID_ORIGIN_X) // TILE)
    row = int((y - GRID_ORIGIN_Y) // TILE)
    return (col, row)


def _point_in_rect(px: float, py: float, rect: Rect) -> bool:
    x, y, w, h = rect
    return x <= px < x + w and y <= py < y + h


def _band_rects(
    grid: list[list[bool]], row: int, y: float, height: float
) -> list[Rect]:
    cols = len(grid[0]) if grid else 0
    rects: list[Rect] = []
    c = 0
    while c < cols:
        if grid[row][c]:
            start = c
            while c < cols and grid[row][c]:
                c += 1
            rects.append((GRID_ORIGIN_X + start * TILE, y, (c - start) * TILE, height))
        else:
            c += 1
    return rects


def build_wall_rects(grid: list[list[bool]]) -> list[Rect]:
    """Merge solid cells into maximal AABBs and append the 4px top/bottom bands."""
    rows = len(grid)
    cols = len(grid[0]) if rows else 0
    consumed = [[False] * cols for _ in range(rows)]
    rects: list[Rect] = []

    for r in range(rows):
        for c in range(cols):
            if not grid[r][c] or consumed[r][c]:
                continue
            w = 0
            while c + w < cols and grid[r][c + w] and not consumed[r][c + w]:
                w += 1
            h = 1
            while r + h < rows and all(
                grid[r + h][c + k] and not consumed[r + h][c + k] for k in range(w)
            ):
                h += 1
            for rr in range(r, r + h):
                for cc in range(c, c + w):
                    consumed[rr][cc] = True
            rects.append(
                (GRID_ORIGIN_X + c * TILE, GRID_ORIGIN_Y + r * TILE, w * TILE, h * TILE)
            )

    if rows:
        if GRID_ORIGIN_Y > 0:
            rects.extend(_band_rects(grid, 0, 0.0, GRID_ORIGIN_Y))
        bottom_y = GRID_ORIGIN_Y + rows * TILE
        bottom_h = PLAYFIELD_H - bottom_y
        if bottom_h > 0:
            rects.extend(_band_rects(grid, rows - 1, bottom_y, bottom_h))

    return rects


def reachable_floor_cells(room: RoomState) -> set[tuple[int, int]]:
    """BFS over floor cells from ``CENTER_CELL`` using ``room.wall_rects``."""

    def is_floor(col: int, row: int) -> bool:
        if not (0 <= col < GRID_W and 0 <= row < GRID_H):
            return False
        cx, cy = cell_center(col, row)
        return not any(_point_in_rect(cx, cy, rect) for rect in room.wall_rects)

    if not is_floor(*CENTER_CELL):
        return set()

    seen: set[tuple[int, int]] = {CENTER_CELL}
    queue: deque[tuple[int, int]] = deque([CENTER_CELL])
    while queue:
        col, row = queue.popleft()
        for dc, dr in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            nxt = (col + dc, row + dr)
            if nxt not in seen and is_floor(*nxt):
                seen.add(nxt)
                queue.append(nxt)
    return seen


def _entity_cells(room: RoomState) -> list[tuple[int, int]]:
    cells = [_cell_for_point(g.x, g.y) for g in room.glyphs]
    cells.extend(_cell_for_point(c.x, c.y) for c in room.crystals)
    cells.extend(_cell_for_point(g.x, g.y) for g in room.generators)
    if room.warlock is not None:
        cells.append(_cell_for_point(room.warlock.x, room.warlock.y))
    return cells


def verify_room_reachability(room: RoomState) -> bool:
    """True when every open door opening and entity sits on a reachable cell."""
    reach = reachable_floor_cells(room)
    if CENTER_CELL not in reach:
        return False
    for direction in room.doors:
        for cell in DOOR_OPEN_CELLS[direction]:
            if cell not in reach:
                return False
    for cell in _entity_cells(room):
        if cell not in reach:
            return False
    return True


def _room_rng(master_seed: int, level_index: int, coord: tuple[int, int]) -> random.Random:
    cx, cy = coord
    mixed = (
        master_seed * 1009
        + level_index * 9176
        + (cx * 0x9E3779B1)
        + (cy * 0x85EBCA77)
    ) & 0xFFFFFFFFFFFF
    return random.Random(mixed)


def _decor_rng(master_seed: int, level_index: int, coord: tuple[int, int]) -> random.Random:
    """A decoration RNG stream distinct from ``_room_rng`` so entities stay stable."""
    cx, cy = coord
    mixed = (
        master_seed * 2203
        + level_index * 7919
        + (cx * 0xC2B2AE35)
        + (cy * 0x85EBCA77)
        + 0x1B2C3D4E
    ) & 0xFFFFFFFFFFFF
    return random.Random(mixed)


def _grid_is_wall(grid: list[list[bool]], col: int, row: int) -> bool:
    if not (0 <= col < GRID_W and 0 <= row < GRID_H):
        return True
    return grid[row][col]


def _wall_faces(
    grid: list[list[bool]], reach: set[tuple[int, int]]
) -> list[tuple[int, int, int, int]]:
    """Sorted ``(wall_col, wall_row, dc, dr)`` faces pointing at reachable floor."""
    faces: list[tuple[int, int, int, int]] = []
    for row in range(GRID_H):
        for col in range(GRID_W):
            if not _grid_is_wall(grid, col, row):
                continue
            for dc, dr in ((0, -1), (0, 1), (-1, 0), (1, 0)):
                if (col + dc, row + dr) in reach:
                    faces.append((col, row, dc, dr))
    faces.sort()
    return faces


def _face_anchor(col: int, row: int, dc: int, dr: int) -> tuple[float, float]:
    cx, cy = cell_center(col, row)
    return (cx + dc * TILE * 0.42, cy + dr * TILE * 0.42)


def _wide_face(
    grid: list[list[bool]],
    reach: set[tuple[int, int]],
    col: int,
    row: int,
    dc: int,
    dr: int,
) -> bool:
    """True when the wall face has >=2 consecutive floor cells along its span."""
    pdx = 1 if dc == 0 else 0
    pdy = 1 if dr == 0 else 0
    for sign in (1, -1):
        cc, rr = col + sign * pdx, row + sign * pdy
        if _grid_is_wall(grid, cc, rr) and (cc + dc, rr + dr) in reach:
            return True
    return False


def _place_decorations(
    room: RoomState, grid: list[list[bool]], rng: random.Random
) -> None:
    """Append deterministic, visual-only decorations to ``room.decorations``.

    Called after ``room.wall_rects`` exists. Wall props are anchored at wall-face
    midpoints (art extends toward the floor); floor props at cell centres. Multi-tile
    rugs are anchored at the top-left corner of their footprint. Every room keeps at
    least one wall fixture and one alcove prop, and the total decoration count stays
    at or below ``_MAX_DECORATIONS``.
    """
    reach = reachable_floor_cells(room)
    if not reach:
        return

    deco: list[Decoration] = []

    def degree(cell: tuple[int, int]) -> int:
        c, r = cell
        return sum((c + dc, r + dr) in reach for dc, dr in ((1, 0), (-1, 0), (0, 1), (0, -1)))

    def _add_rug(kind: str, col: int, row: int) -> None:
        px = GRID_ORIGIN_X + col * TILE
        py = GRID_ORIGIN_Y + row * TILE
        w, h = _CARPET_SIZES[kind]
        if px < 0 or py < 0 or px + w > PLAYFIELD_W or py + h > PLAYFIELD_H:
            return
        deco.append((kind, float(px), float(py)))

    # --- 2x2 chamber rugs anchored at the chosen block's top-left corner.
    for c0, r0, w, h in _CHAMBERS:
        blocks = sorted(
            (c, r)
            for r in range(r0, r0 + h - 1)
            for c in range(c0, c0 + w - 1)
            if all((c + dc, r + dr) in reach for dc in (0, 1) for dr in (0, 1))
        )
        if blocks:
            c, r = blocks[len(blocks) // 2]
            _add_rug("carpet_rug_2x2", c, r)

    # --- A centre-crossroads rug on the spine 2x2 block (else a runner).
    cc, cr = CENTER_CELL
    if all((cc + dc, cr + dr) in reach for dc in (0, 1) for dr in (0, 1)):
        _add_rug("carpet_rug_2x2", cc, cr)
    else:
        _add_rug("carpet_runner_h", cc, cr)

    # --- Branch runners in 2x1 / 1x2 reachable blocks (cap 2, both orientations).
    runners = 0
    for bc0, br0, bw, bh in _BRANCHES:
        if runners >= 2:
            break
        horizontal_blocks = sorted(
            (c, r)
            for r in range(br0, br0 + bh)
            for c in range(bc0, bc0 + bw - 1)
            if (c, r) in reach and (c + 1, r) in reach
        )
        vertical_blocks = sorted(
            (c, r)
            for r in range(br0, br0 + bh - 1)
            for c in range(bc0, bc0 + bw)
            if (c, r) in reach and (c, r + 1) in reach
        )
        if horizontal_blocks:
            c, r = horizontal_blocks[0]
            _add_rug("carpet_runner_h", c, r)
            runners += 1
        elif vertical_blocks:
            c, r = vertical_blocks[0]
            _add_rug("carpet_runner_v", c, r)
            runners += 1

    faces = _wall_faces(grid, reach)

    # --- Banners: one per distinct normal on wide interior faces (cap 1).
    banner_set: set[tuple[int, int, int, int]] = set()
    used_normals: set[tuple[int, int]] = set()
    for col, row, dc, dr in faces:
        if _wide_face(grid, reach, col, row, dc, dr) is False:
            continue
        normal = (dc, dr)
        if normal in used_normals:
            continue
        used_normals.add(normal)
        banner_set.add((col, row, dc, dr))
        ax, ay = _face_anchor(col, row, dc, dr)
        deco.append(("banner", ax, ay))
        if len(banner_set) >= 1:
            break

    # --- Sconces: south-facing wall cells (floor directly below) whose 16x24 sprite
    # stays inside the playfield, every 3rd candidate (cap 1).
    def _sconce_fits(col: int, row: int) -> bool:
        ax, ay = _face_anchor(col, row, 0, 1)
        return ax - 8 >= 0 and ay - 12 >= 0 and ax + 8 <= PLAYFIELD_W and ay + 12 <= PLAYFIELD_H

    sconce_candidates = [
        face
        for face in faces
        if face not in banner_set
        and face[2] == 0
        and face[3] == 1
        and _sconce_fits(face[0], face[1])
    ]
    sconces = sconce_candidates[::3][:1]
    if not sconces and sconce_candidates:
        sconces = sconce_candidates[:1]
    sconce_set: set[tuple[int, int, int, int]] = set(sconces)
    for col, row, dc, dr in sconces:
        ax, ay = _face_anchor(col, row, dc, dr)
        deco.append(("sconce", ax, ay))

    # --- Heraldic / window wall props: only faces with solid, in-bounds span
    # neighbours so art never clips into a door or the room border.
    def _span_solid(col: int, row: int, dc: int, dr: int) -> bool:
        if dc == 0:
            neighbours = ((col - 1, row), (col + 1, row))
        else:
            neighbours = ((col, row - 1), (col, row + 1))
        return all(
            0 <= c < GRID_W and 0 <= r < GRID_H and grid[r][c] for c, r in neighbours
        )

    wall_prop_faces = [
        face
        for face in faces
        if face not in banner_set and face not in sconce_set and _span_solid(*face)
    ]
    wall_kinds = list(_WALL_PROP_KINDS)
    rng.shuffle(wall_kinds)
    for kind in wall_kinds[:2]:
        if not wall_prop_faces:
            break
        face = rng.choice(wall_prop_faces)
        wall_prop_faces.remove(face)
        ax, ay = _face_anchor(*face)
        deco.append((kind, ax, ay))

    # --- Braziers: perpendicular floor corners adjacent to wall (cap 1).
    corners = [
        cell
        for cell in sorted(reach)
        if degree(cell) == 2
        and _is_perpendicular_corner(cell, reach)
    ]
    brazier_cells = corners[:1]
    for cell in brazier_cells:
        bx, by = cell_center(*cell)
        deco.append(("brazier", float(bx), float(by)))

    used_cells: set[tuple[int, int]] = set(brazier_cells)

    # --- Alcove props: barrel + bookshelf from dead-ends, pedestal from a corner.
    dead_ends = [cell for cell in sorted(reach) if degree(cell) == 1]
    alcove_dead = [cell for cell in dead_ends if cell in _ALCOVE_CELLS]
    barrel_pool = [cell for cell in alcove_dead if cell not in used_cells] or [
        cell for cell in dead_ends if cell not in used_cells
    ]
    if barrel_pool:
        cell = rng.choice(barrel_pool)
        used_cells.add(cell)
        bx, by = cell_center(*cell)
        deco.append(("barrel", float(bx), float(by)))
    shelf_pool = [cell for cell in dead_ends if cell not in used_cells]
    if shelf_pool:
        cell = rng.choice(shelf_pool)
        used_cells.add(cell)
        bx, by = cell_center(*cell)
        deco.append(("bookshelf", float(bx), float(by)))
    pedestal_pool = [cell for cell in corners if cell not in used_cells]
    if pedestal_pool:
        cell = rng.choice(pedestal_pool)
        used_cells.add(cell)
        bx, by = cell_center(*cell)
        deco.append(("pedestal", float(bx), float(by)))

    # --- Extra floor props, budgeted so the room never exceeds _MAX_DECORATIONS.
    wall_adjacent = [
        cell
        for cell in sorted(reach)
        if any(_grid_is_wall(grid, cell[0] + dc, cell[1] + dr)
               for dc, dr in ((1, 0), (-1, 0), (0, 1), (0, -1)))
    ]
    chamber_cells = [cell for cell in sorted(reach) if cell in _CHAMBER_CELLS]
    prop_pools: dict[str, list[tuple[int, int]]] = {
        "cauldron": [cell for cell in corners if cell not in used_cells],
        "weapon_rack": [cell for cell in wall_adjacent if cell not in used_cells],
        "chest": [cell for cell in (alcove_dead or dead_ends) if cell not in used_cells],
        "gargoyle": [
            cell for cell in (chamber_cells or corners) if cell not in used_cells
        ],
    }
    floor_kinds = list(_FLOOR_PROP_KINDS)
    rng.shuffle(floor_kinds)
    for kind in floor_kinds:
        if len(deco) >= _MAX_DECORATIONS:
            break
        pool = prop_pools.get(kind, [])
        if not pool:
            continue
        cell = rng.choice(pool)
        used_cells.add(cell)
        for other in prop_pools.values():
            if cell in other:
                other.remove(cell)
        bx, by = cell_center(*cell)
        deco.append((kind, float(bx), float(by)))

    room.decorations.extend(deco[:_MAX_DECORATIONS])


def _is_perpendicular_corner(
    cell: tuple[int, int], reach: set[tuple[int, int]]
) -> bool:
    c, r = cell
    neighbours = [
        (dc, dr) for dc, dr in ((1, 0), (-1, 0), (0, 1), (0, -1)) if (c + dc, r + dr) in reach
    ]
    if len(neighbours) != 2:
        return False
    (ax, ay), (bx, by) = neighbours
    return ax * bx + ay * by == 0


def _add_winding_alcoves(
    grid: list[list[bool]], rng: random.Random, pillars: set[tuple[int, int]]
) -> None:
    for _ in range(rng.randint(0, 3)):
        candidates: list[tuple[int, int]] = []
        for r in range(1, GRID_H - 1):
            for c in range(1, GRID_W - 1):
                if not grid[r][c] or (c, r) in pillars:
                    continue
                if any(
                    not grid[r + dr][c + dc]
                    for dc, dr in ((1, 0), (-1, 0), (0, 1), (0, -1))
                ):
                    candidates.append((c, r))
        if not candidates:
            return
        col, row = rng.choice(candidates)
        grid[row][col] = False


def _carve_room_grid(doors: set[Direction], rng: random.Random) -> list[list[bool]]:
    grid: list[list[bool]] = [[True] * GRID_W for _ in range(GRID_H)]

    def carve(col: int, row: int) -> None:
        if 0 <= col < GRID_W and 0 <= row < GRID_H:
            grid[row][col] = False

    # Spine first: a 2-cell vertical and horizontal corridor through the centre.
    for r in range(1, GRID_H - 1):
        for c in SPINE_COLS:
            carve(c, r)
    for c in range(1, GRID_W - 1):
        for r in SPINE_ROWS:
            carve(c, r)

    # Only open doors become floor; secret doors stay solid stone.
    for direction in doors:
        for c, r in DOOR_OPEN_CELLS[direction]:
            carve(c, r)

    for c0, r0, w, h in _CHAMBERS:
        for r in range(r0, r0 + h):
            for c in range(c0, c0 + w):
                carve(c, r)
    for c0, r0, w, h in _BRANCHES:
        for r in range(r0, r0 + h):
            for c in range(c0, c0 + w):
                carve(c, r)
    for c, r in _ALCOVES:
        carve(c, r)

    # Pillars: re-solidify the centre of each chamber so a wall island remains.
    pillars = set(_PILLARS)
    for c, r in pillars:
        grid[r][c] = True

    _add_winding_alcoves(grid, rng, pillars)
    return grid


def _pick_floor_cell(
    rng: random.Random,
    cells: set[tuple[int, int]],
    preferred: frozenset[tuple[int, int]] | None = None,
    exclude: set[tuple[int, int]] | None = None,
) -> tuple[int, int] | None:
    used = exclude or set()
    ordered = sorted(cell for cell in cells if cell not in used)
    if preferred is not None:
        narrowed = [cell for cell in ordered if cell in preferred]
        if narrowed:
            ordered = narrowed
    if not ordered:
        return None
    return rng.choice(ordered)


def _open_stair_cells(
    room: RoomState, reach: set[tuple[int, int]]
) -> frozenset[tuple[int, int]]:
    # Avoid cells already occupied by decorations/rugs
    deco_cells: set[tuple[int, int]] = set()
    for kind, dx, dy in room.decorations:
        col = int(dx // 32)
        row = int(dy // 32)
        if kind.startswith("rug"):
            for dc in range(3):
                for dr in range(4):
                    deco_cells.add((col + dc, row + dr))
        else:
            deco_cells.add((col, row))
    # Prefer interior chamber cells surrounded on all 4 cardinal sides by walkable floor
    open_cells = frozenset(
        (c, r)
        for (c, r) in reach
        if (c, r) in _CHAMBER_CELLS
        and (c, r) not in deco_cells
        and all((c + dc, r + dr) in reach for dc, dr in ((1, 0), (-1, 0), (0, 1), (0, -1)))
    )
    return open_cells


def _place_glyph(
    room: RoomState,
    glyph_type: GlyphType,
    rng: random.Random,
    reach: set[tuple[int, int]],
    used: set[tuple[int, int]],
) -> None:
    preferred = _open_stair_cells(room, reach) if glyph_type == "TRAVEL" else None
    cell = _pick_floor_cell(rng, reach, preferred=preferred, exclude=used)
    if cell is None:
        return
    used.add(cell)
    x, y = cell_center(*cell)
    room.glyphs.append(FloorGlyph(glyph_type, x=x, y=y))


def _archetypes_for_level(level_index: int) -> tuple[str, ...]:
    """Return a varied, depth-scaled pool of 4-6 enemy archetypes per floor (0..7)."""
    tiers: tuple[tuple[str, ...], ...] = (
        ("skull", "rat", "blob", "bat"),
        ("skull", "rat", "blob", "bat", "blade"),
        ("rat", "blob", "bat", "blade", "archer"),
        ("blob", "bat", "blade", "archer", "wraith"),
        ("bat", "blade", "archer", "wraith", "golem"),
        ("skull", "bat", "blade", "archer", "wraith", "golem"),
        ("skull", "bat", "blade", "archer", "wraith", "golem"),
        ("skull", "bat", "blade", "archer", "wraith", "golem"),
    )
    idx = max(0, min(len(tiers) - 1, int(level_index)))
    return tiers[idx]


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
            if nxt not in rooms:
                continue
            room = rooms[(cx, cy)]
            other = rooms[nxt]
            opp = OPPOSITE_DIR[d]
            # A direction may be at most one kind of door on each side. Skip any
            # edge already open or secret so the two sets stay disjoint.
            if (
                d in room.doors
                or d in room.secret_doors
                or opp in other.doors
                or opp in other.secret_doors
            ):
                continue
            roll = rng.random()
            if roll < 0.16:
                room.doors.add(d)
                other.doors.add(opp)
            elif roll < 0.28:
                room.secret_doors.add(d)
                other.secret_doors.add(opp)

    room_rngs = {coord: _room_rng(master_seed, level_index, coord) for coord in rooms}
    for coord, room in rooms.items():
        grid = _carve_room_grid(room.doors, room_rngs[coord])
        room.wall_rects = build_wall_rects(grid)
        _place_decorations(room, grid, _decor_rng(master_seed, level_index, coord))

    spawn_room = rooms[spawn]
    spawn_rng = room_rngs[spawn]
    spawn_reach = reachable_floor_cells(spawn_room)
    spawn_used: set[tuple[int, int]] = set()
    spawn_glyphs: tuple[GlyphType, ...] = ("SORCERY", "TRAVEL") if level_index > 0 else ("SORCERY",)
    for glyph_type in spawn_glyphs:
        preferred = _open_stair_cells(spawn_room, spawn_reach) if glyph_type == "TRAVEL" else None
        cell = _pick_floor_cell(spawn_rng, spawn_reach, preferred=preferred, exclude=spawn_used)
        if cell is None:
            continue
        spawn_used.add(cell)
        gx, gy = cell_center(*cell)
        spawn_room.glyphs.append(FloorGlyph(glyph_type, x=gx, y=gy))

    archetype_deck = list(_archetypes_for_level(level_index))
    rng.shuffle(archetype_deck)
    archetype_cursor = 0
    non_spawn = [c for c in all_coords if c != spawn]
    rng.shuffle(non_spawn)
    warlock_quota = min(len(non_spawn), 2 + level_index)
    # Ensure the descent TRAVEL room (at index warlock_quota) is a distant room from spawn
    if warlock_quota < len(non_spawn):
        far_candidates = sorted(
            range(warlock_quota, len(non_spawn)),
            key=lambda i: abs(non_spawn[i][0] - spawn[0]) + abs(non_spawn[i][1] - spawn[1]),
            reverse=True,
        )
        far_idx = far_candidates[0]
        non_spawn[warlock_quota], non_spawn[far_idx] = (
            non_spawn[far_idx],
            non_spawn[warlock_quota],
        )
    entity_seq = 1

    for idx, coord in enumerate(non_spawn):
        room = rooms[coord]
        room_rng = room_rngs[coord]
        reach = reachable_floor_cells(room)
        used: set[tuple[int, int]] = set()

        if idx < warlock_quota:
            tier = min(8, level_index + 1 + (idx % 2))
            cell = _pick_floor_cell(room_rng, reach, _CHAMBER_CELLS, used)
            if cell is None:
                cell = _pick_floor_cell(room_rng, reach, exclude=used)
            if cell is not None:
                used.add(cell)
                wx, wy = cell_center(*cell)
                room.warlock = Warlock(
                    warlock_id=entity_seq,
                    name=f"Warlock Tier {tier}",
                    tier=tier,
                    x=wx,
                    y=wy,
                    scramble_swaps=min(12, 3 + tier),
                    ritual_duration=max(10.0, 22.0 - tier * 1.2),
                    kind="WIZARD" if tier < 4 else "NECROMANCER",
                )
                entity_seq += 1
        elif idx == warlock_quota:
            _place_glyph(room, "TRAVEL", room_rng, reach, used)
        elif idx == warlock_quota + 1:
            _place_glyph(room, "SEEING", room_rng, reach, used)
        elif idx == warlock_quota + 2:
            _place_glyph(room, "SORCERY", room_rng, reach, used)
        else:
            if rng.random() < 0.30:
                _place_glyph(room, "POWER", room_rng, reach, used)

        nest_count = 1 + (1 if rng.random() < 0.35 + level_index * 0.05 else 0)
        for _ in range(nest_count):
            cell = _pick_floor_cell(room_rng, reach, _CHAMBER_CELLS, used)
            if cell is None:
                cell = _pick_floor_cell(room_rng, reach, exclude=used)
            if cell is None:
                break
            used.add(cell)
            gx, gy = cell_center(*cell)
            hp = 45.0 + level_index * 15.0
            chosen_archetype = archetype_deck[archetype_cursor % len(archetype_deck)]
            archetype_cursor += 1
            if archetype_cursor % len(archetype_deck) == 0:
                rng.shuffle(archetype_deck)
            room.generators.append(
                WeaponGenerator(
                    gen_id=entity_seq,
                    x=gx,
                    y=gy,
                    hp=hp,
                    max_hp=hp,
                    spawn_archetype=chosen_archetype,
                    spawn_interval=max(2.2, 4.8 - level_index * 0.25),
                    spawn_timer=rng.uniform(0.5, 2.0),
                )
            )
            entity_seq += 1

        if rng.random() < 0.65:
            cell = _pick_floor_cell(room_rng, reach, _ALCOVE_CELLS, used)
            if cell is None:
                cell = _pick_floor_cell(room_rng, reach, exclude=used)
            if cell is not None:
                used.add(cell)
                cx_, cy_ = cell_center(*cell)
                room.crystals.append(
                    EnergyCrystal(
                        crystal_id=entity_seq,
                        x=cx_,
                        y=cy_,
                        energy_value=30.0 + level_index * 5.0,
                    )
                )
                entity_seq += 1

        if level_index >= 2:
            chance = min(0.65, 0.35 + 0.05 * (level_index - 2))
            if room_rng.random() < chance:
                cell = _pick_floor_cell(room_rng, reach, exclude=used)
                if cell is not None:
                    used.add(cell)
                    sx, sy = cell_center(*cell)
                    room.sigils.append(CursedSigil(x=sx, y=sy))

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
