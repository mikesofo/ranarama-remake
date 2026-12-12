from __future__ import annotations

import array
import hashlib
import json
import wave

import pygame
import pytest

from src.core.settings import GameSettings, save_settings
from src.render.game_app import GameApp


def _build_tiny_assets(root, rate):
    from src.render import sound_fx

    root.mkdir(parents=True, exist_ok=True)
    samples = array.array("h", [1234] * 8)
    digest = hashlib.sha256(samples.tobytes()).hexdigest()
    entries = {}
    for suite in sound_fx.SUITES:
        for style in sound_fx.STYLES:
            for track in sound_fx.TRACKS:
                name = f"{suite}-{style}-{track}.wav"
                with wave.open(str(root / name), "wb") as handle:
                    handle.setnchannels(1)
                    handle.setsampwidth(2)
                    handle.setframerate(rate)
                    handle.writeframes(samples.tobytes())
                entries[f"{suite}/{style}/{track}"] = {
                    "file": name,
                    "nframes": len(samples),
                    "sha256": digest,
                }
    manifest = {
        "format": sound_fx.ASSET_FORMAT,
        "generator": "src.render.sound_fx",
        "source_sha256": sound_fx._source_digest().hex(),
        "sample_rate": rate,
        "channels": 1,
        "sample_width": 2,
        "entries": entries,
    }
    (root / sound_fx.MANIFEST_NAME).write_text(
        json.dumps(manifest), encoding="utf-8"
    )


def _make_app(tmp_path, *, difficulty=None, ritual_word=None, start_on_title=True):
    settings_path = tmp_path / "settings.json"
    if difficulty is not None or ritual_word is not None:
        settings = GameSettings()
        if difficulty is not None:
            settings.difficulty = difficulty
        if ritual_word is not None:
            settings.ritual_word = ritual_word
        save_settings(settings_path, settings)
    return GameApp(
        headless=True,
        start_on_title=start_on_title,
        save_path=tmp_path / "save.json",
        settings_path=settings_path,
        scores_path=tmp_path / "scores.json",
    )


def _key(app, key, unicode=""):
    app.handle_event(
        pygame.event.Event(pygame.KEYDOWN, key=key, unicode=unicode)
    )


def _click(app, rect):
    app.handle_event(
        pygame.event.Event(
            pygame.MOUSEBUTTONDOWN, button=1, pos=rect.center
        )
    )


def _title_rects(app):
    items = app._title_items()
    return items, app.menu.draw_title(
        app.screen, items, app.title_sel, app.seed_input
    )


def test_title_loads_injected_settings_and_legacy_keys_write_nothing(tmp_path):
    settings_path = tmp_path / "settings.json"
    settings = GameSettings()
    settings.music_volume = 0.3
    settings.sfx_volume = 0.4
    settings.music_style = "metal"
    settings.difficulty = "ARCHMAGE"
    settings.ritual_word = "PENTACLE"
    save_settings(settings_path, settings)
    before = json.loads(settings_path.read_text(encoding="utf-8"))

    app = _make_app(tmp_path)
    try:
        assert app.settings.music_volume == 0.3
        assert app.settings.sfx_volume == 0.4
        assert app.sound.style == "metal"
        assert app.difficulty == "ARCHMAGE"
        assert app.ritual_word == "PENTACLE"

        _key(app, pygame.K_t, "t")
        _key(app, pygame.K_s, "s")
        _key(app, pygame.K_m, "m")

        after = json.loads(settings_path.read_text(encoding="utf-8"))
        assert after == before, "legacy shortcuts must not persist settings in T6"
    finally:
        app.sound.stop_track()
        pygame.quit()


def test_title_keyboard_navigation_selects_new_game(tmp_path):
    app = _make_app(tmp_path)
    try:
        assert app.mode == "TITLE"
        assert app.title_sel == 0

        _key(app, pygame.K_DOWN)
        assert app.title_sel == 1
        _key(app, pygame.K_UP)
        assert app.title_sel == 0
        _key(app, pygame.K_UP)
        assert app.title_sel == len(app._title_items()) - 1

        app.title_sel = 0
        _key(app, pygame.K_RETURN, "\r")
        assert app.mode == "EXPLORE"
    finally:
        app.sound.stop_track()
        pygame.quit()


