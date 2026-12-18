from __future__ import annotations

import math
import random
from dataclasses import dataclass, field

from src.core.dungeon_gen import (
    DIR_DELTA,
    DOOR_OPEN_CELLS,
    GRID_ORIGIN_X,
    GRID_ORIGIN_Y,
    PLAYFIELD_H,
    PLAYFIELD_W,
    TILE,
    WALL_MARGIN,
    Direction,
    DungeonLevel,
    EnemyProjectile,
    Minion,
    Rect,
    RoomState,
    RuneType,
    Warlock,
)
from src.core.practice import (
    PRACTICE_MAX_MINIONS,
    PRACTICE_SPAWN_INTERVAL_MAX,
    PRACTICE_SPAWN_INTERVAL_MIN,
)

PLAYER_RADIUS = 10.0
MINION_RADIUS = 8.0
NEST_RADIUS = 12.0
PICKUP_RADIUS = 12.0
RUNE_RADIUS = 6.0
DOOR_SPAN = 64.0  # widened from 44.0 to cover the 64px corridor opening
INFINITE_CRYSTAL_COOLDOWN = 3.0

CRYSTAL_PULL_RADIUS = 48.0
CRYSTAL_PULL_SPEED = 70.0
WARLOCK_RETREAT_SPEED = 90.0
WARLOCK_PATROL_SPEED = 38.0
WARLOCK_CAST_WINDUP = 0.45
RUNE_BLINK_FAST_TTL = 3.0
RUNE_BLINK_FAST_TICKS = 6
RUNE_BLINK_SLOW_TICKS = 24
SECRET_DOOR_SHIMMER_RADIUS = 90.0
SECRET_DOOR_SHIMMER_MAX_ALPHA = 120


def warlock_retreats(warlock: Warlock, player_tier: int) -> bool:
    """True only for a Wizard facing a strictly higher player spell tier."""
    return warlock.kind == "WIZARD" and player_tier > warlock.tier


