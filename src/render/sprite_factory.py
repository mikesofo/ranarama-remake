from __future__ import annotations

import math
from dataclasses import dataclass, field

import pygame

PALETTE: dict[str, tuple[int, int, int, int]] = {
    ".": (0, 0, 0, 0),
    "K": (16, 16, 24, 255),
    "W": (244, 244, 248, 255),
    "S": (148, 156, 172, 255),
    "D": (76, 82, 98, 255),
    "G": (64, 216, 96, 255),
    "g": (32, 136, 64, 255),
    "Y": (248, 216, 56, 255),
    "O": (232, 128, 32, 255),
    "R": (224, 48, 64, 255),
    "B": (56, 144, 248, 255),
    "C": (72, 232, 232, 255),
    "P": (176, 72, 232, 255),
    "p": (104, 36, 148, 255),
    "M": (136, 84, 52, 255),
}

# Warm 1987 castle/tower-keep tile palette (sandstone ashlar + granite pavers).
# Kept separate from PALETTE so entity colours and the HUD are untouched.
_WARM_WALL: tuple[tuple[int, int, int], ...] = (
    (150, 120, 92),
    (138, 110, 84),
    (160, 132, 102),
    (144, 116, 90),
    (156, 128, 98),
    (132, 106, 82),
    (164, 136, 106),
    (148, 122, 94),
)
_WARM_FLOOR: tuple[tuple[int, int, int], ...] = (
    (104, 92, 78),
    (96, 86, 74),
    (110, 98, 82),
    (100, 90, 76),
    (108, 96, 80),
    (92, 82, 70),
    (112, 100, 84),
    (98, 88, 74),
)
_CARPET_TINTS: dict[str, tuple[tuple[int, int, int], tuple[int, int, int]]] = {
    "crimson": ((122, 26, 38), (72, 14, 24)),
    "blue": ((32, 52, 132), (16, 26, 84)),
}
_GOLD: tuple[int, int, int] = (212, 172, 64)

_FROG_IDLE_0 = [
    "....KK....KK....",
    "...KWWK..KWWK...",
    "...KWKWKKWKWK...",
    "..KGGGGGGGGGGK..",
    ".KGGGGGGGGGGGGK.",
    ".KGGYGGGGGGYGGK.",
    "KGGGGGGGGGGGGGGK",
    "KggggGGGGGGggggK",
    ".KggggggggggggK.",
    "KKKggggggggggKKK",
    "KggKggggggggKggK",
    "KggK.KKKKKK.KggK",
    ".KK..KggggK..KK.",
    "....KggKKggK....",
    "...KKK....KKK...",
    "................",
]

_FROG_IDLE_1 = [
    "................",
    "....KK....KK....",
    "...KWWK..KWWK...",
    "...KWKWKKWKWK...",
    "..KGGGGGGGGGGK..",
    ".KGGGGGGGGGGGGK.",
    ".KGGYGGGGGGYGGK.",
    "KGGGGGGGGGGGGGGK",
    "KggggGGGGGGggggK",
    ".KggggggggggggK.",
    "KKKggggggggggKKK",
    "KggK.KKKKKK.KggK",
    "KggK.KggggK.KggK",
    ".KK.KggKKggK.KK.",
    "....KKK..KKK....",
    "................",
]

_FROG_HOP_0 = [
    "................",
    "....KK....KK....",
    "...KWWK..KWWK...",
    "...KWKWKKWKWK...",
    "..KGGGGGGGGGGK..",
    ".KGGGGGGGGGGGGK.",
    ".KGGYGGGGGGYGGK.",
    "KGGGGGGGGGGGGGGK",
    "KggggGGGGGGggggK",
    ".KggggggggggggK.",
    "KKKggggggggggKKK",
    "KggKggggggggKggK",
    "KggKKKKKKKKKKggK",
    ".KKKggggggggKKK.",
    "...KKggggggKK...",
    "................",
]

_FROG_HOP_1 = [
    "....KK....KK....",
    "...KWWK..KWWK...",
    "...KWKWKKWKWK...",
    "..KGGGGGGGGGGK..",
    ".KGGGGGGGGGGGGK.",
    ".KGGYGGGGGGYGGK.",
    "KGGGGGGGGGGGGGGK",
    "KggggGGGGGGggggK",
    ".KggggggggggggK.",
    "KKKggggggggggKKK",
    "KggKggggggggKggK",
    "KggK.KKKKKK.KggK",
    "KggK.KggggK.KggK",
    ".KK..KggggK..KK.",
    "..KKK.KggK.KKK..",
    "......KKKK......",
]

_WARLOCK_0 = [
    "......KKKK......",
    ".....KppppK.....",
    "....KpPPPPpK....",
    "....KpPKKPpK....",
    "...KpPKRRKPpK...",
    "...KpPKKKKPpK...",
    "..KppPPPPPPppK..",
    ".KppPPPPPPPPppK.",
    ".KpYPPPPPPPPYpK.",
    "KppPPPPPPPPPPppK",
    "KppPPPPPPPPPPppK",
    ".KKpPPPPPPPPpKK.",
    "..KpPPPPPPPPpK..",
    "..KppPPPPPPppK..",
    "..KKKKKKKKKKKK..",
    "................",
]

_WARLOCK_1 = [
    "......KKKK......",
    ".....KppppK.....",
    "....KpPPPPpK....",
    "....KpPKKPpK....",
    "...KpPKYYKPpK...",
    "...KpPKKKKPpK...",
    "..KppPPPPPPppK..",
    ".KppPPPPPPPPppK.",
    "KppYPPPPPPPPYppK",
    "KppPPPPPPPPPPppK",
    ".KKpPPPPPPPPpKK.",
    "..KpPPPPPPPPpK..",
    "..KppPPPPPPppK..",
    ".KppPPPPPPPPppK.",
    ".KKKKKKKKKKKKKK.",
    "................",
]

