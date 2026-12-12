from __future__ import annotations

from dataclasses import dataclass

import pygame

from src.core.difficulty import tier_for
from src.core.grimoire import GrimoireSection
from src.core.scoreboard import HighScoreEntry
from src.core.settings import GameSettings

SCREEN_W = 640
SCREEN_H = 360

MENU_BUTTON_W = 280
MENU_BUTTON_H = 30
MENU_BUTTON_GAP = 8

OPTIONS_ROW_X = 100
OPTIONS_ROW_W = 440
OPTIONS_ROW_H = 20
OPTIONS_ROW_GAP = 2
OPTIONS_TOP = 48

WORD_SLOT_COUNT = 8
WORD_SLOT_W = 22
WORD_SLOT_H = 24
WORD_SLOT_GAP = 4

SCOREBOARD_ROW_X = 24
SCOREBOARD_ROW_W = 592
SCOREBOARD_ROW_H = 21
SCOREBOARD_ROW_STEP = 25
SCOREBOARD_TOP = 54

GRIMOIRE_LIST_X = 24
GRIMOIRE_LIST_W = 288
GRIMOIRE_LIST_TOP = 68
GRIMOIRE_ROW_H = 22
GRIMOIRE_VISIBLE_ROWS = 9
GRIMOIRE_DETAIL_X = 320
GRIMOIRE_DETAIL_W = 296
GRIMOIRE_DETAIL_TOP = 68
GRIMOIRE_DETAIL_H = 222

COLOR_BG = (12, 14, 22)
COLOR_PANEL = (24, 28, 40)
COLOR_PANEL_BORDER = (70, 76, 96)
COLOR_SELECTED = (48, 62, 92)
COLOR_GOLD = (248, 216, 64)
COLOR_TEXT = (236, 240, 248)
COLOR_DIM = (110, 114, 130)
COLOR_BAR_BG = (36, 38, 48)
COLOR_BAR_BORDER = (180, 188, 208)
COLOR_HIGHLIGHT = (70, 90, 120)


@dataclass(frozen=True, slots=True)
class OptionRow:
    action: str
    label: str
    value_text: str
    fill: float | None = None
    disabled: bool = False


def _volume_pct(value: float) -> str:
    return f"{round(max(0.0, min(1.0, value)) * 100)}%"


def _on_off(value: bool) -> str:
    return "ON" if value else "OFF"


