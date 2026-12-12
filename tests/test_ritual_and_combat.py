from __future__ import annotations

import random
from pathlib import Path

import pytest

from src.core.dungeon_gen import (
    PLAYFIELD_H,
    PLAYFIELD_W,
    ActiveRuneDrop,
    DungeonLevel,
    Minion,
    RoomState,
    Warlock,
    generate_dungeon_level,
)
from src.systems.combat_sim import (
    MINION_RADIUS,
    PLAYER_RADIUS,
    PlayerSimState,
    Projectile,
    can_fire_weapons,
    effective_wall_rects,
    move_circle_with_slide,
    resolve_circle_aabb,
    step_room_simulation,
)
from src.systems.ritual_combat import (
    RITUAL_MODE_EASY,
    RITUAL_MODE_NORMAL,
    SCRAMBLE_MIN_DISTANCE,
    SCRAMBLE_MIN_SWAPS,
    TARGET_WORD,
    RitualSession,
    _has_adjacent_duplicate,
    _scramble_word,
    adjacent_only_for_mode,
    normalize_ritual_mode,
    scatter_warlock_runes,
)

Rect = tuple[float, float, float, float]


def _single_room_level(room: RoomState) -> DungeonLevel:
    return DungeonLevel(
        level_index=0,
        grid_w=1,
        grid_h=1,
        spawn_coord=(0, 0),
        rooms={(0, 0): room},
    )


def _circle_clear(x: float, y: float, radius: float, rects: list[Rect]) -> bool:
    for rx, ry, rw, rh in rects:
        nx = min(max(x, rx), rx + rw)
        ny = min(max(y, ry), ry + rh)
        if (x - nx) ** 2 + (y - ny) ** 2 < (radius - 1e-6) ** 2:
            return False
    return True


def test_resolve_circle_aabb_pushes_out_and_is_pure() -> None:
    wall: Rect = (100.0, 0.0, 100.0, 200.0)
    x, y = resolve_circle_aabb(95.0, 50.0, 10.0, [wall])
    assert x <= 90.0 + 1e-6
    assert y == pytest.approx(50.0)
    assert resolve_circle_aabb(50.0, 50.0, 10.0, [wall]) == (50.0, 50.0)


def test_player_cannot_enter_wall_and_slides_along_it() -> None:
    wall: Rect = (240.0, 40.0, 32.0, 300.0)
    room = RoomState(coord=(0, 0), wall_rects=[wall])
    level = _single_room_level(room)
    player = PlayerSimState(room_coord=(0, 0), x=200.0, y=170.0)
    projectiles: list[Projectile] = []
    rng = random.Random(1)

    for _ in range(30):
        step_room_simulation(level, player, projectiles, 1.0, 0.0, False, {}, rng, 0.05)
    assert player.x == pytest.approx(240.0 - PLAYER_RADIUS, abs=0.5)
    assert _circle_clear(player.x, player.y, PLAYER_RADIUS, room.wall_rects)

    player.x, player.y = 200.0, 170.0
    start_y = player.y
    for _ in range(20):
        step_room_simulation(level, player, projectiles, 1.0, 1.0, False, {}, rng, 0.05)
        assert _circle_clear(player.x, player.y, PLAYER_RADIUS, room.wall_rects)
    assert player.y > start_y + 40.0
    assert player.x <= 240.0 - PLAYER_RADIUS + 1e-3


def test_move_circle_with_slide_slides_along_inside_corner() -> None:
    vertical: Rect = (200.0, 0.0, 40.0, 100.0)
    horizontal: Rect = (200.0, 100.0, 240.0, 40.0)
    rects = [vertical, horizontal]

    x, y = move_circle_with_slide(180.0, 60.0, 30.0, 30.0, 10.0, rects)

    assert x == pytest.approx(190.0)
    assert y == pytest.approx(90.0)
    assert _circle_clear(x, y, 10.0, rects)