def test_title_mouse_click_new_game_and_options(tmp_path):
    app = _make_app(tmp_path)
    try:
        _items, rects = _title_rects(app)
        _click(app, rects["options"])
        assert app.mode == "OPTIONS"

        _key(app, pygame.K_ESCAPE)
        assert app.mode == "TITLE"

        _items, rects = _title_rects(app)
        _click(app, rects["new_game"])
        assert app.mode == "EXPLORE"
    finally:
        app.sound.stop_track()
        pygame.quit()


def test_continue_disabled_without_save(tmp_path):
    app = _make_app(tmp_path)
    try:
        assert app._has_valid_save() is False
        assert app._continue_available is False
        assert "DISABLED" in app._title_items()[1][0]

        app.title_sel = 1
        _key(app, pygame.K_RETURN, "\r")
        assert app.mode == "TITLE"
        assert app.status_banner

        _items, rects = _title_rects(app)
        _click(app, rects["continue"])
        assert app.mode == "TITLE"
    finally:
        app.sound.stop_track()
        pygame.quit()


def test_continue_starts_saved_run(tmp_path):
    source = _make_app(tmp_path, start_on_title=False)
    try:
        source._save_run()
        assert (tmp_path / "save.json").exists()
    finally:
        source.sound.stop_track()
        pygame.quit()

    app = _make_app(tmp_path)
    try:
        assert app._has_valid_save() is True
        assert "DISABLED" not in app._title_items()[1][0]
        app.title_sel = 1
        _key(app, pygame.K_RETURN, "\r")
        assert app.mode == "EXPLORE"
        assert app.status_banner == "SAVED QUEST RESTORED"
    finally:
        app.sound.stop_track()
        pygame.quit()


def _events_module(monkeypatch, events):
    import src.render.game_app as game_app_module

    monkeypatch.setattr(game_app_module, "step_room_simulation", lambda **kwargs: events)
    monkeypatch.setattr(pygame.key, "get_pressed", lambda: _NoKeys())


class _NoKeys:
    def __getitem__(self, _key):
        return False


def test_new_game_applies_difficulty_ritual_word_and_timer(tmp_path, monkeypatch):
    from src.core.dungeon_gen import Warlock
    from src.systems.combat_sim import SimEvents

    app = _make_app(
        tmp_path,
        difficulty="TADPOLE",
        ritual_word="GRIMOIRE",
        start_on_title=False,
    )
    try:
        assert app.loadout.health_multiplier == 3.0
        base = float(app.loadout.get_spell("power")["power_capacity"])
        assert app.loadout.max_energy == base * 3.0
        assert app.ritual_word == "GRIMOIRE"

        warlock = Warlock(
            warlock_id=1,
            name="Warlock Tier 1",
            tier=1,
            x=200.0,
            y=160.0,
            scramble_swaps=4,
            ritual_duration=16.0,
        )
        _events_module(monkeypatch, SimEvents(triggered_warlock=warlock))
        app.step(1.0 / 60.0)

        assert app.mode == "RITUAL"
        assert app.ritual is not None
        assert app.ritual.target_word == "GRIMOIRE"
        assert app.ritual.max_time == 16.0 * 2.0
    finally:
        app.sound.stop_track()
        pygame.quit()


def test_crystal_heal_scales_with_difficulty(tmp_path, monkeypatch):
    from src.systems.combat_sim import SimEvents

    app = _make_app(tmp_path, difficulty="TADPOLE", start_on_title=False)
    try:
        app.loadout.current_energy = 0.0
        _events_module(monkeypatch, SimEvents(energy_gained=10.0))
        app.step(1.0 / 60.0)
        assert app.loadout.current_energy == pytest.approx(30.0, abs=0.1)
    finally:
        app.sound.stop_track()
        pygame.quit()


def test_pause_freezes_simulation_and_resumes(tmp_path):
    app = _make_app(tmp_path, start_on_title=False)
    try:
        app.player.x = 111.0
        _key(app, pygame.K_ESCAPE)
        assert app.mode == "PAUSE"
        assert app._pause_return_mode == "EXPLORE"

        ticks = app.ticks
        x = app.player.x
        for _ in range(5):
            app.step(0.1)
        assert app.ticks == ticks
        assert app.player.x == x

        app.pause_sel = 0
        _key(app, pygame.K_RETURN, "\r")
        assert app.mode == "EXPLORE"
    finally:
        app.sound.stop_track()
        pygame.quit()


