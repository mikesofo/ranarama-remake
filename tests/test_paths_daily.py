from __future__ import annotations

import sys
from datetime import UTC, datetime, timezone
from pathlib import Path

import pytest

from src.core import daily, paths
from src.core.data_loader import DATA_DIR, load_spells


def test_bundle_root_without_meipass() -> None:
    assert paths.bundle_root() == Path(paths.__file__).resolve().parents[2]
    assert paths.bundle_data_dir() == paths.bundle_root() / "data"
    assert paths.bundle_asset_dir("audio") == paths.bundle_root() / "assets" / "audio"


def test_bundle_root_honours_meipass(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setattr(sys, "_MEIPASS", str(tmp_path), raising=False)
    assert paths.bundle_root() == tmp_path
    assert paths.bundle_data_dir() == tmp_path / "data"
    assert paths.bundle_asset_dir("audio") == tmp_path / "assets" / "audio"


def test_ranarama_data_home_overrides_xdg_and_default() -> None:
    env = {
        "RANARAMA_DATA_HOME": "/custom/rana",
        "XDG_DATA_HOME": "/custom/xdg",
    }
    assert paths.data_home(env) == Path("/custom/rana") / paths.APP_DIR_NAME


def test_xdg_data_home_overrides_default() -> None:
    assert paths.data_home({"XDG_DATA_HOME": "/xdg/data"}) == Path("/xdg/data") / paths.APP_DIR_NAME


def test_data_home_default(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.delenv("RANARAMA_DATA_HOME", raising=False)
    monkeypatch.delenv("XDG_DATA_HOME", raising=False)
    assert paths.data_home({}) == tmp_path / ".local" / "share" / paths.APP_DIR_NAME


def test_ranarama_cache_home_overrides_xdg_and_default() -> None:
    env = {
        "RANARAMA_CACHE_HOME": "/custom/rana-cache",
        "XDG_CACHE_HOME": "/custom/xdg-cache",
    }
    assert paths.cache_home(env) == Path("/custom/rana-cache") / paths.APP_DIR_NAME


def test_xdg_cache_home_overrides_default() -> None:
    assert paths.cache_home({"XDG_CACHE_HOME": "/xdg/cache"}) == (
        Path("/xdg/cache") / paths.APP_DIR_NAME
    )


def test_cache_home_default(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.delenv("RANARAMA_CACHE_HOME", raising=False)
    monkeypatch.delenv("XDG_CACHE_HOME", raising=False)
    assert paths.cache_home({}) == tmp_path / ".cache" / paths.APP_DIR_NAME


def test_data_and_cache_env_are_independent(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("RANARAMA_DATA_HOME", "/only-data")
    monkeypatch.setenv("XDG_CACHE_HOME", "/only-cache")
    assert paths.data_home() == Path("/only-data") / paths.APP_DIR_NAME
    assert paths.cache_home() == Path("/only-cache") / paths.APP_DIR_NAME


def test_runtime_dirs_return_override_unchanged(tmp_path: Path) -> None:
    override = tmp_path / "explicit"
    assert paths.runtime_data_dir(override) == override
    assert paths.runtime_cache_dir(override) == override


def test_default_paths_under_overrides(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    data = tmp_path / "data-root"
    cache = tmp_path / "cache-root"
    monkeypatch.setenv("RANARAMA_DATA_HOME", str(data))
    monkeypatch.setenv("RANARAMA_CACHE_HOME", str(cache))

    home = data / paths.APP_DIR_NAME
    assert paths.default_save_path() == home / "savegame_ranarama.json"
    assert paths.default_settings_path() == home / "settings.json"
    assert paths.default_scores_path() == home / "high_scores.json"
    assert paths.default_audio_cache_dir() == cache / paths.APP_DIR_NAME / "audio"
    assert paths.default_save_path().is_absolute()


def test_resolving_paths_creates_no_directories(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    data = tmp_path / "data-root"
    cache = tmp_path / "cache-root"
    monkeypatch.setenv("RANARAMA_DATA_HOME", str(data))
    monkeypatch.setenv("RANARAMA_CACHE_HOME", str(cache))

    paths.default_save_path()
    paths.default_settings_path()
    paths.default_scores_path()
    paths.default_audio_cache_dir()
    paths.bundle_data_dir()

    assert not data.exists()
    assert not cache.exists()


def test_daily_seed_and_label_at_end_of_utc_day() -> None:
    now = datetime(2026, 12, 12, 23, 59, tzinfo=UTC)
    assert daily.daily_seed(now) == 20261212
    assert daily.daily_label(now) == "DAILY CHALLENGE (2026-12-12)"
    assert daily.daily_utc_date(now).isoformat() == "2026-12-12"


def test_daily_rolls_over_at_utc_midnight() -> None:
    before = datetime(2026, 12, 12, 23, 59, 59, tzinfo=UTC)
    after = datetime(2026, 12, 13, 0, 0, 0, tzinfo=UTC)
    assert daily.daily_seed(before) == 20261212
    assert daily.daily_seed(after) == 20261213
    assert daily.daily_label(after) == "DAILY CHALLENGE (2026-12-13)"


def test_daily_converts_other_timezones_to_utc() -> None:
    from datetime import timedelta

    plus_two = timezone(timedelta(hours=2))
    now = datetime(2026, 12, 13, 1, 0, tzinfo=plus_two)
    assert daily.daily_utc_date(now).isoformat() == "2026-12-12"
    assert daily.daily_seed(now) == 20261212


def test_daily_difficulty_constant() -> None:
    assert daily.DAILY_DIFFICULTY == "WARLOCK"


def test_load_spells_reads_real_bundle_data() -> None:
    spells = load_spells()
    assert spells
    assert (DATA_DIR / "spells.json").is_file()
