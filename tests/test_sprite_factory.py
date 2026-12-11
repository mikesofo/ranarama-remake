from __future__ import annotations

import hashlib

import pygame

from src.render.sprite_factory import (
    _WARLOCK_GRIDS,
    _WARLOCK_ORB_CENTER,
    LIGHT_WARM,
    LIGHT_WARM_PLAYER,
    MERVYN_LIGHT_RAISE_PX,
    PLAYER_LIGHT_DIM,
    WARLOCK_ROBE_HIGHLIGHT_MIX,
    SpriteFactory,
    lowest_opaque_row,
)

pygame.init()


def _hash(surf: pygame.Surface) -> str:
    return hashlib.sha256(pygame.image.tobytes(surf, "RGBA")).hexdigest()


def _mean_channel(surf: pygame.Surface, channel: int) -> float:
    w, h = surf.get_size()
    total = 0
    for y in range(h):
        for x in range(w):
            total += surf.get_at((x, y))[channel]
    return total / (w * h)


def _mean_luminance(surf: pygame.Surface) -> float:
    return sum(_mean_channel(surf, c) for c in range(3)) / 3.0


def _mean_distance(a: pygame.Surface, b: pygame.Surface) -> float:
    return sum(
        (_mean_channel(a, c) - _mean_channel(b, c)) ** 2 for c in range(3)
    ) ** 0.5


def test_wall_and_floor_tiles_are_32px_deterministic_and_contrasted() -> None:
    sf = SpriteFactory(scale=2)
    wall = sf.build_stone_wall_tile(3, 1)
    assert wall.get_size() == (32, 32)
    assert _hash(wall) == _hash(SpriteFactory(scale=2).build_stone_wall_tile(3, 1))

    floor = sf.build_flagstone_tile(3, 2)
    assert floor.get_size() == (32, 32)
    assert _hash(floor) == _hash(SpriteFactory(scale=2).build_flagstone_tile(3, 2))

    # Cold slate masonry: blue dominates red and reads darker than the warm floor.
    assert _mean_channel(wall, 2) > _mean_channel(wall, 0)
    assert _mean_luminance(wall) < _mean_luminance(floor) - 10.0
    # Warm sandy flagstones: red dominates blue.
    assert _mean_channel(floor, 0) > _mean_channel(floor, 2)
    # The two ramps stay visually distinct.
    assert _mean_distance(wall, floor) > 30.0


def test_tile_variants_differ() -> None:
    sf = SpriteFactory(scale=2)
    assert _hash(sf.build_stone_wall_tile(0, 0)) != _hash(sf.build_stone_wall_tile(0, 1))
    assert _hash(sf.build_flagstone_tile(0, 0)) != _hash(sf.build_flagstone_tile(0, 1))


def test_pillar_cap_is_alpha_and_deterministic() -> None:
    sf = SpriteFactory(scale=2)
    cap = sf.build_pillar_cap(0)
    assert cap.get_size() == (32, 32)
    assert cap.get_flags() & pygame.SRCALPHA
    assert _hash(cap) == _hash(SpriteFactory(scale=2).build_pillar_cap(0))
    # Cold slate: blue dominates red across the cap.
    assert _mean_channel(cap, 2) > _mean_channel(cap, 0)
    # Bright silver-grey top edge.
    top = cap.get_at((16, 0))
    assert top[:3] >= (180, 180, 190), f"top edge not bright silver: {top}"


def test_sconce_flame_is_compact_and_animates() -> None:
    sf = SpriteFactory(scale=2)
    for f in range(3):
        flame = sf.build_sconce_flame(f)
        assert flame.get_size() == (10, 14)
        assert flame.get_flags() & pygame.SRCALPHA
    assert len({_hash(sf.build_sconce_flame(f)) for f in range(3)}) == 3

    sconce = sf.build_sconce(0)
    assert sconce.get_flags() & pygame.SRCALPHA
    # The compact bracket + flame must be smaller than the old 16x26 art.
    assert sconce.get_width() < 16 and sconce.get_height() < 26
    assert sconce.get_bounding_rect().width > 0


def test_brazier_has_grounded_feet_and_animates() -> None:
    sf = SpriteFactory(scale=2)
    brazier = sf.build_brazier(0)
    w, h = brazier.get_size()
    grounded = any(
        brazier.get_at((x, y)).a > 0
        and max(brazier.get_at((x, y))[:3]) < 80
        for y in range(h - 2, h)
        for x in range(w)
    )
    assert grounded, "brazier needs opaque dark feet on the bottom rows"
    assert len({_hash(sf.build_brazier(f)) for f in range(3)}) == 3


def test_rug_builders_sizes_colours_and_determinism() -> None:
    sf = SpriteFactory(scale=2)
    sizes = {
        "carpet_rug_2x2": (64, 64),
        "carpet_runner_h": (64, 32),
        "carpet_runner_v": (32, 64),
    }
    hashes = set()
    for kind, size in sizes.items():
        rug = sf.build_carpet_rug(kind)
        assert rug.get_size() == size, f"{kind} size {rug.get_size()}"
        assert rug.get_flags() & pygame.SRCALPHA, f"{kind} not SRCALPHA"
        assert _hash(rug) == _hash(SpriteFactory(scale=2).build_carpet_rug(kind))
        pixels = {
            tuple(rug.get_at((x, y))[:3])
            for y in range(size[1])
            for x in range(size[0])
        }
        assert any(r > 90 and r > b for r, g, b in pixels), f"{kind} lacks crimson"
        assert (212, 172, 64) in pixels, f"{kind} lacks gold"
        hashes.add(_hash(rug))
    assert len(hashes) == 3, "rug kinds should differ"


def test_frog_sprite_has_distinct_colours() -> None:
    sf = SpriteFactory(scale=2)
    frame = sf.get_player_frames()[0]
    pixels = {
        tuple(frame.get_at((x, y))[:3])
        for y in range(frame.get_height())
        for x in range(frame.get_width())
        if frame.get_at((x, y)).a > 0
    }
    assert (248, 216, 56) in pixels, "frog should have yellow pupils"
    assert (16, 16, 24) in pixels, "frog should have black eye/outline pixels"
    assert (64, 216, 96) in pixels or (32, 136, 64) in pixels, "frog should be green"


