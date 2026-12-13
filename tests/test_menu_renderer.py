from __future__ import annotations

import pygame

from src.core.grimoire import GRIMOIRE_SECTIONS
from src.core.scoreboard import HighScoreEntry
from src.core.settings import GameSettings
from src.render import menu_renderer
from src.render.menu_renderer import SCREEN_H, SCREEN_W, MenuRenderer, OptionRow

SCREEN = pygame.Rect(0, 0, SCREEN_W, SCREEN_H)


def _surface() -> pygame.Surface:
    return pygame.Surface((SCREEN_W, SCREEN_H))


def _assert_inside_and_non_overlapping(rects: dict[str, pygame.Rect]) -> None:
    items = list(rects.items())
    for action, rect in items:
        assert SCREEN.contains(rect), f"{action} outside screen: {rect}"
    for i, (a_action, a_rect) in enumerate(items):
        for b_action, b_rect in items[i + 1 :]:
            assert not a_rect.colliderect(b_rect), f"{a_action} overlaps {b_action}"


def _entries() -> list[HighScoreEntry]:
    return [
        HighScoreEntry(9000, "GRAND SORCERER", "VICTORY", 8, 8, 123.4, "2026-12-12"),
        HighScoreEntry(4000, "WARLOCK", "DEFEAT", 4, 5, 67.8, "2026-12-11"),
    ]


def test_title_items_actions_and_disabled_continue() -> None:
    renderer = MenuRenderer()
    enabled = renderer.title_items(can_continue=True)
    disabled = renderer.title_items(can_continue=False)

    assert [action for _, action in enabled] == [
        "new_game",
        "continue",
        "daily",
        "options",
        "scoreboard",
        "about",
        "exit",
    ]
    assert [action for _, action in disabled] == [action for _, action in enabled]

    enabled_continue = {action: label for label, action in enabled}["continue"]
    disabled_continue = {action: label for label, action in disabled}["continue"]
    assert "DISABLED" not in enabled_continue
    assert "DISABLED" in disabled_continue

    full = renderer.title_items(can_continue=True, is_practice=True, grimoire=True)
    assert [action for _, action in full] == [
        "new_game",
        "continue",
        "daily",
        "practice",
        "options",
        "grimoire",
        "scoreboard",
        "about",
        "exit",
    ]


def test_pause_items_actions() -> None:
    renderer = MenuRenderer()
    assert [action for _, action in renderer.pause_items()] == [
        "resume",
        "options",
        "save_run",
        "title_screen",
        "exit",
    ]


def test_options_items_cover_actions_and_values() -> None:
    renderer = MenuRenderer()
    rows = renderer.options_items(GameSettings(music_volume=0.7, sfx_volume=0.8))
    assert [row.action for row in rows] == [
        "music_volume",
        "sfx_volume",
        "music_style",
        "muted",
        "difficulty",
        "ritual_word",
        "screen_flash",
        "track_preview",
        "display_mode",
        "reset_scores",
        "music_suite",
        "power_regen",
        "back",
    ]
    by_action = {row.action: row for row in rows}
    assert by_action["music_volume"].value_text == "70%"
    assert by_action["music_volume"].fill == 0.7
    assert by_action["sfx_volume"].value_text == "80%"
    assert by_action["music_style"].value_text == "CHIPTUNE"
    assert by_action["muted"].value_text == "OFF"
    assert by_action["difficulty"].value_text == "WARLOCK"
    assert by_action["ritual_word"].value_text == "RANARAMA"
    assert by_action["screen_flash"].value_text == "ON"
    assert all(row.fill is None for row in rows if row.action not in ("music_volume", "sfx_volume"))


def test_options_music_suite_row_values() -> None:
    renderer = MenuRenderer()
    expectations = {
        "GOLDBERG": "GOLDBERG",
        "BACH_TOCCATA": "BACH TOCCATA",
        "MOUNTAIN_KING": "MOUNTAIN KING",
    }
    for suite, expected in expectations.items():
        rows = renderer.options_items(GameSettings(music_suite=suite))
        by_action = {row.action: row for row in rows}
        assert by_action["music_suite"].label == "MUSIC SUITE"
        assert by_action["music_suite"].value_text == expected


def test_options_random_word_for_grand_sorcerer() -> None:
    renderer = MenuRenderer()
    rows = renderer.options_items(GameSettings(difficulty="GRAND SORCERER"))
    by_action = {row.action: row for row in rows}
    assert by_action["ritual_word"].value_text == "RANDOM (PRESET POOL)"

    stubbed = renderer.options_items(GameSettings(ritual_word="PHANTOMS"))
    assert {r.action: r for r in stubbed}["ritual_word"].value_text == "PHANTOMS"


