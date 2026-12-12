from __future__ import annotations

import pygame

from src.render import game_app as game_app_module
from src.render.game_app import GameApp
from src.render.input_devices import (
    axis_movement,
    button_action,
    dpad_movement,
    joystick_count,
    key_for_button,
)


def _make_app(tmp_path, *, start_on_title=True):
    return GameApp(
        headless=True,
        start_on_title=start_on_title,
        save_path=tmp_path / "save.json",
        settings_path=tmp_path / "settings.json",
        scores_path=tmp_path / "scores.json",
    )


def _joy_button(app, button):
    app.handle_event(pygame.event.Event(pygame.JOYBUTTONDOWN, button=button))


def _joy_hat(app, value):
    app.handle_event(pygame.event.Event(pygame.JOYHATMOTION, value=value))


def _joy_axis(app, axis, value):
    app.handle_event(
        pygame.event.Event(pygame.JOYAXISMOTION, axis=axis, value=value)
    )


class _StubStick:
    def __init__(self, axes=(0.0, 0.0), hat=(0, 0), buttons=(False,)):
        self.axes = axes
        self.hat = hat
        self.buttons = buttons

    def get_axis(self, index):
        return self.axes[index]

    def get_numhats(self):
        return 1 if self.hat is not None else 0

    def get_hat(self, index):
        return self.hat

    def get_numbuttons(self):
        return len(self.buttons)

    def get_button(self, index):
        return self.buttons[index]


def test_axis_movement_applies_deadzone_and_clamps():
    assert axis_movement((0.1, -0.2)) == (0.0, 0.0)
    assert axis_movement((0.8, -0.9)) == (0.8, -0.9)
    assert axis_movement((2.0, -3.0)) == (1.0, -1.0)
    assert axis_movement(()) == (0.0, 0.0)


def test_dpad_movement_maps_hat_directions():
    assert dpad_movement((1, 0)) == (1.0, 0.0)
    assert dpad_movement((-1, 0)) == (-1.0, 0.0)
    # Pygame hats report (0, 1) for UP; movement space uses +y for DOWN.
    assert dpad_movement((0, 1)) == (0.0, -1.0)
    assert dpad_movement((0, -1)) == (0.0, 1.0)
    assert dpad_movement((0, 0)) == (0.0, 0.0)
    assert dpad_movement(None) == (0.0, 0.0)


def test_button_and_key_mappings():
    assert button_action(0) == "confirm"
    assert button_action(1) == "effect"
    assert button_action(7) == "pause"
    assert button_action(4) is None

    assert key_for_button(0) == pygame.K_RETURN
    assert key_for_button(1) == pygame.K_x
    assert key_for_button(7) == pygame.K_ESCAPE
    assert key_for_button(99) is None


def test_joystick_count_is_guarded_integer():
    assert isinstance(joystick_count(), int)
    assert joystick_count() >= 0


def test_headless_app_without_joysticks_runs_unchanged(tmp_path, monkeypatch):
    monkeypatch.setattr(game_app_module, "joystick_count", lambda: 0)
    app = _make_app(tmp_path, start_on_title=False)
    try:
        assert app._joysticks == []
        for _ in range(30):
            app.step(1.0 / 60.0)
        assert app.mode in ("EXPLORE", "RITUAL")
    finally:
        app.sound.stop_track()
        pygame.quit()


def test_joy_button_zero_confirms_title(tmp_path):
    app = _make_app(tmp_path, start_on_title=True)
    try:
        assert app.mode == "TITLE"
        _joy_button(app, 0)
        assert app.mode == "EXPLORE"
    finally:
        app.sound.stop_track()
        pygame.quit()


def test_joy_button_seven_toggles_pause_in_explore(tmp_path):
    app = _make_app(tmp_path, start_on_title=False)
    try:
        _joy_button(app, 7)
        assert app.mode == "PAUSE"
        _joy_button(app, 7)
        assert app.mode == "EXPLORE"
    finally:
        app.sound.stop_track()
        pygame.quit()


