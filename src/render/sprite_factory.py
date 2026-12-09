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


@dataclass(slots=True)
class SpriteFactory:
    """Procedural pixel-art sprite generator and cache for Ranarama."""

    scale: int = 1
    _cache: dict[tuple[str, int], pygame.Surface] = field(default_factory=dict)

    def get_player_frames(self, flashing: bool = False) -> list[pygame.Surface]:
        key_prefix = "player_flash" if flashing else "player"
        frames: list[pygame.Surface] = []
        for idx, grid in enumerate((_FROG_IDLE_0, _FROG_IDLE_1)):
            key = (f"{key_prefix}_{idx}", self.scale)
            if key not in self._cache:
                pal = dict(PALETTE)
                if flashing:
                    pal["G"] = (248, 64, 64, 255)
                    pal["g"] = (248, 224, 64, 255)
                self._cache[key] = _render_ascii_grid(grid, pal, self.scale)
            frames.append(self._cache[key])
        return frames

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
                self._cache[key] = _render_ascii_grid(grid, pal, self.scale)
            frames.append(self._cache[key])
        return frames

    def get_minion_sprite(self, archetype: str, frightened: bool = False) -> pygame.Surface:
        key = (f"minion_{archetype}_{int(frightened)}", self.scale)
        if key not in self._cache:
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
            self._cache[key] = _render_ascii_grid(grid, pal, self.scale)
        return self._cache[key]

    def get_nest_sprite(self, damaged: bool = False) -> pygame.Surface:
        key = (f"nest_{int(damaged)}", self.scale)
        if key not in self._cache:
            pal = dict(PALETTE)
            if damaged:
                pal["Y"] = (255, 255, 255, 255)
                pal["R"] = (255, 140, 40, 255)
            self._cache[key] = _render_ascii_grid(_NEST_SPAWNER, pal, self.scale)
        return self._cache[key]

    def get_crystal_sprite(self) -> pygame.Surface:
        key = ("crystal", self.scale)
        if key not in self._cache:
            self._cache[key] = _render_ascii_grid(_CRYSTAL, PALETTE, self.scale)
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
            self._cache[key] = _render_ascii_grid(_RUNE_BASE, pal, self.scale)
        return self._cache[key]

    def get_glyph_sprite(self, glyph_type: str, used: bool = False) -> pygame.Surface:
        g_type = glyph_type.upper()
        key = (f"glyph_{g_type}_{int(used)}", self.scale)
        if key not in self._cache:
            size = 24 * self.scale
            surf = pygame.Surface((size, size), flags=pygame.SRCALPHA)
            cx = size // 2
            cy = size // 2
            r = int(size * 0.42)

            fg = (96, 104, 120, 200) if used else (248, 216, 64, 255)
            accent = (64, 72, 84, 180) if used else (72, 232, 232, 255)
            border = (32, 36, 48, 255)

            pygame.draw.circle(surf, border, (cx, cy), r + 2)
            pygame.draw.circle(surf, (44, 48, 64, 235), (cx, cy), r)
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

            self._cache[key] = surf
        return self._cache[key]

    def get_projectile_sprite(self, tier: int = 1) -> pygame.Surface:
        key = (f"proj_t{tier}", self.scale)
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
            size = radius * 2 + 2
            surf = pygame.Surface((size, size), flags=pygame.SRCALPHA)
            center = (size // 2, size // 2)
            pygame.draw.circle(surf, color, center, radius)
            pygame.draw.circle(surf, (255, 255, 255, 255), center, max(1, radius // 2))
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