def test_carpet_tile_sizes_and_colours() -> None:
    sf = SpriteFactory(scale=2)
    crimson = sf.build_carpet_tile("crimson")
    blue = sf.build_carpet_tile("blue")
    assert crimson.get_size() == (32, 32)
    assert _hash(crimson) != _hash(blue)
    assert _hash(crimson) == _hash(SpriteFactory(scale=2).build_carpet_tile("crimson"))


def test_glow_halo_is_alpha() -> None:
    sf = SpriteFactory(scale=2)
    glow = sf.build_glow_halo(12)
    assert glow.get_flags() & pygame.SRCALPHA
    assert glow.get_size() == (24, 24)


def test_decoration_props_build_and_are_deterministic() -> None:
    sf = SpriteFactory(scale=2)
    builders = {
        "sconce": lambda: sf.build_sconce(0),
        "brazier": lambda: sf.build_brazier(0),
        "banner": lambda: sf.build_banner("emerald"),
        "barrel": sf.build_barrel,
        "bookshelf": sf.build_bookshelf,
        "pedestal": sf.build_pedestal,
    }
    for name, build in builders.items():
        surf = build()
        assert surf.get_flags() & pygame.SRCALPHA, f"{name} is not SRCALPHA"
        assert surf.get_width() > 0 and surf.get_height() > 0
        assert _hash(surf) == _hash(build()), f"{name} is not deterministic"


def test_flame_props_animate() -> None:
    sf = SpriteFactory(scale=2)
    hashes = {_hash(sf.build_sconce(f)) for f in range(3)}
    assert len(hashes) == 3, "sconce frames should differ"
    hashes_b = {_hash(sf.build_brazier(f)) for f in range(3)}
    assert len(hashes_b) == 3, "brazier frames should differ"


def test_banner_crest_variety() -> None:
    sf = SpriteFactory(scale=2)
    hashes = {_hash(sf.build_banner(k)) for k in ("crimson", "emerald", "gold")}
    assert len(hashes) == 3, "banner crests should differ"


def test_projectile_frames_differ_and_defaults_work() -> None:
    sf = SpriteFactory(scale=2)
    default = sf.get_projectile_sprite(3)
    assert default.get_size() == sf.get_projectile_sprite(3, 0).get_size()
    hashes = {_hash(sf.get_projectile_sprite(3, f)) for f in range(6)}
    assert len(hashes) > 1, "projectile frames should animate"


def test_glyph_frames_pulse_and_used_distinguishable() -> None:
    sf = SpriteFactory(scale=2)
    default = sf.get_glyph_sprite("POWER", used=False)
    pulsing = {_hash(sf.get_glyph_sprite("POWER", used=False, frame=f)) for f in range(4)}
    assert len(pulsing) > 1, "glyph should pulse between frames"
    assert _hash(default) != _hash(sf.get_glyph_sprite("POWER", used=True))


def test_outline_wraps_coloured_shape() -> None:
    base = pygame.Surface((4, 4), flags=pygame.SRCALPHA)
    base.fill((0, 0, 0, 0))
    pygame.draw.rect(base, (220, 60, 60, 255), pygame.Rect(1, 1, 2, 2))
    out = SpriteFactory._outline(base)
    assert out.get_size() == (6, 6)
    # A dark outline pixel now sits just outside the coloured block.
    assert out.get_at((1, 2)).a > 0
    assert out.get_at((1, 2))[:3] == (16, 16, 24)


def test_outline_respects_existing_dark_border() -> None:
    base = pygame.Surface((5, 5), flags=pygame.SRCALPHA)
    base.fill((0, 0, 0, 0))
    pygame.draw.rect(base, (16, 16, 24, 255), pygame.Rect(0, 0, 5, 5), 1)
    pygame.draw.rect(base, (240, 200, 80, 255), pygame.Rect(1, 1, 3, 3))
    out = SpriteFactory._outline(base)
    # Margin adjacent to the existing dark K ring stays transparent (no 2px border).
    assert out.get_at((0, 0)).a == 0


def test_entity_getters_apply_outline() -> None:
    sf = SpriteFactory(scale=2)
    # 24x24 art at scale 2 = 48px, plus the 1px outline on each side = 50px (D2).
    assert sf.get_player_frames()[0].get_size() == (50, 50)
    assert sf.get_crystal_sprite().get_size() == (26, 22)
    assert sf.get_rune_sprite("RED").get_flags() & pygame.SRCALPHA


def test_player_has_four_frames_and_all_eight_facings_differ() -> None:
    sf = SpriteFactory(scale=2)
    frames = sf.get_player_frames()
    assert len(frames) == 4
    assert len({_hash(f) for f in frames}) == 4
    facings = ("N", "S", "E", "W", "NE", "NW", "SE", "SW")
    firsts = {_hash(sf.get_player_frames(facing=f)[0]) for f in facings}
    assert len(firsts) == 8, "each facing should have a distinct first frame"
    # moving/flashing variants still return the same frame count.
    assert len(sf.get_player_frames(moving=True, flashing=True)) == 4


def test_player_attacking_pose_differs_from_idle() -> None:
    sf = SpriteFactory(scale=2)
    idle = sf.get_player_frames(facing="E")
    attack = sf.get_player_frames(facing="E", attacking=True)
    assert len(attack) == 4
    assert len({_hash(f) for f in attack}) == 4
    assert _hash(attack[0]) != _hash(idle[0])
    # Attack pose is directional.
    assert _hash(attack[0]) != _hash(sf.get_player_frames(facing="W", attacking=True)[0])


def test_enemy_archetypes_have_four_distinct_frames() -> None:
    sf = SpriteFactory(scale=2)
    for archetype in ("blade", "blob", "skull"):
        frames = sf.get_enemy_frames(archetype)
        assert len(frames) == 4, f"{archetype} should have 4 frames"
        assert len({_hash(f) for f in frames}) == 4, f"{archetype} frames should differ"


def test_hit_flash_frames_are_brighter() -> None:
    sf = SpriteFactory(scale=2)

    def lum(surf: pygame.Surface) -> float:
        return sum(_mean_channel(surf, c) for c in range(3)) / 3.0

    for archetype in ("blade", "blob", "skull"):
        normal = sf.get_enemy_frames(archetype)
        hit = sf.get_enemy_frames(archetype, hit=True)
        assert len(hit) == 4
        assert _hash(normal[0]) != _hash(hit[0])
        assert lum(hit[0]) > lum(normal[0]), f"{archetype} hit flash should brighten"


