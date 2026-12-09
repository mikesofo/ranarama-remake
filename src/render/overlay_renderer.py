from __future__ import annotations

import pygame

from src.core.dungeon_gen import DungeonLevel
from src.core.energy_system import EnergyLoadoutState, SpellCategory
from src.systems.combat_sim import PlayerSimState
from src.systems.glyph_system import can_craft_spell
from src.systems.ritual_combat import RitualSession

CATEGORIES: tuple[SpellCategory, ...] = ("power", "offensive", "defensive", "effect")


class OverlayRenderer:
    def __init__(self) -> None:
        self.font_sm = pygame.font.SysFont("monospace", 10, bold=True)
        self.font_lg = pygame.font.SysFont("monospace", 18, bold=True)

    def draw_ritual(self, surface: pygame.Surface, session: RitualSession) -> None:
        box = pygame.Rect(40, 64, 400, 232)
        pygame.draw.rect(surface, (18, 14, 28), box)
        pygame.draw.rect(surface, (208, 96, 248), box, 2)

        self._center_text(surface, f"RITUAL COMBAT - {session.warlock.name.upper()}", 82, (248, 216, 64))
        self._center_text(surface, "UNSCRAMBLE THE WORD OF POWER", 104, (190, 198, 220))

        bar = pygame.Rect(80, 126, 320, 12)
        pygame.draw.rect(surface, (40, 32, 52), bar)
        ratio = max(0.0, min(1.0, session.time_remaining / max(0.1, session.max_time)))
        pygame.draw.rect(surface, (232, 64, 96), (bar.x + 1, bar.y + 1, int((bar.width - 2) * ratio), 10))
        pygame.draw.rect(surface, (220, 220, 235), bar, 1)

        start_x = 88
        for idx, ch in enumerate(session.slots):
            slot_rect = pygame.Rect(start_x + idx * 38, 162, 32, 42)
            bg = (48, 40, 72)
            border = (140, 148, 176)
            if session.selected_index == idx:
                bg = (148, 48, 72)
                border = (248, 216, 64)
            elif session.cursor_index == idx:
                border = (72, 232, 232)

            pygame.draw.rect(surface, bg, slot_rect)
            pygame.draw.rect(surface, border, slot_rect, 2)
            glyph = self.font_lg.render(ch, True, (255, 255, 255))
            surface.blit(glyph, glyph.get_rect(center=slot_rect.center))

        self._center_text(surface, "[LEFT/RIGHT] MOVE   [E/SPACE] SELECT & SWAP", 232, (160, 224, 180))

    def draw_sorcery(
        self,
        surface: pygame.Surface,
        loadout: EnergyLoadoutState,
        player: PlayerSimState,
        cat_index: int,
        tier_index: int,
    ) -> None:
        box = pygame.Rect(28, 24, 424, 312)
        pygame.draw.rect(surface, (16, 22, 34), box)
        pygame.draw.rect(surface, (72, 232, 232), box, 2)

        cat = CATEGORIES[cat_index % len(CATEGORIES)]
        self._center_text(surface, f"GLYPH OF SORCERY - {cat.upper()} SPELLS", 36, (248, 216, 64))

        cat_spells = sorted(
            [s for s in loadout.spells_db.values() if s["category"] == cat],
            key=lambda s: int(s["tier"]),
        )

        for idx, sp in enumerate(cat_spells):
            y = 62 + idx * 26
            sid = sp["id"]
            is_selected = idx == tier_index
            is_equipped = loadout.equipped[cat] == sid
            is_unlocked = sid in loadout.unlocked
            affordable = can_craft_spell(sid, loadout, player)

            row_rect = pygame.Rect(42, y - 2, 396, 22)
            if is_selected:
                pygame.draw.rect(surface, (44, 62, 88), row_rect)
                pygame.draw.rect(surface, (248, 216, 64), row_rect, 1)

            status = "[EQUIPPED]" if is_equipped else ("[KNOWN]" if is_unlocked else "")
            cost = sp["rune_cost"]
            cost_str = (
                status
                if status
                else f"R:{cost['RED']} B:{cost['BLUE']} G:{cost['GREEN']} Au:{cost['GOLD']}"
            )
            color = (96, 232, 136) if is_equipped else ((240, 240, 248) if affordable else (128, 132, 148))
            lbl = self.font_sm.render(f"T{sp['tier']} {sp['name']:<13} {cost_str}", True, color)
            surface.blit(lbl, (48, y + 3))

        chosen = cat_spells[tier_index % len(cat_spells)]
        desc = self.font_sm.render(chosen["description"][:58], True, (184, 208, 232))
        surface.blit(desc, (44, 282))
        hint = self.font_sm.render("[L/R] DISCIPLINE  [U/D] TIER  [E] CAST/EQUIP  [ESC] EXIT", True, (148, 160, 180))
        surface.blit(hint, (44, 304))

    def draw_seeing(
        self,
        surface: pygame.Surface,
        level: DungeonLevel,
        player: PlayerSimState,
        show_warlocks: bool,
    ) -> None:
        box = pygame.Rect(48, 36, 384, 288)
        pygame.draw.rect(surface, (14, 18, 26), box)
        pygame.draw.rect(surface, (112, 224, 160), box, 2)
        self._center_text(surface, f"GLYPH OF SEEING - LEVEL {level.level_index + 1}", 48, (248, 216, 64))

        cell = 28
        ox = box.centerx - (level.grid_w * cell) // 2
        oy = box.centery - (level.grid_h * cell) // 2 + 6

        for (gx, gy), room in level.rooms.items():
            if not room.explored and not (show_warlocks and room.warlock and not room.warlock.defeated):
                continue
            r = pygame.Rect(ox + gx * cell + 2, oy + gy * cell + 2, cell - 4, cell - 4)
            fill = (56, 72, 96) if room.explored else (36, 24, 36)
            pygame.draw.rect(surface, fill, r)
            pygame.draw.rect(surface, (140, 156, 184), r, 1)
            if (gx, gy) == player.room_coord:
                pygame.draw.circle(surface, (64, 232, 96), r.center, 5)
            elif show_warlocks and room.warlock and not room.warlock.defeated:
                pygame.draw.circle(surface, (232, 48, 64), r.center, 5)

        self._center_text(surface, "[ESC / E] CLOSE AUTOMAP", 298, (160, 176, 196))

    def draw_travel(
        self,
        surface: pygame.Surface,
        current_level: int,
        selected_level: int,
        total_levels: int = 8,
    ) -> None:
        box = pygame.Rect(68, 44, 344, 272)
        pygame.draw.rect(surface, (18, 20, 32), box)
        pygame.draw.rect(surface, (248, 196, 64), box, 2)
        self._center_text(surface, "GLYPH OF TRAVEL - DUNGEON SHAFT", 58, (248, 216, 64))

        for lvl in range(total_levels):
            y = 88 + lvl * 22
            row = pygame.Rect(110, y, 260, 18)
            if lvl == selected_level:
                pygame.draw.rect(surface, (56, 68, 96), row)
                pygame.draw.rect(surface, (248, 216, 64), row, 1)
            tag = "  <-- HERE" if lvl == current_level else ""
            txt = self.font_sm.render(f"DUNGEON LEVEL {lvl + 1}{tag}", True, (236, 240, 248))
            surface.blit(txt, (124, y + 3))

        self._center_text(surface, "[UP/DOWN] SELECT   [E] TRAVEL   [ESC] EXIT", 286, (160, 176, 196))

    def _center_text(
        self,
        surface: pygame.Surface,
        msg: str,
        y: int,
        color: tuple[int, int, int],
    ) -> None:
        img = self.font_sm.render(msg, True, color)
        surface.blit(img, img.get_rect(centerx=240, y=y))
