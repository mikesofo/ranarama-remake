from __future__ import annotations

import math
import random
from dataclasses import dataclass, field

from src.core.dungeon_gen import (
    DIR_DELTA,
    PLAYFIELD_H,
    PLAYFIELD_W,
    WALL_MARGIN,
    Direction,
    DungeonLevel,
    Minion,
    RoomState,
    RuneType,
    Warlock,
)

PLAYER_RADIUS = 10.0
MINION_RADIUS = 8.0
NEST_RADIUS = 12.0
PICKUP_RADIUS = 12.0
DOOR_SPAN = 44.0


@dataclass(slots=True)
class Projectile:
    x: float
    y: float
    vx: float
    vy: float
    damage: float
    remaining_range: float
    piercing: bool = False
    nest_multiplier: float = 1.0
    alive: bool = True


@dataclass(slots=True)
class PlayerSimState:
    room_coord: tuple[int, int]
    x: float = PLAYFIELD_W * 0.5
    y: float = PLAYFIELD_H * 0.5
    facing_x: float = 0.0
    facing_y: float = -1.0
    speed: float = 135.0
    fire_cooldown: float = 0.0
    invuln_timer: float = 0.0
    foolsbane_timer: float = 0.0
    secret_doors_revealed: bool = False
    runes: dict[RuneType, int] = field(
        default_factory=lambda: {"RED": 0, "BLUE": 0, "GREEN": 0, "GOLD": 0}
    )
    score: int = 0


@dataclass(slots=True)
class SimEvents:
    fired: bool = False
    energy_spent: float = 0.0
    energy_gained: float = 0.0
    damage_taken: float = 0.0
    runes_collected: list[RuneType] = field(default_factory=list)
    triggered_warlock: Warlock | None = None
    room_changed: bool = False
    minions_killed: int = 0
    nests_destroyed: int = 0


def _dist_sq(ax: float, ay: float, bx: float, by: float) -> float:
    dx = ax - bx
    dy = ay - by
    return dx * dx + dy * dy


def can_fire_weapons(room: RoomState) -> bool:
    """In Ranarama, weapons are locked while uncollected runes are scattered in the room."""
    return not any(not r.collected and r.ttl > 0.0 for r in room.active_runes)


