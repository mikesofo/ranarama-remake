from __future__ import annotations

import pathlib

from src.core import dungeon_gen as dg
from src.core.dungeon_gen import generate_dungeon_level, verify_level_connectivity


def _cell_in_wall(room: dg.RoomState, col: int, row: int) -> bool:
    cx, cy = dg.cell_center(col, row)
    return any(dg._point_in_rect(cx, cy, rect) for rect in room.wall_rects)


def test_dungeon_generation_is_deterministic_and_connected() -> None:
    lvl_a = generate_dungeon_level(level_index=0, master_seed=1987)
    lvl_b = generate_dungeon_level(level_index=0, master_seed=1987)

    assert verify_level_connectivity(lvl_a) is True
    assert set(lvl_a.rooms.keys()) == set(lvl_b.rooms.keys())
    for coord in lvl_a.rooms:
        assert lvl_a.rooms[coord].doors == lvl_b.rooms[coord].doors


def test_all_eight_levels_have_warlocks_and_glyphs() -> None:
    for idx in range(8):
        lvl = generate_dungeon_level(level_index=idx, master_seed=42)
        assert verify_level_connectivity(lvl) is True
        assert lvl.remaining_warlocks >= 2
        all_glyphs = [g.glyph_type for r in lvl.rooms.values() for g in r.glyphs]
        assert "SORCERY" in all_glyphs
        assert "TRAVEL" in all_glyphs
        assert "SEEING" in all_glyphs


def test_wall_rects_are_deterministic_non_empty_and_in_bounds() -> None:
    lvl_a = generate_dungeon_level(level_index=0, master_seed=1987)
    lvl_b = generate_dungeon_level(level_index=0, master_seed=1987)
    for coord, room in lvl_a.rooms.items():
        assert room.wall_rects, f"room {coord} has empty wall_rects"
        assert room.wall_rects == lvl_b.rooms[coord].wall_rects
        for x, y, w, h in room.wall_rects:
            assert w > 0 and h > 0
            assert 0.0 <= x and x + w <= dg.PLAYFIELD_W
            assert 0.0 <= y and y + h <= dg.PLAYFIELD_H


def test_grid_constants_and_two_cell_spine() -> None:
    assert (dg.GRID_W, dg.GRID_H, dg.TILE) == (15, 11, 32.0)
    assert dg.SPINE_COLS == (7, 8)
    assert dg.SPINE_ROWS == (5, 6)
    assert dg.CENTER_CELL == (7, 5)
    assert dg.cell_center(7, 5) == (240.0, 180.0)

    lvl = generate_dungeon_level(level_index=0, master_seed=1987)
    spine_cells = (
        (7, 5), (8, 5), (7, 6), (8, 6),  # crossroads
        (7, 1), (8, 1),                  # vertical corridor
        (1, 5), (1, 6),                  # horizontal corridor
    )
    for room in lvl.rooms.values():
        for cell in spine_cells:
            assert not _cell_in_wall(room, *cell), f"{cell} should be floor in {room.coord}"


def test_open_doors_and_center_are_floor() -> None:
    lvl = generate_dungeon_level(level_index=0, master_seed=1987)
    for room in lvl.rooms.values():
        cells = [dg.CENTER_CELL]
        for direction in room.doors:
            cells.extend(dg.DOOR_OPEN_CELLS[direction])
        for col, row in cells:
            assert not _cell_in_wall(room, col, row)


def test_every_room_has_pillar_alcove_and_chamber() -> None:
    for level_index, master_seed in ((0, 1987), (3, 42), (7, 7)):
        lvl = generate_dungeon_level(level_index=level_index, master_seed=master_seed)
        for room in lvl.rooms.values():
            reach = dg.reachable_floor_cells(room)

            pillars = [
                (c, r)
                for r in range(1, dg.GRID_H - 1)
                for c in range(1, dg.GRID_W - 1)
                if _cell_in_wall(room, c, r)
                and all(
                    (c + dc, r + dr) in reach
                    for dc, dr in ((1, 0), (-1, 0), (0, 1), (0, -1))
                )
            ]
            assert pillars, f"no pillar in {room.coord}"

            alcoves = [
                (c, r)
                for c, r in reach
                if sum(
                    (c + dc, r + dr) in reach
                    for dc, dr in ((1, 0), (-1, 0), (0, 1), (0, -1))
                )
                == 1
            ]
            assert alcoves, f"no alcove in {room.coord}"

            chambers = [
                (c, r)
                for c, r in reach
                if (c + 1, r) in reach
                and (c, r + 1) in reach
                and (c + 1, r + 1) in reach
            ]
            assert chambers, f"no chamber in {room.coord}"