def test_player_diagonal_at_doorway_jamb_slides_and_transitions() -> None:
    lvl = generate_dungeon_level(level_index=0, master_seed=1987)
    coord, room = next(
        (c, r)
        for c, r in lvl.rooms.items()
        if "N" in r.doors and (c[0], c[1] - 1) in lvl.rooms
    )
    walls = effective_wall_rects(room, False)
    player = PlayerSimState(room_coord=coord, x=PLAYFIELD_W * 0.5 - 50.0, y=60.0)
    rng = random.Random(9)

    start_x = player.x
    max_x_before_transition = start_x
    transitioned = False
    for _ in range(60):
        events = step_room_simulation(lvl, player, [], 1.0, -1.0, False, {}, rng, 0.05)
        assert _circle_clear(player.x, player.y, PLAYER_RADIUS, walls)
        max_x_before_transition = max(max_x_before_transition, player.x)
        if events.room_changed:
            transitioned = True
            break

    assert transitioned
    assert max_x_before_transition > start_x
    assert player.room_coord == (coord[0], coord[1] - 1)


def test_minions_slide_around_pillar_without_clipping() -> None:
    pillar: Rect = (200.0, 150.0, 40.0, 60.0)
    room = RoomState(coord=(0, 0), wall_rects=[pillar])
    room.minions.append(
        Minion(
            minion_id=1,
            archetype="blob",
            x=150.0,
            y=180.0,
            vx=0.0,
            vy=0.0,
            hp=20.0,
            damage=10.0,
            speed=52.0,
        )
    )
    level = _single_room_level(room)
    player = PlayerSimState(room_coord=(0, 0), x=300.0, y=240.0)
    rng = random.Random(2)

    passed = False
    for _ in range(120):
        step_room_simulation(level, player, [], 0.0, 0.0, False, {}, rng, 0.05)
        if not room.minions:
            break
        minion = room.minions[0]
        assert _circle_clear(minion.x, minion.y, MINION_RADIUS, room.wall_rects)
        if minion.x > 200.0 or minion.y > 210.0:
            passed = True
    assert passed


def test_projectile_dies_on_interior_wall() -> None:
    wall: Rect = (240.0, 100.0, 32.0, 160.0)
    room = RoomState(coord=(0, 0), wall_rects=[wall])
    level = _single_room_level(room)
    player = PlayerSimState(room_coord=(0, 0), x=200.0, y=170.0)
    projectiles = [Projectile(x=200.0, y=170.0, vx=300.0, vy=0.0, damage=10.0, remaining_range=350.0)]
    rng = random.Random(3)

    for _ in range(10):
        step_room_simulation(level, player, projectiles, 0.0, 0.0, False, {}, rng, 0.05)
        if not projectiles:
            break
    assert projectiles == []
    assert all(not p.alive for p in projectiles)


def test_scattered_runes_reflect_and_stay_in_playfield() -> None:
    wall: Rect = (260.0, 120.0, 32.0, 120.0)
    room = RoomState(coord=(0, 0), wall_rects=[wall])
    room.active_runes.append(
        ActiveRuneDrop(rune_type="RED", x=200.0, y=180.0, vx=300.0, vy=0.0, ttl=20.0)
    )
    drop = room.active_runes[0]
    level = _single_room_level(room)
    player = PlayerSimState(room_coord=(0, 0), x=100.0, y=60.0)
    rng = random.Random(4)

    reflected = False
    for _ in range(60):
        step_room_simulation(level, player, [], 0.0, 0.0, False, {}, rng, 0.05)
        if not room.active_runes:
            break
        assert 0.0 <= drop.x <= PLAYFIELD_W
        assert 0.0 <= drop.y <= PLAYFIELD_H
        if drop.vx < 0.0:
            reflected = True
    assert reflected
    assert room.active_runes


def test_effective_wall_rects_drops_revealed_secret_opening() -> None:
    opening_cover: Rect = (200.0, 4.0, 100.0, 32.0)
    room = RoomState(coord=(0, 0), secret_doors={"N"}, wall_rects=[opening_cover])
    assert effective_wall_rects(room, False) == [opening_cover]
    opened = effective_wall_rects(room, True)
    assert not any(rx <= 250.0 <= rx + rw and ry <= 20.0 <= ry + rh for rx, ry, rw, rh in opened)


def test_wall_rects_do_not_block_door_transition() -> None:
    lvl = generate_dungeon_level(level_index=0, master_seed=1987)
    coord, room = next(
        (c, r)
        for c, r in lvl.rooms.items()
        if "N" in r.doors and (c[0], c[1] - 1) in lvl.rooms
    )
    player = PlayerSimState(room_coord=coord, x=PLAYFIELD_W * 0.5, y=40.0)
    rng = random.Random(9)

    transitioned = False
    for _ in range(30):
        events = step_room_simulation(lvl, player, [], 0.0, -1.0, False, {}, rng, 0.05)
        assert _circle_clear(player.x, player.y, PLAYER_RADIUS, effective_wall_rects(room, False))
        if events.room_changed:
            transitioned = True
            break

    assert transitioned
    assert player.room_coord == (coord[0], coord[1] - 1)


