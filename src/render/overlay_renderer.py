from __future__ import annotations

import math

import pygame

from src.core.dungeon_gen import DungeonLevel
from src.core.energy_system import EnergyLoadoutState, SpellCategory
from src.core.minimap import MinimapRoom, MinimapView
from src.render.sprite_factory import (
    RITUAL_BEAM_RECT,
    RITUAL_NICHE_XS,
    ritual_niche_cy,
)
from src.systems.combat_sim import PlayerSimState
from src.systems.glyph_system import can_craft_spell
from src.systems.ritual_combat import RitualSession

CATEGORIES: tuple[SpellCategory, ...] = ("power", "offensive", "defensive", "effect")


class OverlayRenderer:
    def __init__(self) -> None:
        self.font_sm = pygame.font.SysFont("monospace", 10, bold=True)
        self.font_lg = pygame.font.SysFont("monospace", 18, bold=True)
        # Render-only lock-spark state for the ritual overlay (D3: no core/systems state).
        self._last_matched: int = 0
        self._lock_spark_tick: int = -10_000

    def _ritual_stone_rects(self, session: RitualSession) -> list[pygame.Rect]:
        rects: list[pygame.Rect] = []
        for idx in range(len(session.slots)):
            rects.append(pygame.Rect(148 + idx * 44, 258, 36, 42))
        return rects

    @staticmethod
    def _ritual_mode_label(session: RitualSession) -> str:
        return "NORMAL" if session.adjacent_only else "EASY"

    def _ritual_header_text(self, session: RitualSession) -> str:
        tier = getattr(session.warlock, "tier", 1)
        return f"ARCANE DUEL - WARLOCK TIER {tier} [{self._ritual_mode_label(session)}]"

    @staticmethod
    def _ritual_pair_index(session: RitualSession) -> int:
        return min(max(session.cursor_index, 0), max(0, len(session.slots) - 2))

    def _draw_ritual_pair_bracket(
        self, surface: pygame.Surface, rects: list[pygame.Rect], pair: int
    ) -> None:
        if len(rects) < 2:
            return
        a, b = rects[pair], rects[pair + 1]
        bracket = pygame.Rect(a.left - 3, a.top - 3, b.right - a.left + 6, a.height + 6)
        pygame.draw.rect(surface, (248, 216, 64), bracket, 2, border_radius=6)
        mid = (a.right + b.left) // 2
        pygame.draw.line(
            surface, (248, 216, 64), (mid, bracket.top), (mid, bracket.bottom), 2
        )
        for label, rect in (("L1", a), ("L2", b)):
            img = self.font_sm.render(label, True, (248, 216, 64))
            surface.blit(img, img.get_rect(centerx=rect.centerx, y=302))

    def draw_ritual(
        self,
        surface: pygame.Surface,
        session: RitualSession,
        sprites,
        ticks: int = 0,
    ) -> None:
        surface.blit(sprites.build_chamber_backdrop(640, 360), (0, 0))

        pentagram = sprites.build_pentagram_floor(120, (ticks // 12) % 12)
        surface.blit(pentagram, pentagram.get_rect(center=(320, 210)))

        for px in (150, 490):
            plinth = sprites.build_plinth(120, 22)
            surface.blit(plinth, plinth.get_rect(midbottom=(px, 246)))

        total = max(1, len(session.target_word))
        matched = sum(
            1
            for i, ch in enumerate(session.slots)
            if i < len(session.target_word) and ch == session.target_word[i]
        )
        progress = matched / total
        time_ratio = max(0.0, min(1.0, session.time_remaining / max(0.1, session.max_time)))
        frame = (ticks // 6) % 4

        # Lock-spark state machine (reset when a new session starts at a lower match).
        if matched < self._last_matched:
            self._lock_spark_tick = -10_000
        elif matched > self._last_matched:
            self._lock_spark_tick = ticks
        self._last_matched = matched
        spark_elapsed = ticks - self._lock_spark_tick
        spark_active = 0 <= spark_elapsed < 16

        # Contact shadows, then the connected multi-layer beam, then the casters.
        for px in (150, 490):
            shadow = sprites.build_ground_shadow(72, 16)
            surface.blit(shadow, shadow.get_rect(center=(px, 244)))
        beam = sprites.build_ritual_beam(progress, time_ratio, frame)
        surface.blit(beam, RITUAL_BEAM_RECT.topleft)

        for px, kind, facing in ((150, "mervyn", "E"), (490, "warlock", "W")):
            caster = sprites.build_ritual_combatant(
                kind, session.warlock.tier, facing, frame
            )
            surface.blit(caster, caster.get_rect(midbottom=(px, 244)))

        clash = sprites.ritual_clash_point(progress)
        orb = sprites.build_clash_orb(progress, frame)
        surface.blit(orb, orb.get_rect(center=clash))

        for i, bx in enumerate(RITUAL_NICHE_XS):
            niche_cy = ritual_niche_cy(bx)
            halo = sprites.build_glow_halo(18)
            surface.blit(halo, halo.get_rect(center=(bx, niche_cy - 12)))
            brazier = sprites.build_ritual_brazier((ticks // 5 + i) % 3)
            surface.blit(
                brazier, brazier.get_rect(midbottom=(bx, niche_cy + 23))
            )

        header = sprites.build_ritual_header(560, 30)
        surface.blit(header, (40, 4))
        title = self.font_lg.render(self._ritual_header_text(session), True, (248, 216, 64))
        surface.blit(title, title.get_rect(center=(320, 19)))

        mana = sprites.build_mana_bar(time_ratio, (ticks // 6) % 8)
        surface.blit(mana, mana.get_rect(midtop=(320, 40)))
        pct = round(time_ratio * 100)
        secs = math.ceil(session.time_remaining)
        numeric = self.font_sm.render(f"{pct}% | {secs}s", True, (236, 240, 248))
        surface.blit(numeric, numeric.get_rect(right=478, y=42))

        rects = self._ritual_stone_rects(session)
        for idx, ch in enumerate(session.slots):
            locked = idx < len(session.target_word) and ch == session.target_word[idx]
            if session.adjacent_only:
                stone = sprites.build_runestone(ch, locked, False, False, frame)
            else:
                stone = sprites.build_runestone(
                    ch,
                    locked,
                    session.selected_index == idx,
                    session.cursor_index == idx,
                    frame,
                )
            rect = rects[idx]
            surface.blit(stone, rect)
            if locked and spark_active:
                for s in range(6):
                    ang = math.tau * s / 6 + spark_elapsed * 0.4
                    rad = 18 + (spark_elapsed % 8)
                    sx = rect.centerx + int(math.cos(ang) * rad)
                    sy = rect.centery + int(math.sin(ang) * rad)
                    pygame.draw.circle(surface, (255, 240, 170), (sx, sy), 1)

        if session.adjacent_only:
            self._draw_ritual_pair_bracket(
                surface, rects, self._ritual_pair_index(session)
            )
            footer = "[LEFT/RIGHT] MOVE PAIR   [E/SPACE] SWAP PAIR"
        else:
            footer = "[LEFT/RIGHT] MOVE   [E/SPACE] SELECT & SWAP"
        self._center_text(surface, footer, 330, (160, 224, 180), centerx=320)

        if session.outcome == "WON":
            self._center_text(surface, "WORD OF POWER RESTORED!", 186, (96, 232, 136), centerx=320)
        elif session.outcome == "LOST":
            self._center_text(surface, "THE RITUAL FAILS...", 186, (232, 64, 96), centerx=320)

    def draw_sorcery(
        self,
        surface: pygame.Surface,
        loadout: EnergyLoadoutState,
        player: PlayerSimState,
        cat_index: int,
        tier_index: int,
        sprites: SpriteFactory | None = None,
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
            text_x = 48
            if sprites is not None:
                cat_rune = {"offensive": "RED", "defensive": "BLUE", "power": "GREEN", "effect": "GOLD"}.get(cat, "GOLD")
                r_spr = sprites.get_spell_rune_sprite(sid, cat_rune)
                surface.blit(r_spr, r_spr.get_rect(midleft=(46, y + 9)))
                text_x = 64
            lbl = self.font_sm.render(f"T{sp['tier']} {sp['name']:<13} {cost_str}", True, color)
            surface.blit(lbl, (text_x, y + 3))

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

    @staticmethod
    def _draw_exit_tick(
        surface: pygame.Surface, rect: pygame.Rect, direction: str
    ) -> None:
        color = (86, 92, 110)
        size = max(2, rect.width // 4)
        if direction == "N":
            tick = pygame.Rect(rect.centerx - size // 2, rect.top - 3, size, 3)
        elif direction == "S":
            tick = pygame.Rect(rect.centerx - size // 2, rect.bottom, size, 3)
        elif direction == "W":
            tick = pygame.Rect(rect.left - 3, rect.centery - size // 2, 3, size)
        else:
            tick = pygame.Rect(rect.right, rect.centery - size // 2, 3, size)
        pygame.draw.rect(surface, color, tick)

    def draw_minimap(self, surface: pygame.Surface, view: MinimapView) -> None:
        panel = pygame.Rect(48, 36, 384, 288)
        shade = pygame.Surface(panel.size, pygame.SRCALPHA)
        shade.fill((10, 14, 24, 214))
        surface.blit(shade, panel.topleft)
        pygame.draw.rect(surface, (72, 224, 232), panel, 2)
        self._center_text(
            surface,
            f"AUTOMAP - LEVEL {view.level_index + 1}",
            44,
            (248, 216, 64),
        )

        map_top = panel.top + 40
        map_h = panel.height - 40 - 34
        cell = max(
            8,
            min(
                28,
                (panel.width - 40) // max(1, view.grid_w),
                map_h // max(1, view.grid_h),
            ),
        )
        ox = panel.centerx - (view.grid_w * cell) // 2
        oy = map_top + max(0, (map_h - view.grid_h * cell) // 2)

        for room in view.rooms:
            self._draw_minimap_cell(surface, room, ox, oy, cell)

        if view.travel_glyphs:
            label = self.font_sm.render("TRAVEL", True, (248, 216, 64))
            surface.blit(label, (panel.left + 20, panel.bottom - 22))
            base_x = panel.left + 84
            base_y = panel.bottom - 14
            for idx in range(len(view.travel_glyphs)):
                cx = base_x + idx * 16
                pygame.draw.circle(surface, (248, 216, 64), (cx, base_y), 2)
                pygame.draw.line(
                    surface, (255, 240, 170), (cx - 4, base_y), (cx + 4, base_y), 1
                )
                pygame.draw.line(
                    surface, (255, 240, 170), (cx, base_y - 4), (cx, base_y + 4), 1
                )

        self._center_text(surface, "[M / ESC] CLOSE MAP", 298, (160, 176, 196))

    def _draw_minimap_cell(
        self,
        surface: pygame.Surface,
        room: MinimapRoom,
        ox: int,
        oy: int,
        cell: int,
    ) -> None:
        gx, gy = room.coord
        rect = pygame.Rect(
            ox + gx * cell + 2, oy + gy * cell + 2, cell - 4, cell - 4
        )
        fill = (64, 232, 236) if room.current else (96, 104, 124)
        pygame.draw.rect(surface, fill, rect)
        border = (200, 248, 248) if room.current else (150, 164, 190)
        pygame.draw.rect(surface, border, rect, 1)
        if room.cleared_warlock:
            pygame.draw.circle(
                surface, (248, 216, 64), rect.center, max(2, cell // 6)
            )
        for direction in room.unvisited_exit_dirs:
            self._draw_exit_tick(surface, rect, direction)

    def draw_travel(
        self,
        surface: pygame.Surface,
        current_level: int,
        selected_level: int,
        total_levels: int = 8,
        *,
        adjacent_only: bool = False,
        allowed_levels: list[int] | None = None,
    ) -> None:
        box = pygame.Rect(68, 44, 344, 272)
        pygame.draw.rect(surface, (18, 20, 32), box)
        pygame.draw.rect(surface, (248, 196, 64), box, 2)
        title = (
            "STONE STAIRWAY - ADJACENT FLOORS"
            if adjacent_only
            else "STONE STAIRWAY - ALL FLOORS"
        )
        self._center_text(surface, title, 58, (248, 216, 64))

        for lvl in range(total_levels):
            y = 88 + lvl * 22
            row = pygame.Rect(110, y, 260, 18)
            if allowed_levels is not None:
                reachable = lvl in allowed_levels
            else:
                reachable = (not adjacent_only) or (abs(lvl - current_level) <= 1)
            if lvl == selected_level:
                pygame.draw.rect(surface, (56, 68, 96), row)
                pygame.draw.rect(surface, (248, 216, 64), row, 1)
            tag = (
                "  <-- HERE"
                if lvl == current_level
                else ("" if reachable else "  [SEALED]")
            )
            color = (236, 240, 248) if reachable else (112, 120, 138)
            txt = self.font_sm.render(f"DUNGEON LEVEL {lvl + 1}{tag}", True, color)
            surface.blit(txt, (124, y + 3))

        self._center_text(
            surface, "[UP/DOWN] SELECT   [E] TRAVEL   [ESC] EXIT", 286, (160, 176, 196)
        )

    def _center_text(
        self,
        surface: pygame.Surface,
        msg: str,
        y: int,
        color: tuple[int, int, int],
        centerx: int = 240,
    ) -> None:
        img = self.font_sm.render(msg, True, color)
        surface.blit(img, img.get_rect(centerx=centerx, y=y))