def test_step_advances_ui_tick_even_while_paused(tmp_path):
    app = _make_app(tmp_path, start_on_title=False)
    try:
        start = app.ui_tick
        app.step(0.1)
        assert app.ui_tick == start + 1

        _key(app, pygame.K_ESCAPE)
        assert app.mode == "PAUSE"
        ticks = app.ticks
        ui_tick = app.ui_tick
        for _ in range(3):
            app.step(0.1)
        assert app.ticks == ticks, "game ticks stay frozen while paused"
        assert app.ui_tick == ui_tick + 3, "menu animation advances while paused"
    finally:
        app.sound.stop_track()
        pygame.quit()


def test_pause_from_ritual_resumes_ritual(tmp_path):
    app = _make_app(tmp_path, start_on_title=False)
    try:
        app.mode = "RITUAL"
        app.ritual = None
        _key(app, pygame.K_ESCAPE)
        assert app.mode == "PAUSE"
        assert app.sound.current_track == "ritual"

        app.pause_sel = 0
        _key(app, pygame.K_RETURN, "\r")
        assert app.mode == "RITUAL"
    finally:
        app.sound.stop_track()
        pygame.quit()


def test_pause_save_run_and_title_screen(tmp_path):
    app = _make_app(tmp_path, start_on_title=False)
    try:
        _key(app, pygame.K_ESCAPE)
        assert app.mode == "PAUSE"

        app.pause_sel = 2
        _key(app, pygame.K_RETURN, "\r")
        assert (tmp_path / "save.json").exists()
        assert app.mode == "PAUSE"
        assert app.status_banner == "QUEST SAVED TO GRIMOIRE"

        app.pause_sel = 3
        _key(app, pygame.K_RETURN, "\r")
        assert app.mode == "TITLE"
        assert app.projectiles == []
        assert app.particles == []
    finally:
        app.sound.stop_track()
        pygame.quit()


def test_exit_from_pause_sets_running_false_and_run_returns(tmp_path):
    app = _make_app(tmp_path, start_on_title=False)
    try:
        _key(app, pygame.K_ESCAPE)
        app.pause_sel = 4
        _key(app, pygame.K_RETURN, "\r")
        assert app.running is False
        assert app.sound.current_track is None

        app.run()
        assert app.running is False
    finally:
        pygame.quit()


def test_request_exit_does_not_raise(tmp_path):
    app = _make_app(tmp_path, start_on_title=True)
    try:
        app.request_exit()
        assert app.running is False
        assert app.sound.current_track is None
    finally:
        pygame.quit()


def _open_options(app):
    app._open_options("TITLE")
    assert app.mode == "OPTIONS"


def _settings_payload(tmp_path):
    return json.loads((tmp_path / "settings.json").read_text(encoding="utf-8"))


def test_options_volume_steps_apply_live_preview_and_persist(tmp_path, monkeypatch):
    app = _make_app(tmp_path)
    try:
        _open_options(app)
        previews: list[str] = []
        monkeypatch.setattr(app.sound, "play_sfx", lambda name: previews.append(name))

        app.option_sel = 0
        _key(app, pygame.K_RIGHT)
        _key(app, pygame.K_RIGHT)
        assert app.settings.music_volume == pytest.approx(0.9)
        assert app.sound.music_volume == pytest.approx(0.9)
        assert _settings_payload(tmp_path)["music_volume"] == pytest.approx(0.9)

        app.option_sel = 1
        _key(app, pygame.K_RIGHT)
        assert app.settings.sfx_volume == pytest.approx(0.9)
        assert app.sound.sfx_volume == pytest.approx(0.9)
        assert previews == ["pickup_item"]
        assert _settings_payload(tmp_path)["sfx_volume"] == pytest.approx(0.9)

        for _ in range(12):
            _key(app, pygame.K_RIGHT)
        assert app.settings.sfx_volume == pytest.approx(1.0)
    finally:
        app.sound.stop_track()
        pygame.quit()