class MenuRenderer:
    def __init__(self) -> None:
        pygame.font.init()
        self.font_lg = pygame.font.SysFont("monospace", 20, bold=True)
        self.font_md = pygame.font.SysFont("monospace", 14, bold=True)
        self.font_sm = pygame.font.SysFont("monospace", 11, bold=True)
        self.word_slot_rects: list[pygame.Rect] = []
        self.option_bar_rects: list[pygame.Rect] = []
        self.scoreboard_row_rects: list[pygame.Rect] = []
        self.scoreboard_reset_rect: pygame.Rect | None = None

    # -- item builders -------------------------------------------------
    def title_items(
        self,
        can_continue: bool,
        *,
        is_practice: bool = False,
        grimoire: bool = False,
    ) -> list[tuple[str, str]]:
        continue_label = "CONTINUE SAVE" if can_continue else "CONTINUE SAVE (DISABLED)"
        items = [
            ("NEW GAME", "new_game"),
            (continue_label, "continue"),
            ("OPTIONS", "options"),
            ("SCOREBOARD", "scoreboard"),
            ("EXIT TO DESKTOP", "exit"),
        ]
        if is_practice:
            items.append(("PRACTICE CHAMBER", "practice"))
        if grimoire:
            items.append(("ARCANE GRIMOIRE", "grimoire"))
        return items

    def pause_items(
        self, *, is_practice: bool = False, grimoire: bool = False
    ) -> list[tuple[str, str]]:
        save_label = "SAVE RUN (DISABLED)" if is_practice else "SAVE RUN"
        items = [
            ("RESUME", "resume"),
            ("OPTIONS", "options"),
            (save_label, "save_run"),
            ("TITLE SCREEN", "title_screen"),
            ("EXIT TO DESKTOP", "exit"),
        ]
        if grimoire:
            items.append(("ARCANE GRIMOIRE", "grimoire"))
        return items

    def options_items(
        self, settings: GameSettings, *, reset_confirm: bool = False
    ) -> list[OptionRow]:
        tier = tier_for(settings.difficulty)
        ritual_word = (
            "RANDOM (PRESET POOL)" if tier.random_ritual_word else settings.ritual_word
        )
        reset_value = "CONFIRM? Y/N" if reset_confirm else "ENTER"
        return [
            OptionRow(
                "music_volume",
                "MUSIC VOLUME",
                _volume_pct(settings.music_volume),
                fill=max(0.0, min(1.0, settings.music_volume)),
            ),
            OptionRow(
                "sfx_volume",
                "SFX VOLUME",
                _volume_pct(settings.sfx_volume),
                fill=max(0.0, min(1.0, settings.sfx_volume)),
            ),
            OptionRow("music_style", "MUSIC STYLE", settings.music_style.upper()),
            OptionRow("muted", "MUTE AUDIO", _on_off(settings.muted)),
            OptionRow("difficulty", "DIFFICULTY", tier.label.upper()),
            OptionRow("ritual_word", "RITUAL WORD", ritual_word),
            OptionRow("screen_flash", "SCREEN FLASH", _on_off(settings.screen_flash)),
            OptionRow("track_preview", "TRACK PREVIEW", settings.track_preview),
            OptionRow("display_mode", "DISPLAY MODE", settings.display_mode),
            OptionRow("reset_scores", "RESET HIGH SCORES", reset_value),
            OptionRow(
                "music_suite", "MUSIC SUITE", settings.music_suite.replace("_", " ")
            ),
            OptionRow("back", "BACK", ""),
        ]

    # -- drawing -------------------------------------------------------
    def _draw_button(
        self,
        surface: pygame.Surface,
        label: str,
        rect: pygame.Rect,
        selected: bool,
        disabled: bool,
    ) -> None:
        if selected and not disabled:
            pygame.draw.rect(surface, COLOR_SELECTED, rect)
            pygame.draw.rect(surface, COLOR_GOLD, rect, 2)
        else:
            pygame.draw.rect(surface, COLOR_PANEL, rect)
            pygame.draw.rect(surface, COLOR_PANEL_BORDER, rect, 1)
        color = COLOR_DIM if disabled else (COLOR_GOLD if selected else COLOR_TEXT)
        img = self.font_md.render(label, True, color)
        surface.blit(img, img.get_rect(center=rect.center))

    def _draw_menu(
        self,
        surface: pygame.Surface,
        items: list[tuple[str, str]],
        selected: int,
    ) -> dict[str, pygame.Rect]:
        surface.fill(COLOR_BG)
        count = len(items)
        total_h = count * MENU_BUTTON_H + (count - 1) * MENU_BUTTON_GAP
        top = (SCREEN_H - total_h) // 2
        rects: dict[str, pygame.Rect] = {}
        for idx, (label, action) in enumerate(items):
            y = top + idx * (MENU_BUTTON_H + MENU_BUTTON_GAP)
            rect = pygame.Rect((SCREEN_W - MENU_BUTTON_W) // 2, y, MENU_BUTTON_W, MENU_BUTTON_H)
            disabled = "DISABLED" in label
            self._draw_button(surface, label, rect, idx == selected, disabled)
            rects[action] = rect
        return rects

    def _center_text(
        self,
        surface: pygame.Surface,
        text: str,
        y: int,
        font: pygame.font.Font,
        color: tuple[int, int, int],
    ) -> None:
        img = font.render(text, True, color)
        surface.blit(img, img.get_rect(centerx=SCREEN_W // 2, y=y))

    def draw_title(
        self,
        surface: pygame.Surface,
        items: list[tuple[str, str]],
        selected: int,
        seed_input: str,
    ) -> dict[str, pygame.Rect]:
        rects = self._draw_menu(surface, items, selected)
        self._center_text(surface, "RANARAMA", 34, self.font_lg, COLOR_GOLD)
        self._center_text(surface, "REMAKE", 58, self.font_sm, COLOR_TEXT)
        seed = f"SEED: {seed_input}" if seed_input else "SEED: (NONE)"
        self._center_text(surface, seed, 320, self.font_sm, COLOR_DIM)
        return rects

    def draw_pause(
        self,
        surface: pygame.Surface,
        items: list[tuple[str, str]],
        selected: int,
    ) -> dict[str, pygame.Rect]:
        rects = self._draw_menu(surface, items, selected)
        self._center_text(surface, "PAUSED", 34, self.font_lg, COLOR_GOLD)
        return rects

    def draw_options(
        self,
        surface: pygame.Surface,
        rows: list[OptionRow],
        selected: int,
        *,
        editing_word: bool,
        word_slots: list[str],
        word_cursor: int,
    ) -> dict[str, pygame.Rect]:
        surface.fill(COLOR_BG)
        self._center_text(surface, "OPTIONS", 18, self.font_lg, COLOR_GOLD)
        self.option_bar_rects = []
        self.word_slot_rects = []
        rects: dict[str, pygame.Rect] = {}

        for idx, row in enumerate(rows):
            y = OPTIONS_TOP + idx * (OPTIONS_ROW_H + OPTIONS_ROW_GAP)
            rect = pygame.Rect(OPTIONS_ROW_X, y, OPTIONS_ROW_W, OPTIONS_ROW_H)
            is_selected = idx == selected
            if is_selected:
                pygame.draw.rect(surface, COLOR_SELECTED, rect)
                pygame.draw.rect(surface, COLOR_GOLD, rect, 2)
            else:
                pygame.draw.rect(surface, COLOR_PANEL, rect)
                pygame.draw.rect(surface, COLOR_PANEL_BORDER, rect, 1)

            text_color = COLOR_DIM if row.disabled else (COLOR_GOLD if is_selected else COLOR_TEXT)
            label = self.font_sm.render(row.label, True, text_color)
            surface.blit(label, (rect.x + 10, rect.centery - label.get_height() // 2))

            if row.fill is not None:
                bar = pygame.Rect(rect.x + 250, rect.centery - 6, 150, 12)
                pygame.draw.rect(surface, COLOR_BAR_BG, bar)
                fill_w = int((bar.width - 2) * max(0.0, min(1.0, row.fill)))
                if fill_w > 0:
                    pygame.draw.rect(
                        surface,
                        COLOR_GOLD,
                        pygame.Rect(bar.x + 1, bar.y + 1, fill_w, bar.height - 2),
                    )
                pygame.draw.rect(surface, COLOR_BAR_BORDER, bar, 1)
                bar_color = COLOR_DIM if row.disabled else COLOR_TEXT
                bar_value = self.font_sm.render(row.value_text, True, bar_color)
                surface.blit(
                    bar_value,
                    (bar.right + 8, rect.centery - bar_value.get_height() // 2),
                )
                self.option_bar_rects.append(bar)
            else:
                value = self.font_sm.render(row.value_text, True, text_color)
                surface.blit(value, (rect.right - value.get_width() - 10, rect.centery - value.get_height() // 2))

            rects[row.action] = rect

        if editing_word:
            self._draw_word_slots(surface, word_slots, word_cursor)
            self._center_text(
                surface, "A-Z TYPE   [BKSP] DELETE   [ENTER] SAVE   [ESC] CANCEL", 334, self.font_sm, COLOR_DIM
            )
        else:
            self._center_text(
                surface, "[UP/DOWN] SELECT   [LEFT/RIGHT] CHANGE   [ESC] BACK", 334, self.font_sm, COLOR_DIM
            )
        return rects

    def _draw_word_slots(
        self,
        surface: pygame.Surface,
        word_slots: list[str],
        word_cursor: int,
    ) -> None:
        total_w = WORD_SLOT_COUNT * WORD_SLOT_W + (WORD_SLOT_COUNT - 1) * WORD_SLOT_GAP
        start_x = (SCREEN_W - total_w) // 2
        y = 306
        for idx in range(WORD_SLOT_COUNT):
            rect = pygame.Rect(
                start_x + idx * (WORD_SLOT_W + WORD_SLOT_GAP), y, WORD_SLOT_W, WORD_SLOT_H
            )
            is_cursor = idx == word_cursor
            pygame.draw.rect(surface, COLOR_SELECTED if is_cursor else COLOR_PANEL, rect)
            pygame.draw.rect(
                surface, COLOR_GOLD if is_cursor else COLOR_PANEL_BORDER, rect, 2 if is_cursor else 1
            )
            ch = word_slots[idx] if idx < len(word_slots) else ""
            img = self.font_md.render(ch or "_", True, COLOR_GOLD if is_cursor else COLOR_TEXT)
            surface.blit(img, img.get_rect(center=rect.center))
            self.word_slot_rects.append(rect)

    def draw_scoreboard(
        self,
        surface: pygame.Surface,
        scores: list[HighScoreEntry],
        highlight: int | None = None,
    ) -> dict[str, pygame.Rect]:
        surface.fill(COLOR_BG)
        self._center_text(surface, "SCOREBOARD", 12, self.font_lg, COLOR_GOLD)
        self.scoreboard_row_rects = []

        header = self.font_sm.render(
            f"{'#':>2}  {'SCORE':>6}  {'DIFFICULTY':<15} {'RESULT':<7} {'DEPTH':>5}  {'TIME':>6}  DATE",
            True,
            COLOR_DIM,
        )
        surface.blit(header, (SCOREBOARD_ROW_X + 6, 40))

        if not scores:
            self._center_text(surface, "NO SCORES RECORDED YET", 170, self.font_md, COLOR_DIM)

        for idx, entry in enumerate(scores):
            y = SCOREBOARD_TOP + idx * SCOREBOARD_ROW_STEP
            rect = pygame.Rect(SCOREBOARD_ROW_X, y, SCOREBOARD_ROW_W, SCOREBOARD_ROW_H)
            is_highlight = highlight == idx
            if is_highlight:
                pygame.draw.rect(surface, COLOR_HIGHLIGHT, rect)
                pygame.draw.rect(surface, COLOR_GOLD, rect, 2)
                color = COLOR_GOLD
            else:
                pygame.draw.rect(surface, (20, 22, 32) if idx % 2 else (16, 18, 26), rect)
                color = COLOR_TEXT
            row = (
                f"{idx + 1:>2}  {entry.score:>6}  {entry.difficulty[:15]:<15} "
                f"{entry.outcome[:7]:<7} {entry.depth:>5}  {entry.clear_time:>6.1f}  {entry.date}"
            )
            img = self.font_sm.render(row, True, color)
            surface.blit(img, (rect.x + 6, rect.centery - img.get_height() // 2))
            self.scoreboard_row_rects.append(rect)

        reset_rect = pygame.Rect(24, 326, 160, 24)
        self._draw_button(surface, "RESET SCORES", reset_rect, False, False)
        self.scoreboard_reset_rect = reset_rect
        back_rect = pygame.Rect((SCREEN_W - 120) // 2, 326, 120, 24)
        self._draw_button(surface, "BACK", back_rect, False, False)
        return {"back": back_rect}

    def _wrap_text(
        self, text: str, font: pygame.font.Font, max_width: int
    ) -> list[str]:
        lines: list[str] = []
        current = ""
        for word in text.split():
            candidate = f"{current} {word}".strip()
            if not current or font.size(candidate)[0] <= max_width:
                current = candidate
            else:
                lines.append(current)
                current = word
        if current:
            lines.append(current)
        return lines

    def draw_grimoire(
        self,
        surface: pygame.Surface,
        sections: tuple[GrimoireSection, ...],
        section_idx: int,
        entry_sel: int,
    ) -> dict[str, pygame.Rect]:
        surface.fill(COLOR_BG)
        self._center_text(surface, "ARCANE GRIMOIRE", 12, self.font_lg, COLOR_GOLD)

        section_idx %= len(sections)
        section = sections[section_idx]

        # Section tabs across the top, the active one highlighted in gold.
        tab_imgs = [
            (
                idx,
                self.font_sm.render(
                    sec.title, True, COLOR_GOLD if idx == section_idx else COLOR_DIM
                ),
            )
            for idx, sec in enumerate(sections)
        ]
        gap = 18
        total_w = sum(img.get_width() for _idx, img in tab_imgs) + gap * (len(tab_imgs) - 1)
        tx = (SCREEN_W - total_w) // 2
        for _idx, img in tab_imgs:
            surface.blit(img, (tx, 42))
            tx += img.get_width() + gap
        pygame.draw.line(surface, COLOR_PANEL_BORDER, (24, 60), (SCREEN_W - 24, 60), 1)

        entries = section.entries
        count = len(entries)
        entry_sel %= count

        # Keep the selected row inside a scrolling window.
        first = 0
        if count > GRIMOIRE_VISIBLE_ROWS:
            first = max(
                0,
                min(entry_sel - GRIMOIRE_VISIBLE_ROWS + 1, count - GRIMOIRE_VISIBLE_ROWS),
            )
        for row in range(min(count, GRIMOIRE_VISIBLE_ROWS)):
            idx = first + row
            rect = pygame.Rect(
                GRIMOIRE_LIST_X,
                GRIMOIRE_LIST_TOP + row * GRIMOIRE_ROW_H,
                GRIMOIRE_LIST_W,
                GRIMOIRE_ROW_H,
            )
            is_selected = idx == entry_sel
            if is_selected:
                pygame.draw.rect(surface, COLOR_SELECTED, rect)
                pygame.draw.rect(surface, COLOR_GOLD, rect, 1)
            else:
                pygame.draw.rect(surface, COLOR_PANEL, rect)
            color = COLOR_GOLD if is_selected else COLOR_TEXT
            img = self.font_sm.render(entries[idx].label, True, color)
            surface.blit(img, (rect.x + 10, rect.centery - img.get_height() // 2))

        # Detail panel for the selected entry.
        panel = pygame.Rect(
            GRIMOIRE_DETAIL_X,
            GRIMOIRE_DETAIL_TOP,
            GRIMOIRE_DETAIL_W,
            GRIMOIRE_DETAIL_H,
        )
        pygame.draw.rect(surface, COLOR_PANEL, panel)
        pygame.draw.rect(surface, COLOR_PANEL_BORDER, panel, 1)
        selected = entries[entry_sel]
        title_img = self.font_md.render(selected.label, True, COLOR_GOLD)
        surface.blit(title_img, (panel.x + 12, panel.y + 10))
        detail_color = COLOR_TEXT
        y = panel.y + 40
        for line in self._wrap_text(selected.detail, self.font_sm, panel.width - 24):
            img = self.font_sm.render(line, True, detail_color)
            surface.blit(img, (panel.x + 12, y))
            y += img.get_height() + 4
            if y > panel.bottom - 16:
                break

        self._center_text(
            surface,
            "[UP/DOWN] ENTRY   [LEFT/RIGHT] OR [TAB] SECTION   [ESC] BACK",
            306,
            self.font_sm,
            COLOR_DIM,
        )
        back_rect = pygame.Rect((SCREEN_W - 120) // 2, 326, 120, 24)
        self._draw_button(surface, "BACK", back_rect, False, False)
        return {"back": back_rect}

    def draw_summary(
        self,
        surface: pygame.Surface,
        *,
        outcome: str,
        score: int,
        multiplier: float,
        difficulty_label: str,
        score_index: int | None,
    ) -> dict[str, pygame.Rect]:
        surface.fill(COLOR_BG)
        panel = pygame.Rect(110, 44, 420, 200)
        pygame.draw.rect(surface, COLOR_PANEL, panel)
        pygame.draw.rect(surface, COLOR_GOLD, panel, 2)

        win = outcome.upper() == "VICTORY"
        self._center_text(
            surface,
            "VICTORY" if win else "DEFEAT",
            60,
            self.font_lg,
            (96, 232, 136) if win else (232, 64, 96),
        )
        final_score = round(score * multiplier)
        lines = [
            f"DIFFICULTY: {difficulty_label.upper()}",
            f"MULTIPLIER: x{multiplier:.1f}",
            f"FINAL SCORE: {final_score:06d}",
        ]
        for i, line in enumerate(lines):
            self._center_text(surface, line, 104 + i * 22, self.font_md, COLOR_TEXT)
        if score_index is not None:
            self._center_text(
                surface, f"NEW HIGH SCORE - RANK {score_index + 1}", 176, self.font_sm, COLOR_GOLD
            )

        specs = (
            ("scoreboard", "SCOREBOARD"),
            ("title_screen", "TITLE SCREEN"),
            ("exit", "EXIT TO DESKTOP"),
        )
        button_w = 120
        gap = 10
        total_w = len(specs) * button_w + (len(specs) - 1) * gap
        start_x = (SCREEN_W - total_w) // 2
        y = 268
        rects: dict[str, pygame.Rect] = {}
        for idx, (action, label) in enumerate(specs):
            rect = pygame.Rect(start_x + idx * (button_w + gap), y, button_w, 28)
            self._draw_button(surface, label, rect, False, False)
            rects[action] = rect
        return rects
