from __future__ import annotations

import pygame

from src.core.grimoire import GRIMOIRE_SECTIONS, GrimoireEntry, GrimoireSection
from src.render.game_app import GameApp
from src.render.menu_renderer import SCREEN_H, SCREEN_W, MenuRenderer


def _app(tmp_path):
    return GameApp(
        headless=True,
        start_on_title=True,
        save_path=tmp_path / "save.json",
        settings_path=tmp_path / "settings.json",
        scores_path=tmp_path / "scores.json",
    )


def _key(app, key, unicode="", mod=0):
    app.handle_event(
        pygame.event.Event(pygame.KEYDOWN, key=key, unicode=unicode, mod=mod)
    )


def _section(title: str) -> GrimoireSection:
    return next(section for section in GRIMOIRE_SECTIONS if section.title == title)


def test_grimoire_sections_cover_required_content() -> None:
    titles = [section.title for section in GRIMOIRE_SECTIONS]
    assert titles == ["MINIONS", "WARLOCKS", "GLYPHS", "RUNES", "SCHOOLS", "KEYBINDS"]

    minions = _section("MINIONS").entries
    assert len(minions) == 8
    assert len({entry.label for entry in minions}) == 8

    warlocks = [entry.label for entry in _section("WARLOCKS").entries]
    assert len(warlocks) == 2
    assert any("WIZARD" in label for label in warlocks)
    assert any("NECROMANCER" in label for label in warlocks)

    glyphs = {entry.label for entry in _section("GLYPHS").entries}
    assert glyphs == {"POWER", "SEEING", "SORCERY", "TRAVEL"}
    assert "RESET" not in glyphs, "RESET is practice-only and excluded from the grimoire"

    schools = {entry.label for entry in _section("SCHOOLS").entries}
    assert schools == {"POWER", "OFFENCE", "DEFENCE", "EFFECT"}

    keybinds = " ".join(
        f"{entry.label} {entry.detail}" for entry in _section("KEYBINDS").entries
    ).upper()
    assert "TAB" in keybinds and "SHIFT" in keybinds
    assert "F11" in keybinds
    assert "ESCAPE" in keybinds


def test_grimoire_entries_are_immutable_and_distinct() -> None:
    assert isinstance(GRIMOIRE_SECTIONS, tuple)
    for section in GRIMOIRE_SECTIONS:
        assert isinstance(section, GrimoireSection)
        assert isinstance(section.entries, tuple)
        labels = [entry.label for entry in section.entries]
        assert len(labels) == len(set(labels)), f"duplicate entries in {section.title}"
        for entry in section.entries:
            assert isinstance(entry, GrimoireEntry)
            assert entry.label and entry.detail


def test_title_and_pause_expose_grimoire_entry() -> None:
    renderer = MenuRenderer()
    title = renderer.title_items(can_continue=True, is_practice=True, grimoire=True)
    pause = renderer.pause_items(is_practice=True, grimoire=True)
    assert ("ARCANE GRIMOIRE", "grimoire") in title
    assert ("ARCANE GRIMOIRE", "grimoire") in pause


def test_grimoire_navigation_and_title_return_preserve_run(tmp_path) -> None:
    app = _app(tmp_path)
    try:
        assert any(action == "grimoire" for _label, action in app._title_items())
        assert any(action == "grimoire" for _label, action in app._pause_items())
        score = app.player.score
        app._open_grimoire("TITLE")
        assert app.mode == "GRIMOIRE"
        assert app.grimoire_section_idx == 0
        assert app.grimoire_entry_sel == 0

        _key(app, pygame.K_DOWN)
        assert app.grimoire_entry_sel == 1
        _key(app, pygame.K_UP)
        assert app.grimoire_entry_sel == 0
        _key(app, pygame.K_UP)
        assert app.grimoire_entry_sel == len(GRIMOIRE_SECTIONS[0].entries) - 1

        _key(app, pygame.K_RIGHT)
        assert app.grimoire_section_idx == 1
        assert app.grimoire_entry_sel == 0
        _key(app, pygame.K_TAB)
        assert app.grimoire_section_idx == 2
        _key(app, pygame.K_LEFT)
        assert app.grimoire_section_idx == 1

        _key(app, pygame.K_ESCAPE)
        assert app.mode == "TITLE"
        assert app.player.score == score, "grimoire browsing must not mutate the run"

        app._start_new_game()
        app._open_pause()
        app._activate_pause_action("grimoire")
        assert app.mode == "GRIMOIRE"
        assert app._grimoire_return_mode == "PAUSE"
        rects = app._draw_grimoire()
        assert set(rects) == {"back"}
        app.handle_event(
            pygame.event.Event(
                pygame.MOUSEBUTTONDOWN, button=1, pos=rects["back"].center
            )
        )
        assert app.mode == "PAUSE"

        app._activate_pause_action("grimoire")
        _key(app, pygame.K_ESCAPE)
        assert app.mode == "PAUSE"
    finally:
        app.sound.stop_track()
        pygame.quit()


def test_draw_grimoire_is_deterministic_and_scrolls() -> None:
    renderer = MenuRenderer()
    first = pygame.Surface((SCREEN_W, SCREEN_H))
    second = pygame.Surface((SCREEN_W, SCREEN_H))

    rects_a = renderer.draw_grimoire(first, GRIMOIRE_SECTIONS, 0, 0)
    rects_b = renderer.draw_grimoire(second, GRIMOIRE_SECTIONS, 0, 0)
    assert rects_a == rects_b
    assert set(rects_a) == {"back"}
    assert first.get_rect().contains(rects_a["back"])
    assert pygame.image.tobytes(first, "RGB") == pygame.image.tobytes(second, "RGB")

    keybinds_idx = len(GRIMOIRE_SECTIONS) - 1
    last = len(GRIMOIRE_SECTIONS[keybinds_idx].entries) - 1
    surface = pygame.Surface((SCREEN_W, SCREEN_H))
    rects = renderer.draw_grimoire(surface, GRIMOIRE_SECTIONS, keybinds_idx, last)
    assert set(rects) == {"back"}
    assert pygame.image.tobytes(surface, "RGB") != pygame.image.tobytes(first, "RGB")