def test_draw_title_returns_non_overlapping_rects() -> None:
    renderer = MenuRenderer()
    surface = _surface()
    items = renderer.title_items(can_continue=False)
    rects = renderer.draw_title(surface, items, selected=1, seed_input="abc123")
    assert set(rects) == {action for _, action in items}
    _assert_inside_and_non_overlapping(rects)


def test_draw_title_exposes_zoned_rects_and_never_overlaps() -> None:
    renderer = MenuRenderer()
    surface = _surface()
    items = renderer.title_items(can_continue=True, is_practice=True, grimoire=True)
    rects = renderer.draw_title(surface, items, selected=0, seed_input="abc123")

    header = renderer.title_header_rect
    footer = renderer.title_footer_rect
    assert header is not None and footer is not None
    assert header == pygame.Rect(0, 0, SCREEN_W, 92)
    assert footer == pygame.Rect(0, SCREEN_H - 58, SCREEN_W, 58)
    assert not header.colliderect(footer)

    assert renderer.title_button_rects == rects
    assert set(rects) == {action for _, action in items}
    _assert_inside_and_non_overlapping(rects)
    for action, rect in rects.items():
        assert not rect.colliderect(header), f"{action} overlaps header"
        assert not rect.colliderect(footer), f"{action} overlaps footer"
        assert header.bottom <= rect.top, f"{action} not below header"
        assert rect.bottom <= footer.top, f"{action} not above footer"

    baseline = {action: rect.copy() for action, rect in rects.items()}
    for selected in (1, len(items) - 1):
        again = renderer.draw_title(surface, items, selected, "abc123")
        assert {action: rect.copy() for action, rect in again.items()} == baseline
        assert renderer.title_button_rects == again


def test_draw_title_full_nine_items_fit_zoned_layout() -> None:
    renderer = MenuRenderer()
    surface = _surface()
    items = renderer.title_items(can_continue=True, is_practice=True, grimoire=True)
    assert len(items) == 9

    rects = renderer.draw_title(surface, items, selected=0, seed_input="abc123")

    header = renderer.title_header_rect
    footer = renderer.title_footer_rect
    assert header == pygame.Rect(0, 0, SCREEN_W, 92)
    assert footer == pygame.Rect(0, SCREEN_H - 58, SCREEN_W, 58)

    assert set(rects) == {action for _, action in items}
    assert renderer.title_button_rects == rects

    for action, rect in renderer.title_button_rects.items():
        assert SCREEN.contains(rect), f"{action} outside screen: {rect}"
        assert not rect.colliderect(header), f"{action} overlaps header"
        assert not rect.colliderect(footer), f"{action} overlaps footer"
    _assert_inside_and_non_overlapping(renderer.title_button_rects)


def test_draw_about_returns_back_and_credit_lines() -> None:
    renderer = MenuRenderer()
    hint_band = pygame.Rect(0, 300, SCREEN_W, 20)

    for tick in (0, 1, 7):
        surface = _surface()
        rects = renderer.draw_about(surface, version="1.0.0", tick=tick)
        assert set(rects) == {"back"}
        back = rects["back"]
        assert SCREEN.contains(back)
        assert not back.colliderect(hint_band)

        text = "\n".join(renderer.about_credit_lines)
        for token in (
            "RANARAMA REMAKE",
            "v1.0.0",
            "GRAFTGOLD",
            "HEWSON",
            "BWV 988",
            "BWV 565",
            "BWV 582",
            "MOUNTAIN KING",
            "PYGAME-CE",
            "PROCEDURAL",
            "DETERMINISTIC",
            "MICHALIS SOFOPOULOS",
            "2026",
        ):
            assert token in text, f"missing credit token {token!r}"


def test_package_version_prefers_newer_authoritative_version() -> None:
    import src

    assert src.__version__ == "1.0.0"
    assert src.package_version() == "1.0.0"


def test_draw_title_does_not_render_seed_footer_text() -> None:
    renderer = MenuRenderer()
    items = renderer.title_items(can_continue=True)

    rendered: list[bytes] = []
    for seed in ("abc123", "", "zzz999"):
        surface = _surface()
        renderer.draw_title(surface, items, selected=1, seed_input=seed, tick=5)
        rendered.append(pygame.image.tobytes(surface, "RGB"))

    assert rendered[0] == rendered[1] == rendered[2]


def test_draw_pause_returns_non_overlapping_rects() -> None:
    renderer = MenuRenderer()
    surface = _surface()
    items = renderer.pause_items()
    rects = renderer.draw_pause(surface, items, selected=0)
    assert set(rects) == {action for _, action in items}
    _assert_inside_and_non_overlapping(rects)