def test_reachability_holds_for_all_rooms_all_levels() -> None:
    for level_index in range(8):
        for master_seed in (42, 1987, 7):
            lvl = generate_dungeon_level(level_index=level_index, master_seed=master_seed)
            for room in lvl.rooms.values():
                assert dg.verify_room_reachability(room) is True


def test_doors_and_secret_doors_are_disjoint() -> None:
    for level_index in range(8):
        for master_seed in (0, 7, 42, 1987, 12345):
            lvl = generate_dungeon_level(level_index=level_index, master_seed=master_seed)
            for coord, room in lvl.rooms.items():
                overlap = room.doors & room.secret_doors
                assert not overlap, (
                    f"room {coord} (level {level_index}, seed {master_seed}) lists "
                    f"{sorted(overlap)} as both open and secret"
                )


def test_secret_door_cells_stay_solid() -> None:
    for level_index in range(8):
        for master_seed in (0, 42, 1987):
            lvl = generate_dungeon_level(level_index=level_index, master_seed=master_seed)
            for room in lvl.rooms.values():
                for direction in room.secret_doors:
                    for col, row in dg.DOOR_OPEN_CELLS[direction]:
                        assert _cell_in_wall(room, col, row), (
                            f"secret {direction} opening ({col},{row}) is carved in "
                            f"room {room.coord} (level {level_index}, seed {master_seed})"
                        )


def _door_opening_rect(direction: str) -> tuple[float, float, float, float]:
    cells = dg.DOOR_OPEN_CELLS[direction]
    xs = [dg.GRID_ORIGIN_X + col * dg.TILE for col, _ in cells]
    ys = [dg.GRID_ORIGIN_Y + row * dg.TILE for _, row in cells]
    min_x, min_y = min(xs), min(ys)
    return (min_x, min_y, max(xs) + dg.TILE - min_x, max(ys) + dg.TILE - min_y)


def _rects_overlap(a: tuple[float, float, float, float], b: tuple[float, float, float, float]) -> bool:
    ax, ay, aw, ah = a
    bx, by, bw, bh = b
    return min(ax + aw, bx + bw) > max(ax, bx) and min(ay + ah, by + bh) > max(ay, by)


def test_wall_rects_do_not_intersect_open_door_cells() -> None:
    for level_index in range(8):
        for master_seed in (0, 42, 1987):
            lvl = generate_dungeon_level(level_index=level_index, master_seed=master_seed)
            for room in lvl.rooms.values():
                for direction in room.doors:
                    opening = _door_opening_rect(direction)
                    for rect in room.wall_rects:
                        assert not _rects_overlap(rect, opening), (
                            f"wall rect {rect} blocks open {direction} door in "
                            f"room {room.coord} (level {level_index}, seed {master_seed})"
                        )


def test_wall_rects_are_non_overlapping() -> None:
    for level_index in range(8):
        for master_seed in (0, 42, 1987):
            lvl = generate_dungeon_level(level_index=level_index, master_seed=master_seed)
            for room in lvl.rooms.values():
                rects = room.wall_rects
                for i, a in enumerate(rects):
                    for b in rects[i + 1:]:
                        assert not _rects_overlap(a, b), (
                            f"overlapping wall rects {a} and {b} in room {room.coord} "
                            f"(level {level_index}, seed {master_seed})"
                        )


