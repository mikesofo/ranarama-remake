"""Read-only bundle paths and XDG-compliant writable directory helpers.

Pure standard-library module: resolving a path never creates directories and
never imports ``pygame``. Bundle (read-only) assets live under the package root
(or ``sys._MEIPASS`` when frozen); writable files live under XDG data/cache
directories, overridable via ``RANARAMA_*_HOME`` for tests and packaging.
"""

from __future__ import annotations

import os
import sys
from collections.abc import Mapping
from pathlib import Path

APP_DIR_NAME = "ranarama-remake"

_DATA_HOME_ENV = "RANARAMA_DATA_HOME"
_CACHE_HOME_ENV = "RANARAMA_CACHE_HOME"
_XDG_DATA_HOME_ENV = "XDG_DATA_HOME"
_XDG_CACHE_HOME_ENV = "XDG_CACHE_HOME"


def bundle_root() -> Path:
    """Return the read-only package root, honouring PyInstaller's ``_MEIPASS``."""
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass is not None:
        return Path(meipass)
    return Path(__file__).resolve().parents[2]


def bundle_data_dir() -> Path:
    return bundle_root() / "data"


def bundle_asset_dir(name: str) -> Path:
    return bundle_root() / "assets" / name


def _env(env: Mapping[str, str] | None) -> Mapping[str, str]:
    return os.environ if env is None else env


def _home_from_env(
    env: Mapping[str, str],
    override_key: str,
    xdg_key: str,
    default_parts: tuple[str, ...],
) -> Path:
    override = env.get(override_key)
    if override:
        return Path(override)
    xdg = env.get(xdg_key)
    if xdg:
        return Path(xdg)
    return Path.home().joinpath(*default_parts)


def data_home(env: Mapping[str, str] | None = None) -> Path:
    base = _home_from_env(_env(env), _DATA_HOME_ENV, _XDG_DATA_HOME_ENV, (".local", "share"))
    return base / APP_DIR_NAME


def cache_home(env: Mapping[str, str] | None = None) -> Path:
    base = _home_from_env(_env(env), _CACHE_HOME_ENV, _XDG_CACHE_HOME_ENV, (".cache",))
    return base / APP_DIR_NAME


def runtime_data_dir(override: Path | None = None) -> Path:
    if override is not None:
        return override
    return data_home()


def runtime_cache_dir(override: Path | None = None) -> Path:
    if override is not None:
        return override
    return cache_home()


def default_save_path() -> Path:
    return data_home() / "savegame_ranarama.json"


def default_settings_path() -> Path:
    return data_home() / "settings.json"


def default_scores_path() -> Path:
    return data_home() / "high_scores.json"


def default_audio_cache_dir() -> Path:
    return cache_home() / "audio"
