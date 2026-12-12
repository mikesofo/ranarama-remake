from __future__ import annotations

import pygame

from src.core.scoreboard import HighScoreEntry
from src.core.settings import GameSettings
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
        "options",
        "scoreboard",
        "exit",
    ]
    assert [action for _, action in disabled] == [action for _, action in enabled]

    enabled_continue = {action: label for label, action in enabled}["continue"]
    disabled_continue = {action: label for label, action in disabled}["continue"]
    assert "DISABLED" not in enabled_continue
    assert "DISABLED" in disabled_continue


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
