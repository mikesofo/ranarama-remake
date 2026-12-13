from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

from src.core import paths
from src.core.difficulty import (
    DEFAULT_MUSIC_SUITE,
    DEFAULT_RITUAL_WORD,
    DIFFICULTY_DEFAULT,
    MUSIC_STYLES,
    MUSIC_SUITES,
    is_valid_ritual_word,
    normalize_difficulty,
)

DEFAULT_SETTINGS_PATH = paths.default_settings_path()
DEFAULT_MUSIC_VOLUME = 0.7
DEFAULT_SFX_VOLUME = 0.8
DEFAULT_MUSIC_STYLE = MUSIC_STYLES[0]
TRACK_PREVIEWS: tuple[str, ...] = ("TITLE", "DUNGEON", "RITUAL")
DISPLAY_MODES: tuple[str, ...] = ("1X", "2X", "FULLSCREEN")
DEFAULT_TRACK_PREVIEW = TRACK_PREVIEWS[0]
DEFAULT_DISPLAY_MODE = DISPLAY_MODES[0]


def _coerce_choice(value: object, choices: tuple[str, ...], default: str) -> str:
    return value if isinstance(value, str) and value in choices else default


def _clamp_volume(value: object, default: float) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return default
    return max(0.0, min(1.0, round(float(value) * 10) / 10))


def _coerce_bool(value: object, default: bool) -> bool:
    return value if isinstance(value, bool) else default


@dataclass(slots=True)
class GameSettings:
    music_volume: float = DEFAULT_MUSIC_VOLUME
    sfx_volume: float = DEFAULT_SFX_VOLUME
    music_style: str = DEFAULT_MUSIC_STYLE
    music_suite: str = DEFAULT_MUSIC_SUITE
    muted: bool = False
    difficulty: str = DIFFICULTY_DEFAULT
    ritual_word: str = DEFAULT_RITUAL_WORD
    screen_flash: bool = True
    power_regen: bool = True
    track_preview: str = DEFAULT_TRACK_PREVIEW
    display_mode: str = DEFAULT_DISPLAY_MODE


def load_settings(path: Path) -> GameSettings:
    settings = GameSettings()
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return settings
    if not isinstance(payload, dict):
        return settings

    settings.music_volume = _clamp_volume(payload.get("music_volume"), DEFAULT_MUSIC_VOLUME)
    settings.sfx_volume = _clamp_volume(payload.get("sfx_volume"), DEFAULT_SFX_VOLUME)

    style = payload.get("music_style")
    settings.music_style = style if style in MUSIC_STYLES else DEFAULT_MUSIC_STYLE
    settings.music_suite = _coerce_choice(
        payload.get("music_suite"), MUSIC_SUITES, DEFAULT_MUSIC_SUITE
    )

    settings.muted = _coerce_bool(payload.get("muted"), False)
    settings.difficulty = normalize_difficulty(payload.get("difficulty"))

    word = payload.get("ritual_word")
    settings.ritual_word = word if is_valid_ritual_word(word) else DEFAULT_RITUAL_WORD

    settings.screen_flash = _coerce_bool(payload.get("screen_flash"), True)
    settings.power_regen = _coerce_bool(payload.get("power_regen"), True)
    settings.track_preview = _coerce_choice(
        payload.get("track_preview"), TRACK_PREVIEWS, DEFAULT_TRACK_PREVIEW
    )
    settings.display_mode = _coerce_choice(
        payload.get("display_mode"), DISPLAY_MODES, DEFAULT_DISPLAY_MODE
    )
    return settings


def save_settings(path: Path, settings: GameSettings) -> None:
    settings.music_volume = _clamp_volume(settings.music_volume, DEFAULT_MUSIC_VOLUME)
    settings.sfx_volume = _clamp_volume(settings.sfx_volume, DEFAULT_SFX_VOLUME)
    settings.music_style = (
        settings.music_style if settings.music_style in MUSIC_STYLES else DEFAULT_MUSIC_STYLE
    )
    settings.music_suite = _coerce_choice(
        settings.music_suite, MUSIC_SUITES, DEFAULT_MUSIC_SUITE
    )
    settings.difficulty = normalize_difficulty(settings.difficulty)
    settings.ritual_word = (
        settings.ritual_word
        if is_valid_ritual_word(settings.ritual_word)
        else DEFAULT_RITUAL_WORD
    )
    settings.muted = _coerce_bool(settings.muted, False)
    settings.screen_flash = _coerce_bool(settings.screen_flash, True)
    settings.power_regen = _coerce_bool(settings.power_regen, True)
    settings.track_preview = _coerce_choice(
        settings.track_preview, TRACK_PREVIEWS, DEFAULT_TRACK_PREVIEW
    )
    settings.display_mode = _coerce_choice(
        settings.display_mode, DISPLAY_MODES, DEFAULT_DISPLAY_MODE
    )

    payload = {
        "music_volume": settings.music_volume,
        "sfx_volume": settings.sfx_volume,
        "music_style": settings.music_style,
        "music_suite": settings.music_suite,
        "muted": settings.muted,
        "difficulty": settings.difficulty,
        "ritual_word": settings.ritual_word,
        "screen_flash": settings.screen_flash,
        "power_regen": settings.power_regen,
        "track_preview": settings.track_preview,
        "display_mode": settings.display_mode,
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