def test_all_open_doors_and_entities_are_bfs_reachable() -> None:
    for level_index in range(8):
        for master_seed in (42, 1987):
            lvl = generate_dungeon_level(level_index=level_index, master_seed=master_seed)
            for room in lvl.rooms.values():
                reach = dg.reachable_floor_cells(room)
                assert dg.CENTER_CELL in reach
                for direction in room.doors:
                    for cell in dg.DOOR_OPEN_CELLS[direction]:
                        assert cell in reach, (
                            f"{direction} door cell {cell} unreachable in room {room.coord}"
                        )
                for cell in dg._entity_cells(room):
                    assert cell in reach, (
                        f"entity cell {cell} unreachable in room {room.coord}"
                    )


def test_core_has_no_pygame_import() -> None:
    core_dir = pathlib.Path(dg.__file__).parent
    for source in core_dir.glob("*.py"):
        text = source.read_text(encoding="utf-8")
        assert "import pygame" not in text, f"pygame leaked into {source.name}"


def _decoration_rooms():
    for level_index in (0, 3, 7):
        for master_seed in (42, 1987, 7):
            lvl = generate_dungeon_level(level_index=level_index, master_seed=master_seed)
            for coord, room in lvl.rooms.items():
                yield level_index, master_seed, coord, room


def test_decorations_are_deterministic() -> None:
    for level_index, master_seed in ((0, 1987), (5, 42)):
        lvl_a = generate_dungeon_level(level_index, master_seed)
        lvl_b = generate_dungeon_level(level_index, master_seed)
        for coord in lvl_a.rooms:
            assert lvl_a.rooms[coord].decorations == lvl_b.rooms[coord].decorations, (
                f"decorations differ for room {coord} (level {level_index}, seed {master_seed})"
            )


def test_decoration_kinds_and_bounds() -> None:
    for level_index, master_seed, coord, room in _decoration_rooms():
        for kind, x, y in room.decorations:
            assert kind in dg.DECORATION_KINDS, f"bad kind {kind} in {coord}"
            assert 0.0 <= x < dg.PLAYFIELD_W, f"x out of bounds in {coord}: {x}"
            assert 0.0 <= y < dg.PLAYFIELD_H, f"y out of bounds in {coord}: {y}"


def test_every_room_has_a_wall_fixture() -> None:
    for level_index, master_seed, coord, room in _decoration_rooms():
        kinds = {kind for kind, _, _ in room.decorations}
        assert kinds & {"sconce", "banner"}, (
            f"room {coord} (level {level_index}, seed {master_seed}) lacks a wall fixture"
        )


def test_chambers_have_carpets_and_alcoves_have_props() -> None:
    for level_index, master_seed, coord, room in _decoration_rooms():
        kinds = [kind for kind, _, _ in room.decorations]
        assert any(k.startswith("carpet_") for k in kinds), f"no carpet in {coord}"
        assert kinds.count("barrel") + kinds.count("bookshelf") + kinds.count("pedestal") >= 1, (
            f"no alcove prop in {coord} (level {level_index}, seed {master_seed})"
        )


def test_clearing_decorations_is_non_blocking() -> None:
    lvl = generate_dungeon_level(level_index=0, master_seed=1987)
    for room in lvl.rooms.values():
        assert room.decorations, "expected decorations to exist"
        walls_before = list(room.wall_rects)
        reach_before = dg.reachable_floor_cells(room)
        verify_before = dg.verify_room_reachability(room)
        room.decorations.clear()
        assert room.wall_rects == walls_before
        assert dg.reachable_floor_cells(room) == reach_before
        assert dg.verify_room_reachability(room) == verify_before


def test_decorations_do_not_perturb_entity_placement(monkeypatch) -> None:
    def _entities(level):
        out = {}
        for coord, room in level.rooms.items():
            out[coord] = (
                sorted((g.glyph_type, g.x, g.y) for g in room.glyphs),
                sorted((c.x, c.y) for c in room.crystals),
                sorted((g.x, g.y) for g in room.generators),
                None
                if room.warlock is None
                else (room.warlock.x, room.warlock.y, room.warlock.tier),
            )
        return out

    with_decor = generate_dungeon_level(level_index=3, master_seed=1987)
    monkeypatch.setattr(dg, "_place_decorations", lambda room, grid, rng: None)
    without_decor = generate_dungeon_level(level_index=3, master_seed=1987)

    assert _entities(with_decor) == _entities(without_decor)

