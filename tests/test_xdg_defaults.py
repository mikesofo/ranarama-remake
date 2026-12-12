from __future__ import annotations

import json
import os
import subprocess
import sys
from collections.abc import Mapping, Sequence
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]

ENV_KEYS = (
    "RANARAMA_DATA_HOME",
    "XDG_DATA_HOME",
    "RANARAMA_CACHE_HOME",
    "XDG_CACHE_HOME",
)


def _clean_env(overrides: Mapping[str, str]) -> dict[str, str]:
    env = {key: value for key, value in os.environ.items() if key not in ENV_KEYS}
    env["SDL_VIDEODRIVER"] = "dummy"
    env["SDL_AUDIODRIVER"] = "dummy"
    env.update(overrides)
    return env


def _probe(
    script: str,
    overrides: Mapping[str, str],
    args: Sequence[str] = (),
) -> str:
    result = subprocess.run(
        [sys.executable, "-c", script, *args],
        cwd=REPO_ROOT,
        env=_clean_env(overrides),
        capture_output=True,
        text=True,
        check=True,
    )
    return result.stdout.strip().splitlines()[-1]


_DEFAULTS_PROBE = """
import inspect
import json
from src.core import save_system, scoreboard, settings
from src.render import sound_fx

print(json.dumps({
    "save": str(save_system.DEFAULT_SAVE_PATH),
    "scores": str(scoreboard.DEFAULT_SCORES_PATH),
    "settings": str(settings.DEFAULT_SETTINGS_PATH),
    "audio": str(sound_fx.DEFAULT_CACHE_DIR),
    "preload_cache_default": str(
        inspect.signature(sound_fx.preload_track).parameters["cache_dir"].default
    ),
}))
"""


def test_ranarama_data_home_sets_default_paths(tmp_path: Path) -> None:
    data_home = tmp_path / "data"
    payload = json.loads(
        _probe(_DEFAULTS_PROBE, {"RANARAMA_DATA_HOME": str(data_home)})
    )
    app_dir = data_home / "ranarama-remake"

    assert Path(payload["save"]) == app_dir / "savegame_ranarama.json"
    assert Path(payload["scores"]) == app_dir / "high_scores.json"
    assert Path(payload["settings"]) == app_dir / "settings.json"


def test_xdg_data_home_sets_default_paths(tmp_path: Path) -> None:
    xdg = tmp_path / "xdg-data"
    payload = json.loads(_probe(_DEFAULTS_PROBE, {"XDG_DATA_HOME": str(xdg)}))
    app_dir = xdg / "ranarama-remake"

    assert Path(payload["save"]) == app_dir / "savegame_ranarama.json"
    assert Path(payload["scores"]) == app_dir / "high_scores.json"
    assert Path(payload["settings"]) == app_dir / "settings.json"


@pytest.mark.parametrize("env_key", ["RANARAMA_CACHE_HOME", "XDG_CACHE_HOME"])
def test_cache_home_sets_audio_cache_dir(tmp_path: Path, env_key: str) -> None:
    cache_home = tmp_path / "cache"
    payload = json.loads(_probe(_DEFAULTS_PROBE, {env_key: str(cache_home)}))
    expected = cache_home / "ranarama-remake" / "audio"

    assert Path(payload["audio"]) == expected
    assert Path(payload["preload_cache_default"]) == expected


_EXPLICIT_WRITE_PROBE = """
import json
import sys
from pathlib import Path

from src.core.data_loader import load_levels, load_spells
from src.core.dungeon_gen import generate_dungeon_level
from src.core.energy_system import EnergyLoadoutState
from src.core.save_system import save_game_to_file
from src.core.scoreboard import HighScoreEntry, record_high_score
from src.core.settings import GameSettings, save_settings
from src.systems.combat_sim import PlayerSimState

out = Path(sys.argv[1])
spells_db = load_spells()

save_settings(out / "settings.json", GameSettings(music_volume=0.3))
record_high_score(
    out / "scores.json",
    HighScoreEntry(
        score=100,
        difficulty="WARLOCK",
        outcome="DEFEAT",
        rooms=3,
        depth=1,
        clear_time=12.0,
        date="2026-12-12",
    ),
)

cfg = load_levels()[0]
levels = {
    cfg["level_index"]: generate_dungeon_level(
        level_index=cfg["level_index"],
        master_seed=7,
        grid_w=cfg["grid_w"],
        grid_h=cfg["grid_h"],
    )
}
player = PlayerSimState(room_coord=next(iter(levels[0].rooms)))
loadout = EnergyLoadoutState(spells_db=spells_db)
save_game_to_file(out / "slot.json", 7, 0, levels, player, loadout)

print(json.dumps(sorted(p.name for p in out.iterdir())))
"""


def test_explicit_paths_write_only_to_given_location(tmp_path: Path) -> None:
    fake_data = tmp_path / "fake-data"
    fake_cache = tmp_path / "fake-cache"
    out = tmp_path / "out"
    out.mkdir()

    payload = json.loads(
        _probe(
            _EXPLICIT_WRITE_PROBE,
            {
                "RANARAMA_DATA_HOME": str(fake_data),
                "RANARAMA_CACHE_HOME": str(fake_cache),
            },
            (str(out),),
        )
    )

    assert payload == ["scores.json", "settings.json", "slot.json"]
    assert not fake_data.exists()
    assert not fake_cache.exists()