def test_combat_sim_has_no_pygame_import() -> None:
    source = Path(__file__).resolve().parents[1] / "src" / "systems" / "combat_sim.py"
    text = source.read_text(encoding="utf-8")
    assert "import pygame" not in text
    assert "from pygame" not in text


def test_ritual_combat_scramble_and_win() -> None:
    rng = random.Random(101)
    lvl = generate_dungeon_level(level_index=0, master_seed=101)
    warlock = next(r.warlock for r in lvl.rooms.values() if r.warlock is not None)

    session = RitualSession.start(warlock, rng)
    assert "".join(session.slots) != TARGET_WORD
    assert session.outcome == "ACTIVE"

    for target_idx, expected_char in enumerate(TARGET_WORD):
        if session.slots[target_idx] == expected_char:
            continue
        swap_idx = next(
            i for i in range(target_idx + 1, len(TARGET_WORD)) if session.slots[i] == expected_char
        )
        session.cursor_index = target_idx
        assert session.press_action() == "SELECTED"
        session.cursor_index = swap_idx
        res = session.press_action()
        if "".join(session.slots) == TARGET_WORD:
            assert res == "WON"
            break

    assert session.outcome == "WON"
    assert warlock.defeated is True


def test_ritual_combat_timeout_loses() -> None:
    rng = random.Random(7)
    lvl = generate_dungeon_level(level_index=1, master_seed=7)
    warlock = next(r.warlock for r in lvl.rooms.values() if r.warlock is not None)
    session = RitualSession.start(warlock, rng)

    outcome = session.tick(warlock.ritual_duration + 1.0)
    assert outcome == "LOST"
    assert warlock.defeated is False


def test_normalize_ritual_mode_and_adjacent_flag() -> None:
    assert normalize_ritual_mode("easy") == RITUAL_MODE_EASY
    for value in (None, "", "normal", "EASY", "legendary"):
        assert normalize_ritual_mode(value) == RITUAL_MODE_NORMAL
    assert adjacent_only_for_mode("normal") is True
    assert adjacent_only_for_mode(None) is True
    assert adjacent_only_for_mode("easy") is False


def test_ritual_session_defaults_and_start_flag() -> None:
    rng = random.Random(11)
    lvl = generate_dungeon_level(level_index=0, master_seed=11)
    warlock = next(r.warlock for r in lvl.rooms.values() if r.warlock is not None)

    assert RitualSession(warlock, list(TARGET_WORD)).adjacent_only is False
    assert isinstance(RitualSession.start(warlock, rng), RitualSession)
    assert RitualSession.start(warlock, rng).adjacent_only is False
    assert RitualSession.start(warlock, rng, adjacent_only=True).adjacent_only is True


def _warlock_for_ritual(seed: int):
    lvl = generate_dungeon_level(level_index=0, master_seed=seed)
    return next(r.warlock for r in lvl.rooms.values() if r.warlock is not None)


def _warlock_for_tier(tier: int) -> Warlock:
    return Warlock(
        warlock_id=tier,
        name=f"Warlock-{tier}",
        tier=tier,
        x=0.0,
        y=0.0,
        scramble_swaps=min(12, 3 + tier),
        ritual_duration=18.0,
    )


class _CountingRng(random.Random):
    def __init__(self, seed: int) -> None:
        super().__init__(seed)
        self.sample_calls = 0

    def sample(self, population, k):  # type: ignore[override]
        self.sample_calls += 1
        return super().sample(population, k)


def test_ritual_start_scramble_is_non_adjacent_and_far() -> None:
    for tier in range(1, 9):
        warlock = _warlock_for_tier(tier)
        for seed in range(64):
            session = RitualSession.start(warlock, random.Random(seed * 131 + tier))
            assert "".join(session.slots) != TARGET_WORD
            assert not _has_adjacent_duplicate(session.slots)
            distance = sum(a != b for a, b in zip(session.slots, TARGET_WORD))
            assert distance >= SCRAMBLE_MIN_DISTANCE