def test_draw_options_bars_and_slots() -> None:
    renderer = MenuRenderer()
    surface = _surface()
    rows = renderer.options_items(GameSettings(difficulty="GRAND SORCERER"))

    rects = renderer.draw_options(
        surface,
        rows,
        selected=0,
        editing_word=False,
        word_slots=[],
        word_cursor=0,
    )
    assert set(rects) == {row.action for row in rows}
    _assert_inside_and_non_overlapping(rects)
    assert max(rect.bottom for rect in rects.values()) < 330
    assert len(renderer.option_bar_rects) == 2


def test_word_entry_draws_eight_slots_with_cursor_highlight() -> None:
    renderer = MenuRenderer()
    surface = _surface()
    rows = renderer.options_items(GameSettings(ritual_word="PHANTOMS"))
    slots = list("PHANTOMS")

    renderer.draw_options(
        surface,
        rows,
        selected=5,
        editing_word=True,
        word_slots=slots,
        word_cursor=3,
    )

    assert len(renderer.word_slot_rects) == 8
    for rect in renderer.word_slot_rects:
        assert SCREEN.contains(rect)
    for i, a in enumerate(renderer.word_slot_rects):
        for b in renderer.word_slot_rects[i + 1 :]:
            assert not a.colliderect(b)

    cursor_rect = renderer.word_slot_rects[3]
    other_rect = renderer.word_slot_rects[0]
    cursor_px = surface.get_at((cursor_rect.x + 2, cursor_rect.y + 2))
    other_px = surface.get_at((other_rect.x + 2, other_rect.y + 2))
    assert tuple(cursor_px)[:3] != tuple(other_px)[:3]


def test_draw_scoreboard_renders_rows_and_highlight() -> None:
    renderer = MenuRenderer()
    surface = _surface()
    entries = _entries()

    rects = renderer.draw_scoreboard(surface, entries, highlight=0)
    assert set(rects) == {"back"}
    _assert_inside_and_non_overlapping(rects)
    assert len(renderer.scoreboard_row_rects) == len(entries)
    for rect in renderer.scoreboard_row_rects:
        assert SCREEN.contains(rect)

    row0 = renderer.scoreboard_row_rects[0]
    row1 = renderer.scoreboard_row_rects[1]
    highlight_px = surface.get_at((row0.x + 3, row0.centery))
    normal_px = surface.get_at((row1.x + 3, row1.centery))
    assert tuple(highlight_px)[:3] != tuple(normal_px)[:3]


def test_draw_scoreboard_empty_does_not_raise() -> None:
    renderer = MenuRenderer()
    rects = renderer.draw_scoreboard(_surface(), [], highlight=None)
    assert set(rects) == {"back"}
    assert renderer.scoreboard_row_rects == []


def test_draw_summary_returns_nav_rects() -> None:
    renderer = MenuRenderer()
    rects = renderer.draw_summary(
        _surface(),
        outcome="VICTORY",
        score=1000,
        multiplier=2.0,
        difficulty_label="Grand Sorcerer",
        score_index=0,
    )
    assert set(rects) == {"scoreboard", "title_screen", "exit"}
    _assert_inside_and_non_overlapping(rects)

    rects_no_index = renderer.draw_summary(
        _surface(),
        outcome="DEFEAT",
        score=250,
        multiplier=0.5,
        difficulty_label="Tadpole",
        score_index=None,
    )
    assert set(rects_no_index) == {"scoreboard", "title_screen", "exit"}


def test_option_row_is_frozen() -> None:
    row = OptionRow("music_volume", "MUSIC VOLUME", "70%", fill=0.7)
    try:
        row.label = "OTHER"
    except (AttributeError, TypeError):
        return
    raise AssertionError("OptionRow should be immutable")


def test_star_points_deterministic_inside_and_tick_brightness() -> None:
    rect = pygame.Rect(10, 20, 120, 60)
    points = menu_renderer._star_points(rect, 0, count=28)
    assert len(points) == 28
    assert points == menu_renderer._star_points(rect, 0, count=28)
    assert all(rect.collidepoint(x, y) for x, y, _brightness in points)
    assert all(0 <= brightness <= 255 for _x, _y, brightness in points)
    assert menu_renderer._star_points(rect, 3, count=0) == []

    tick0 = [brightness for _x, _y, brightness in points]
    tick7 = [brightness for _x, _y, brightness in menu_renderer._star_points(rect, 7)]
    assert tick0 != tick7


