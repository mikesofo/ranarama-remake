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

HEADER_H = 92
FOOTER_H = 58
TITLE_BUTTON_H = 20
TITLE_BUTTON_GAP = 2

ABOUT_TRIBUTE = "IN TRIBUTE TO GRAFTGOLD & HEWSON, 1987"
ABOUT_CLASSICAL = (
    "BACH - GOLDBERG VARIATIONS BWV 988",
    "BACH - TOCCATA & FUGUE BWV 565",
    "BACH - PASSACAGLIA BWV 582",
    "GRIEG - HALL OF THE MOUNTAIN KING",
)
ABOUT_TECHNICAL = (
    "CHIPTUNE + METAL ARRANGEMENTS",
    "PYTHON 3.12 + PYGAME-CE",
    "PROCEDURAL SPRITES + SYNTHESIS",
    "DETERMINISTIC DUNGEON GEN",
)
ABOUT_AUTHOR = "MICHALIS SOFOPOULOS, 2026"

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
SCOREBOARD_DAILY_SLOT = len("[DAILY]") + 1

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
COLOR_CYAN = (96, 226, 240)
COLOR_EMBER = (232, 140, 64)
COLOR_BEVEL_LIGHT = (60, 70, 92)
COLOR_BEVEL_DARK = (8, 10, 16)
COLOR_STAR = (180, 196, 232)