def test_ritual_start_applies_minimum_swap_operations() -> None:
    for tier in range(1, 9):
        warlock = _warlock_for_tier(tier)
        rng = _CountingRng(tier)
        RitualSession.start(warlock, rng)
        assert rng.sample_calls >= max(SCRAMBLE_MIN_SWAPS, warlock.scramble_swaps)
        assert len(_scramble_word(TARGET_WORD, 5, random.Random(tier))) == len(TARGET_WORD)


def test_ritual_start_is_deterministic() -> None:
    warlock = _warlock_for_tier(4)
    first = RitualSession.start(warlock, random.Random(2026)).slots
    second = RitualSession.start(warlock, random.Random(2026)).slots
    assert first == second


def test_ritual_start_fallback_is_valid_when_attempts_exhausted(monkeypatch) -> None:
    from src.systems import ritual_combat

    monkeypatch.setattr(ritual_combat, "SCRAMBLE_MAX_ATTEMPTS", 0)
    session = ritual_combat.RitualSession.start(_warlock_for_tier(1), random.Random(0))
    assert session.slots == list(reversed(TARGET_WORD))
    assert not _has_adjacent_duplicate(session.slots)
    distance = sum(a != b for a, b in zip(session.slots, TARGET_WORD))
    assert distance >= SCRAMBLE_MIN_DISTANCE


def test_normal_move_cursor_clamps_without_wrap() -> None:
    warlock = _warlock_for_ritual(202)
    session = RitualSession(
        warlock, ["A"] * 8, adjacent_only=True
    )
    for _ in range(20):
        session.move_cursor(1)
    assert session.cursor_index == 6
    for _ in range(20):
        session.move_cursor(-1)
    assert session.cursor_index == 0

    short = RitualSession(warlock, ["A"], adjacent_only=True)
    short.move_cursor(1)
    assert short.cursor_index == 0
    short.move_cursor(-1)
    assert short.cursor_index == 0


def test_normal_press_action_swaps_adjacent_pair_only() -> None:
    warlock = _warlock_for_ritual(303)
    session = RitualSession(
        warlock,
        ["B", "A", "C", "D", "E", "F", "G", "H"],
        cursor_index=0,
        adjacent_only=True,
    )
    assert session.press_action() == "SWAPPED"
    assert session.slots[:2] == ["A", "B"]
    assert session.selected_index is None
    assert session.cursor_index == 0
    # Never enters the EASY select state.
    assert session.press_action() != "SELECTED"


def test_normal_press_action_solves_word_and_defeats_warlock() -> None:
    warlock = _warlock_for_ritual(404)
    almost = list(TARGET_WORD)
    almost[0], almost[1] = almost[1], almost[0]
    session = RitualSession(warlock, almost, cursor_index=0, adjacent_only=True)

    assert session.press_action() == "WON"
    assert "".join(session.slots) == TARGET_WORD
    assert session.outcome == "WON"
    assert warlock.defeated is True


def test_scattered_runes_lock_weapons_until_collected_or_expired() -> None:
    rng = random.Random(55)
    lvl = generate_dungeon_level(level_index=0, master_seed=55)
    room = lvl.rooms[lvl.spawn_coord]
    player = PlayerSimState(room_coord=lvl.spawn_coord, x=PLAYFIELD_W * 0.5, y=PLAYFIELD_H * 0.5)
    projectiles: list[Projectile] = []
    weapon = {"cooldown": 0.1, "cast_cost": 1.0, "damage": 20.0, "projectile_speed": 300.0}

    assert can_fire_weapons(room) is True
    drops = scatter_warlock_runes(room, PLAYFIELD_W * 0.5, PLAYFIELD_H * 0.5, rng, ttl=10.0)
    assert len(drops) == 4
    assert can_fire_weapons(room) is False

    ev = step_room_simulation(lvl, player, projectiles, 0.0, 0.0, True, weapon, rng, dt=0.016)
    assert ev.fired is False
    assert len(projectiles) == 0

    step_room_simulation(lvl, player, projectiles, 0.0, 0.0, False, weapon, rng, dt=10.5)
    assert can_fire_weapons(room) is True
    ev2 = step_room_simulation(lvl, player, projectiles, 0.0, 0.0, True, weapon, rng, dt=0.016)
    assert ev2.fired is True
    assert len(projectiles) == 1


def test_ritual_tick_large_dt_expires_without_underflow() -> None:
    warlock = _warlock_for_tier(2)
    session = RitualSession(warlock, ["Z"] * len(TARGET_WORD), time_remaining=0.05)
    session.time_remaining = 0.05

    assert session.tick(1000.0) == "LOST"
    assert session.time_remaining == 0.0
    assert session.outcome == "LOST"
    assert warlock.defeated is False