def test_options_toggles_style_mute_flash_persist(tmp_path):
    app = _make_app(tmp_path)
    try:
        _open_options(app)
        app.option_sel = 2
        _key(app, pygame.K_RETURN, "\r")
        assert app.settings.music_style == "metal"
        assert app.sound.style == "metal"

        app.option_sel = 3
        _key(app, pygame.K_RETURN, "\r")
        assert app.settings.muted is True
        assert app.sound.muted is True

        app.option_sel = 6
        _key(app, pygame.K_RETURN, "\r")
        assert app.settings.screen_flash is False
        assert app.screen_flash is False

        payload = _settings_payload(tmp_path)
        assert payload["music_style"] == "metal"
        assert payload["muted"] is True
        assert payload["screen_flash"] is False
    finally:
        app.sound.stop_track()
        pygame.quit()


def test_options_difficulty_cycles_five_tiers_and_shows_random_word(tmp_path):
    app = _make_app(tmp_path)
    try:
        _open_options(app)
        app.option_sel = 4
        seen = []
        for _ in range(5):
            _key(app, pygame.K_RIGHT)
            seen.append(app.difficulty)
        assert set(seen) == {
            "TADPOLE",
            "ACOLYTE",
            "WARLOCK",
            "ARCHMAGE",
            "GRAND SORCERER",
        }
        assert _settings_payload(tmp_path)["difficulty"] == app.difficulty

        app.settings.difficulty = "GRAND SORCERER"
        app.difficulty = "GRAND SORCERER"
        rows = {row.action: row for row in app._options_rows()}
        assert rows["ritual_word"].value_text == "RANDOM (PRESET POOL)"
    finally:
        app.sound.stop_track()
        pygame.quit()


def test_options_ritual_word_preset_cycle_and_typing_commit(tmp_path):
    app = _make_app(tmp_path, ritual_word="RANARAMA")
    try:
        _open_options(app)
        app.option_sel = 5
        _key(app, pygame.K_RIGHT)
        assert app.ritual_word == "GRIMOIRE"
        assert _settings_payload(tmp_path)["ritual_word"] == "GRIMOIRE"

        _key(app, pygame.K_RETURN, "\r")
        assert app.word_editor is not None
        for ch in "PENTACLE":
            _key(app, ord(ch), ch.lower())
        assert app.word_editor.value() == "PENTACLE"
        _key(app, pygame.K_RETURN, "\r")
        assert app.word_editor is None
        assert app.ritual_word == "PENTACLE"
        assert app.settings.ritual_word == "PENTACLE"
        assert _settings_payload(tmp_path)["ritual_word"] == "PENTACLE"
    finally:
        app.sound.stop_track()
        pygame.quit()


def test_options_ritual_word_rejects_short_commit_and_esc_cancels(tmp_path):
    app = _make_app(tmp_path, ritual_word="RANARAMA")
    try:
        _open_options(app)
        app.option_sel = 5
        _key(app, pygame.K_RETURN, "\r")
        _key(app, pygame.K_BACKSPACE)
        _key(app, pygame.K_RETURN, "\r")
        assert app.word_editor is not None
        assert app.status_banner
        assert app.ritual_word == "RANARAMA"

        _key(app, pygame.K_ESCAPE)
        assert app.word_editor is None
        assert app.ritual_word == "RANARAMA"
        assert app.mode == "OPTIONS"
        assert _settings_payload(tmp_path)["ritual_word"] == "RANARAMA"
    finally:
        app.sound.stop_track()
        pygame.quit()


def test_options_mouse_selects_and_adjusts_row(tmp_path):
    app = _make_app(tmp_path)
    try:
        _open_options(app)
        rects = app._draw_options()
        _click(app, rects["difficulty"])
        assert app.difficulty == "ARCHMAGE"
        assert app.option_sel == 4
    finally:
        app.sound.stop_track()
        pygame.quit()


def _defeat_all_warlocks(app):
    for level in app.levels.values():
        for room in level.rooms.values():
            if room.warlock is not None:
                room.warlock.defeated = True