def rune_blink_hidden(ttl: float, ticks: int) -> bool:
    """Blink cadence for a dropped rune: faster in the final seconds of its ttl."""
    period = RUNE_BLINK_FAST_TICKS if ttl <= RUNE_BLINK_FAST_TTL else RUNE_BLINK_SLOW_TICKS
    return (ticks // period) % 2 == 1


def secret_door_shimmer_alpha(distance: float, ticks: int) -> int:
    """Overlay alpha for a hidden secret door; 0 at/over radius, rising as Mervyn nears."""
    if distance >= SECRET_DOOR_SHIMMER_RADIUS:
        return 0
    closeness = 1.0 - max(0.0, distance) / SECRET_DOOR_SHIMMER_RADIUS
    base = int(SECRET_DOOR_SHIMMER_MAX_ALPHA * closeness)
    shimmer = ((ticks // 6) % 3) * 6
    return min(255, base + shimmer)


def resolve_circle_aabb(
    px: float, py: float, radius: float, rects: list[tuple[float, float, float, float]]
) -> tuple[float, float]:
    """Slide (px,py) out of every overlapping AABB; return corrected center."""
    if radius <= 0.0 or not rects:
        return px, py
    cx, cy = px, py
    r2 = radius * radius
    for _ in range(4):
        moved = False
        for x, y, w, h in rects:
            nearest_x = min(max(cx, x), x + w)
            nearest_y = min(max(cy, y), y + h)
            dx = cx - nearest_x
            dy = cy - nearest_y
            dist2 = dx * dx + dy * dy
            if dist2 > 1e-9:
                if dist2 >= r2:
                    continue
                dist = math.sqrt(dist2)
                push = (radius - dist) / dist
                cx += dx * push
                cy += dy * push
            else:
                left = cx - x
                right = x + w - cx
                top = cy - y
                bottom = y + h - cy
                smallest = min(left, right, top, bottom)
                if smallest == left:
                    cx = x - radius
                elif smallest == right:
                    cx = x + w + radius
                elif smallest == top:
                    cy = y - radius
                else:
                    cy = y + h + radius
            moved = True
        if not moved:
            break
    return cx, cy


def move_circle_with_slide(
    px: float,
    py: float,
    dx: float,
    dy: float,
    radius: float,
    rects: list[tuple[float, float, float, float]],
) -> tuple[float, float]:
    """Apply dx then resolve, then dy then resolve; return a non-penetrating center."""
    cx, cy = px, py
    if dx != 0.0:
        cx, cy = resolve_circle_aabb(cx + dx, cy, radius, rects)
    if dy != 0.0:
        cx, cy = resolve_circle_aabb(cx, cy + dy, radius, rects)
    return cx, cy


def _door_opening_rect(direction: Direction) -> Rect:
    cells = DOOR_OPEN_CELLS[direction]
    xs = [GRID_ORIGIN_X + col * TILE for col, _ in cells]
    ys = [GRID_ORIGIN_Y + row * TILE for _, row in cells]
    min_x = min(xs)
    min_y = min(ys)
    max_x = max(xs) + TILE
    max_y = max(ys) + TILE
    return (min_x, min_y, max_x - min_x, max_y - min_y)


def _subtract_rect(rect: Rect, cut: Rect) -> list[Rect]:
    rx, ry, rw, rh = rect
    cx, cy, cw, ch = cut
    ix0 = max(rx, cx)
    iy0 = max(ry, cy)
    ix1 = min(rx + rw, cx + cw)
    iy1 = min(ry + rh, cy + ch)
    if ix0 >= ix1 or iy0 >= iy1:
        return [rect]

    out: list[Rect] = []
    if rx < ix0:
        out.append((rx, ry, ix0 - rx, rh))
    if ix1 < rx + rw:
        out.append((ix1, ry, rx + rw - ix1, rh))
    if ry < iy0:
        out.append((ix0, ry, ix1 - ix0, iy0 - ry))
    if iy1 < ry + rh:
        out.append((ix0, iy1, ix1 - ix0, ry + rh - iy1))
    return out


def effective_wall_rects(
    room: RoomState, revealed: bool
) -> list[tuple[float, float, float, float]]:
    """room.wall_rects minus the secret-door opening rect when `revealed` is True."""
    rects = list(room.wall_rects)
    if not revealed or not room.secret_doors:
        return rects
    for direction in room.secret_doors:
        opening = _door_opening_rect(direction)
        next_rects: list[Rect] = []
        for rect in rects:
            next_rects.extend(_subtract_rect(rect, opening))
        rects = next_rects
    return rects


def _segment_hits_rect(
    x0: float, y0: float, x1: float, y1: float, rect: Rect
) -> bool:
    """Slab test: does the segment (x0,y0)->(x1,y1) intersect the AABB?"""
    x, y, w, h = rect
    dx = x1 - x0
    dy = y1 - y0
    t_min = 0.0
    t_max = 1.0
    for p, d, lo, hi in ((x0, dx, x, x + w), (y0, dy, y, y + h)):
        if abs(d) < 1e-9:
            if p < lo or p > hi:
                return False
            continue
        t1 = (lo - p) / d
        t2 = (hi - p) / d
        if t1 > t2:
            t1, t2 = t2, t1
        t_min = max(t_min, t1)
        t_max = min(t_max, t2)
        if t_min > t_max:
            return False
    return True


def _segment_hits_any(
    x0: float, y0: float, x1: float, y1: float, rects: list[Rect]
) -> bool:
    return any(_segment_hits_rect(x0, y0, x1, y1, rect) for rect in rects)


def _point_in_any_rect(x: float, y: float, rects: list[Rect]) -> bool:
    return any(rx <= x <= rx + rw and ry <= y <= ry + rh for rx, ry, rw, rh in rects)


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
    speed_multiplier: float = 1.0
    fire_cooldown: float = 0.0
    invuln_timer: float = 0.0
    foolsbane_timer: float = 0.0
    demon_timer: float = 0.0
    demon_fire_cooldown: float = 0.0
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
    spell_runes_collected: list[str] = field(default_factory=list)
    triggered_warlock: Warlock | None = None
    room_changed: bool = False
    minions_killed: int = 0
    nests_destroyed: int = 0
    wall_hits: list[tuple[float, float]] = field(default_factory=list)


def _dist_sq(ax: float, ay: float, bx: float, by: float) -> float:
    dx = ax - bx
    dy = ay - by
    return dx * dx + dy * dy


def can_fire_weapons(room: RoomState) -> bool:
    """In Ranarama, weapons are locked while uncollected runes are scattered in the room."""
    return not any(not r.collected and r.ttl > 0.0 for r in room.active_runes)


MINION_ARCHETYPE_STATS: dict[str, tuple[float, float, float]] = {
    # archetype: (hp_mult, speed_mult, damage_mult)
    "rat": (0.65, 1.32, 0.75),
    "skull": (1.00, 1.00, 1.00),
    "blob": (1.35, 0.78, 1.10),
    "bat": (0.80, 1.40, 0.90),
    "blade": (1.10, 1.30, 1.20),
    "archer": (1.05, 0.92, 1.15),
    "wraith": (1.25, 1.12, 1.30),
    "golem": (2.25, 0.68, 1.60),
}


def _minion_stats_for(archetype: str, level_index: int) -> tuple[float, float, float]:
    hp_m, spd_m, dmg_m = MINION_ARCHETYPE_STATS.get(archetype, (1.0, 1.0, 1.0))
    base_hp = (20.0 + level_index * 6.0) * hp_m
    base_spd = (52.0 + level_index * 6.0) * spd_m
    base_dmg = (12.0 + level_index * 2.5) * dmg_m
    return base_hp, base_spd, base_dmg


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
    practice: bool = False,
    score_multiplier: float = 1.0,
    defensive_tier: int = 0,
) -> SimEvents:
    """Advances one deterministic simulation tick in the active room."""
    events = SimEvents()
    room = level.rooms[player.room_coord]
    room.explored = True

    player.fire_cooldown = max(0.0, player.fire_cooldown - dt)
    player.invuln_timer = max(0.0, player.invuln_timer - dt)
    player.foolsbane_timer = max(0.0, player.foolsbane_timer - dt)
    player.demon_timer = max(0.0, player.demon_timer - dt)
    player.demon_fire_cooldown = max(0.0, player.demon_fire_cooldown - dt)

    if player.demon_timer > 0.0 and player.demon_fire_cooldown <= 0.0:
        targets: list[tuple[float, float, float]] = []
        for m in room.minions:
            if m.alive:
                targets.append((_dist_sq(player.x, player.y, m.x, m.y), m.x, m.y))
        if room.warlock is not None and not room.warlock.defeated:
            targets.append(
                (
                    _dist_sq(player.x, player.y, room.warlock.x, room.warlock.y),
                    room.warlock.x,
                    room.warlock.y,
                )
            )
        if targets:
            _, tx, ty = min(targets, key=lambda item: item[0])
            angle = math.atan2(ty - player.y, tx - player.x)
            bolt_speed = 290.0
            projectiles.append(
                Projectile(
                    x=player.x + math.cos(angle) * 14.0,
                    y=player.y + math.sin(angle) * 14.0,
                    vx=math.cos(angle) * bolt_speed,
                    vy=math.sin(angle) * bolt_speed,
                    damage=28.0,
                    remaining_range=260.0,
                )
            )
            player.demon_fire_cooldown = 0.55

    walls = effective_wall_rects(room, player.secret_doors_revealed)

    mag = math.hypot(move_x, move_y)
    if mag > 0.0:
        nx, ny = move_x / mag, move_y / mag
        player.facing_x, player.facing_y = nx, ny
        step = player.speed * player.speed_multiplier * dt
        player.x, player.y = move_circle_with_slide(
            player.x, player.y, nx * step, ny * step, PLAYER_RADIUS, walls
        )

    transitioned = _check_door_transition(level, player)
    if transitioned:
        projectiles.clear()
        events.room_changed = True
        room = level.rooms[player.room_coord]
        room.explored = True
        return events

    player.x = max(0.0, min(PLAYFIELD_W, player.x))
    player.y = max(0.0, min(PLAYFIELD_H, player.y))

    if fire_pressed and player.fire_cooldown <= 0.0 and can_fire_weapons(room):
        _spawn_weapon_projectiles(player, projectiles, weapon_stats)
        player.fire_cooldown = float(weapon_stats.get("cooldown", 0.25))
        events.fired = True
        events.energy_spent += float(weapon_stats.get("cast_cost", 0.5))

    for proj in projectiles:
        if not proj.alive:
            continue
        step_dist = math.hypot(proj.vx * dt, proj.vy * dt)
        prev_x, prev_y = proj.x, proj.y
        proj.x += proj.vx * dt
        proj.y += proj.vy * dt
        proj.remaining_range -= step_dist

        if _segment_hits_any(prev_x, prev_y, proj.x, proj.y, walls):
            events.wall_hits.append((proj.x, proj.y))
            proj.alive = False
            continue

        if (
            proj.remaining_range <= 0.0
            or proj.x < 0.0
            or proj.x > PLAYFIELD_W
            or proj.y < 0.0
            or proj.y > PLAYFIELD_H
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
                    player.score += round(25 * score_multiplier)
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
        if practice:
            if gen.spawn_timer <= 0.0:
                gen.spawn_timer = rng.uniform(
                    PRACTICE_SPAWN_INTERVAL_MIN, PRACTICE_SPAWN_INTERVAL_MAX
                )
                if len(room.minions) < PRACTICE_MAX_MINIONS:
                    spd = 28.0
                    angle = rng.uniform(0.0, math.tau)
                    room.minions.append(
                        Minion(
                            minion_id=next_id,
                            archetype=gen.spawn_archetype,
                            x=gen.x,
                            y=gen.y,
                            vx=math.cos(angle) * spd,
                            vy=math.sin(angle) * spd,
                            hp=8.0,
                            damage=4.0,
                            speed=spd,
                        )
                    )
                    next_id += 1
        elif gen.spawn_timer <= 0.0 and len(room.minions) < 12:
            gen.spawn_timer = gen.spawn_interval
            angle = rng.uniform(0.0, math.tau)
            m_hp, spd, m_dmg = _minion_stats_for(gen.spawn_archetype, level.level_index)
            room.minions.append(
                Minion(
                    minion_id=next_id,
                    archetype=gen.spawn_archetype,
                    x=gen.x,
                    y=gen.y,
                    vx=math.cos(angle) * spd,
                    vy=math.sin(angle) * spd,
                    hp=m_hp,
                    damage=m_dmg,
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
            nx, ny = dx / d, dy / d
            if minion.archetype == "archer" and flee_sign > 0.0:
                if d < 75.0:
                    nx, ny = -nx, -ny
                elif d < 125.0:
                    nx, ny = -ny * 0.75, nx * 0.75
                minion.attack_cooldown = max(0.0, minion.attack_cooldown - dt)
                if (
                    minion.attack_cooldown <= 0.0
                    and 28.0 <= d <= 240.0
                    and not _segment_hits_any(minion.x, minion.y, player.x, player.y, walls)
                ):
                    arrow_speed = 165.0
                    room.enemy_projectiles.append(
                        EnemyProjectile(
                            x=minion.x + (dx / d) * 10.0,
                            y=minion.y + (dy / d) * 10.0,
                            vx=(dx / d) * arrow_speed,
                            vy=(dy / d) * arrow_speed,
                            damage=max(4.0, minion.damage * 0.85),
                            remaining_range=260.0,
                        )
                    )
                    minion.attack_cooldown = 2.1
            elif minion.archetype in ("bat", "wraith"):
                wobble = math.sin((minion.x + minion.y) * 0.05 + minion.minion_id) * 0.45
                nx, ny = nx - ny * wobble, ny + nx * wobble
                norm = math.hypot(nx, ny) or 1.0
                nx, ny = nx / norm, ny / norm
            minion.vx = nx * minion.speed
            minion.vy = ny * minion.speed
        minion.x, minion.y = move_circle_with_slide(
            minion.x, minion.y, minion.vx * dt, minion.vy * dt, MINION_RADIUS, walls
        )
        minion.x = max(0.0, min(PLAYFIELD_W, minion.x))
        minion.y = max(0.0, min(PLAYFIELD_H, minion.y))

        if (
            player.invuln_timer <= 0.0
            and _dist_sq(player.x, player.y, minion.x, minion.y)
            <= (PLAYER_RADIUS + MINION_RADIUS) ** 2
        ):
            events.damage_taken += minion.damage
            player.invuln_timer = 0.65
            if defensive_tier > 0:
                minion.hp -= 8.0 + defensive_tier * 6.0
                kx = minion.x - player.x
                ky = minion.y - player.y
                kd = math.hypot(kx, ky)
                if kd > 1e-4:
                    push = 18.0 + defensive_tier * 2.0
                    minion.x, minion.y = move_circle_with_slide(
                        minion.x,
                        minion.y,
                        (kx / kd) * push,
                        (ky / kd) * push,
                        MINION_RADIUS,
                        walls,
                    )
                if minion.hp <= 0.0:
                    minion.alive = False
                    events.minions_killed += 1
                    player.score += int(25 * score_multiplier)

    room.minions[:] = [m for m in room.minions if m.alive]

    for arrow in room.enemy_projectiles:
        if not arrow.alive:
            continue
        if arrow.turn_rate > 0.0:
            to_px = player.x - arrow.x
            to_py = player.y - arrow.y
            td = math.hypot(to_px, to_py)
            spd = math.hypot(arrow.vx, arrow.vy)
            if td > 1e-4 and spd > 1e-4:
                cur_ang = math.atan2(arrow.vy, arrow.vx)
                des_ang = math.atan2(to_py, to_px)
                diff = (des_ang - cur_ang + math.pi) % (2.0 * math.pi) - math.pi
                max_step = arrow.turn_rate * dt
                cur_ang += max(-max_step, min(max_step, diff))
                arrow.vx = math.cos(cur_ang) * spd
                arrow.vy = math.sin(cur_ang) * spd

        step_dist = math.hypot(arrow.vx * dt, arrow.vy * dt)
        prev_x, prev_y = arrow.x, arrow.y
        next_x = prev_x + arrow.vx * dt
        next_y = prev_y + arrow.vy * dt
        arrow.remaining_range -= step_dist

        hit_x = not (8.0 <= next_x <= PLAYFIELD_W - 8.0) or _segment_hits_any(prev_x, prev_y, next_x, prev_y, walls)
        hit_y = not (8.0 <= next_y <= PLAYFIELD_H - 8.0) or _segment_hits_any(prev_x, prev_y, prev_x, next_y, walls)
        if (hit_x or hit_y) and arrow.bounces_left > 0:
            arrow.bounces_left -= 1
            if hit_x:
                arrow.vx = -arrow.vx
                next_x = prev_x + arrow.vx * dt
            if hit_y:
                arrow.vy = -arrow.vy
                next_y = prev_y + arrow.vy * dt
            if _segment_hits_any(prev_x, prev_y, next_x, next_y, walls):
                arrow.alive = False
                continue
            arrow.x, arrow.y = next_x, next_y
        else:
            arrow.x, arrow.y = next_x, next_y
            if (
                arrow.remaining_range <= 0.0
                or not (0.0 <= arrow.x <= PLAYFIELD_W and 0.0 <= arrow.y <= PLAYFIELD_H)
                or _segment_hits_any(prev_x, prev_y, arrow.x, arrow.y, walls)
            ):
                arrow.alive = False
                continue
        if _dist_sq(arrow.x, arrow.y, player.x, player.y) <= (PLAYER_RADIUS + 3.0) ** 2:
            arrow.alive = False
            if player.invuln_timer <= 0.0:
                events.damage_taken += arrow.damage
                player.invuln_timer = 0.65

    room.enemy_projectiles[:] = [a for a in room.enemy_projectiles if a.alive]

    for crystal in room.crystals:
        if crystal.infinite:
            crystal.cooldown = max(0.0, crystal.cooldown - dt)
        if crystal.collected:
            continue
        _pull_crystal_toward_player(crystal, player, walls, dt)
        if _dist_sq(player.x, player.y, crystal.x, crystal.y) <= (
            PLAYER_RADIUS + PICKUP_RADIUS
        ) ** 2:
            if crystal.infinite:
                if crystal.cooldown > 0.0:
                    continue
                crystal.cooldown = INFINITE_CRYSTAL_COOLDOWN
                events.energy_gained += crystal.energy_value
            else:
                crystal.collected = True
                events.energy_gained += crystal.energy_value
                player.score += 50

    for drop in room.active_runes:
        if drop.collected:
            continue
        drop.ttl -= dt
        next_x = drop.x + drop.vx * dt
        next_y = drop.y + drop.vy * dt
        if _point_in_any_rect(next_x, drop.y, walls):
            drop.vx = -drop.vx
            next_x = drop.x
        if _point_in_any_rect(next_x, next_y, walls):
            drop.vy = -drop.vy
            next_y = drop.y
        if next_x < RUNE_RADIUS or next_x > PLAYFIELD_W - RUNE_RADIUS:
            drop.vx = -drop.vx
            next_x = max(RUNE_RADIUS, min(PLAYFIELD_W - RUNE_RADIUS, next_x))
        if next_y < RUNE_RADIUS or next_y > PLAYFIELD_H - RUNE_RADIUS:
            drop.vy = -drop.vy
            next_y = max(RUNE_RADIUS, min(PLAYFIELD_H - RUNE_RADIUS, next_y))
        drop.x, drop.y = next_x, next_y
        drop.vx *= max(0.0, 1.0 - 3.2 * dt)
        drop.vy *= max(0.0, 1.0 - 3.2 * dt)

        if drop.ttl > 0.0 and _dist_sq(player.x, player.y, drop.x, drop.y) <= (PLAYER_RADIUS + PICKUP_RADIUS) ** 2:
            drop.collected = True
            player.runes[drop.rune_type] += 1
            events.runes_collected.append(drop.rune_type)
            if drop.spell_id:
                events.spell_runes_collected.append(drop.spell_id)
            player.score += 150

    room.active_runes[:] = [r for r in room.active_runes if not r.collected and r.ttl > 0.0]

    if room.warlock is not None and not room.warlock.defeated:
        player_tier = int(weapon_stats.get("tier", 1))
        _step_warlock_ai(room, room.warlock, player, player_tier, walls, rng, dt)
        if _dist_sq(player.x, player.y, room.warlock.x, room.warlock.y) <= (PLAYER_RADIUS + 14.0) ** 2:
            if warlock_retreats(room.warlock, player_tier):
                _retreat_warlock(room.warlock, player, walls, dt)
            else:
                events.triggered_warlock = room.warlock

    return events


def _pull_crystal_toward_player(crystal, player, walls, dt: float) -> None:
    dx = player.x - crystal.x
    dy = player.y - crystal.y
    dist = math.hypot(dx, dy)
    if dist <= 0.0 or dist > CRYSTAL_PULL_RADIUS:
        return
    step = min(dist, CRYSTAL_PULL_SPEED * dt)
    nx = crystal.x + (dx / dist) * step
    ny = crystal.y + (dy / dist) * step
    if not _point_in_any_rect(nx, ny, walls):
        crystal.x, crystal.y = nx, ny
    elif not _point_in_any_rect(nx, crystal.y, walls):
        crystal.x = nx
    elif not _point_in_any_rect(crystal.x, ny, walls):
        crystal.y = ny


def _step_warlock_ai(
    room: RoomState,
    warlock: Warlock,
    player: PlayerSimState,
    player_tier: int,
    walls: list[tuple[float, float, float, float]],
    rng: random.Random,
    dt: float,
) -> None:
    dx = player.x - warlock.x
    dy = player.y - warlock.y
    dist = math.hypot(dx, dy)
    retreating = warlock_retreats(warlock, player_tier)

    # Movement: evade if outmatched and player is near; otherwise roam/strafe slowly
    if retreating and dist < 135.0:
        _retreat_warlock(warlock, player, walls, dt)
    else:
        warlock.move_timer -= dt
        if warlock.move_timer <= 0.0:
            warlock.move_timer = rng.uniform(1.1, 2.2)
            if dist > 1e-4 and dist < 240.0 and player.foolsbane_timer <= 0.0:
                ux, uy = dx / dist, dy / dist
                if dist < 85.0:
                    # Keep slight spacing so Mervyn must press in for the ritual
                    warlock.move_dir_x, warlock.move_dir_y = -ux, -uy
                else:
                    # Strafe tangentially around the chamber
                    side = -1.0 if rng.random() < 0.5 else 1.0
                    warlock.move_dir_x, warlock.move_dir_y = -uy * side, ux * side
            else:
                ang = rng.uniform(0.0, math.tau)
                warlock.move_dir_x, warlock.move_dir_y = math.cos(ang), math.sin(ang)

        # Slow down slightly while charging a spell telegraph
        spd = WARLOCK_PATROL_SPEED * (0.45 if warlock.cast_telegraph > 0.0 else 1.0)
        prev_x, prev_y = warlock.x, warlock.y
        warlock.x, warlock.y = move_circle_with_slide(
            warlock.x,
            warlock.y,
            warlock.move_dir_x * spd * dt,
            warlock.move_dir_y * spd * dt,
            14.0,
            walls,
        )
        warlock.x = max(WALL_MARGIN + 14.0, min(PLAYFIELD_W - WALL_MARGIN - 14.0, warlock.x))
        warlock.y = max(WALL_MARGIN + 14.0, min(PLAYFIELD_H - WALL_MARGIN - 14.0, warlock.y))
        if math.hypot(warlock.x - prev_x, warlock.y - prev_y) < spd * dt * 0.25:
            warlock.move_timer = 0.0

    # Ranged arcane spell casting with visual wind-up telegraph
    if player.foolsbane_timer > 0.0:
        warlock.cast_telegraph = 0.0
        return

    has_los = (
        26.0 <= dist <= 270.0
        and not _segment_hits_any(warlock.x, warlock.y, player.x, player.y, walls)
    )

    if warlock.cast_telegraph > 0.0:
        warlock.cast_telegraph -= dt
        if warlock.cast_telegraph <= 0.0:
            warlock.cast_telegraph = 0.0
            if dist > 1e-4 and not _segment_hits_any(warlock.x, warlock.y, player.x, player.y, walls):
                bolt_speed = 175.0 + min(5, warlock.tier) * 10.0
                bolt_damage = 9.0 + warlock.tier * 2.5
                ux, uy = dx / dist, dy / dist
                base_ang = math.atan2(uy, ux)
                tier = max(1, warlock.tier)
                volley_idx = warlock.warlock_id + int(warlock.move_timer * 10.0)

                def _emit_bolt(
                    ang: float,
                    spd: float = bolt_speed,
                    dmg: float = bolt_damage,
                    rng_dist: float = 310.0,
                    kind: str = "warlock_bolt",
                    bounces: int = 0,
                    turn: float = 0.0,
                    ox: float = 0.0,
                    oy: float = 0.0,
                ) -> None:
                    vx = math.cos(ang) * spd
                    vy = math.sin(ang) * spd
                    sx = warlock.x + math.cos(ang) * 14.0 + ox
                    sy = warlock.y + math.sin(ang) * 14.0 + oy
                    if not _segment_hits_any(warlock.x, warlock.y, sx, sy, walls):
                        room.enemy_projectiles.append(
                            EnemyProjectile(
                                x=sx,
                                y=sy,
                                vx=vx,
                                vy=vy,
                                damage=dmg,
                                remaining_range=rng_dist,
                                kind=kind,
                                bounces_left=bounces,
                                turn_rate=turn,
                            )
                        )

                if tier == 1:
                    # Tier 1: Classic single arcane bolt
                    _emit_bolt(base_ang, kind="warlock_bolt")
                elif tier == 2:
                    # Tier 2: Twin parallel bolts (mirrors Mervyn's Twin spell)
                    px, py = -uy * 6.0, ux * 6.0
                    _emit_bolt(base_ang, dmg=bolt_damage * 0.75, kind="warlock_twin", ox=px, oy=py)
                    _emit_bolt(base_ang, dmg=bolt_damage * 0.75, kind="warlock_twin", ox=-px, oy=-py)
                elif tier == 3:
                    # Tier 3: 3-way fan spread
                    for spread in (-0.30, 0.0, 0.30):
                        _emit_bolt(base_ang + spread, dmg=bolt_damage * 0.7, kind="warlock_spread")
                elif tier == 4:
                    # Tier 4: Dual wall-ricochet spheres
                    for spread in (-0.22, 0.22):
                        _emit_bolt(
                            base_ang + spread,
                            spd=bolt_speed * 0.92,
                            dmg=bolt_damage * 0.75,
                            rng_dist=460.0,
                            kind="warlock_ricochet",
                            bounces=3,
                        )
                elif tier == 5:
                    # Tier 5: Seeking homing arcane missile
                    _emit_bolt(
                        base_ang,
                        spd=bolt_speed * 0.85,
                        dmg=bolt_damage * 0.9,
                        rng_dist=360.0,
                        kind="warlock_homing",
                        turn=2.4,
                    )
                elif tier == 6:
                    # Tier 6: 8-way radial nova burst
                    for k in range(8):
                        _emit_bolt(
                            base_ang + k * (math.pi / 4.0),
                            spd=bolt_speed * 0.85,
                            dmg=bolt_damage * 0.65,
                            rng_dist=260.0,
                            kind="warlock_nova",
                        )
                else:
                    # Tier 7-8 Archmages: Alternate twin homing bolts and 6-way ricochet star
                    if volley_idx % 2 == 0:
                        for spread in (-0.35, 0.35):
                            _emit_bolt(
                                base_ang + spread,
                                spd=bolt_speed * 0.88,
                                dmg=bolt_damage * 0.75,
                                rng_dist=380.0,
                                kind="warlock_homing",
                                turn=2.6,
                            )
                    else:
                        for k in range(6):
                            _emit_bolt(
                                base_ang + k * (math.pi / 3.0),
                                spd=bolt_speed * 0.9,
                                dmg=bolt_damage * 0.65,
                                rng_dist=440.0,
                                kind="warlock_ricochet",
                                bounces=2,
                            )
            warlock.attack_cooldown = max(1.45, 2.55 - warlock.tier * 0.14)
    else:
        warlock.attack_cooldown = max(0.0, warlock.attack_cooldown - dt)
        if warlock.attack_cooldown <= 0.0 and has_los:
            warlock.cast_telegraph = WARLOCK_CAST_WINDUP


def _retreat_warlock(warlock, player, walls, dt: float) -> None:
    dx = warlock.x - player.x
    dy = warlock.y - player.y
    dist = math.hypot(dx, dy)
    if dist <= 0.0:
        dx, dy, dist = 1.0, 0.0, 1.0
    step = WARLOCK_RETREAT_SPEED * dt
    warlock.x, warlock.y = move_circle_with_slide(
        warlock.x,
        warlock.y,
        (dx / dist) * step,
        (dy / dist) * step,
        14.0,
        walls,
    )
    warlock.x = max(0.0, min(PLAYFIELD_W, warlock.x))
    warlock.y = max(0.0, min(PLAYFIELD_H, warlock.y))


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