def _star_points(
    rect: pygame.Rect, tick: int, count: int = 28
) -> list[tuple[int, int, int]]:
    """Deterministic star positions/brightness derived only from ``tick``."""
    rect = pygame.Rect(rect)
    width = max(1, rect.width)
    height = max(1, rect.height)
    points: list[tuple[int, int, int]] = []
    for index in range(max(0, count)):
        x = rect.x + (index * 73 + tick * 11) % width
        y = rect.y + (index * 41 + tick * 7 + index * index * 3) % height
        brightness = 70 + ((index * 53 + tick * 17) % 150)
        points.append((x, y, brightness))
    return points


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
        self.title_header_rect: pygame.Rect | None = None
        self.title_footer_rect: pygame.Rect | None = None
        self.title_button_rects: dict[str, pygame.Rect] = {}
        self.about_credit_lines: list[str] = []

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
            ("DAILY CHALLENGE", "daily"),
        ]
        if is_practice:
            items.append(("PRACTICE CHAMBER", "practice"))
        items.append(("OPTIONS", "options"))
        if grimoire:
            items.append(("ARCANE GRIMOIRE", "grimoire"))
        items.append(("SCOREBOARD", "scoreboard"))
        items.append(("ABOUT", "about"))
        items.append(("EXIT TO DESKTOP", "exit"))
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
    def _draw_double_frame(
        self,
        surface: pygame.Surface,
        rect: pygame.Rect,
        *,
        outer: tuple[int, int, int] = COLOR_GOLD,
        inner: tuple[int, int, int] = COLOR_PANEL_BORDER,
    ) -> None:
        pygame.draw.rect(surface, outer, rect, 2)
        inset = rect.inflate(-6, -6)
        if inset.width > 0 and inset.height > 0:
            pygame.draw.rect(surface, inner, inset, 1)

    def _draw_corner_brackets(
        self,
        surface: pygame.Surface,
        rect: pygame.Rect,
        *,
        color: tuple[int, int, int] = COLOR_GOLD,
        length: int = 14,
    ) -> None:
        length = max(1, min(length, rect.width // 2, rect.height // 2))
        left, top, right, bottom = rect.left, rect.top, rect.right - 1, rect.bottom - 1
        for x0, y0, x1, y1 in (
            (left, top, left + length, top),
            (left, top, left, top + length),
            (right, top, right - length, top),
            (right, top, right, top + length),
            (left, bottom, left + length, bottom),
            (left, bottom, left, bottom - length),
            (right, bottom, right - length, bottom),
            (right, bottom, right, bottom - length),
        ):
            pygame.draw.line(surface, color, (x0, y0), (x1, y1), 2)

    def _draw_starfield(
        self, surface: pygame.Surface, rect: pygame.Rect, tick: int
    ) -> None:
        for x, y, brightness in _star_points(rect, tick):
            shimmer = min(255, brightness + 24)
            surface.set_at((x, y), (brightness, brightness, shimmer))

    def _draw_embers(
        self, surface: pygame.Surface, rect: pygame.Rect, tick: int
    ) -> None:
        if rect.width <= 0 or rect.height <= 0:
            return
        for index in range(12):
            x = rect.x + (index * 97 + tick * 13) % rect.width
            rise = (index * 53 + tick * 3) % (rect.height + 8)
            y = rect.bottom - 4 - rise
            if not (rect.top <= y < rect.bottom):
                continue
            glow = 120 + ((index * 29 + tick * 7) % 100)
            surface.set_at((x, y), (min(255, glow + 90), glow // 2, 20))

    def _draw_beveled_button(
        self,
        surface: pygame.Surface,
        label: str,
        rect: pygame.Rect,
        selected: bool,
        disabled: bool,
    ) -> None:
        active = selected and not disabled
        base = COLOR_SELECTED if active else COLOR_PANEL
        light = (44, 48, 62) if disabled else COLOR_BEVEL_LIGHT
        pygame.draw.rect(surface, base, rect)
        pygame.draw.line(surface, light, rect.topleft, (rect.right - 1, rect.top))
        pygame.draw.line(surface, light, rect.topleft, (rect.left, rect.bottom - 1))
        pygame.draw.line(
            surface, COLOR_BEVEL_DARK, (rect.left, rect.bottom - 1), (rect.right - 1, rect.bottom - 1)
        )
        pygame.draw.line(
            surface, COLOR_BEVEL_DARK, (rect.right - 1, rect.top), (rect.right - 1, rect.bottom - 1)
        )
        if active:
            pygame.draw.rect(surface, COLOR_GOLD, rect, 2)
            inner = rect.inflate(-4, -4)
            if inner.width > 0 and inner.height > 0:
                pygame.draw.rect(surface, COLOR_CYAN, inner, 1)
        else:
            pygame.draw.rect(
                surface,
                (60, 64, 76) if disabled else COLOR_PANEL_BORDER,
                rect,
                1,
            )
        color = COLOR_DIM if disabled else (COLOR_GOLD if selected else COLOR_TEXT)
        img = self.font_md.render(label, True, color)
        surface.blit(img, img.get_rect(center=rect.center))

    def _draw_button(
        self,
        surface: pygame.Surface,
        label: str,
        rect: pygame.Rect,
        selected: bool,
        disabled: bool,
    ) -> None:
        self._draw_beveled_button(surface, label, rect, selected, disabled)

    def _draw_frog_crest(
        self, surface: pygame.Surface, rect: pygame.Rect, tick: int
    ) -> None:
        if rect.width <= 0 or rect.height <= 0:
            return
        body_w = max(10, rect.width - 12)
        body_h = max(8, rect.height // 2)
        body = pygame.Rect(0, 0, body_w, body_h)
        body.center = (rect.centerx, rect.bottom - body_h // 2)
        pygame.draw.ellipse(surface, (58, 132, 78), body)
        pygame.draw.ellipse(surface, (92, 178, 108), body.inflate(-8, -6))
        eye_y = body.top - 1
        for side in (-1, 1):
            eye_center = (body.centerx + side * body_w // 4, eye_y)
            pygame.draw.circle(surface, (18, 30, 20), eye_center, 3)
            pygame.draw.circle(surface, COLOR_GOLD, eye_center, 3, 1)
            pupil_dx = (tick // 2) % 3 - 1
            pygame.draw.circle(
                surface, (240, 248, 240), (eye_center[0] + pupil_dx, eye_center[1] - 1), 1
            )
        pygame.draw.line(
            surface,
            (24, 40, 28),
            (body.centerx - body_w // 4, body.centery + 1),
            (body.centerx + body_w // 4, body.centery + 1),
            1,
        )
        crown_y = rect.top
        sparkle = (200 + tick * 3) % 56
        crown = [
            (rect.centerx - 8, crown_y + 8),
            (rect.centerx - 5, crown_y + 1),
            (rect.centerx - 1, crown_y + 6),
            (rect.centerx + 3, crown_y),
            (rect.centerx + 7, crown_y + 7),
        ]
        pygame.draw.lines(surface, COLOR_GOLD, False, crown, 2)
        pygame.draw.circle(
            surface,
            (255, 230, sparkle + 120),
            (rect.centerx + 1, crown_y + 4),
            1,
        )

    def _draw_menu(
        self,
        surface: pygame.Surface,
        items: list[tuple[str, str]],
        selected: int,
        *,
        button_h: int = MENU_BUTTON_H,
        gap: int = MENU_BUTTON_GAP,
        top_band: int = 0,
        bottom_band: int = SCREEN_H,
        tick: int = 0,
    ) -> dict[str, pygame.Rect]:
        surface.fill(COLOR_BG)
        band = pygame.Rect(0, top_band, SCREEN_W, max(0, bottom_band - top_band))
        self._draw_starfield(surface, band, tick)
        self._draw_embers(surface, band, tick)
        count = len(items)
        total_h = count * button_h + (count - 1) * gap
        band_h = bottom_band - top_band
        top = top_band + (band_h - total_h) // 2
        rects: dict[str, pygame.Rect] = {}
        for idx, (label, action) in enumerate(items):
            y = top + idx * (button_h + gap)
            rect = pygame.Rect((SCREEN_W - MENU_BUTTON_W) // 2, y, MENU_BUTTON_W, button_h)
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
        *,
        tick: int = 0,
    ) -> dict[str, pygame.Rect]:
        self.title_header_rect = pygame.Rect(0, 0, SCREEN_W, HEADER_H)
        self.title_footer_rect = pygame.Rect(0, SCREEN_H - FOOTER_H, SCREEN_W, FOOTER_H)
        rects = self._draw_menu(
            surface,
            items,
            selected,
            button_h=TITLE_BUTTON_H,
            gap=TITLE_BUTTON_GAP,
            top_band=HEADER_H,
            bottom_band=SCREEN_H - FOOTER_H,
            tick=tick,
        )
        self.title_button_rects = dict(rects)

        pygame.draw.rect(surface, COLOR_PANEL, self.title_header_rect)
        pygame.draw.line(
            surface, COLOR_PANEL_BORDER, (0, HEADER_H - 1), (SCREEN_W, HEADER_H - 1), 1
        )
        pygame.draw.rect(surface, COLOR_PANEL, self.title_footer_rect)
        pygame.draw.line(
            surface, COLOR_PANEL_BORDER, (0, SCREEN_H - FOOTER_H), (SCREEN_W, SCREEN_H - FOOTER_H), 1
        )

        self._draw_starfield(surface, self.title_header_rect, tick)
        self._draw_starfield(surface, self.title_footer_rect, tick + 5)
        self._draw_embers(surface, self.title_footer_rect, tick)
        self._draw_double_frame(surface, surface.get_rect())
        self._draw_corner_brackets(surface, self.title_header_rect)
        self._draw_corner_brackets(
            surface, self.title_footer_rect, color=COLOR_PANEL_BORDER
        )
        crest = pygame.Rect(0, 0, 56, 30)
        crest.center = (SCREEN_W // 2, 16)
        self._draw_frog_crest(surface, crest, tick)

        self._center_text(surface, "RANARAMA", 34, self.font_lg, COLOR_GOLD)
        self._center_text(surface, "REMAKE", 58, self.font_sm, COLOR_TEXT)
        return rects

    def draw_about(
        self,
        surface: pygame.Surface,
        *,
        version: str,
        tick: int = 0,
    ) -> dict[str, pygame.Rect]:
        surface.fill(COLOR_BG)
        self._draw_starfield(surface, surface.get_rect(), tick)
        self._draw_embers(surface, surface.get_rect(), tick)
        self._draw_double_frame(surface, surface.get_rect())
        self._draw_corner_brackets(surface, surface.get_rect())

        version_line = f"RANARAMA REMAKE  v{version}"
        self._center_text(surface, "ABOUT", 14, self.font_lg, COLOR_GOLD)
        self._center_text(surface, version_line, 42, self.font_md, COLOR_TEXT)

        left = pygame.Rect(40, 66, 270, 150)
        right = pygame.Rect(330, 66, 270, 150)
        for panel, heading, lines in (
            (left, "CLASSICAL SUITE", ABOUT_CLASSICAL),
            (right, "MADE WITH", ABOUT_TECHNICAL),
        ):
            pygame.draw.rect(surface, COLOR_PANEL, panel)
            pygame.draw.rect(surface, COLOR_PANEL_BORDER, panel, 1)
            self._draw_corner_brackets(surface, panel, length=10)
            head = self.font_sm.render(heading, True, COLOR_GOLD)
            surface.blit(head, (panel.x + 12, panel.y + 8))
            y = panel.y + 30
            for line in lines:
                img = self.font_sm.render(line, True, COLOR_TEXT)
                surface.blit(img, (panel.x + 12, y))
                y += img.get_height() + 4

        self._center_text(surface, ABOUT_TRIBUTE, 228, self.font_sm, COLOR_DIM)
        self._center_text(surface, ABOUT_AUTHOR, 244, self.font_sm, COLOR_TEXT)

        self.about_credit_lines = [
            version_line,
            *ABOUT_CLASSICAL,
            *ABOUT_TECHNICAL,
            ABOUT_TRIBUTE,
            ABOUT_AUTHOR,
        ]

        self._center_text(
            surface, "[ESC/ENTER] BACK", 306, self.font_sm, COLOR_DIM
        )
        back_rect = pygame.Rect((SCREEN_W - 120) // 2, 326, 120, 24)
        self._draw_button(surface, "BACK", back_rect, False, False)
        return {"back": back_rect}

    def draw_pause(
        self,
        surface: pygame.Surface,
        items: list[tuple[str, str]],
        selected: int,
        *,
        tick: int = 0,
    ) -> dict[str, pygame.Rect]:
        rects = self._draw_menu(surface, items, selected, tick=tick)
        self._draw_double_frame(surface, surface.get_rect())
        self._draw_corner_brackets(surface, surface.get_rect())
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
        tick: int = 0,
    ) -> dict[str, pygame.Rect]:
        surface.fill(COLOR_BG)
        self._draw_starfield(surface, surface.get_rect(), tick)
        self._draw_embers(surface, surface.get_rect(), tick)
        self._draw_double_frame(surface, surface.get_rect())
        self._draw_corner_brackets(surface, surface.get_rect())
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
        *,
        tick: int = 0,
    ) -> dict[str, pygame.Rect]:
        surface.fill(COLOR_BG)
        self._draw_starfield(surface, surface.get_rect(), tick)
        self._draw_embers(surface, surface.get_rect(), tick)
        self._draw_corner_brackets(surface, surface.get_rect())
        self._center_text(surface, "SCOREBOARD", 12, self.font_lg, COLOR_GOLD)
        self.scoreboard_row_rects = []

        header = self.font_sm.render(
            f"{'':<{SCOREBOARD_DAILY_SLOT}}{'#':>2}  {'SCORE':>6}  {'DIFFICULTY':<15} "
            f"{'RESULT':<7} {'DEPTH':>5}  {'TIME':>6}  DATE",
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
            marker = "[DAILY] " if entry.is_daily else " " * SCOREBOARD_DAILY_SLOT
            row = (
                f"{marker}{idx + 1:>2}  {entry.score:>6}  {entry.difficulty[:15]:<15} "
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
        *,
        tick: int = 0,
    ) -> dict[str, pygame.Rect]:
        surface.fill(COLOR_BG)
        self._draw_starfield(surface, surface.get_rect(), tick)
        self._draw_embers(surface, surface.get_rect(), tick)
        self._draw_corner_brackets(surface, surface.get_rect())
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
        daily_label: str | None = None,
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
        if daily_label is not None:
            self._center_text(surface, daily_label, 196, self.font_sm, COLOR_CYAN)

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