def step_room_simulation(
    level: DungeonLevel,
    player: PlayerSimState,
    projectiles: list[Projectile],
    move_x: float,
    move_y: float,
    fire_pressed: bool,
    weapon_stats: dict[str, float | int | bool],
    rng: random.Random,
    dt: float,
) -> SimEvents:
    """Advances one deterministic simulation tick in the active room."""
    events = SimEvents()
    room = level.rooms[player.room_coord]
    room.explored = True

    player.fire_cooldown = max(0.0, player.fire_cooldown - dt)
    player.invuln_timer = max(0.0, player.invuln_timer - dt)
    player.foolsbane_timer = max(0.0, player.foolsbane_timer - dt)

    mag = math.hypot(move_x, move_y)
    if mag > 0.0:
        nx, ny = move_x / mag, move_y / mag
        player.facing_x, player.facing_y = nx, ny
        player.x += nx * player.speed * dt
        player.y += ny * player.speed * dt

    transitioned = _check_door_transition(level, player)
    if transitioned:
        projectiles.clear()
        events.room_changed = True
        room = level.rooms[player.room_coord]
        room.explored = True
        return events

    player.x = max(WALL_MARGIN, min(PLAYFIELD_W - WALL_MARGIN, player.x))
    player.y = max(WALL_MARGIN, min(PLAYFIELD_H - WALL_MARGIN, player.y))

    if fire_pressed and player.fire_cooldown <= 0.0 and can_fire_weapons(room):
        _spawn_weapon_projectiles(player, projectiles, weapon_stats)
        player.fire_cooldown = float(weapon_stats.get("cooldown", 0.25))
        events.fired = True
        events.energy_spent += float(weapon_stats.get("cast_cost", 0.5))

    for proj in projectiles:
        if not proj.alive:
            continue
        step_dist = math.hypot(proj.vx * dt, proj.vy * dt)
        proj.x += proj.vx * dt
        proj.y += proj.vy * dt
        proj.remaining_range -= step_dist

        if (
            proj.remaining_range <= 0.0
            or proj.x < WALL_MARGIN
            or proj.x > PLAYFIELD_W - WALL_MARGIN
            or proj.y < WALL_MARGIN
            or proj.y > PLAYFIELD_H - WALL_MARGIN
        ):
            proj.alive = False
            continue

        for minion in room.minions:
            if not minion.alive:
                continue
            if _dist_sq(proj.x, proj.y, minion.x, minion.y) <= (MINION_RADIUS + 4.0) ** 2:
                minion.hp -= proj.damage
                if not proj.piercing:
                    proj.alive = False
                if minion.hp <= 0.0:
                    minion.alive = False
                    events.minions_killed += 1
                    player.score += 25
                if not proj.alive:
                    break

        if not proj.alive:
            continue

        for gen in room.generators:
            if not gen.alive:
                continue
            if _dist_sq(proj.x, proj.y, gen.x, gen.y) <= (NEST_RADIUS + 4.0) ** 2:
                gen.hp -= proj.damage * proj.nest_multiplier
                if not proj.piercing:
                    proj.alive = False
                if gen.hp <= 0.0:
                    gen.alive = False
                    events.nests_destroyed += 1
                    player.score += 100
                if not proj.alive:
                    break

    projectiles[:] = [p for p in projectiles if p.alive]

    next_id = len(room.minions) + 1000
    for gen in room.generators:
        if not gen.alive:
            continue
        gen.spawn_timer -= dt
        if gen.spawn_timer <= 0.0 and len(room.minions) < 12:
            gen.spawn_timer = gen.spawn_interval
            angle = rng.uniform(0.0, math.tau)
            spd = 52.0 + level.level_index * 6.0
            room.minions.append(
                Minion(
                    minion_id=next_id,
                    archetype=gen.spawn_archetype,
                    x=gen.x,
                    y=gen.y,
                    vx=math.cos(angle) * spd,
                    vy=math.sin(angle) * spd,
                    hp=20.0 + level.level_index * 6.0,
                    damage=12.0 + level.level_index * 2.5,
                    speed=spd,
                )
            )
            next_id += 1

    flee_sign = -1.0 if player.foolsbane_timer > 0.0 else 1.0
    for minion in room.minions:
        if not minion.alive:
            continue
        dx = (player.x - minion.x) * flee_sign
        dy = (player.y - minion.y) * flee_sign
        d = math.hypot(dx, dy)
        if d > 1e-4:
            minion.vx = (dx / d) * minion.speed
            minion.vy = (dy / d) * minion.speed
        minion.x = max(WALL_MARGIN, min(PLAYFIELD_W - WALL_MARGIN, minion.x + minion.vx * dt))
        minion.y = max(WALL_MARGIN, min(PLAYFIELD_H - WALL_MARGIN, minion.y + minion.vy * dt))

        if (
            player.invuln_timer <= 0.0
            and _dist_sq(player.x, player.y, minion.x, minion.y)
            <= (PLAYER_RADIUS + MINION_RADIUS) ** 2
        ):
            events.damage_taken += minion.damage
            player.invuln_timer = 0.65

    room.minions[:] = [m for m in room.minions if m.alive]

    for crystal in room.crystals:
        if not crystal.collected and _dist_sq(player.x, player.y, crystal.x, crystal.y) <= (PLAYER_RADIUS + PICKUP_RADIUS) ** 2:
            crystal.collected = True
            events.energy_gained += crystal.energy_value
            player.score += 50

    for drop in room.active_runes:
        if drop.collected:
            continue
        drop.ttl -= dt
        drop.x = max(WALL_MARGIN + 8.0, min(PLAYFIELD_W - WALL_MARGIN - 8.0, drop.x + drop.vx * dt))
        drop.y = max(WALL_MARGIN + 8.0, min(PLAYFIELD_H - WALL_MARGIN - 8.0, drop.y + drop.vy * dt))
        drop.vx *= max(0.0, 1.0 - 3.2 * dt)
        drop.vy *= max(0.0, 1.0 - 3.2 * dt)

        if drop.ttl > 0.0 and _dist_sq(player.x, player.y, drop.x, drop.y) <= (PLAYER_RADIUS + PICKUP_RADIUS) ** 2:
            drop.collected = True
            player.runes[drop.rune_type] += 1
            events.runes_collected.append(drop.rune_type)
            player.score += 150

    room.active_runes[:] = [r for r in room.active_runes if not r.collected and r.ttl > 0.0]

    if (
        room.warlock is not None
        and not room.warlock.defeated
        and _dist_sq(player.x, player.y, room.warlock.x, room.warlock.y) <= (PLAYER_RADIUS + 14.0) ** 2
    ):
        events.triggered_warlock = room.warlock

    return events


