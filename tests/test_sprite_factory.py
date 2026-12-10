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


def test_wall_and_floor_tiles_are_32px_deterministic_and_warm() -> None:
    sf = SpriteFactory(scale=2)
    wall = sf.build_stone_wall_tile(3, 1)
    assert wall.get_size() == (32, 32)
    assert _hash(wall) == _hash(SpriteFactory(scale=2).build_stone_wall_tile(3, 1))

    floor = sf.build_flagstone_tile(3, 2)
    assert floor.get_size() == (32, 32)
    assert _hash(floor) == _hash(SpriteFactory(scale=2).build_flagstone_tile(3, 2))

    # Warm sandstone/granite: red channel dominates blue.
    assert _mean_channel(wall, 0) > _mean_channel(wall, 2)
    assert _mean_channel(floor, 0) > _mean_channel(floor, 2)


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
    # 16x16 art at scale 2 = 32px, plus the 1px outline on each side = 34px.
    assert sf.get_player_frames()[0].get_size() == (34, 34)
    assert sf.get_crystal_sprite().get_size() == (26, 22)
    assert sf.get_rune_sprite("RED").get_flags() & pygame.SRCALPHA


def test_ground_shadow_is_alpha_ellipse() -> None:
    sf = SpriteFactory(scale=2)
    shadow = sf.build_ground_shadow(20, 8)
    assert shadow.get_flags() & pygame.SRCALPHA
    assert shadow.get_at((10, 4)).a > 0
    assert shadow.get_at((0, 0)).a == 0
    assert _hash(shadow) == _hash(SpriteFactory(scale=2).build_ground_shadow(20, 8))
