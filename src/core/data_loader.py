from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from src.core.paths import bundle_data_dir


def _resolve_data_dir() -> Path:
    return bundle_data_dir()


DATA_DIR = _resolve_data_dir()


def load_spells(path: Path | None = None) -> dict[str, dict[str, Any]]:
    target = path or (DATA_DIR / "spells.json")
    raw = json.loads(target.read_text(encoding="utf-8"))
    spells_by_id: dict[str, dict[str, Any]] = {}
    for entry in raw["spells"]:
        spells_by_id[entry["id"]] = entry
    return spells_by_id


def load_levels(path: Path | None = None) -> list[dict[str, Any]]:
    target = path or (DATA_DIR / "levels.json")
    raw = json.loads(target.read_text(encoding="utf-8"))
    return list(raw["levels"])


def load_enemies(path: Path | None = None) -> dict[str, Any]:
    target = path or (DATA_DIR / "enemies.json")
    return json.loads(target.read_text(encoding="utf-8"))