_MINION_SKULL = [
    "....KKKKKKKK....",
    "...KSSSSSSSSK...",
    "..KSWWWWWWWWSSK.",
    "..KSWKKWWKKWSSK.",
    "..KSWKKWWKKWSSK.",
    "..KSWWWWWWWWSSK.",
    "...KSSWKKWSSSK..",
    "....KWWWWWWWK...",
    "....KWKWKWKWK...",
    ".....KKKKKKK....",
    "................",
    "................",
]

_MINION_BLOB = [
    ".....KKKKKK.....",
    "...KKRRRRRRKK...",
    "..KRRRRRRRRRRK..",
    ".KRRWWRRRRWWRRK.",
    ".KRRWKRRRRWKRRK.",
    "KRRRRRRRRRRRRRRK",
    "KRRRRRRRRRRRRRRK",
    "KRRRRRRRRRRRRRRK",
    ".KRRRRRRRRRRRRK.",
    "..KKKKKKKKKKKK..",
    "................",
    "................",
]

_MINION_BLADE = [
    ".......KK.......",
    "......KCCK......",
    "..KK..KCCK..KK..",
    ".KCCKKWWWWKKCCK.",
    "..KKWWWWWWWWKK..",
    "KKKKWWKRRKWWKKKK",
    "KCCKWWKRRKWWKCCK",
    "KKKKWWWWWWWWKKKK",
    "..KKWWWWWWWWKK..",
    ".KCCKKWWWWKKCCK.",
    "..KK..KCCK..KK..",
    "......KCCK......",
]

_NEST_SPAWNER = [
    "....KKKKKKKK....",
    "..KKDDDDDDDDKK..",
    ".KDDSSSSSSSSDDK.",
    "KDSSKKKKKKKKSSDK",
    "KDSKKRRRRRRKKSDK",
    "KDSKRRYYYYRRKSDK",
    "KDSKRRYYYYRRKSDK",
    "KDSKKRRRRRRKKSDK",
    "KDSSKKKKKKKKSSDK",
    ".KDDSSSSSSSSDDK.",
    "..KKDDDDDDDDKK..",
    "....KKKKKKKK....",
]

_CRYSTAL = [
    ".....KK.....",
    "....KCCK....",
    "...KCWWCK...",
    "..KCWWWWCK..",
    ".KCWWCCWWCK.",
    ".KCWCCCCWCK.",
    "..KCWWWWCK..",
    "...KCWWCK...",
    "....KCCK....",
    ".....KK.....",
]

_RUNE_BASE = [
    "....KKKK....",
    "..KKXXXXKK..",
    ".KXXXXXXXXK.",
    "KXXXWWWWXXXK",
    "KXXWXXXXWXXK",
    "KXXWXXXXWXXK",
    "KXXXWWWWXXXK",
    ".KXXXXXXXXK.",
    "..KKXXXXKK..",
    "....KKKK....",
]


def _render_ascii_grid(
    rows: list[str],
    palette: dict[str, tuple[int, int, int, int]] = PALETTE,
    scale: int = 1,
) -> pygame.Surface:
    height = len(rows)
    width = max(len(r) for r in rows) if height else 1
    surf = pygame.Surface((width, height), flags=pygame.SRCALPHA)
    surf.fill((0, 0, 0, 0))

    for y, row in enumerate(rows):
        for x, ch in enumerate(row):
            color = palette.get(ch)
            if color and color[3] > 0:
                surf.set_at((x, y), color)

    if scale > 1:
        surf = pygame.transform.scale(surf, (width * scale, height * scale))
    return surf


def _draw_cracks(
    surf: pygame.Surface,
    color: tuple[int, int, int],
    seed: int,
    size: int,
) -> None:
    """Draw three deterministic short crack segments onto ``surf``."""
    v = seed
    for _ in range(3):
        v = (v * 1103515245 + 12345) & 0x7FFFFFFF
        x0 = 4 + v % (size - 8)
        v = (v * 1103515245 + 12345) & 0x7FFFFFFF
        y0 = 4 + v % (size - 8)
        v = (v * 1103515245 + 12345) & 0x7FFFFFFF
        x1 = max(1, min(size - 2, x0 + (v % 9) - 4))
        v = (v * 1103515245 + 12345) & 0x7FFFFFFF
        y1 = max(1, min(size - 2, y0 + (v % 9) - 4))
        pygame.draw.line(surf, color, (x0, y0), (x1, y1))


