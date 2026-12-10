from __future__ import annotations

import hashlib

import pygame

from src.render.sprite_factory import SpriteFactory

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


def test_warlock_has_four_frames_and_tier_colours() -> None:
    sf = SpriteFactory(scale=2)
    frames = sf.get_warlock_frames(1)
    assert len(frames) == 4
    assert len({_hash(f) for f in frames}) == 4
    assert _hash(sf.get_warlock_frames(1)[0]) != _hash(sf.get_warlock_frames(2)[0])


def test_wall_shadow_strip_fades_downward() -> None:
    sf = SpriteFactory(scale=2)
    strip = sf.build_wall_shadow_strip(64, 4)
    assert strip.get_flags() & pygame.SRCALPHA
    assert strip.get_size() == (64, 4)
    assert _hash(strip) == _hash(SpriteFactory(scale=2).build_wall_shadow_strip(64, 4))
    top_alpha = strip.get_at((10, 0)).a
    bottom_alpha = strip.get_at((10, 3)).a
    assert top_alpha > bottom_alpha, "shadow should fade from wall side to floor"
    assert top_alpha > 0
    assert strip.get_size() == sf.build_wall_shadow_strip(64).get_size()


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