def test_warlock_grids_are_24x24_hooded_sorcerer() -> None:
    assert len(_WARLOCK_GRIDS) == 4
    for grid in _WARLOCK_GRIDS:
        assert len(grid) == 24
        assert all(len(row) == 24 for row in grid)
        # Blank top/bottom rows and side margins keep hover/outline from clipping.
        assert set(grid[0]) == {"."}
        assert set(grid[23]) == {"."}
        assert all(row[0] == "." and row[23] == "." for row in grid)
        flat = "".join(grid)
        # Pointed cowl with K outline and P/p fold shading.
        assert grid[1].count("K") >= 1
        assert {"P", "p", "K"} <= set(flat)
        # Recessed shadowed face.
        face = "".join(grid[5:8])
        assert "D" in face and "K" in face
        # Two bright eyes (C/Y) with a W glint beneath them.
        assert grid[6][11] in ("C", "Y")
        assert grid[6][13] in ("C", "Y")
        assert grid[7][11] == "W" and grid[7][13] == "W"
        # Staff shaft (M/D) rising to a W-cored crystal orb at the anchor.
        ox, oy = _WARLOCK_ORB_CENTER
        assert grid[oy][ox] == "W"
        assert any(grid[y][ox] in ("M", "D") for y in range(oy + 1, 21))


def test_warlock_frames_are_distinct_tiered_and_sized() -> None:
    sf = SpriteFactory(scale=1)
    frames = sf.get_warlock_frames(1)
    assert len(frames) == 4
    assert len({_hash(f) for f in frames}) == 4
    assert all(f.get_size() == (26, 26) for f in frames)
    assert _hash(frames[0]) != _hash(SpriteFactory(scale=1).get_warlock_frames(2)[0])
    # Deterministic across fresh factories.
    assert _hash(SpriteFactory(scale=1).get_warlock_frames(1)[0]) == _hash(frames[0])


