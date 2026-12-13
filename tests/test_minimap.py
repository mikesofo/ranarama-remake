from __future__ import annotations

from pathlib import Path

from src.core.data_loader import load_levels
from src.core.dungeon_gen import DIR_DELTA, generate_dungeon_level
from src.core.energy_system import EnergyLoadoutState
from src.core.minimap import MinimapRoom, MinimapView, build_minimap
from src.core.save_system import (
    load_game_from_file,
    restore_run_state,
    save_game_to_file,
    serialize_run_state,
)
from src.systems.combat_sim import PlayerSimState

_SEED = 424242
_DIR_ORDER = {"N": 0, "S": 1, "E": 2, "W": 3}


def _level(seed: int = _SEED):
    return generate_dungeon_level(level_index=0, master_seed=seed, grid_w=6, grid_h=6)


def _neighbour(level, coord: tuple[int, int], direction: str) -> tuple[int, int]:
    dx, dy = DIR_DELTA[direction]
    return (coord[0] + dx, coord[1] + dy)


def test_build_minimap_includes_only_visited_rooms_with_current_flag() -> None:
    level = _level()
    spawn = level.spawn_coord
    view = build_minimap(level, spawn)

    assert isinstance(view, MinimapView)
    assert view.level_index == 0
    assert view.grid_w == 6
    assert view.grid_h == 6
    assert [room.coord for room in view.rooms] == [spawn]

    current = view.rooms[0]
    assert isinstance(current, MinimapRoom)
    assert current.current is True
    assert current.visited is True
    assert current.cleared_warlock is False


def test_unvisited_exits_and_travel_glyphs_from_spawn() -> None:
    level = _level()
    spawn = level.spawn_coord
    room = level.rooms[spawn]
    view = build_minimap(level, spawn)
    spawn_view = view.rooms[0]

    expected_dirs = sorted(
        (
            direction
            for direction in room.doors
            if not level.rooms[_neighbour(level, spawn, direction)].explored
        ),
        key=_DIR_ORDER.__getitem__,
    )
    assert spawn_view.unvisited_exit_dirs == tuple(expected_dirs)

    # On Floor 1, the descent TRAVEL glyph is hidden in a non-spawn room until explored
    assert view.travel_glyphs == ()
    travel_coord = next(
        coord
        for coord, r in sorted(level.rooms.items())
        if any(g.glyph_type == "TRAVEL" for g in r.glyphs)
    )
    travel_room = level.rooms[travel_coord]
    travel_room.explored = True
    revealed_view = build_minimap(level, spawn)
    expected_glyphs = tuple(
        sorted(
            (glyph.x, glyph.y)
            for glyph in travel_room.glyphs
            if glyph.glyph_type == "TRAVEL"
        )
    )
    assert revealed_view.travel_glyphs == expected_glyphs
    assert expected_glyphs


def test_current_flag_follows_current_coord() -> None:
    level = _level()
    spawn = level.spawn_coord
    other = next(
        coord
        for coord, room in sorted(level.rooms.items())
        if coord != spawn and room.warlock is not None
    )
    level.rooms[other].explored = True

    view = build_minimap(level, other)
    by_coord = {room.coord: room for room in view.rooms}
    assert by_coord[other].current is True
    assert by_coord[spawn].current is False


def test_cleared_warlock_is_flagged() -> None:
    level = _level()
    warlock_coord = next(
        coord for coord, room in sorted(level.rooms.items()) if room.warlock is not None
    )
    room = level.rooms[warlock_coord]
    room.explored = True

    view = build_minimap(level, level.spawn_coord)
    flagged = next(r for r in view.rooms if r.coord == warlock_coord)
    assert flagged.visited is True
    assert flagged.cleared_warlock is False

    assert room.warlock is not None
    room.warlock.defeated = True
    view = build_minimap(level, level.spawn_coord)
    flagged = next(r for r in view.rooms if r.coord == warlock_coord)
    assert flagged.cleared_warlock is True


def test_view_is_deterministic_and_does_not_mutate_level() -> None:
    level = _level()
    before = {
        coord: (room.explored, room.warlock.defeated if room.warlock else None)
        for coord, room in level.rooms.items()
    }
    first = build_minimap(level, level.spawn_coord)
    second = build_minimap(level, level.spawn_coord)
    assert first == second
    after = {
        coord: (room.explored, room.warlock.defeated if room.warlock else None)
        for coord, room in level.rooms.items()
    }
    assert before == after


def test_minimap_module_does_not_import_pygame() -> None:
    source = (
        Path(__file__).resolve().parents[1] / "src" / "core" / "minimap.py"
    ).read_text(encoding="utf-8")
    assert "pygame" not in source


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


def test_save_round_trips_visited_and_cleared_warlock(
    tmp_path: Path, spells_db: dict
) -> None:
    level_configs = load_levels()
    levels = _levels_for(77)
    level0 = levels[0]
    warlock_coord = next(
        coord for coord, room in sorted(level0.rooms.items()) if room.warlock is not None
    )
    warlock_room = level0.rooms[warlock_coord]
    warlock_room.explored = True
    assert warlock_room.warlock is not None
    warlock_room.warlock.defeated = True

    loadout = EnergyLoadoutState(spells_db=spells_db)
    player = PlayerSimState(room_coord=warlock_coord, x=100.0, y=100.0)
    save_path = tmp_path / "minimap.json"
    save_game_to_file(save_path, 77, 0, levels, player, loadout)

    payload = serialize_run_state(77, 0, levels, player, loadout)
    key = f"{warlock_coord[0]},{warlock_coord[1]}"
    assert payload["levels"]["0"][key]["visited"] is True
    assert payload["levels"]["0"][key]["explored"] is True

    _, _, restored, *_ = load_game_from_file(save_path, spells_db, level_configs)
    restored_room = restored[0].rooms[warlock_coord]
    assert restored_room.explored is True
    assert restored_room.warlock is not None
    assert restored_room.warlock.defeated is True


def test_legacy_payload_without_visited_still_loads(spells_db: dict) -> None:
    level_configs = load_levels()
    levels = _levels_for(77)
    spawn = levels[0].spawn_coord
    loadout = EnergyLoadoutState(spells_db=spells_db)
    player = PlayerSimState(room_coord=spawn, x=100.0, y=100.0)
    payload = serialize_run_state(77, 0, levels, player, loadout)

    for rooms in payload["levels"].values():
        for rdata in rooms.values():
            rdata.pop("visited", None)

    _, _, restored, *_ = restore_run_state(payload, spells_db, level_configs)
    assert restored[0].rooms[spawn].explored is True
