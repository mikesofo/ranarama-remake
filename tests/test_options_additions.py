from __future__ import annotations

import json

import pygame

from src.core.scoreboard import HighScoreEntry, load_high_scores, save_high_scores
from src.core.settings import (
    DEFAULT_DISPLAY_MODE,
    DEFAULT_TRACK_PREVIEW,
    GameSettings,
    load_settings,
    save_settings,
)
from src.render.game_app import GameApp


def _app(tmp_path):
    return GameApp(
        headless=True,
        start_on_title=True,
        save_path=tmp_path / "save.json",
        settings_path=tmp_path / "settings.json",
        scores_path=tmp_path / "scores.json",
    )


def _key(app, key, unicode=""):
    app.handle_event(
        pygame.event.Event(pygame.KEYDOWN, key=key, unicode=unicode)
    )


def _settings_payload(tmp_path):
    return json.loads((tmp_path / "settings.json").read_text(encoding="utf-8"))


def _entry(score: int = 9000) -> HighScoreEntry:
    return HighScoreEntry(score, "WARLOCK", "VICTORY", 3, 2, 90.0, "2026-12-12")


def test_settings_round_trip_track_preview_and_display_mode(tmp_path) -> None:
    path = tmp_path / "settings.json"
    settings = GameSettings(track_preview="RITUAL", display_mode="FULLSCREEN")
    save_settings(path, settings)

    payload = _settings_payload(tmp_path)
    assert payload["track_preview"] == "RITUAL"
    assert payload["display_mode"] == "FULLSCREEN"

    loaded = load_settings(path)
    assert loaded.track_preview == "RITUAL"
    assert loaded.display_mode == "FULLSCREEN"


def test_invalid_track_preview_and_display_mode_fall_back(tmp_path) -> None:
    path = tmp_path / "settings.json"
    path.write_text(
        json.dumps({"track_preview": "LOBBY", "display_mode": "4X"}),
        encoding="utf-8",
    )
    loaded = load_settings(path)
    assert loaded.track_preview == DEFAULT_TRACK_PREVIEW == "TITLE"
    assert loaded.display_mode == DEFAULT_DISPLAY_MODE == "1X"

    bad_types = tmp_path / "bad.json"
    bad_types.write_text(
        json.dumps({"track_preview": 5, "display_mode": ["2X"]}),
        encoding="utf-8",
    )
    loaded = load_settings(bad_types)
    assert loaded.track_preview == "TITLE"
    assert loaded.display_mode == "1X"


def test_settings_payload_includes_music_suite(tmp_path) -> None:
    path = tmp_path / "settings.json"
    save_settings(path, GameSettings(music_suite="MOUNTAIN_KING"))
    payload = _settings_payload(tmp_path)
    assert payload["music_suite"] == "MOUNTAIN_KING"
    assert load_settings(path).music_suite == "MOUNTAIN_KING"


def test_options_music_suite_cycles_sound_and_persists(tmp_path) -> None:
    app = _app(tmp_path)
    try:
        app._open_options("TITLE")
        rows = app._options_rows()
        assert rows[10].action == "music_suite"
        assert rows[11].action == "power_regen"
        assert rows[12].action == "back"
        assert app.sound.suite == "GOLDBERG"

        app.option_sel = 10
        _key(app, pygame.K_RIGHT)
        assert app.settings.music_suite == "BACH_TOCCATA"
        assert app.sound.suite == "BACH_TOCCATA"
        assert _settings_payload(tmp_path)["music_suite"] == "BACH_TOCCATA"

        _key(app, pygame.K_RIGHT)
        assert app.sound.suite == "MOUNTAIN_KING"
        assert _settings_payload(tmp_path)["music_suite"] == "MOUNTAIN_KING"

        _key(app, pygame.K_RIGHT)
        assert app.sound.suite == "GOLDBERG"
        assert _settings_payload(tmp_path)["music_suite"] == "GOLDBERG"

        _key(app, pygame.K_LEFT)
        assert app.sound.suite == "MOUNTAIN_KING"
    finally:
        app.sound.stop_track()
        pygame.quit()


def test_options_app_flow_preview_display_and_reset_confirmation(tmp_path) -> None:
    app = _app(tmp_path)
    try:
        original_size = app.screen.get_size()
        save_high_scores(app.scores_path, [_entry()])
        app._open_options("TITLE")

        app.option_sel = 7
        _key(app, pygame.K_RIGHT)
        assert app.settings.track_preview == "DUNGEON"
        assert app.sound.current_track == "dungeon"
        assert _settings_payload(tmp_path)["track_preview"] == "DUNGEON"
        _key(app, pygame.K_RIGHT)
        assert app.settings.track_preview == "RITUAL"
        assert app.sound.current_track == "ritual"
        _key(app, pygame.K_RIGHT)
        assert app.settings.track_preview == "TITLE"
        assert app.sound.current_track == "title"

        app.option_sel = 8
        _key(app, pygame.K_RIGHT)
        assert app.settings.display_mode == "2X"
        assert _settings_payload(tmp_path)["display_mode"] == "2X"
        _key(app, pygame.K_RIGHT)
        assert app.settings.display_mode == "FULLSCREEN"
        _key(app, pygame.K_RIGHT)
        assert app.settings.display_mode == "1X"
        assert app.screen.get_size() == original_size, (
            "headless display-mode changes must not resize the dummy window"
        )

        app.option_sel = 9
        _key(app, pygame.K_RETURN, "\r")
        assert app.reset_scores_confirm is True
        rows = {row.action: row for row in app._options_rows()}
        assert rows["reset_scores"].value_text == "CONFIRM? Y/N"
        app.render()
        _key(app, pygame.K_ESCAPE)
        assert app.reset_scores_confirm is False
        assert len(load_high_scores(app.scores_path)) == 1, "cancel must keep scores"
        _key(app, pygame.K_RETURN, "\r")
        _key(app, pygame.K_RETURN, "\r")
        assert load_high_scores(app.scores_path) == []
        assert app.status_banner == "HIGH SCORES CLEARED"

        _key(app, pygame.K_ESCAPE)
        assert app.mode == "TITLE"
        _key(app, pygame.K_F11)
        assert app.settings.display_mode == "2X"
        assert _settings_payload(tmp_path)["display_mode"] == "2X"

        save_high_scores(app.scores_path, [_entry()])
        app._open_scoreboard("TITLE")
        _key(app, pygame.K_r, "r")
        assert app.reset_scores_confirm is True
        app.render()
        _key(app, pygame.K_n, "n")
        assert app.reset_scores_confirm is False
        assert len(load_high_scores(app.scores_path)) == 1
        _key(app, pygame.K_r, "r")
        _key(app, pygame.K_y, "y")
        assert load_high_scores(app.scores_path) == []
        assert app.status_banner == "HIGH SCORES CLEARED"
    finally:
        app.sound.stop_track()
        pygame.quit()