def test_victory_records_exactly_one_multiplied_entry(tmp_path):
    import random

    from src.core.dungeon_gen import Warlock
    from src.core.scoreboard import load_high_scores
    from src.systems.ritual_combat import RitualSession

    app = _make_app(tmp_path, difficulty="ARCHMAGE", start_on_title=False)
    try:
        _defeat_all_warlocks(app)
        app.player.score = 1000
        app.run_time = 42.5
        app.current_level_idx = 2
        warlock = Warlock(
            warlock_id=1,
            name="Warlock Tier 1",
            tier=1,
            x=200.0,
            y=160.0,
            scramble_swaps=4,
            ritual_duration=16.0,
        )
        app.ritual = RitualSession.start(warlock, random.Random(7))
        app._resolve_ritual_win()

        assert app.mode == "VICTORY"
        scores = load_high_scores(tmp_path / "scores.json")
        assert len(scores) == 1
        entry = scores[0]
        assert entry.score == round(app.player.score * 1.5)
        assert entry.difficulty == "ARCHMAGE"
        assert entry.outcome == "VICTORY"
        assert entry.depth == 3
        assert entry.clear_time == pytest.approx(42.5)
        assert entry.rooms == sum(
            1
            for level in app.levels.values()
            for room in level.rooms.values()
            if room.explored
        )
        assert app.last_score_index == 0
        assert app.last_score_entry is not None
        assert app.last_score_entry.score == entry.score

        app._record_run_score("VICTORY")
        assert len(load_high_scores(tmp_path / "scores.json")) == 1
    finally:
        app.sound.stop_track()
        pygame.quit()


def test_game_over_records_exactly_one_defeat_entry(tmp_path, monkeypatch):
    from src.core.scoreboard import load_high_scores
    from src.systems.combat_sim import SimEvents

    app = _make_app(tmp_path, start_on_title=False)
    try:
        app.player.score = 500
        app.run_time = 12.0
        app.loadout.game_over = True
        _events_module(monkeypatch, SimEvents())
        app.step(0.02)
        assert app.mode == "GAME_OVER"

        scores = load_high_scores(tmp_path / "scores.json")
        assert len(scores) == 1
        assert scores[0].outcome == "DEFEAT"
        assert scores[0].score == 500
        assert app.last_score_index == 0

        app._record_run_score("DEFEAT")
        assert len(load_high_scores(tmp_path / "scores.json")) == 1
    finally:
        app.sound.stop_track()
        pygame.quit()


def test_scoreboard_reachable_from_title_and_summary(tmp_path):
    app = _make_app(tmp_path)
    try:
        app._activate_title_action("scoreboard")
        assert app.mode == "SCOREBOARD"
        _key(app, pygame.K_ESCAPE)
        assert app.mode == "TITLE"

        app.mode = "VICTORY"
        app._open_scoreboard("VICTORY")
        assert app.mode == "SCOREBOARD"
        _key(app, pygame.K_RETURN, "\r")
        assert app.mode == "VICTORY"

        app.mode = "GAME_OVER"
        app._open_scoreboard("GAME_OVER")
        rects = app.menu.draw_scoreboard(app.screen, [])
        _click(app, rects["back"])
        assert app.mode == "GAME_OVER"
    finally:
        app.sound.stop_track()
        pygame.quit()


def test_about_reachable_from_title_and_returns(tmp_path):
    app = _make_app(tmp_path)
    try:
        items = app._title_items()
        actions = [action for _label, action in items]
        about_index = actions.index("about")

        app.title_sel = about_index
        _key(app, pygame.K_RETURN, "\r")
        assert app.mode == "ABOUT"
        assert app.sound.current_track == "title"

        _key(app, pygame.K_ESCAPE)
        assert app.mode == "TITLE"

        app.title_sel = about_index
        _key(app, pygame.K_RETURN, "\r")
        assert app.mode == "ABOUT"
        _key(app, pygame.K_RETURN, "\r")
        assert app.mode == "TITLE"

        app.title_sel = about_index
        _key(app, pygame.K_RETURN, "\r")
        rects = app._draw_about()
        _click(app, rects["back"])
        assert app.mode == "TITLE"
    finally:
        app.sound.stop_track()
        pygame.quit()