@dataclass(slots=True)
class SpriteFactory:
    """Procedural pixel-art sprite generator and cache for Ranarama."""

    scale: int = 1
    _cache: dict[tuple[str, int], pygame.Surface] = field(default_factory=dict)

    @staticmethod
    def _orient(surf: pygame.Surface, facing: str) -> pygame.Surface:
        """Return ``surf`` reoriented for a compass facing using flip/rotate only."""
        if facing == "S":
            return surf
        if facing == "N":
            return pygame.transform.rotate(surf, 180)
        if facing == "E":
            return pygame.transform.rotate(surf, -90)
        if facing == "W":
            return pygame.transform.flip(pygame.transform.rotate(surf, -90), True, False)
        angles = {"NE": -135, "NW": 135, "SE": -45, "SW": 45}
        rotated = pygame.transform.rotate(surf, angles[facing])
        return pygame.transform.scale(rotated, surf.get_size())

    @staticmethod
    def _burst_surface(size: int, color: tuple[int, int, int, int]) -> pygame.Surface:
        """An 8-point star flash used for cast muzzles and pulses."""
        surf = pygame.Surface((size, size), flags=pygame.SRCALPHA)
        cx = cy = size // 2
        outer = size // 2
        inner = max(2, size // 6)
        pts: list[tuple[int, int]] = []
        for i in range(16):
            r = outer if i % 2 == 0 else inner
            ang = (i / 16.0) * math.tau
            pts.append((cx + int(math.cos(ang) * r), cy + int(math.sin(ang) * r)))
        pygame.draw.polygon(surf, color, pts)
        pygame.draw.circle(surf, (255, 255, 255, 235), (cx, cy), max(1, inner // 2))
        return surf

    @staticmethod
    def _outline(
        surf: pygame.Surface, color: tuple[int, int, int, int] = (16, 16, 24, 255)
    ) -> pygame.Surface:
        """Return a copy with a 1px dark border around non-dark opaque pixels.

        Pixels already bordered by the existing dark ``K`` art are left alone so the
        outline never thickens an existing border to 2px.
        """
        w, h = surf.get_size()
        out = pygame.Surface((w + 2, h + 2), flags=pygame.SRCALPHA)
        out.blit(surf, (1, 1))
        ow, oh = out.get_size()

        def _is_lit(px: pygame.Color) -> bool:
            return px.a > 0 and (px.r + px.g + px.b) >= 128

        for y in range(oh):
            for x in range(ow):
                if out.get_at((x, y)).a != 0:
                    continue
                for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                    nx, ny = x + dx, y + dy
                    if 0 <= nx < ow and 0 <= ny < oh and _is_lit(out.get_at((nx, ny))):
                        out.set_at((x, y), color)
                        break
        return out

    @staticmethod
    def _finish_entity(surf: pygame.Surface) -> pygame.Surface:
        """Apply the standard entity outline to ``surf``."""
        return SpriteFactory._outline(surf)

    def build_ground_shadow(self, w: int, h: int) -> pygame.Surface:
        """A soft dark SRCALPHA ellipse drawn beneath entities."""
        w = max(4, int(w))
        h = max(3, int(h))
        key = (f"ground_shadow_{w}x{h}", 1)
        if key not in self._cache:
            surf = pygame.Surface((w, h), flags=pygame.SRCALPHA)
            pygame.draw.ellipse(surf, (0, 0, 0, 92), pygame.Rect(0, 0, w, h))
            pygame.draw.ellipse(
                surf, (0, 0, 0, 70), pygame.Rect(w // 6, h // 6, max(2, w * 2 // 3),
                                                 max(2, h * 2 // 3))
            )
            self._cache[key] = surf
        return self._cache[key]

    def get_player_frames(
        self, facing: str = "S", moving: bool = False, flashing: bool = False
    ) -> list[pygame.Surface]:
        facing = (facing or "S").upper()
        if facing not in ("N", "S", "E", "W", "NE", "NW", "SE", "SW"):
            facing = "S"
        grids = (_FROG_IDLE_0, _FROG_IDLE_1, _FROG_HOP_0, _FROG_HOP_1)
        frames: list[pygame.Surface] = []
        for idx, grid in enumerate(grids):
            key = (f"player_{idx}_{facing}_{int(flashing)}", self.scale)
            if key not in self._cache:
                pal = dict(PALETTE)
                if flashing:
                    pal["G"] = (248, 64, 64, 255)
                    pal["g"] = (248, 224, 64, 255)
                base = self._finish_entity(_render_ascii_grid(grid, pal, self.scale))
                self._cache[key] = self._orient(base, facing)
            frames.append(self._cache[key])
        return frames

    def get_cast_flash(self, tier: int = 1) -> pygame.Surface:
        key = (f"cast_flash_t{tier}", self.scale)
        if key not in self._cache:
            tier_colors = [
                (96, 232, 120, 255),
                (72, 224, 248, 255),
                (128, 160, 255, 255),
                (248, 128, 32, 255),
                (248, 224, 56, 255),
                (232, 64, 232, 255),
                (255, 64, 80, 255),
                (255, 255, 255, 255),
            ]
            color = tier_colors[(max(1, tier) - 1) % len(tier_colors)]
            self._cache[key] = self._burst_surface(14 * self.scale, color)
        return self._cache[key]

    def get_enemy_frames(
        self, archetype: str, frightened: bool = False
    ) -> list[pygame.Surface]:
        key = (f"enemy_frames_{archetype}_{int(frightened)}", self.scale)
        if key in self._cache:
            return self._cache[key]

        pal = dict(PALETTE)
        if frightened:
            pal["R"] = (72, 168, 248, 255)
            pal["S"] = (136, 208, 255, 255)
        match archetype:
            case "blade":
                grid = _MINION_BLADE
            case "blob":
                grid = _MINION_BLOB
            case _:
                grid = _MINION_SKULL
        base = self._finish_entity(_render_ascii_grid(grid, pal, self.scale))
        w, h = base.get_size()

        frames: list[pygame.Surface]
        if archetype == "blade":
            frames = []
            for angle in (0, 45, 90, 135):
                rotated = pygame.transform.rotate(base, angle)
                frames.append(pygame.transform.scale(rotated, (w, h)))
        elif archetype == "blob":
            frames = [
                base,
                pygame.transform.scale(base, (int(w * 1.16), max(1, int(h * 0.86)))),
                pygame.transform.scale(base, (max(1, int(w * 0.88)), int(h * 1.14))),
            ]
        else:
            frames = [
                base,
                pygame.transform.scale(base, (w, max(1, h - max(1, self.scale)))),
                pygame.transform.scale(base, (w, h + max(1, self.scale))),
            ]
        self._cache[key] = frames
        return frames

    def get_minion_sprite(self, archetype: str, frightened: bool = False) -> pygame.Surface:
        return self.get_enemy_frames(archetype, frightened)[0]

    def get_warlock_frames(self, tier: int = 1) -> list[pygame.Surface]:
        robe_colors = [
            ((176, 72, 232, 255), (104, 36, 148, 255)),
            ((56, 144, 248, 255), (28, 72, 148, 255)),
            ((224, 48, 64, 255), (128, 20, 32, 255)),
            ((64, 216, 96, 255), (28, 112, 48, 255)),
            ((248, 200, 48, 255), (156, 112, 24, 255)),
        ]
        primary, secondary = robe_colors[(max(1, tier) - 1) % len(robe_colors)]
        frames: list[pygame.Surface] = []
        for idx, grid in enumerate((_WARLOCK_0, _WARLOCK_1)):
            key = (f"warlock_t{tier}_{idx}", self.scale)
            if key not in self._cache:
                pal = dict(PALETTE)
                pal["P"] = primary
                pal["p"] = secondary
                base = self._finish_entity(_render_ascii_grid(grid, pal, self.scale))
                self._cache[key] = base
            frames.append(self._cache[key])

        glow_key = (f"warlock_glow_t{tier}", self.scale)
        if glow_key not in self._cache:
            glow = self._burst_surface(10 * self.scale, (primary[0], primary[1], primary[2], 210))
            staff_x = int(13 * self.scale)
            staff_y = int(9 * self.scale)
            glowing: list[pygame.Surface] = []
            for base in frames:
                surf = base.copy()
                surf.blit(glow, glow.get_rect(center=(staff_x, staff_y)))
                glowing.append(surf)
            self._cache[glow_key] = glowing
        return frames + self._cache[glow_key]

    def get_nest_sprite(self, damaged: bool = False) -> pygame.Surface:
        key = (f"nest_{int(damaged)}", self.scale)
        if key not in self._cache:
            pal = dict(PALETTE)
            if damaged:
                pal["Y"] = (255, 255, 255, 255)
                pal["R"] = (255, 140, 40, 255)
            self._cache[key] = self._finish_entity(
                _render_ascii_grid(_NEST_SPAWNER, pal, self.scale)
            )
        return self._cache[key]

    def get_crystal_sprite(self) -> pygame.Surface:
        key = ("crystal", self.scale)
        if key not in self._cache:
            self._cache[key] = self._finish_entity(
                _render_ascii_grid(_CRYSTAL, PALETTE, self.scale)
            )
        return self._cache[key]

    def get_rune_sprite(self, rune_type: str) -> pygame.Surface:
        rune_key = rune_type.upper()
        key = (f"rune_{rune_key}", self.scale)
        if key not in self._cache:
            color_map = {
                "RED": (232, 48, 64, 255),
                "BLUE": (56, 144, 248, 255),
                "GREEN": (56, 216, 88, 255),
                "GOLD": (248, 212, 48, 255),
            }
            pal = dict(PALETTE)
            pal["X"] = color_map.get(rune_key, (220, 220, 220, 255))
            self._cache[key] = self._finish_entity(
                _render_ascii_grid(_RUNE_BASE, pal, self.scale)
            )
        return self._cache[key]

    def get_glyph_sprite(
        self, glyph_type: str, used: bool = False, frame: int = 0
    ) -> pygame.Surface:
        g_type = glyph_type.upper()
        idx = frame % 4
        key = (f"glyph_{g_type}_{int(used)}_{idx}", self.scale)
        if key not in self._cache:
            size = 24 * self.scale
            surf = pygame.Surface((size, size), flags=pygame.SRCALPHA)
            cx = size // 2
            cy = size // 2
            pulse = (0, 1, 2, 1)[idx]
            r = int(size * 0.42) + pulse * max(1, self.scale // 2)

            fg = (96, 104, 120, 200) if used else (248, 216, 64, 255)
            accent = (64, 72, 84, 180) if used else (96, 244, 240, 255)
            border = (32, 36, 48, 255)

            pygame.draw.circle(surf, border, (cx, cy), r + 2)
            pygame.draw.circle(surf, (44, 48, 64, 235), (cx, cy), r)
            if not used and pulse:
                ring = r + 2 + pulse
                pygame.draw.circle(surf, (*accent[:3], 120), (cx, cy), ring, width=1)
            pygame.draw.circle(surf, fg, (cx, cy), r, width=max(1, self.scale))

            inner = int(r * 0.68)
            if g_type == "SORCERY":
                pts = [
                    (cx, cy - inner),
                    (cx - inner, cy + int(inner * 0.75)),
                    (cx + inner, cy + int(inner * 0.75)),
                ]
                pygame.draw.polygon(surf, accent, pts, width=max(1, self.scale))
            elif g_type == "POWER":
                pts_up = [
                    (cx, cy - inner),
                    (cx - int(inner * 0.85), cy + int(inner * 0.5)),
                    (cx + int(inner * 0.85), cy + int(inner * 0.5)),
                ]
                pts_dn = [
                    (cx, cy + inner),
                    (cx - int(inner * 0.85), cy - int(inner * 0.5)),
                    (cx + int(inner * 0.85), cy - int(inner * 0.5)),
                ]
                pygame.draw.polygon(surf, accent, pts_up, width=max(1, self.scale))
                pygame.draw.polygon(surf, accent, pts_dn, width=max(1, self.scale))
            elif g_type == "SEEING":
                rect = pygame.Rect(cx - inner, cy - inner // 2, inner * 2, inner)
                pygame.draw.ellipse(surf, accent, rect, width=max(1, self.scale))
                pygame.draw.circle(surf, fg, (cx, cy), max(2, inner // 3))
            elif g_type == "TRAVEL":
                pts = [
                    (cx, cy - inner),
                    (cx + inner, cy),
                    (cx, cy + inner),
                    (cx - inner, cy),
                ]
                pygame.draw.polygon(surf, accent, pts, width=max(1, self.scale))

            self._cache[key] = self._finish_entity(surf)
        return self._cache[key]

    def get_projectile_sprite(self, tier: int = 1, frame: int = 0) -> pygame.Surface:
        idx = frame % 6
        key = (f"proj_t{tier}_f{idx}", self.scale)
        if key not in self._cache:
            tier_colors = [
                (96, 232, 120, 255),
                (72, 224, 248, 255),
                (128, 160, 255, 255),
                (248, 128, 32, 255),
                (248, 224, 56, 255),
                (232, 64, 232, 255),
                (255, 64, 80, 255),
                (255, 255, 255, 255),
            ]
            color = tier_colors[(max(1, tier) - 1) % len(tier_colors)]
            radius = (3 + min(3, tier // 3)) * self.scale
            pad = max(1, self.scale)
            size = radius * 2 + pad * 2
            surf = pygame.Surface((size, size), flags=pygame.SRCALPHA)
            cx = cy = size // 2
            ring = radius + pad - 1
            # Soft outer glow + rotating rune ring.
            pygame.draw.circle(surf, (*color[:3], 80), (cx, cy), radius + 2)
            pygame.draw.circle(surf, (*color[:3], 190), (cx, cy), ring, width=max(1, self.scale))
            for i in range(4):
                ang = math.tau * (i / 4.0 + idx / 24.0)
                dx = int(math.cos(ang) * ring)
                dy = int(math.sin(ang) * ring)
                pygame.draw.circle(surf, (255, 255, 255, 235), (cx + dx, cy + dy), pad)
            # Bright core.
            pygame.draw.circle(surf, color, (cx, cy), radius)
            pygame.draw.circle(surf, (255, 255, 255, 255), (cx, cy), max(1, radius // 2))
            self._cache[key] = surf
        return self._cache[key]

    def build_room_floor_tile(self, level_index: int = 0, tile_size: int = 16) -> pygame.Surface:
        key = (f"floor_{level_index}_{tile_size}", self.scale)
        if key not in self._cache:
            tints = [
                (34, 38, 52),
                (44, 34, 48),
                (30, 46, 44),
                (48, 40, 32),
                (36, 36, 58),
                (52, 32, 36),
                (28, 42, 54),
                (46, 44, 34),
            ]
            base = tints[level_index % len(tints)]
            size = tile_size * self.scale
            surf = pygame.Surface((size, size))
            surf.fill(base)
            border_dark = tuple(max(0, c - 10) for c in base)
            highlight = tuple(min(255, c + 8) for c in base)
            pygame.draw.rect(surf, border_dark, pygame.Rect(0, 0, size, size), width=1)
            pygame.draw.line(surf, highlight, (1, 1), (size - 2, 1))
            for idx in range(3):
                px = int((math.sin(idx * 2.1 + level_index) * 0.35 + 0.5) * (size - 4)) + 2
                py = int((math.cos(idx * 1.7 + level_index) * 0.35 + 0.5) * (size - 4)) + 2
                surf.set_at((px, py), border_dark)
            self._cache[key] = surf
        return self._cache[key]

    def build_stone_wall_tile(
        self, level_index: int = 0, variant: int = 0
    ) -> pygame.Surface:
        """A warm 32x32 ashlar block: offset courses, 1px mortar, TL lit / BR shaded."""
        key = (f"stone_wall_{level_index}_{variant}", 1)
        if key not in self._cache:
            size = 32
            base = _WARM_WALL[(level_index + variant) % len(_WARM_WALL)]
            surf = pygame.Surface((size, size))
            surf.fill(base)
            mortar = tuple(max(0, c - 44) for c in base)
            hi = tuple(min(255, c + 34) for c in base)
            hi2 = tuple(min(255, c + 18) for c in base)
            lo = tuple(max(0, c - 26) for c in base)
            # 1px mortar frame.
            pygame.draw.rect(surf, mortar, pygame.Rect(0, 0, size, size), 1)
            # Top-left highlight, bottom-right shadow.
            pygame.draw.line(surf, hi, (1, 1), (size - 2, 1))
            pygame.draw.line(surf, hi2, (1, 1), (1, size - 2))
            pygame.draw.line(surf, lo, (1, size - 2), (size - 2, size - 2))
            pygame.draw.line(surf, lo, (size - 2, 1), (size - 2, size - 2))
            # Staggered offset course: mid mortar line + a vertical joint per course.
            mid = size // 2
            pygame.draw.line(surf, mortar, (1, mid), (size - 2, mid))
            upper_joint = size // 4 if variant % 2 == 0 else (3 * size) // 4
            pygame.draw.line(surf, mortar, (upper_joint, 1), (upper_joint, mid))
            lower_joint = (3 * size) // 4 if variant % 2 == 0 else size // 4
            pygame.draw.line(surf, mortar, (lower_joint, mid), (lower_joint, size - 2))
            crack = tuple(max(0, c - 58) for c in base)
            _draw_cracks(surf, crack, level_index * 131 + variant * 977 + 17, size)
            self._cache[key] = surf
        return self._cache[key]

    def build_pillar_cap(self, variant: int = 0) -> pygame.Surface:
        """A 32x32 SRCALPHA crenellated cap overlay for interior pillar cells."""
        key = (f"pillar_cap_{variant}", 1)
        if key not in self._cache:
            size = 32
            surf = pygame.Surface((size, size), flags=pygame.SRCALPHA)
            stone = (112, 92, 70, 255)
            hi = (168, 138, 104, 255)
            lo = (72, 58, 44, 255)
            # Chamfered cap slab across the top third.
            cap_h = 11
            pygame.draw.rect(surf, stone, pygame.Rect(1, 2, size - 2, cap_h))
            pygame.draw.line(surf, hi, (2, 2), (size - 3, 2))
            pygame.draw.line(surf, lo, (2, 2 + cap_h), (size - 3, 2 + cap_h))
            pygame.draw.line(surf, hi, (1, 2), (1, 2 + cap_h))
            pygame.draw.line(surf, lo, (size - 2, 2), (size - 2, 2 + cap_h))
            # Three merlons poking up.
            merlon_w = 6
            for i in range(3):
                mx = 2 + i * (size - 4 - merlon_w) // 2
                pygame.draw.rect(surf, stone, pygame.Rect(mx, 0, merlon_w, 4))
                pygame.draw.line(surf, hi, (mx, 0), (mx + merlon_w - 1, 0))
            # Decorative arrow-slit shadow under the cap.
            slit_x = size // 2 + (1 if variant % 2 else -1)
            pygame.draw.line(surf, lo, (slit_x, 14), (slit_x, 22), 2)
            self._cache[key] = surf
        return self._cache[key]

    def build_carpet_tile(self, kind: str = "crimson", variant: int = 0) -> pygame.Surface:
        """A 32x32 woven carpet overlay with gold fringe and a border motif."""
        key = (f"carpet_{kind}_{variant}", 1)
        if key not in self._cache:
            size = 32
            field, shade = _CARPET_TINTS.get(kind, _CARPET_TINTS["crimson"])
            shift = (variant * 5) % 9 - 4
            field = tuple(max(0, min(255, c + shift)) for c in field)
            surf = pygame.Surface((size, size), flags=pygame.SRCALPHA)
            surf.fill((*field, 255))
            # Gold fringe border.
            pygame.draw.rect(surf, _GOLD, pygame.Rect(0, 0, size, size), 1)
            pygame.draw.rect(surf, shade, pygame.Rect(2, 2, size - 4, size - 4), 1)
            # Corner diamonds / inner medallion.
            mid = size // 2
            for cx_, cy_ in ((4, 4), (size - 5, 4), (4, size - 5), (size - 5, size - 5)):
                pygame.draw.line(surf, _GOLD, (cx_ - 1, cy_), (cx_ + 1, cy_))
                pygame.draw.line(surf, _GOLD, (cx_, cy_ - 1), (cx_, cy_ + 1))
            pygame.draw.circle(surf, shade, (mid, mid), 6)
            pygame.draw.circle(surf, _GOLD, (mid, mid), 6, 1)
            pygame.draw.line(surf, _GOLD, (mid - 3, mid), (mid + 3, mid))
            pygame.draw.line(surf, _GOLD, (mid, mid - 3), (mid, mid + 3))
            self._cache[key] = surf
        return self._cache[key]

    def build_flagstone_tile(
        self, level_index: int = 0, variant: int = 0
    ) -> pygame.Surface:
        """A warm 32x32 granite paver with beveled seams and subtle variation."""
        key = (f"flagstone_{level_index}_{variant}", 1)
        if key not in self._cache:
            size = 32
            base = _WARM_FLOOR[(level_index + variant) % len(_WARM_FLOOR)]
            shift = (variant * 7) % 11 - 5
            base = tuple(max(0, min(255, c + shift)) for c in base)
            surf = pygame.Surface((size, size))
            surf.fill(base)
            hi = tuple(min(255, c + 18) for c in base)
            lo = tuple(max(0, c - 22) for c in base)
            # Beveled seam.
            pygame.draw.line(surf, hi, (2, 2), (size - 3, 2))
            pygame.draw.line(surf, hi, (2, 2), (2, size - 3))
            pygame.draw.line(surf, lo, (2, size - 3), (size - 3, size - 3))
            pygame.draw.line(surf, lo, (size - 3, 2), (size - 3, size - 3))
            pygame.draw.rect(surf, lo, pygame.Rect(0, 0, size, size), 1)
            crack = tuple(max(0, c - 30) for c in base)
            seed = level_index * 313 + variant * 661 + 29
            _draw_cracks(surf, crack, seed, size)
            # A few darker flecks for granite speckle.
            v = seed * 5 + 1
            speck = tuple(max(0, c - 16) for c in base)
            for _ in range(4):
                v = (v * 1103515245 + 12345) & 0x7FFFFFFF
                sx = 3 + v % (size - 6)
                v = (v * 1103515245 + 12345) & 0x7FFFFFFF
                sy = 3 + v % (size - 6)
                surf.set_at((sx, sy), speck)
            self._cache[key] = surf
        return self._cache[key]

    def build_glow_halo(
        self, radius: int, color: tuple[int, int, int] = (255, 170, 60)
    ) -> pygame.Surface:
        """A soft SRCALPHA radial glow used for flame spill and portal light."""
        key = (f"glow_{radius}_{color}", 1)
        if key not in self._cache:
            size = max(2, radius * 2)
            surf = pygame.Surface((size, size), flags=pygame.SRCALPHA)
            steps = max(3, radius)
            for i in range(steps, 0, -1):
                rr = int(radius * i / steps)
                alpha = int(70 * (1.0 - i / steps) ** 1.4)
                if alpha <= 0:
                    continue
                pygame.draw.circle(surf, (*color, alpha), (radius, radius), rr)
            self._cache[key] = surf
        return self._cache[key]


    @staticmethod
    def _flame(frame: int, height: int, width: int) -> pygame.Surface:
        """A small 3-frame flame surface (caller positions it)."""
        idx = frame % 3
        surf = pygame.Surface((width * 2, height + 4), flags=pygame.SRCALPHA)
        fx = width
        sway = (idx % 3) - 1
        outer = [
            (fx - width // 2, height + 3),
            (fx - width // 2 - 1, height - height // 3),
            (fx + sway, 0),
            (fx + width // 2 + 1, height - height // 3),
            (fx + width // 2, height + 3),
        ]
        pygame.draw.polygon(surf, (230, 110, 30), outer)
        inner = [
            (fx - width // 3, height + 2),
            (fx - 1, height - height // 2),
            (fx + sway, height // 3),
            (fx + 1, height - height // 2),
            (fx + width // 3, height + 2),
        ]
        pygame.draw.polygon(surf, (250, 210, 90), inner)
        pygame.draw.circle(surf, (255, 248, 220), (fx, height - 2), 1)
        return surf

    def build_sconce(self, frame: int = 0) -> pygame.Surface:
        """A wall-mounted iron sconce with a 3-frame flickering flame."""
        key = (f"sconce_{frame % 3}", 1)
        if key not in self._cache:
            w, h = 16, 26
            surf = pygame.Surface((w, h), flags=pygame.SRCALPHA)
            iron = (48, 46, 54)
            iron_hi = (92, 92, 104)
            # Back plate against the wall.
            pygame.draw.rect(surf, iron, pygame.Rect(6, 10, 4, 12))
            pygame.draw.line(surf, iron_hi, (7, 11), (7, 21))
            # Arm and cup.
            pygame.draw.line(surf, iron, (8, 18), (8, 22), 2)
            pygame.draw.rect(surf, iron, pygame.Rect(5, 19, 7, 3))
            pygame.draw.line(surf, iron_hi, (5, 19), (11, 19))
            flame = self._flame(frame, 12, 5)
            surf.blit(flame, flame.get_rect(midbottom=(8, 21)))
            self._cache[key] = surf
        return self._cache[key]

    def build_brazier(self, frame: int = 0) -> pygame.Surface:
        """An iron fire-bowl on a tripod with a 3-frame flame."""
        key = (f"brazier_{frame % 3}", 1)
        if key not in self._cache:
            w, h = 22, 30
            surf = pygame.Surface((w, h), flags=pygame.SRCALPHA)
            iron = (46, 44, 52)
            iron_hi = (96, 96, 108)
            ember = (232, 96, 32)
            # Tripod legs.
            pygame.draw.line(surf, iron, (11, 20), (4, 29), 2)
            pygame.draw.line(surf, iron, (11, 20), (18, 29), 2)
            pygame.draw.line(surf, iron, (11, 20), (11, 29), 2)
            # Bowl.
            pygame.draw.polygon(
                surf, iron, [(3, 16), (19, 16), (16, 23), (6, 23)]
            )
            pygame.draw.line(surf, iron_hi, (3, 16), (19, 16))
            pygame.draw.line(surf, ember, (6, 18), (16, 18), 2)
            flame = self._flame(frame, 14, 6)
            surf.blit(flame, flame.get_rect(midbottom=(11, 18)))
            self._cache[key] = surf
        return self._cache[key]

    def build_banner(self, kind: str = "crimson") -> pygame.Surface:
        """A hanging heraldic banner with a gold pole and crest."""
        key = (f"banner_{kind}", 1)
        if key not in self._cache:
            w, h = 18, 30
            surf = pygame.Surface((w, h), flags=pygame.SRCALPHA)
            cloth_colors = {
                "crimson": (150, 30, 44),
                "emerald": (28, 132, 78),
                "gold": (196, 152, 44),
            }
            cloth = cloth_colors.get(kind, cloth_colors["crimson"])
            shade = tuple(max(0, c - 46) for c in cloth)
            # Gold hanging pole.
            pygame.draw.rect(surf, _GOLD, pygame.Rect(1, 2, w - 2, 2))
            pygame.draw.circle(surf, (240, 220, 140), (2, 3), 1)
            pygame.draw.circle(surf, (240, 220, 140), (w - 3, 3), 1)
            # Cloth with a swallowtail bottom.
            pts = [(3, 5), (w - 3, 5), (w - 3, 24), (w // 2, 20), (3, 24)]
            pygame.draw.polygon(surf, cloth, pts)
            pygame.draw.line(surf, shade, (4, 6), (4, 23))
            pygame.draw.line(surf, shade, (w - 4, 6), (w - 4, 23))
            # Central crest diamond.
            cx, cy = w // 2, 13
            pygame.draw.polygon(
                surf, _GOLD, [(cx, cy - 4), (cx + 4, cy), (cx, cy + 4), (cx - 4, cy)]
            )
            pygame.draw.polygon(
                surf, shade, [(cx, cy - 2), (cx + 2, cy), (cx, cy + 2), (cx - 2, cy)]
            )
            self._cache[key] = surf
        return self._cache[key]

    def build_barrel(self) -> pygame.Surface:
        """A coopered wooden barrel with iron hoops."""
        key = ("barrel", 1)
        if key not in self._cache:
            w, h = 20, 24
            surf = pygame.Surface((w, h), flags=pygame.SRCALPHA)
            wood = (120, 84, 52)
            wood_hi = (156, 114, 74)
            wood_lo = (78, 54, 34)
            hoop = (74, 70, 80)
            pygame.draw.rect(surf, wood, pygame.Rect(2, 4, w - 4, h - 6))
            pygame.draw.ellipse(surf, wood, pygame.Rect(2, 1, w - 4, 8))
            pygame.draw.ellipse(surf, wood_lo, pygame.Rect(2, h - 9, w - 4, 8))
            # Staves.
            for sx in range(5, w - 3, 4):
                pygame.draw.line(surf, wood_lo, (sx, 5), (sx, h - 5))
                pygame.draw.line(surf, wood_hi, (sx + 1, 6), (sx + 1, h - 6))
            # Iron hoops.
            pygame.draw.line(surf, hoop, (2, 8), (w - 3, 8), 2)
            pygame.draw.line(surf, hoop, (2, h - 8), (w - 3, h - 8), 2)
            self._cache[key] = surf
        return self._cache[key]

    def build_bookshelf(self) -> pygame.Surface:
        """A wooden bookshelf packed with colourful spines."""
        key = ("bookshelf", 1)
        if key not in self._cache:
            w, h = 22, 28
            surf = pygame.Surface((w, h), flags=pygame.SRCALPHA)
            wood = (96, 64, 40)
            wood_hi = (132, 92, 58)
            pygame.draw.rect(surf, wood, pygame.Rect(1, 1, w - 2, h - 2))
            pygame.draw.rect(surf, wood_hi, pygame.Rect(1, 1, w - 2, h - 2), 1)
            spines = [
                (196, 60, 64),
                (72, 140, 208),
                (96, 180, 96),
                (212, 176, 64),
                (168, 96, 200),
                (220, 220, 220),
            ]
            for shelf_y in (3, 13):
                pygame.draw.line(surf, (60, 40, 26), (2, shelf_y + 8), (w - 3, shelf_y + 8), 2)
                bx = 3
                for i, color in enumerate(spines):
                    bw = 2 + (i % 2)
                    bh = 6 + (i % 3)
                    if bx + bw > w - 3:
                        break
                    pygame.draw.rect(surf, color, pygame.Rect(bx, shelf_y + 8 - bh, bw, bh))
                    bx += bw + 1
            self._cache[key] = surf
        return self._cache[key]

    def build_pedestal(self, kind: str = "gargoyle") -> pygame.Surface:
        """A stepped stone pedestal topped with a carved gargoyle."""
        key = (f"pedestal_{kind}", 1)
        if key not in self._cache:
            w, h = 22, 30
            surf = pygame.Surface((w, h), flags=pygame.SRCALPHA)
            stone = (120, 112, 100)
            stone_hi = (168, 158, 140)
            stone_lo = (78, 72, 64)
            # Stepped base and column.
            pygame.draw.rect(surf, stone, pygame.Rect(3, h - 6, w - 6, 5))
            pygame.draw.line(surf, stone_hi, (3, h - 6), (w - 4, h - 6))
            pygame.draw.rect(surf, stone, pygame.Rect(6, 12, w - 12, h - 17))
            pygame.draw.line(surf, stone_hi, (6, 12), (6, h - 6))
            pygame.draw.line(surf, stone_lo, (w - 7, 12), (w - 7, h - 6))
            pygame.draw.rect(surf, stone, pygame.Rect(4, 9, w - 8, 4))
            # Gargoyle: hunched body, wings, glowing eyes.
            body = (92, 86, 80)
            pygame.draw.ellipse(surf, body, pygame.Rect(7, 1, w - 14, 11))
            pygame.draw.polygon(surf, stone_lo, [(6, 6), (0, 0), (7, 8)])
            pygame.draw.polygon(surf, stone_lo, [(w - 7, 6), (w - 1, 0), (w - 8, 8)])
            pygame.draw.circle(surf, (236, 84, 48), (10, 5), 1)
            pygame.draw.circle(surf, (236, 84, 48), (w - 11, 5), 1)
            self._cache[key] = surf
        return self._cache[key]

    def build_torch_flame(self, frame: int) -> pygame.Surface:
        """An animated torch flame (with a soft baked glow) for flicker frame ``frame``."""
        idx = frame % 3
        key = (f"torch_flame_{idx}", 1)
        if key not in self._cache:
            w, h = 24, 34
            surf = pygame.Surface((w, h), flags=pygame.SRCALPHA)
            cx = w // 2
            for radius, alpha in ((13, 26), (10, 40), (7, 60)):
                glow = pygame.Surface((radius * 2, radius * 2), flags=pygame.SRCALPHA)
                pygame.draw.circle(glow, (255, 170, 60, alpha), (radius, radius), radius)
                surf.blit(glow, (cx - radius, h - 10 - radius))
            base_y = h - 6
            tip_y = 6 + (idx % 2) * 2
            sway = (idx % 3) - 1
            outer = [
                (cx - 4, base_y),
                (cx - 5, base_y - 8),
                (cx + sway, tip_y),
                (cx + 5, base_y - 8),
                (cx + 4, base_y),
            ]
            pygame.draw.polygon(surf, (230, 110, 30), outer)
            inner = [
                (cx - 2, base_y - 1),
                (cx - 3, base_y - 7),
                (cx + sway, tip_y + 6),
                (cx + 3, base_y - 7),
                (cx + 2, base_y - 1),
            ]
            pygame.draw.polygon(surf, (250, 210, 90), inner)
            pygame.draw.circle(surf, (255, 248, 210), (cx, base_y - 4), 2)
            self._cache[key] = surf
        return self._cache[key]

    def build_vignette(self, w: int, h: int) -> pygame.Surface:
        """A SRCALPHA radial-darkened overlay that darkens the playfield corners."""
        key = (f"vignette_{w}x{h}", 1)
        if key not in self._cache:
            surf = pygame.Surface((w, h), flags=pygame.SRCALPHA)
            cx = w / 2.0
            cy = h / 2.0
            maxd = math.hypot(cx, cy)
            for y in range(h):
                dy = y - cy
                for x in range(w):
                    d = math.hypot(x - cx, dy) / maxd
                    if d <= 0.45:
                        continue
                    alpha = int(min(1.0, (d - 0.45) / 0.55) * 215)
                    if alpha > 0:
                        surf.set_at((x, y), (0, 0, 0, alpha))
            self._cache[key] = surf
        return self._cache[key]