def test_arcane_helpers_render_without_error() -> None:
    renderer = MenuRenderer()
    crest = pygame.Rect(0, 0, 56, 30)
    crest.center = (SCREEN_W // 2, 16)
    for tick in (0, 1, 7):
        surface = _surface()
        renderer._draw_starfield(surface, SCREEN, tick)
        renderer._draw_embers(surface, SCREEN, tick)
        renderer._draw_double_frame(surface, SCREEN)
        renderer._draw_corner_brackets(surface, SCREEN)
        renderer._draw_frog_crest(surface, crest, tick)


def test_beveled_button_selected_has_gold_and_cyan_border(monkeypatch) -> None:
    renderer = MenuRenderer()
    rect = pygame.Rect(10, 10, 100, 24)
    calls: list[tuple[tuple[int, int, int], pygame.Rect, int]] = []
    real_rect = pygame.draw.rect

    def spy(surface, color, area, *args, **kwargs):
        width = args[0] if args else kwargs.get("width", 0)
        calls.append((tuple(color), pygame.Rect(area), width))
        return real_rect(surface, color, area, *args, **kwargs)

    monkeypatch.setattr(pygame.draw, "rect", spy)

    renderer._draw_beveled_button(_surface(), "LABEL", rect, False, False)
    unselected = list(calls)
    calls.clear()

    renderer._draw_beveled_button(_surface(), "LABEL", rect, True, False)
    selected = list(calls)

    assert len(selected) > len(unselected)
    assert any(color == menu_renderer.COLOR_GOLD and width >= 2 for color, _r, width in selected)
    assert not any(
        color == menu_renderer.COLOR_GOLD and width >= 2 for color, _r, width in unselected
    )
    assert any(color == menu_renderer.COLOR_CYAN for color, _r, _w in selected)
    assert not any(color == menu_renderer.COLOR_CYAN for color, _r, _w in unselected)


def test_menu_draws_accept_tick_and_keep_rects_stable() -> None:
    renderer = MenuRenderer()
    surface = _surface()

    title_items = renderer.title_items(can_continue=True, is_practice=True, grimoire=True)
    title_baseline = None
    for tick in (0, 1, 7):
        for selected in (0, 2):
            rects = renderer.draw_title(surface, title_items, selected, "abc123", tick=tick)
            snapshot = (
                {action: r.copy() for action, r in rects.items()},
                renderer.title_header_rect.copy(),
                renderer.title_footer_rect.copy(),
                {action: r.copy() for action, r in renderer.title_button_rects.items()},
            )
            if title_baseline is None:
                title_baseline = snapshot
            else:
                assert snapshot == title_baseline

    pause_items = renderer.pause_items(grimoire=True)
    pause_baseline = None
    for tick in (0, 1, 7):
        for selected in (0, 1):
            rects = renderer.draw_pause(surface, pause_items, selected, tick=tick)
            snapshot = {action: r.copy() for action, r in rects.items()}
            if pause_baseline is None:
                pause_baseline = snapshot
            else:
                assert snapshot == pause_baseline

    rows = renderer.options_items(GameSettings(difficulty="GRAND SORCERER"))
    options_baseline = None
    for tick in (0, 1, 7):
        for selected in (0, 3):
            rects = renderer.draw_options(
                surface,
                rows,
                selected,
                editing_word=False,
                word_slots=[],
                word_cursor=0,
                tick=tick,
            )
            snapshot = {action: r.copy() for action, r in rects.items()}
            if options_baseline is None:
                options_baseline = snapshot
            else:
                assert snapshot == options_baseline

    renderer.draw_options(
        surface,
        rows,
        selected=5,
        editing_word=True,
        word_slots=list("PHANTOMS"),
        word_cursor=3,
        tick=7,
    )

    score_baseline = None
    for tick in (0, 1, 7):
        for highlight in (None, 0, 1):
            rects = renderer.draw_scoreboard(surface, _entries(), highlight=highlight, tick=tick)
            snapshot = (
                {action: r.copy() for action, r in rects.items()},
                [r.copy() for r in renderer.scoreboard_row_rects],
                renderer.scoreboard_reset_rect.copy(),
            )
            if score_baseline is None:
                score_baseline = snapshot
            else:
                assert snapshot == score_baseline

    grimoire_baseline = None
    for tick in (0, 1, 7):
        for section_idx in (0, 1):
            for entry_sel in (0, 1):
                rects = renderer.draw_grimoire(
                    surface, GRIMOIRE_SECTIONS, section_idx, entry_sel, tick=tick
                )
                snapshot = {action: r.copy() for action, r in rects.items()}
                if grimoire_baseline is None:
                    grimoire_baseline = snapshot
                else:
                    assert snapshot == grimoire_baseline