def test_warlock_frames_carry_palette_eyes_and_pulsing_orb() -> None:
    sf = SpriteFactory(scale=1)
    frames = sf.get_warlock_frames(1)
    primary = (176, 72, 232, 255)
    secondary = (104, 36, 148, 255)
    bright = {(72, 232, 232), (248, 216, 56), (244, 244, 248)}
    cx, cy = _WARLOCK_ORB_CENTER
    orb_hashes = set()
    for frame in frames:
        colours = {
            tuple(frame.get_at((x, y)))
            for y in range(frame.get_height())
            for x in range(frame.get_width())
        }
        assert primary in colours, "frame missing tier primary"
        assert secondary in colours, "frame missing tier secondary"
        upper_bright = sum(
            1
            for y in range(frame.get_height() // 2)
            for x in range(frame.get_width())
            if tuple(frame.get_at((x, y))[:3]) in bright and frame.get_at((x, y)).a > 0
        )
        assert upper_bright >= 2, "frame needs >=2 bright eye pixels in upper half"
        # Finished surface carries a 1px outline border, so shift by one.
        assert sum(frame.get_at((cx + 1, cy + 1))[:3]) > 300, "orb not visible at anchor"
        crop = pygame.Surface((9, 9), flags=pygame.SRCALPHA)
        crop.blit(frame, (0, 0), pygame.Rect(cx + 1 - 4, cy + 1 - 4, 9, 9))
        orb_hashes.add(_hash(crop))
    assert len(orb_hashes) == 4, "orb pulse should differ across frames"


def test_warlock_robe_gains_a_tier_highlight_colour() -> None:
    assert WARLOCK_ROBE_HIGHLIGHT_MIX == 0.35
    robe_colors = [
        (176, 72, 232, 255),
        (56, 144, 248, 255),
        (224, 48, 64, 255),
        (64, 216, 96, 255),
        (248, 200, 48, 255),
    ]
    sf = SpriteFactory(scale=1)
    for tier in range(1, 6):
        primary = robe_colors[tier - 1]
        highlight = tuple(
            round(c + (255 - c) * WARLOCK_ROBE_HIGHLIGHT_MIX) for c in primary[:3]
        ) + (primary[3],)
        for frame in sf.get_warlock_frames(tier):
            colours = [
                tuple(frame.get_at((x, y)))
                for y in range(frame.get_height())
                for x in range(frame.get_width())
            ]
            assert primary in colours, f"tier {tier}: primary robe colour gone"
            lit = sum(1 for c in colours if c == highlight)
            assert lit >= 6, f"tier {tier}: only {lit} highlight pixels"


def test_warlock_orb_has_a_hot_core_and_outgrows_the_old_burst() -> None:
    sf = SpriteFactory(scale=1)
    cx, cy = _WARLOCK_ORB_CENTER
    anchor = (cx + 1, cy + 1)  # finished surface adds a 1px outline
    top_rows: list[int] = []
    for frame in sf.get_warlock_frames(1):
        core = frame.get_at(anchor)
        assert core.a > 200 and min(core[:3]) > 200, "no near-white crystal core at anchor"
        top_rows.append(
            min(
                y
                for y in range(frame.get_height())
                for x in range(cx - 4, cx + 5)
                if frame.get_at((x, y)).a > 0
            )
        )
    # The old 7-11px burst stopped at row 1; the hotter crystal reaches the top.
    assert min(top_rows) == 0, "crystal glow did not grow past the old 11px burst"


def test_warlock_ritual_combatant_and_mervyn_still_build() -> None:
    sf = SpriteFactory(scale=2)
    for idx in range(4):
        surf = sf.build_ritual_combatant("warlock", 1, "W", idx)
        assert surf.get_size() == (90, 96)
        assert any(
            surf.get_at((x, y)).a > 0 for x in range(0, 90, 6) for y in range(0, 96, 6)
        )
    mervyn = sf.build_ritual_combatant("mervyn", 1, "E", 0)
    assert mervyn.get_size() == (90, 96)
    assert any(
        mervyn.get_at((x, y)).a > 0 for x in range(0, 90, 6) for y in range(0, 96, 6)
    )


def test_wall_shadow_strip_fades_downward() -> None:
    sf = SpriteFactory(scale=2)
    strip = sf.build_wall_shadow_strip(64, 4)
    assert strip.get_flags() & pygame.SRCALPHA
    assert strip.get_size() == (64, 4)
    assert _hash(strip) == _hash(SpriteFactory(scale=2).build_wall_shadow_strip(64, 4))
    top_alpha = strip.get_at((10, 0)).a
    bottom_alpha = strip.get_at((10, 3)).a
    assert top_alpha > bottom_alpha, "shadow should fade from wall side to floor"
    assert 80 <= top_alpha <= 90, "wall shadow peak alpha should be about 85"
    assert bottom_alpha == 0, "wall shadow should fade fully to zero"
    assert strip.get_size() == sf.build_wall_shadow_strip(64).get_size()


def test_mervyn_dungeon_frames_are_scaled_and_cached() -> None:
    sf = SpriteFactory(scale=2)
    frames = sf.get_mervyn_dungeon_frames()
    assert len(frames) == 4
    player = sf.get_player_frames()
    expected = round(player[0].get_width() * 0.82)
    assert all(frame.get_size() == (expected, expected) for frame in frames)
    assert expected == 41
    again = sf.get_mervyn_dungeon_frames()
    assert [id(frame) for frame in frames] == [id(frame) for frame in again]
    assert _hash(frames[0]) != _hash(frames[1]), "scaled frames must stay distinct"
    assert len(sf.get_mervyn_dungeon_frames(facing="E")) == 4


def _scan_lowest_opaque_row(surf: pygame.Surface) -> int:
    w, h = surf.get_size()
    for y in range(h - 1, -1, -1):
        for x in range(w):
            if surf.get_at((x, y)).a > 0:
                return y
    return -1


def test_lowest_opaque_row_matches_drawn_feet_rows() -> None:
    # AC1: every default Mervyn dungeon frame reports its true bottom opaque row.
    sf = SpriteFactory(scale=2)
    frames = sf.get_mervyn_dungeon_frames()
    h = frames[0].get_height()
    rows = [lowest_opaque_row(frame) for frame in frames]
    assert all(0 <= row < h for row in rows)
    for frame, row in zip(frames, rows):
        assert any(frame.get_at((x, row)).a > 0 for x in range(frame.get_width()))
        for y in range(row + 1, h):
            assert all(frame.get_at((x, y)).a == 0 for x in range(frame.get_width()))
    assert any(row < h - 1 for row in rows), "feet must not reach the surface bottom"

    # AC2: helper agrees with an independent scan over facings and variants.
    for facing in ("N", "S", "E", "W", "NE", "NW", "SE", "SW"):
        for moving in (False, True):
            for attacking in (False, True):
                variant = sf.get_mervyn_dungeon_frames(
                    facing=facing, moving=moving, attacking=attacking
                )
                for frame in variant:
                    assert lowest_opaque_row(frame) == _scan_lowest_opaque_row(frame)

    # Two variants spot-checked fully independently of the helper.
    for facing, moving in (("E", False), ("SW", True)):
        frame = sf.get_mervyn_dungeon_frames(facing=facing, moving=moving)[2]
        assert lowest_opaque_row(frame) == _scan_lowest_opaque_row(frame)


def test_lowest_opaque_row_empty_deterministic_and_non_mutating() -> None:
    # AC3: a fully transparent surface has no opaque row.
    blank = pygame.Surface((6, 5), pygame.SRCALPHA)
    assert lowest_opaque_row(blank) == -1

    surf = pygame.Surface((4, 4), pygame.SRCALPHA)
    surf.set_at((1, 2), (255, 0, 0, 255))
    before = _hash(surf)
    first = lowest_opaque_row(surf)
    assert lowest_opaque_row(surf) == first
    assert _hash(surf) == before, "helper must not mutate the surface pixels"

    # Deterministic across independently constructed factories.
    frame_a = SpriteFactory(scale=2).get_mervyn_dungeon_frames()[0]
    frame_b = SpriteFactory(scale=2).get_mervyn_dungeon_frames()[0]
    assert lowest_opaque_row(frame_a) == lowest_opaque_row(frame_b)


def test_mervyn_light_raise_constant_is_int_in_range() -> None:
    # AC4: shared light-raise constant is a sane int.
    assert isinstance(MERVYN_LIGHT_RAISE_PX, int)
    assert 10 <= MERVYN_LIGHT_RAISE_PX <= 12



def test_new_wall_and_floor_props_build_and_are_deterministic() -> None:
    sf = SpriteFactory(scale=2)
    builders = {
        "shield": lambda: sf.build_shield("blue"),
        "crest": sf.build_crest,
        "crossed_weapons": sf.build_crossed_weapons,
        "window": lambda: sf.build_window("slit", 1),
        "cauldron": lambda: sf.build_cauldron(1),
        "weapon_rack": sf.build_weapon_rack,
        "chest": sf.build_chest,
        "gargoyle": sf.build_gargoyle,
    }
    for name, build in builders.items():
        surf = build()
        assert surf.get_flags() & pygame.SRCALPHA, f"{name} is not SRCALPHA"
        assert surf.get_width() > 0 and surf.get_height() > 0
        assert surf.get_bounding_rect().width > 0, f"{name} is empty"
        assert _hash(surf) == _hash(build()), f"{name} is not deterministic"


def test_cauldron_and_window_animate() -> None:
    sf = SpriteFactory(scale=2)
    cauldron = {_hash(sf.build_cauldron(f)) for f in range(4)}
    assert len(cauldron) >= 3, "cauldron should bubble across frames"
    window = {_hash(sf.build_window("glass", f)) for f in range(4)}
    assert len(window) >= 3, "window should stained-glass shift across frames"


def test_ground_shadow_is_alpha_ellipse() -> None:
    sf = SpriteFactory(scale=2)
    shadow = sf.build_ground_shadow(20, 8)
    assert shadow.get_flags() & pygame.SRCALPHA
    assert shadow.get_at((10, 4)).a > 0
    assert shadow.get_at((0, 0)).a == 0
    assert _hash(shadow) == _hash(SpriteFactory(scale=2).build_ground_shadow(20, 8))


def test_contact_shadow_is_dark_tight_ellipse() -> None:
    sf = SpriteFactory(scale=2)
    shadow = sf.build_contact_shadow(24)
    assert shadow.get_flags() & pygame.SRCALPHA
    assert shadow.get_size() == (24, 12)
    assert shadow.get_at((12, 6)).a >= 140
    assert shadow.get_at((0, 0)).a == 0
    rect = shadow.get_bounding_rect()
    assert rect.width == shadow.get_width()
    assert rect.height == shadow.get_height()
    assert shadow.get_at((rect.left + rect.width // 2, rect.top)).a > 0
    assert shadow.get_at((rect.left + rect.width // 2, rect.bottom - 1)).a > 0
    assert _hash(shadow) == _hash(SpriteFactory(scale=2).build_contact_shadow(24))


def test_cast_shadow_is_soft_and_fades_at_long_ends() -> None:
    sf = SpriteFactory(scale=2)
    shadow = sf.build_cast_shadow(28, 10)
    assert shadow.get_flags() & pygame.SRCALPHA
    assert shadow.get_size() == (28, 10)
    assert 28 > 2 * 10
    rows = [shadow.get_at((x, y)).a for x in range(28) for y in range(10)]
    assert max(rows) <= 90
    assert shadow.get_at((0, 5)).a == 0
    assert shadow.get_at((27, 5)).a == 0
    assert shadow.get_at((14, 5)).a > 0
    assert _hash(shadow) == _hash(SpriteFactory(scale=2).build_cast_shadow(28, 10))


def test_ritual_builders_are_alpha_deterministic_and_stable() -> None:
    sf = SpriteFactory(scale=2)

    frame = sf.build_ritual_frame(200, 120)
    assert frame.get_size() == (200, 120)
    assert frame.get_flags() & pygame.SRCALPHA
    assert frame.get_bounding_rect().width > 0
    assert _hash(frame) == _hash(SpriteFactory(scale=2).build_ritual_frame(200, 120))

    circle = sf.build_summoning_circle(48, 0)
    assert circle.get_size() == (96, 96)
    assert circle.get_flags() & pygame.SRCALPHA
    assert circle.get_bounding_rect().width > 0
    assert _hash(circle) == _hash(SpriteFactory(scale=2).build_summoning_circle(48, 0))
    assert _hash(circle) != _hash(sf.build_summoning_circle(48, 3))

    combos = [
        (False, False, False),
        (True, False, False),
        (False, True, False),
        (False, False, True),
    ]
    stone_hashes = set()
    for locked, selected, cursor in combos:
        stone = sf.build_runestone("R", locked, selected, cursor, 0)
        assert stone.get_size() == (36, 42)
        assert stone.get_flags() & pygame.SRCALPHA
        assert stone.get_bounding_rect().width > 0
        assert _hash(stone) == _hash(
            SpriteFactory(scale=2).build_runestone("R", locked, selected, cursor, 0)
        )
        stone_hashes.add(_hash(stone))
    assert len(stone_hashes) == len(combos), "runestone variants should differ"

    beam = sf.build_ritual_beam(0.5, 1.0, 0)
    assert beam.get_flags() & pygame.SRCALPHA
    assert beam.get_bounding_rect().width > 0
    assert beam.get_size() == sf.build_ritual_beam(0.0, 0.2, 2).get_size()
    assert _hash(beam) == _hash(SpriteFactory(scale=2).build_ritual_beam(0.5, 1.0, 0))

    mana = sf.build_mana_bar(0.75, 0)
    assert mana.get_flags() & pygame.SRCALPHA
    assert mana.get_bounding_rect().width > 0
    assert mana.get_size() == sf.build_mana_bar(0.1, 3).get_size()
    assert _hash(mana) == _hash(SpriteFactory(scale=2).build_mana_bar(0.75, 0))


def test_chamber_backdrop_is_opaque_and_deterministic() -> None:
    sf = SpriteFactory(scale=2)
    backdrop = sf.build_chamber_backdrop(640, 360)
    assert backdrop.get_size() == (640, 360)
    assert backdrop.get_flags() & pygame.SRCALPHA
    assert backdrop.get_bounding_rect().width > 0
    for pt in ((0, 0), (639, 0), (0, 359), (639, 359), (320, 180)):
        assert backdrop.get_at(pt).a == 255, f"backdrop must be opaque at {pt}"
    assert _hash(backdrop) == _hash(SpriteFactory(scale=2).build_chamber_backdrop(640, 360))


def test_pentagram_floor_is_deterministic_and_phase_animated() -> None:
    sf = SpriteFactory(scale=2)
    floor = sf.build_pentagram_floor(48, 0)
    assert floor.get_size() == (96, 96)
    assert floor.get_flags() & pygame.SRCALPHA
    assert floor.get_bounding_rect().width > 0
    assert _hash(floor) == _hash(SpriteFactory(scale=2).build_pentagram_floor(48, 0))
    assert _hash(floor) != _hash(sf.build_pentagram_floor(48, 3))


def test_plinth_is_deterministic_with_lit_top() -> None:
    sf = SpriteFactory(scale=2)
    plinth = sf.build_plinth()
    assert plinth.get_flags() & pygame.SRCALPHA
    assert plinth.get_bounding_rect().width > 0
    assert _hash(plinth) == _hash(SpriteFactory(scale=2).build_plinth())
    top = plinth.get_at((plinth.get_width() // 2, 2))
    base = plinth.get_at((plinth.get_width() // 2, plinth.get_height() - 2))
    assert sum(top[:3]) > sum(base[:3]), "top surface should be lighter than the base"


def test_mana_bar_has_segment_dividers() -> None:
    sf = SpriteFactory(scale=2)
    mana = sf.build_mana_bar(0.9, 0)
    assert mana.get_size() == (320, 16)
    divider_x = 32
    assert mana.get_at((divider_x, 8))[:3] == (12, 14, 20)


def _has_color(surf: pygame.Surface, pred) -> bool:
    w, h = surf.get_size()
    for y in range(h):
        for x in range(w):
            if pred(surf.get_at((x, y))):
                return True
    return False


def _has_outline_ring(surf: pygame.Surface) -> bool:
    w, h = surf.get_size()
    for y in range(h):
        for x in range(w):
            px = surf.get_at((x, y))
            if px.a != 255 or tuple(px[:3]) != (16, 16, 24):
                continue
            for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                nx, ny = x + dx, y + dy
                if 0 <= nx < w and 0 <= ny < h:
                    q = surf.get_at((nx, ny))
                    if q.a > 0 and sum(q[:3]) >= 128:
                        return True
    return False


def test_ambient_overlay_indigo_gradient() -> None:
    from src.render.sprite_factory import AMBIENT_INDIGO, AMBIENT_MAX_ALPHA

    sf = SpriteFactory(scale=2)
    ambient = sf.build_ambient_overlay(640, 360)
    assert ambient.get_flags() & pygame.SRCALPHA
    assert ambient.get_size() == (640, 360)
    assert _hash(ambient) == _hash(SpriteFactory(scale=2).build_ambient_overlay(640, 360))
    corner = ambient.get_at((0, 0))
    centre = ambient.get_at((320, 180))
    assert corner.a > centre.a > 0, "centre must clear, corners darken but stay > 0"
    assert corner.a <= AMBIENT_MAX_ALPHA
    assert tuple(corner[:3]) == AMBIENT_INDIGO


def test_light_pool_is_radial_and_additive_ready() -> None:
    sf = SpriteFactory(scale=2)
    pool = sf.build_light_pool(24)
    assert pool.get_size() == (48, 48)
    assert pool.get_flags() & pygame.SRCALPHA
    assert _hash(pool) == _hash(SpriteFactory(scale=2).build_light_pool(24))
    centre = pool.get_at((24, 24))
    rim = pool.get_at((0, 0))
    assert centre.a > 0 and rim.a == 0
    assert sum(centre[:3]) > sum(rim[:3])
    assert sf.build_light_pool(10).get_size() == (20, 20)
    assert _hash(pool) != _hash(sf.build_light_pool(24, intensity=120))


def test_player_light_is_dimmed_without_changing_alpha() -> None:
    assert all(p < w for p, w in zip(LIGHT_WARM_PLAYER, LIGHT_WARM))
    warm_sum = sum(LIGHT_WARM)
    player_sum = sum(LIGHT_WARM_PLAYER)
    assert abs(player_sum / warm_sum - PLAYER_LIGHT_DIM) <= 0.03

    sf = SpriteFactory(scale=2)
    warm_pool = sf.build_light_pool(24, LIGHT_WARM)
    player_pool = sf.build_light_pool(24, LIGHT_WARM_PLAYER)
    warm_centre = warm_pool.get_at((24, 24))
    player_centre = player_pool.get_at((24, 24))
    assert abs(sum(player_centre[:3]) / sum(warm_centre[:3]) - PLAYER_LIGHT_DIM) <= 0.03
    assert player_centre.a == warm_centre.a, "peak alpha must be unchanged"


def test_decor_props_are_outlined_and_deterministic() -> None:
    sf = SpriteFactory(scale=2)
    builders = {
        "shield": lambda: sf.build_shield("blue"),
        "crest": sf.build_crest,
        "crossed_weapons": sf.build_crossed_weapons,
        "cauldron": lambda: sf.build_cauldron(1),
        "weapon_rack": sf.build_weapon_rack,
        "chest": sf.build_chest,
        "gargoyle": sf.build_gargoyle,
        "bookshelf": sf.build_bookshelf,
    }
    for name, build in builders.items():
        surf = build()
        assert _hash(surf) == _hash(build()), f"{name} not deterministic"
        assert _has_outline_ring(surf), f"{name} lacks an outlined ring"


def test_frog_is_polished_with_eyes_back_and_collar() -> None:
    sf = SpriteFactory(scale=2)
    frame = sf.get_player_frames(facing="S")[0]
    palette = {
        tuple(frame.get_at((x, y))[:3])
        for y in range(frame.get_height())
        for x in range(frame.get_width())
    }
    assert (248, 216, 56) in palette, "frog needs yellow eyes"
    assert (16, 16, 24) in palette, "frog needs black eye/border pixels"
    assert (32, 136, 64) in palette, "frog needs a mottled back (g)"
    assert (104, 36, 148) in palette, "frog needs a purple collar band (p)"


def test_ritual_geometry_is_anchored_connected_and_monotonic() -> None:
    import itertools

    from src.render.sprite_factory import (
        RITUAL_BEAM_RECT,
        RITUAL_CLASH_BASE,
        RITUAL_MERVYN_HAND,
        RITUAL_WARLOCK_STAFF,
    )

    assert RITUAL_MERVYN_HAND == (182, 196)
    assert RITUAL_WARLOCK_STAFF == (456, 196)
    assert RITUAL_CLASH_BASE == (320, 196)

    sf = SpriteFactory(scale=2)
    assert sf.ritual_clash_point(0.0) == RITUAL_CLASH_BASE
    assert sf.ritual_clash_point(0.0) == RITUAL_CLASH_BASE == (320, 196)
    for p in (0.0, 0.5, 1.0):
        assert RITUAL_BEAM_RECT.collidepoint(sf.ritual_clash_point(p))
    xs = [sf.ritual_clash_point(p)[0] for p in (0.0, 0.25, 0.5, 0.75, 1.0)]
    assert xs == sorted(xs), "clash x must be non-decreasing with progress"
    assert sf.ritual_clash_point(1.0)[0] > sf.ritual_clash_point(0.0)[0]
    assert sf.ritual_clash_point(1.0)[0] <= RITUAL_WARLOCK_STAFF[0]

    for p in (0.0, 0.5, 1.0):
        for frame in range(4):
            spine = sf.ritual_beam_geometry(p, frame)
            assert spine[0] == RITUAL_MERVYN_HAND
            assert spine[-1] == RITUAL_WARLOCK_STAFF
            assert sf.ritual_clash_point(p) in spine
            for (x0, y0), (x1, y1) in itertools.pairwise(spine):
                assert abs(x1 - x0) <= 24 and abs(y1 - y0) <= 24


def test_ritual_combatants_cast_from_chest_anchors() -> None:
    from src.render.sprite_factory import RITUAL_MERVYN_HAND, RITUAL_WARLOCK_STAFF

    # The overlay blits each 90x96 surface at these midbottom positions, so the
    # local casting anchors follow from the absolute constants plus the top-lefts.
    surf_size = (90, 96)
    midbottom = {"mervyn": (150, 244), "warlock": (490, 244)}
    topleft = {
        kind: (mx - surf_size[0] // 2, my - surf_size[1])
        for kind, (mx, my) in midbottom.items()
    }
    mervyn_hand = (
        RITUAL_MERVYN_HAND[0] - topleft["mervyn"][0],
        RITUAL_MERVYN_HAND[1] - topleft["mervyn"][1],
    )
    warlock_staff = (
        RITUAL_WARLOCK_STAFF[0] - topleft["warlock"][0],
        RITUAL_WARLOCK_STAFF[1] - topleft["warlock"][1],
    )
    assert mervyn_hand == (77, 48)
    assert warlock_staff == (11, 48)

    sf = SpriteFactory(scale=2)
    for kind in ("mervyn", "warlock"):
        facing = "E" if kind == "mervyn" else "W"
        frames = [sf.build_ritual_combatant(kind, 3, facing, f) for f in range(4)]
        for surf in frames:
            assert surf.get_size() == surf_size
            assert surf.get_flags() & pygame.SRCALPHA
        assert len({_hash(s) for s in frames}) >= 2, f"{kind} frames should differ"
        assert _hash(frames[0]) == _hash(
            sf.build_ritual_combatant(kind, 3, facing, 0)
        )

    mervyn = sf.build_ritual_combatant("mervyn", 3, "E", 0)
    assert sum(mervyn.get_at(mervyn_hand)[:3]) > 400, "mervyn hand glow off-anchor"
    warlock = sf.build_ritual_combatant("warlock", 3, "W", 0)
    assert sum(warlock.get_at(warlock_staff)[:3]) > 300, "warlock staff glow off-anchor"

    # The old diagonal stick-line endpoints must be fully transparent now.
    for surf in (mervyn, warlock):
        for pt in ((7, 4), (83, 2)):
            assert surf.get_at(pt).a == 0, f"stale stick-line pixel at {pt}"


def test_ritual_beam_has_opposed_layers() -> None:
    sf = SpriteFactory(scale=2)
    beam = sf.build_ritual_beam(0.5, 1.0, 0)
    assert beam.get_flags() & pygame.SRCALPHA
    assert beam.get_size() == sf.build_ritual_beam(0.0, 0.2, 2).get_size()
    assert _hash(beam) == _hash(SpriteFactory(scale=2).build_ritual_beam(0.5, 1.0, 0))

    def cyan(p):
        return p.a > 0 and p.g > 200 and p.b > 200 and p.r < 160

    def violet(p):
        return p.a > 0 and p.r > 120 and p.b > 150 and p.g < 110

    assert _has_color(beam, cyan), "beam needs a cyan/gold side"
    assert _has_color(beam, violet), "beam needs a crimson/violet side"

    orb = sf.build_clash_orb(0.5, 0)
    assert orb.get_flags() & pygame.SRCALPHA
    assert _hash(orb) == _hash(SpriteFactory(scale=2).build_clash_orb(0.5, 0))
    assert orb.get_at((orb.get_width() // 2, orb.get_height() // 2))[:3] == (255, 255, 255)


def test_alcoves_glass_and_brazier_frames() -> None:
    sf = SpriteFactory(scale=2)
    a0 = sf.build_alcove(92, 120, 0)
    a2 = sf.build_alcove(92, 120, 2)
    assert a0.get_flags() & pygame.SRCALPHA
    assert a0.get_size() == (92, 120)
    assert _hash(a0) == _hash(SpriteFactory(scale=2).build_alcove(92, 120, 0))
    assert _hash(a0) != _hash(a2)

    def colourful(p):
        return p.a > 0 and (max(p[:3]) - min(p[:3])) > 90

    assert _has_color(a0, colourful), "alcove glass should not be flat black"

    # Arch-clipped: square corners outside the pointed arch stay transparent so
    # the chamber brickwork can show through instead of rainbow panel bars.
    w, h = a0.get_size()
    for pt in ((0, 0), (w - 1, 0), (0, 2), (w - 1, 2)):
        assert a0.get_at(pt).a == 0, f"corner {pt} must be transparent outside arch"

    # Midnight-indigo interior: blue dominates red and it stays dark.
    def indigo(p):
        return p.a == 255 and p.b > p.r and max(p[:3]) < 80

    assert _has_color(a0, indigo), "glass must be a dark indigo starfield"

    # Vertical gradient: lower glass is brighter than upper glass.
    def region_luminance(top: bool) -> float:
        ys = range(12, 58) if top else range(74, 118)
        total = 0
        count = 0
        for y in ys:
            for x in range(14, 78):
                p = a0.get_at((x, y))
                if indigo(p):
                    total += sum(p[:3])
                    count += 1
        return total / max(1, count)

    assert region_luminance(False) > region_luminance(True), "glass needs a vertical gradient"

    # Silver/gold star sparks per phase, with a phase-dependent bright count.
    bright_silver = (244, 246, 255)
    bright_gold = (250, 226, 140)
    dim_silver = (208, 214, 228)
    dim_gold = (212, 172, 64)

    def bright_stars(surf: pygame.Surface) -> int:
        return sum(
            1
            for y in range(surf.get_height())
            for x in range(surf.get_width())
            if tuple(surf.get_at((x, y))[:3]) in (bright_silver, bright_gold)
            and surf.get_at((x, y)).a == 255
        )

    def has_spark(surf: pygame.Surface) -> bool:
        return _has_color(
            surf,
            lambda p: p.a > 0 and tuple(p[:3]) in (bright_gold, dim_gold)
            or p.a > 0 and tuple(p[:3]) in (bright_silver, dim_silver),
        )

    assert has_spark(a0), "each phase needs at least one silver/gold spark"
    assert has_spark(a2), "each phase needs at least one silver/gold spark"
    assert bright_stars(a0) != bright_stars(a2), "phase must change bright-star count"

    # Grey ashlar stone at the arch crown.
    crown = a0.get_at((w // 2, 3))
    assert crown.a == 255, "arch crown should be stone"
    assert max(crown[:3]) - min(crown[:3]) < 45 and sum(crown[:3]) > 120, (
        f"crown should be grey stone, got {crown}"
    )

    # Vertical stone mullion pixels inside the glass.
    border = max(3, w // 9)
    span_x = w - 1 - 2 * border
    mullion_x = border + span_x // 3
    grey = [
        1
        for y in range(border, h - border)
        if max(a0.get_at((mullion_x, y))[:3]) - min(a0.get_at((mullion_x, y))[:3]) < 40
        and sum(a0.get_at((mullion_x, y))[:3]) > 120
    ]
    assert len(grey) >= 4, "alcove needs vertical stone mullion pixels"

    braz = {_hash(sf.build_ritual_brazier(f)) for f in range(3)}
    assert len(braz) >= 3, "ritual brazier needs >=3 distinct frames"

    backdrop = sf.build_chamber_backdrop(640, 360)

    def ember(p):
        return p.a == 255 and tuple(p[:3]) == (232, 96, 32)

    assert _has_color(backdrop, ember), "brazier niches should have ember variance"


def test_runestone_clean_face_locked_sparks_header_and_mana() -> None:
    sf = SpriteFactory(scale=2)
    plain = sf.build_runestone("R", False, False, False, 0)
    assert plain.get_size() == (36, 42)
    for pt in ((18, 10), (28, 21), (18, 32), (8, 21)):
        assert tuple(plain.get_at(pt)[:3]) != (30, 34, 48), "inner diamond must be gone"

    locked = sf.build_runestone("R", True, False, False, 0)
    assert locked.get_size() == (36, 42)
    corners = [
        locked.get_at((x, y))
        for x in range(6)
        for y in range(6)
    ]
    assert any(sum(p[:3]) > 600 for p in corners), "locked stone needs a bright spark"

    header = sf.build_ritual_header(560, 30)
    assert header.get_size() == (560, 30)
    assert header.get_flags() & pygame.SRCALPHA
    assert _hash(header) == _hash(SpriteFactory(scale=2).build_ritual_header(560, 30))

    def gold(p):
        return tuple(p[:3]) == (212, 172, 64) and p.a == 255

    assert _has_color(header, gold), "header needs gold trim"

    mana = sf.build_mana_bar(0.9, 0)
    assert mana.get_size() == (320, 16)
    assert tuple(mana.get_at((32, 8))[:3]) == (12, 14, 20)


def test_upgraded_render_contracts_consolidated() -> None:
    from src.render.sprite_factory import (
        LIGHT_POOL_RADII,
        RITUAL_BEAM_RECT,
        RITUAL_MERVYN_HAND,
        RITUAL_WARLOCK_STAFF,
    )

    sf = SpriteFactory(scale=2)
    assert RITUAL_MERVYN_HAND == (182, 196)
    assert RITUAL_WARLOCK_STAFF == (456, 196)
    assert RITUAL_BEAM_RECT == pygame.Rect(40, 136, 560, 128)
    assert RITUAL_BEAM_RECT.size == (560, 128)
    assert set(LIGHT_POOL_RADII) >= {"player", "sconce", "brazier", "glyph", "projectile"}
    assert sf.build_light_pool(16).get_flags() & pygame.SRCALPHA
    assert sf.build_gargoyle().get_bounding_rect().width > 0
    assert sf.build_ritual_combatant("mervyn", 1, "E", 0).get_width() >= 72
    spine = sf.ritual_beam_geometry(0.5, 0)
    assert spine[0] == RITUAL_MERVYN_HAND and spine[-1] == RITUAL_WARLOCK_STAFF
    assert sf.build_runestone("A", False, False, False, 0).get_size() == (36, 42)
    assert sf.build_ritual_header(560, 30).get_size() == (560, 30)
    assert sf.build_mana_bar(0.5, 0).get_size() == (320, 16)


def test_ritual_render_contracts_published_for_later_cards() -> None:
    from src.render.sprite_factory import (
        LIGHT_POOL_RADII,
        LIGHT_WARM_ENEMY,
        MERVYN_DUNGEON_SCALE,
        RITUAL_NICHE_CY,
        RITUAL_NICHE_INNER_CY,
        RITUAL_NICHE_INNER_XS,
        ritual_niche_cy,
    )

    assert RITUAL_NICHE_INNER_XS == (224, 416)
    assert RITUAL_NICHE_INNER_CY == 132
    assert RITUAL_NICHE_INNER_CY < RITUAL_NICHE_CY
    assert LIGHT_WARM_ENEMY == (89, 59, 25)
    assert LIGHT_POOL_RADII["enemy"] == 13
    assert sum(LIGHT_WARM_ENEMY) <= 0.4 * sum(LIGHT_WARM)
    assert LIGHT_POOL_RADII["player"] == 36
    assert MERVYN_DUNGEON_SCALE == 0.82
    for x in (96, 224, 416, 544):
        expected = RITUAL_NICHE_INNER_CY if x in RITUAL_NICHE_INNER_XS else RITUAL_NICHE_CY
        assert ritual_niche_cy(x) == expected


def test_chamber_backdrop_raises_inner_brazier_niches() -> None:
    from src.render.sprite_factory import (
        RITUAL_NICHE_CY,
        RITUAL_NICHE_INNER_CY,
        RITUAL_NICHE_XS,
        ritual_niche_cy,
    )

    sf = SpriteFactory(scale=2)
    backdrop = sf.build_chamber_backdrop(640, 360)
    ember = (232, 96, 32)
    seen: set[int] = set()
    for bx in RITUAL_NICHE_XS:
        cy = ritual_niche_cy(bx)
        # The ember bed is drawn at the niche bottom minus 9px (= cy + 19).
        assert tuple(backdrop.get_at((bx, cy + 19))[:3]) == ember, (
            f"niche at {bx} not drawn at cy {cy}"
        )
        seen.add(cy)
    assert seen == {RITUAL_NICHE_INNER_CY, RITUAL_NICHE_CY}


def test_warlock_combatant_is_flipped_with_real_orb_on_anchor() -> None:
    sf = SpriteFactory(scale=2)
    old_staff_colors = {(92, 70, 44), (150, 114, 72)}
    seen_hashes: set[str] = set()
    for frame in range(4):
        surf = sf.build_ritual_combatant("warlock", 3, "W", frame)
        assert surf.get_size() == (90, 96)
        seen_hashes.add(_hash(surf))

        bright = [
            (x, y)
            for x in range(9, 14)
            for y in range(46, 51)
            if surf.get_at((x, y)).a > 0 and sum(surf.get_at((x, y))[:3]) > 400
        ]
        assert bright, f"frame {frame}: no bright orb pixel near the (11,48) anchor"

        for x in range(90):
            for y in range(96):
                px = surf.get_at((x, y))
                assert (px.r, px.g, px.b) not in old_staff_colors, (
                    f"procedural staff colour leaked at ({x},{y})"
                )

        # The unflipped mirror used to hold a near-white orb at ~(66,42).
        mirror = surf.get_at((66, 42))
        assert not (mirror.r > 230 and mirror.g > 230 and mirror.b > 230), (
            "near-white orb still at the unflipped mirror"
        )
    assert len(seen_hashes) == 4, "four Warlock combatant frames must stay distinct"
