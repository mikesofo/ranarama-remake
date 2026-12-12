from __future__ import annotations

import pygame

from src.core.dungeon_gen import DungeonLevel
from src.core.energy_system import EnergyLoadoutState
from src.core.practice import PRACTICE_BANNER
from src.render.sprite_factory import SpriteFactory
from src.systems.combat_sim import PlayerSimState

HUD_X = 480
HUD_W = 160
HUD_H = 360


class HudRenderer:
    def __init__(self, sprites: SpriteFactory) -> None:
        self.sprites = sprites
        self.font_sm = pygame.font.SysFont("monospace", 10, bold=True)
        self.font_md = pygame.font.SysFont("monospace", 12, bold=True)

    def draw(
        self,
        surface: pygame.Surface,
        level: DungeonLevel,
        player: PlayerSimState,
        loadout: EnergyLoadoutState,
        ticks: int,
        *,
        difficulty_label: str | None = None,
        score_multiplier: float | None = None,
        practice: bool = False,
    ) -> None:
        panel = pygame.Rect(HUD_X, 0, HUD_W, HUD_H)
        pygame.draw.rect(surface, (20, 22, 32), panel)
        pygame.draw.line(surface, (92, 100, 124), (HUD_X, 0), (HUD_X, HUD_H), 2)

        if practice:
            banner = self.font_sm.render(PRACTICE_BANNER, True, (248, 216, 64))
            strip = pygame.Rect(0, 0, HUD_X, banner.get_height() + 6)
            pygame.draw.rect(surface, (24, 18, 44), strip)
            pygame.draw.rect(surface, (150, 120, 230), strip, 1)
            surface.blit(banner, banner.get_rect(center=strip.center))

        x0 = HUD_X + 8
        self._text(surface, f"SCORE {player.score:06d}", x0, 8, (248, 248, 252))
        self._text(surface, f"LEVEL {level.level_index + 1} / 8", x0, 24, (136, 208, 248))
        self._text(surface, f"WARLOCKS: {level.remaining_warlocks}", x0, 40, (232, 112, 248))

        pygame.draw.line(surface, (56, 62, 80), (HUD_X + 4, 58), (HUD_X + HUD_W - 4, 58), 1)

        pwr = loadout.get_spell("power")
        self._text(surface, "POWER:", x0, 64, (160, 168, 188))
        self._text(surface, pwr["name"].upper(), x0, 77, (248, 216, 64))

        bar_rect = pygame.Rect(x0, 94, HUD_W - 16, 14)
        pygame.draw.rect(surface, (36, 38, 48), bar_rect)
        ratio = max(0.0, min(1.0, loadout.current_energy / max(1.0, loadout.max_energy)))
        fill_w = int((bar_rect.width - 2) * ratio)
        bar_color = (248, 216, 56)
        if loadout.is_low_energy and (ticks // 8) % 2 == 0:
            bar_color = (232, 48, 64)
        if fill_w > 0:
            pygame.draw.rect(
                surface,
                bar_color,
                pygame.Rect(bar_rect.x + 1, bar_rect.y + 1, fill_w, bar_rect.height - 2),
            )
        pygame.draw.rect(surface, (180, 188, 208), bar_rect, 1)
        self._text(
            surface,
            f"{int(loadout.current_energy)}/{int(loadout.max_energy)}",
            x0 + 28,
            111,
            (220, 224, 232),
        )

        pygame.draw.line(surface, (56, 62, 80), (HUD_X + 4, 128), (HUD_X + HUD_W - 4, 128), 1)

        off_name = loadout.get_spell("offensive")["name"].upper()
        def_name = loadout.get_spell("defensive")["name"].upper()
        eff_name = loadout.get_spell("effect")["name"].upper()

        self._text(surface, f"OFF: {off_name}", x0, 136, (248, 128, 96))
        self._text(surface, f"DEF: {def_name}", x0, 152, (96, 200, 248))
        self._text(surface, f"EFF: {eff_name}", x0, 168, (112, 232, 144))

        drain = loadout.drain_rating
        drain_colors = {
            "MINIMAL": (72, 216, 112),
            "LOW": (152, 224, 88),
            "MODERATE": (248, 216, 64),
            "HIGH": (248, 136, 48),
            "VAST": (232, 48, 64),
        }
        self._text(surface, "DRAIN:", x0, 188, (160, 168, 188))
        self._text(surface, drain, x0 + 44, 188, drain_colors[drain])

        pygame.draw.line(surface, (56, 62, 80), (HUD_X + 4, 206), (HUD_X + HUD_W - 4, 206), 1)

        self._text(surface, "RUNES:", x0, 212, (160, 168, 188))
        rune_order = ("RED", "BLUE", "GREEN", "GOLD")
        for idx, rtype in enumerate(rune_order):
            rx = x0 + (idx % 2) * 72
            ry = 228 + (idx // 2) * 20
            icon = self.sprites.get_rune_sprite(rtype)
            surface.blit(icon, (rx, ry))
            self._text(surface, f"x{player.runes[rtype]}", rx + 16, ry + 1, (240, 240, 245))

        radar = pygame.Rect(HUD_X + 54, 282, 52, 40)
        pygame.draw.rect(surface, (32, 36, 48), radar)
        pygame.draw.rect(surface, (140, 148, 170), radar, 1)
        room = level.rooms[player.room_coord]
        if "N" in room.doors:
            pygame.draw.rect(surface, (248, 216, 64), (radar.centerx - 4, radar.top - 2, 8, 4))
        if "S" in room.doors:
            pygame.draw.rect(surface, (248, 216, 64), (radar.centerx - 4, radar.bottom - 2, 8, 4))
        if "W" in room.doors:
            pygame.draw.rect(surface, (248, 216, 64), (radar.left - 2, radar.centery - 4, 4, 8))
        if "E" in room.doors:
            pygame.draw.rect(surface, (248, 216, 64), (radar.right - 2, radar.centery - 4, 4, 8))
        pygame.draw.circle(surface, (64, 216, 96), radar.center, 3)

        self._text(surface, "[E] GLYPH [X] EFF", x0, 336, (132, 140, 160))

        if difficulty_label is not None:
            line = difficulty_label.upper()
            if score_multiplier is not None:
                line = f"{line}  x{score_multiplier:.1f}"
            self._text(surface, line, x0, 321, (200, 176, 248))

    def _text(
        self,
        surface: pygame.Surface,
        msg: str,
        x: int,
        y: int,
        color: tuple[int, int, int],
    ) -> None:
        img = self.font_sm.render(msg, True, color)
        surface.blit(img, (x, y))
