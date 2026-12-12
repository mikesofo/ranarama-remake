from __future__ import annotations

from datetime import date

import pygame

from src.core.daily import DAILY_DIFFICULTY, daily_label, daily_seed
from src.core.scoreboard import load_high_scores
from src.core.settings import GameSettings, save_settings
from src.render.game_app import GameApp


def _make_app(tmp_path, *, difficulty: str | None = None) -> GameApp:
    settings_path = tmp_path / "settings.json"
    if difficulty is not None:
        settings = GameSettings()
        settings.difficulty = difficulty
        save_settings(settings_path, settings)
    return GameApp(
        headless=True,
        start_on_title=True,
        save_path=tmp_path / "save.json",
        settings_path=settings_path,
        scores_path=tmp_path / "scores.json",
    )


def _key(app: GameApp, key: int, unicode: str = "") -> None:
    app.handle_event(pygame.event.Event(pygame.KEYDOWN, key=key, unicode=unicode))


def _click(app: GameApp, center: tuple[int, int]) -> None:
    app.handle_event(
        pygame.event.Event(pygame.MOUSEBUTTONDOWN, button=1, pos=center)
    )


def _shutdown(app: GameApp) -> None:
    app.sound.stop_track()
    pygame.quit()


def test_daily_action_starts_ranked_warlock_run(tmp_path):
    app = _make_app(tmp_path, difficulty="ARCHMAGE")
    try:
        app._activate_title_action("daily")

        assert app.mode == "EXPLORE"
        assert app.master_seed == daily_seed()
        assert app.difficulty == DAILY_DIFFICULTY
        assert app.is_daily is True
        assert app.daily_label == daily_label()
        assert app.daily_label is not None

        app._enter_title()
        assert app.difficulty == "ARCHMAGE"
    finally:
        _shutdown(app)


def test_daily_run_records_daily_score_and_practice_records_nothing(tmp_path):
    app = _make_app(tmp_path)
    try:
        app._activate_title_action("daily")
        app.player.score = 1000
        entry = app._record_run_score("DEFEAT")

        assert entry is not None
        assert entry.is_daily is True
        assert entry.difficulty == DAILY_DIFFICULTY
        assert entry.date == app._run_date.isoformat()

        scores = load_high_scores(app.scores_path)
        assert len(scores) == 1
        assert scores[0].is_daily is True
    finally:
        _shutdown(app)

    practice_app = _make_app(tmp_path / "practice")
    try:
        practice_app._start_practice()
        practice_app.player.score = 500
        result = practice_app._record_run_score("DEFEAT")
        assert result is not None
        assert result.is_daily is False
        assert not practice_app.scores_path.exists()
    finally:
        _shutdown(practice_app)


def test_daily_not_reachable_from_practice_pause_menu(tmp_path):
    app = _make_app(tmp_path)
    try:
        app._start_practice()
        actions = [action for _label, action in app._pause_items()]
        assert "daily" not in actions
        assert app.is_daily is False
        assert app.daily_label is None
    finally:
        _shutdown(app)


def test_keyboard_and_mouse_activate_daily(tmp_path):
    app = _make_app(tmp_path)
    try:
        items = app._title_items()
        actions = [action for _label, action in items]
        app.title_sel = actions.index("daily")
        _key(app, pygame.K_RETURN, "\r")
        assert app.mode == "EXPLORE"
        assert app.is_daily is True
    finally:
        _shutdown(app)

    mouse_app = _make_app(tmp_path / "mouse")
    try:
        items = mouse_app._title_items()
        rects = mouse_app.menu.draw_title(
            mouse_app.screen, items, mouse_app.title_sel, mouse_app.seed_input
        )
        _click(mouse_app, rects["daily"].center)
        assert mouse_app.mode == "EXPLORE"
        assert mouse_app.is_daily is True
    finally:
        _shutdown(mouse_app)


def test_normal_new_game_keeps_settings_difficulty(tmp_path):
    app = _make_app(tmp_path, difficulty="ARCHMAGE")
    try:
        app._start_new_game()
        assert app.difficulty == "ARCHMAGE"
        assert app.is_daily is False
        assert app.daily_label is None
    finally:
        _shutdown(app)


def test_hud_and_summary_render_daily_badge(tmp_path):
    app = _make_app(tmp_path)
    try:
        label = "DAILY CHALLENGE (2026-12-12)"
        surf_plain = pygame.Surface((640, 360))
        surf_badge = pygame.Surface((640, 360))
        app.hud.draw(
            surf_plain,
            app.current_level,
            app.player,
            app.loadout,
            app.ticks,
            difficulty_label=app.difficulty,
        )
        app.hud.draw(
            surf_badge,
            app.current_level,
            app.player,
            app.loadout,
            app.ticks,
            difficulty_label=app.difficulty,
            daily_label=label,
        )
        assert pygame.image.tobytes(surf_plain, "RGB") != pygame.image.tobytes(
            surf_badge, "RGB"
        )

        summary_plain = pygame.Surface((640, 360))
        summary_badge = pygame.Surface((640, 360))
        common = {
            "outcome": "DEFEAT",
            "score": 250,
            "multiplier": 0.5,
            "difficulty_label": "Warlock",
            "score_index": None,
        }
        app.menu.draw_summary(summary_plain, **common)
        app.menu.draw_summary(summary_badge, daily_label=label, **common)
        assert pygame.image.tobytes(summary_plain, "RGB") != pygame.image.tobytes(
            summary_badge, "RGB"
        )
    finally:
        _shutdown(app)


def test_daily_state_does_not_leak_into_continued_normal_save(tmp_path):
    app = _make_app(tmp_path)
    try:
        app._start_new_game()
        app._save_run()

        app._enter_title()
        app._activate_title_action("daily")
        assert app.is_daily is True

        app._enter_title()
        assert app._load_saved_run() is True
        assert app.is_daily is False
        assert app.daily_label is None
        assert app._run_date == date.today()

        app.player.score = 500
        entry = app._record_run_score("DEFEAT")
        assert entry is not None
        assert entry.is_daily is False
    finally:
        _shutdown(app)


def test_hud_daily_badge_fully_on_screen_and_clear_of_radar(tmp_path):
    app = _make_app(tmp_path)
    try:
        label = "DAILY CHALLENGE (2026-12-12)"
        width, height = 640, 360
        plain = pygame.Surface((width, height))
        badge = pygame.Surface((width, height))
        app.hud.draw(
            plain, app.current_level, app.player, app.loadout, app.ticks,
            difficulty_label=app.difficulty,
        )
        app.hud.draw(
            badge, app.current_level, app.player, app.loadout, app.ticks,
            difficulty_label=app.difficulty, daily_label=label,
        )

        changed = [
            (x, y)
            for y in range(height)
            for x in range(width)
            if plain.get_at((x, y)) != badge.get_at((x, y))
        ]
        assert changed
        assert all(0 <= x < width and 0 <= y < height for x, y in changed)
        radar = pygame.Rect(534, 282, 52, 40)
        assert not any(radar.collidepoint(x, y) for x, y in changed)
    finally:
        _shutdown(app)