def _spawn_weapon_projectiles(
    player: PlayerSimState,
    projectiles: list[Projectile],
    stats: dict[str, float | int | bool],
) -> None:
    count = int(stats.get("projectile_count", 1))
    speed = float(stats.get("projectile_speed", 300.0))
    rng_dist = float(stats.get("projectile_range", 350.0))
    damage = float(stats.get("damage", 15.0))
    spread_deg = float(stats.get("spread_angle_deg", 0.0))
    piercing = bool(stats.get("piercing", False))
    nest_mult = 2.0 if stats.get("special") == "bonus_nest_damage_2x" else 1.0

    base_angle = math.atan2(player.facing_y, player.facing_x)
    for idx in range(count):
        if count == 1:
            offset = 0.0
        elif spread_deg >= 360.0:
            offset = (math.tau / count) * idx
        else:
            step = math.radians(spread_deg) / max(1, count - 1)
            offset = -math.radians(spread_deg) * 0.5 + step * idx
        ang = base_angle + offset
        projectiles.append(
            Projectile(
                x=player.x,
                y=player.y,
                vx=math.cos(ang) * speed,
                vy=math.sin(ang) * speed,
                damage=damage,
                remaining_range=rng_dist,
                piercing=piercing,
                nest_multiplier=nest_mult,
            )
        )


def _check_door_transition(level: DungeonLevel, player: PlayerSimState) -> bool:
    room = level.rooms[player.room_coord]
    open_dirs = set(room.doors)
    if player.secret_doors_revealed:
        open_dirs |= room.secret_doors

    mid_x = PLAYFIELD_W * 0.5
    mid_y = PLAYFIELD_H * 0.5

    target_dir: Direction | None = None
    if player.y < WALL_MARGIN and "N" in open_dirs and abs(player.x - mid_x) <= DOOR_SPAN:
        target_dir = "N"
    elif player.y > PLAYFIELD_H - WALL_MARGIN and "S" in open_dirs and abs(player.x - mid_x) <= DOOR_SPAN:
        target_dir = "S"
    elif player.x < WALL_MARGIN and "W" in open_dirs and abs(player.y - mid_y) <= DOOR_SPAN:
        target_dir = "W"
    elif player.x > PLAYFIELD_W - WALL_MARGIN and "E" in open_dirs and abs(player.y - mid_y) <= DOOR_SPAN:
        target_dir = "E"

    if target_dir is None:
        return False

    dx, dy = DIR_DELTA[target_dir]
    nxt_coord = (player.room_coord[0] + dx, player.room_coord[1] + dy)
    if nxt_coord not in level.rooms:
        return False

    player.room_coord = nxt_coord
    if target_dir == "N":
        player.y = PLAYFIELD_H - WALL_MARGIN - 8.0
    elif target_dir == "S":
        player.y = WALL_MARGIN + 8.0
    elif target_dir == "W":
        player.x = PLAYFIELD_W - WALL_MARGIN - 8.0
    elif target_dir == "E":
        player.x = WALL_MARGIN + 8.0
    return True