def test_joy_button_one_casts_effect(tmp_path, monkeypatch):
    calls = []
    monkeypatch.setattr(
        game_app_module,
        "cast_active_effect_spell",
        lambda *args, **kwargs: calls.append(args) or "EFFECT",
    )
    app = _make_app(tmp_path, start_on_title=False)
    try:
        _joy_button(app, 1)
        assert calls, "button 1 should cast the active effect spell"
    finally:
        app.sound.stop_track()
        pygame.quit()


def test_axis_and_dpad_move_mervyn_in_explore(tmp_path):
    app = _make_app(tmp_path, start_on_title=False)
    try:
        app._joysticks = [_StubStick(axes=(0.9, 0.0))]
        app.step(1.0 / 60.0)
        assert app.player_moving is True

        app._joysticks = [_StubStick(axes=(0.0, 0.0), hat=(0, 1))]
        app.step(1.0 / 60.0)
        assert app.player_moving is True
    finally:
        app.sound.stop_track()
        pygame.quit()


def test_axis_and_hat_navigate_title_menu(tmp_path):
    app = _make_app(tmp_path, start_on_title=True)
    try:
        items = app._title_items()
        assert app.title_sel == 0

        _joy_axis(app, 1, -1.0)
        assert app.title_sel == len(items) - 1

        _joy_axis(app, 1, -1.0)
        assert app.title_sel == len(items) - 1, "holding the stick must not spam"

        _joy_axis(app, 1, 0.0)
        _joy_axis(app, 1, 1.0)
        assert app.title_sel == 0

        _joy_hat(app, (0, 1))
        assert app.title_sel == len(items) - 1, "hat UP should wrap to last item"

        _joy_hat(app, (0, -1))
        assert app.title_sel == 0, "hat DOWN should advance/wrap to first item"
    finally:
        app.sound.stop_track()
        pygame.quit()


def test_dpad_moves_mervyn_up_and_down(tmp_path):
    app = _make_app(tmp_path, start_on_title=False)
    try:
        app._joysticks = [_StubStick(axes=(0.0, 0.0), hat=(0, 1))]
        start_y = app.player.y
        app.step(1.0 / 60.0)
        assert app.player.y < start_y, "hat UP must move Mervyn up (decreasing y)"

        app._joysticks = [_StubStick(axes=(0.0, 0.0), hat=(0, -1))]
        start_y = app.player.y
        app.step(1.0 / 60.0)
        assert app.player.y > start_y, "hat DOWN must move Mervyn down (increasing y)"
    finally:
        app.sound.stop_track()
        pygame.quit()


def test_axis_moves_mervyn_vertically(tmp_path):
    app = _make_app(tmp_path, start_on_title=False)
    try:
        app._joysticks = [_StubStick(axes=(0.0, -0.9))]
        start_y = app.player.y
        app.step(1.0 / 60.0)
        assert app.player.y < start_y, "stick up (-y) must move Mervyn up"

        app._joysticks = [_StubStick(axes=(0.0, 0.9))]
        start_y = app.player.y
        app.step(1.0 / 60.0)
        assert app.player.y > start_y, "stick down (+y) must move Mervyn down"
    finally:
        app.sound.stop_track()
        pygame.quit()


def test_joy_button_one_closes_options(tmp_path):
    app = _make_app(tmp_path, start_on_title=True)
    try:
        app._activate_title_action("options")
        assert app.mode == "OPTIONS"
        _joy_button(app, 1)
        assert app.mode == "TITLE", "button 1/B should act as back"
    finally:
        app.sound.stop_track()
        pygame.quit()


def test_joy_button_one_closes_pause(tmp_path):
    app = _make_app(tmp_path, start_on_title=False)
    try:
        app._open_pause()
        assert app.mode == "PAUSE"
        _joy_button(app, 1)
        assert app.mode == "EXPLORE", "button 1/B should back out of pause"
    finally:
        app.sound.stop_track()
        pygame.quit()
