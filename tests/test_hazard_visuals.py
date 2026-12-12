from __future__ import annotations

import random

import pygame

from src.core import dungeon_gen as dg
from src.core.dungeon_gen import (
    GRID_H,
    GRID_W,
    CursedSigil,
    DungeonLevel,
    RoomState,
    cell_center,
)
from src.core.hazards import ACTIVE, DORMANT, WARNING, cracked_wall_cells
from src.render.game_app import GameApp
from src.systems.combat_sim import (
    PlayerSimState,
    Projectile,
    SimEvents,
    step_room_simulation,
)


def _wall_cells_room(secret: set[str]) -> RoomState:
    room = RoomState(coord=(0, 0))
    room.secret_doors = set(secret)
    grid = dg._carve_room_grid(set(), random.Random(0))
    room.wall_rects = dg.build_wall_rects(grid)
    return room


def _is_wall(room: RoomState, col: int, row: int) -> bool:
    cx, cy = cell_center(col, row)
    return any(
        rx <= cx < rx + rw and ry <= cy < ry + rh
        for rx, ry, rw, rh in room.wall_rects
    )


def test_cracked_wall_cells_empty_without_secret_doors() -> None:
    room = _wall_cells_room(set())
    assert cracked_wall_cells(room) == set()


def test_cracked_wall_cells_non_empty_valid_and_stable() -> None:
    room = _wall_cells_room({"N"})
    cells = cracked_wall_cells(room)

    assert cells
    assert cells == cracked_wall_cells(room)
    for col, row in cells:
        assert 0 <= col < GRID_W
        assert 0 <= row < GRID_H
        assert _is_wall(room, col, row)


def test_cracked_wall_cells_cover_each_secret_direction() -> None:
    room = _wall_cells_room({"N", "E"})
    cells = cracked_wall_cells(room)
    for direction in ("N", "E"):
        opening = set(dg.DOOR_OPEN_CELLS[direction])
        assert opening <= cells


def test_step_room_simulation_reports_wall_hits() -> None:
    room = RoomState(coord=(0, 0))
    room.wall_rects = [(200.0, 150.0, 40.0, 40.0)]
    level = DungeonLevel(
        level_index=0,
        grid_w=1,
        grid_h=1,
        spawn_coord=(0, 0),
        rooms={(0, 0): room},
    )
    player = PlayerSimState(room_coord=(0, 0), x=100.0, y=100.0)
    projectile = Projectile(
        x=190.0, y=170.0, vx=200.0, vy=0.0, damage=1.0, remaining_range=50.0
    )
    projectiles = [projectile]

    events = step_room_simulation(
        level,
        player,
        projectiles,
        0.0,
        0.0,
        False,
        {"tier": 1},
        random.Random(1),
        0.1,
    )

    assert events.wall_hits == [(210.0, 170.0)]
    assert projectiles == []


def _app(tmp_path) -> GameApp:
    return GameApp(
        master_seed=1987,
        headless=True,
        start_on_title=False,
        save_path=tmp_path / "save.json",
        settings_path=tmp_path / "settings.json",
        scores_path=tmp_path / "scores.json",
    )


def test_headless_renders_all_sigil_phases_and_cracks(tmp_path) -> None:
    app = _app(tmp_path)
    try:
        room = app.current_level.rooms[app.player.room_coord]
        room.secret_doors = {"N"}
        room.sigils = [
            CursedSigil(x=220.0, y=180.0, phase=DORMANT, timer=3.0),
            CursedSigil(x=240.0, y=180.0, phase=WARNING, timer=0.5),
            CursedSigil(x=260.0, y=180.0, phase=ACTIVE, timer=0.2),
        ]
        app.ticks = 12
        app.render()
    finally:
        app.sound.stop_track()
        pygame.quit()


def test_projectile_impact_only_puffs_dust_near_secret_wall(
    tmp_path, monkeypatch
) -> None:
    app = _app(tmp_path)
    try:
        room = app.current_level.rooms[app.player.room_coord]
        room.secret_doors = {"N"}
        room.sigils.clear()
        grid = [[True] * GRID_W for _ in range(GRID_H)]
        room.wall_rects = dg.build_wall_rects(grid)

        cells = sorted(cracked_wall_cells(room))
        assert cells
        near_x, near_y = cell_center(*cells[0])

        hits: list[tuple[float, float]] = []
        monkeypatch.setattr(
            "src.render.game_app.step_room_simulation",
            lambda **kwargs: SimEvents(wall_hits=list(hits)),
        )

        app.particles.clear()
        hits[:] = [(1.0, 1.0)]
        app.step(1.0 / 60.0)
        assert app.particles == []

        hits[:] = [(near_x, near_y)]
        app.step(1.0 / 60.0)
        assert len(app.particles) == 6
    finally:
        app.sound.stop_track()
        pygame.quit()