def test_ritual_tick_clamps_negative_dt() -> None:
    warlock = _warlock_for_tier(2)
    session = RitualSession(warlock, ["Z"] * len(TARGET_WORD), time_remaining=5.0)

    assert session.tick(-3.0) == "ACTIVE"
    assert session.time_remaining == pytest.approx(5.0)


def test_ritual_tick_solve_wins_on_expiry_tick() -> None:
    warlock = _warlock_for_tier(2)
    session = RitualSession(warlock, list(TARGET_WORD), time_remaining=0.05)

    assert session.tick(0.05) == "WON"
    assert session.time_remaining == 0.0
    assert session.outcome == "WON"
    assert warlock.defeated is True


def test_ritual_press_action_solves_at_zero_time() -> None:
    warlock = _warlock_for_tier(2)
    almost = list(TARGET_WORD)
    almost[0], almost[1] = almost[1], almost[0]
    session = RitualSession(warlock, almost, time_remaining=0.0, adjacent_only=True)

    assert session.press_action() == "WON"
    assert session.outcome == "WON"
    assert warlock.defeated is True


def test_ritual_press_action_non_solving_swap_at_zero_time_loses() -> None:
    warlock = _warlock_for_tier(2)
    session = RitualSession(
        warlock, ["B", "A", "C", "D", "E", "F", "G", "H"],
        time_remaining=0.0,
        adjacent_only=True,
    )

    assert session.press_action() == "LOST"
    assert session.outcome == "LOST"
    assert warlock.defeated is False


def test_ritual_session_restarts_fully_reset_after_win() -> None:
    warlock = _warlock_for_tier(2)
    almost = list(TARGET_WORD)
    almost[0], almost[1] = almost[1], almost[0]
    won = RitualSession(warlock, almost, adjacent_only=True)
    assert won.press_action() == "WON"

    fresh = RitualSession.start(warlock, random.Random(2026), adjacent_only=True)
    assert fresh.outcome == "ACTIVE"
    assert fresh.cursor_index == 0
    assert fresh.selected_index is None
    assert fresh.time_remaining == warlock.ritual_duration
    assert fresh.max_time == warlock.ritual_duration
    assert fresh.slots is not won.slots
    assert "".join(fresh.slots) != TARGET_WORD


def test_ritual_custom_target_word_is_scrambled_and_must_be_solved() -> None:
    warlock = _warlock_for_tier(3)
    target = "GRIMOIRE"
    session = RitualSession.start(warlock, random.Random(77), target_word=target)

    assert session.target_word == target
    assert "".join(session.slots) != target
    assert sorted(session.slots) == sorted(target)

    for idx, expected_char in enumerate(target):
        if session.slots[idx] == expected_char:
            continue
        swap_idx = next(i for i in range(idx + 1, len(target)) if session.slots[i] == expected_char)
        session.cursor_index = idx
        assert session.press_action() == "SELECTED"
        session.cursor_index = swap_idx
        result = session.press_action()
        if "".join(session.slots) == target:
            assert result == "WON"
            break

    assert session.outcome == "WON"
    assert session.warlock.defeated is True


def test_ritual_custom_target_word_rejects_different_word() -> None:
    warlock = _warlock_for_tier(3)
    session = RitualSession(
        warlock,
        list("GRIMOIRE"),
        target_word="GRIMOIRE",
        time_remaining=5.0,
        max_time=5.0,
    )

    other = list("GRIMOIRE")
    other[0], other[1] = other[1], other[0]
    session.slots = other
    assert session.tick(0.1) == "ACTIVE"
    assert session.outcome == "ACTIVE"
    assert warlock.defeated is False


def test_ritual_duration_multiplier_scales_timers() -> None:
    warlock = _warlock_for_tier(2)
    base = warlock.ritual_duration

    doubled = RitualSession.start(warlock, random.Random(1), duration_multiplier=2.0)
    assert doubled.time_remaining == pytest.approx(base * 2.0)
    assert doubled.max_time == pytest.approx(base * 2.0)

    shrunk = RitualSession.start(warlock, random.Random(1), duration_multiplier=0.75)
    assert shrunk.time_remaining == pytest.approx(base * 0.75)
    assert shrunk.max_time == pytest.approx(base * 0.75)
