"""Guarded gamepad helpers shared by the render layer.

Everything here is safe to import and call when pygame has no joystick
subsystem, no display or no attached devices: such environments simply
produce neutral input.
"""

from __future__ import annotations

from collections.abc import Sequence

import pygame

DEADZONE = 0.35


def _clamp(value: float) -> float:
    return max(-1.0, min(1.0, value))


def axis_movement(
    axes: Sequence[float], deadzone: float = DEADZONE
) -> tuple[float, float]:
    """Map the first two stick axes to a (x, y) movement vector.

    Values inside ``deadzone`` are treated as centred. Missing axes yield
    no movement.
    """
    if axes is None or len(axes) < 2:
        return (0.0, 0.0)
    x = _clamp(float(axes[0]))
    y = _clamp(float(axes[1]))
    if abs(x) < deadzone:
        x = 0.0
    if abs(y) < deadzone:
        y = 0.0
    return (x, y)


def dpad_movement(hat) -> tuple[float, float]:
    """Map a pygame hat value ``(x, y)`` to a movement vector.

    Pygame hats report ``(0, 1)`` for UP, but the game's movement space uses
    ``+y`` for DOWN, so the vertical component is negated.
    """
    if hat is None:
        return (0.0, 0.0)
    try:
        x, y = hat
    except (TypeError, ValueError):
        return (0.0, 0.0)
    return (_clamp(float(x)), _clamp(-float(y)))


def button_action(button: int) -> str | None:
    """Return the semantic action bound to a joystick button."""
    mapping = {0: "confirm", 1: "effect", 7: "pause"}
    return mapping.get(int(button))


def key_for_button(button: int) -> int | None:
    """Translate a joystick button into an equivalent ``pygame`` key."""
    mapping = {0: pygame.K_RETURN, 1: pygame.K_x, 7: pygame.K_ESCAPE}
    return mapping.get(int(button))


def joystick_count() -> int:
    """Number of attached joysticks, or ``0`` when unavailable."""
    try:
        if not pygame.joystick.get_init():
            pygame.joystick.init()
        return int(pygame.joystick.get_count())
    except (pygame.error, AttributeError, RuntimeError):
        return 0