def test_scoreboard_highlights_latest_entry(tmp_path, monkeypatch):
    from src.core.scoreboard import HighScoreEntry, save_high_scores

    app = _make_app(tmp_path)
    try:
        save_high_scores(
            tmp_path / "scores.json",
            [
                HighScoreEntry(9000, "GRAND SORCERER", "VICTORY", 8, 8, 100.0, "2026-12-01"),
                HighScoreEntry(5000, "WARLOCK", "DEFEAT", 4, 5, 50.0, "2026-12-02"),
            ],
        )
        app.last_score_index = 1
        captured: dict[str, object] = {}

        def fake_draw(surface, scores, highlight=None, **_kwargs):
            captured["scores"] = scores
            captured["highlight"] = highlight
            return {"back": pygame.Rect(0, 0, 10, 10)}

        monkeypatch.setattr(app.menu, "draw_scoreboard", fake_draw)
        app.mode = "SCOREBOARD"
        app.render()
        assert captured["highlight"] == 1
        assert len(captured["scores"]) == 2
    finally:
        app.sound.stop_track()
        pygame.quit()


def test_summary_shows_difficulty_multiplier_and_multiplied_score(tmp_path, monkeypatch):
    app = _make_app(tmp_path, difficulty="ARCHMAGE", start_on_title=False)
    try:
        app.player.score = 1000
        app.mode = "VICTORY"
        app.last_score_index = 0
        captured: dict[str, object] = {}

        def fake_summary(surface, **kwargs):
            captured.update(kwargs)
            return {
                "scoreboard": pygame.Rect(0, 0, 10, 10),
                "title_screen": pygame.Rect(20, 0, 10, 10),
                "exit": pygame.Rect(40, 0, 10, 10),
            }

        monkeypatch.setattr(app.menu, "draw_summary", fake_summary)
        app.render()
        assert captured["outcome"] == "VICTORY"
        assert captured["score"] == 1000
        assert captured["multiplier"] == pytest.approx(1.5)
        assert captured["difficulty_label"] == "Archmage"
        assert captured["score_index"] == 0
    finally:
        app.sound.stop_track()
        pygame.quit()


def test_summary_mouse_opens_scoreboard_and_returns(tmp_path):
    app = _make_app(tmp_path, start_on_title=False)
    try:
        app.mode = "VICTORY"
        rects = app._draw_summary()
        _click(app, rects["scoreboard"])
        assert app.mode == "SCOREBOARD"

        back = app.menu.draw_scoreboard(app.screen, [])
        _click(app, back["back"])
        assert app.mode == "VICTORY"

        rects = app._draw_summary()
        _click(app, rects["title_screen"])
        assert app.mode == "TITLE"
    finally:
        app.sound.stop_track()
        pygame.quit()


def test_sound_fx_suite_defaults_and_cycles() -> None:
    from src.render import sound_fx

    manager = sound_fx.SoundFX()
    try:
        assert manager.suite == "GOLDBERG"
        assert manager.cycle_suite() == "BACH_TOCCATA"
        assert manager.cycle_suite() == "MOUNTAIN_KING"
        assert manager.cycle_suite() == "GOLDBERG"
        assert manager.set_suite("MOUNTAIN_KING") is None
        assert manager.suite == "MOUNTAIN_KING"
        with pytest.raises(ValueError):
            manager.set_suite("NOT_A_SUITE")
        with pytest.raises(ValueError):
            sound_fx.SoundFX(suite="NOT_A_SUITE")
    finally:
        manager.stop_track()


def test_sound_fx_set_suite_restarts_active_loop(monkeypatch) -> None:
    from src.render import sound_fx

    manager = sound_fx.SoundFX()
    manager._playing = object()  # sentinel: a loop is active
    started: list[int] = []
    monkeypatch.setattr(manager, "_stop_loop", lambda: setattr(manager, "_playing", None))
    monkeypatch.setattr(manager, "_start_current", lambda: started.append(1))

    manager.set_suite("BACH_TOCCATA")
    assert manager.suite == "BACH_TOCCATA"
    assert started == [1], "switching suite while playing must restart the loop"


def test_sound_fx_deferred_track_sound_uses_live_suite(monkeypatch) -> None:
    from src.render import sound_fx

    manager = sound_fx.SoundFX(suite="BACH_TOCCATA", defer_missing_tracks=True)
    key = ("BACH_TOCCATA", manager.style, "title", manager._track_sample_rate)
    sentinel = object()
    sound_fx._TRACK_CACHE[key] = sentinel  # type: ignore[assignment]
    captured: dict[str, object] = {}
    monkeypatch.setattr(
        manager, "_to_sound", lambda data: captured.setdefault("data", data)
    )
    try:
        result = manager._track_sound("title")
        assert result is captured["data"]
        assert captured["data"] is sentinel
        assert manager._track_sounds[("BACH_TOCCATA", manager.style, "title")] is result
    finally:
        sound_fx._TRACK_CACHE.pop(key, None)


def test_game_app_loads_music_suite_from_settings(tmp_path) -> None:
    settings_path = tmp_path / "settings.json"
    save_settings(settings_path, GameSettings(music_suite="MOUNTAIN_KING"))
    app = GameApp(
        headless=True,
        start_on_title=True,
        save_path=tmp_path / "save.json",
        settings_path=settings_path,
        scores_path=tmp_path / "scores.json",
    )
    try:
        assert app.settings.music_suite == "MOUNTAIN_KING"
        assert app.sound.suite == "MOUNTAIN_KING"
    finally:
        app.sound.stop_track()
        pygame.quit()


def test_game_app_asset_dir_cycles_styles_without_building(tmp_path, monkeypatch):
    import src.render.game_app as game_app_module
    from src.render import sound_fx

    assets = tmp_path / "assets"
    _build_tiny_assets(assets, sound_fx.SAMPLE_RATE)
    monkeypatch.setattr(game_app_module, "preload_all_tracks", lambda **kwargs: [])

    calls = {"n": 0}

    def fake_build(*args, **kwargs):
        calls["n"] += 1
        return array.array("h", [0] * 8)

    monkeypatch.setattr(sound_fx, "_build_track", fake_build)

    app = GameApp(
        headless=True,
        start_on_title=True,
        preload_audio=True,
        audio_sample_rate=sound_fx.SAMPLE_RATE,
        audio_cache_dir=tmp_path / "cache",
        audio_asset_dir=assets,
        save_path=tmp_path / "save.json",
        settings_path=tmp_path / "settings.json",
        scores_path=tmp_path / "scores.json",
    )
    suite = app.sound.suite
    try:
        assert app.sound._asset_dir == assets
        app.sound.set_muted(False)
        assert app.sound.current_track == "title"

        start_style = app.sound.style
        _key(app, pygame.K_t, "t")
        assert app.sound.style != start_style
        _key(app, pygame.K_t, "t")
        assert app.sound.style == start_style
        assert app.sound.current_track == "title"
        assert (suite, "chiptune", "title") in app.sound._track_sounds
        assert (suite, "metal", "title") in app.sound._track_sounds
        assert calls["n"] == 0, "assets must load without synthesizing on this thread"
    finally:
        app.sound.stop_track()
        for style in ("chiptune", "metal"):
            sound_fx._TRACK_CACHE.pop(
                (suite, style, "title", sound_fx.SAMPLE_RATE), None
            )
        pygame.quit()


def test_game_app_custom_rate_without_assets_stays_deferred(tmp_path, monkeypatch):
    import src.render.game_app as game_app_module
    from src.render import sound_fx

    monkeypatch.setattr(game_app_module, "preload_all_tracks", lambda **kwargs: [])
    calls = {"n": 0}

    def fake_build(*args, **kwargs):
        calls["n"] += 1
        return array.array("h", [0] * 8)

    monkeypatch.setattr(sound_fx, "_build_track", fake_build)

    app = GameApp(
        headless=True,
        start_on_title=True,
        preload_audio=True,
        audio_sample_rate=4000,
        audio_cache_dir=tmp_path / "cache",
        save_path=tmp_path / "save.json",
        settings_path=tmp_path / "settings.json",
        scores_path=tmp_path / "scores.json",
    )
    try:
        assert app.sound._asset_dir is None
        app.sound.set_muted(False)
        assert app.sound._track_sound("title") is None
        assert calls["n"] == 0, "deferred track must not synthesize without an asset"
    finally:
        app.sound.stop_track()
        pygame.quit()

