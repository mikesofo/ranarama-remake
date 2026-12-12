"""Test-only performance helpers.

Keeping the production synthesis rates untouched, the tests use a deliberately
low track rate for full-track structural assertions and a mid rate for short
waveform checks.  Dungeon generation is memoized per key and every fetch returns
a deep copy because tests mutate the returned levels.
"""

from __future__ import annotations

import array
import copy
import time
from collections.abc import Callable
from typing import Any

TRACK_TEST_RATE = 90
DETAIL_RATE = 4000
CACHE_CLEAR_RATE = 90

# Serial (`-n0`) wall-clock ceiling. The configured parallel run stays well
# under the <15s gate; this guards against a serial regression with headroom
# above the current ~31.4s serial baseline.
SUITE_SERIAL_BUDGET = 35.0
AUDIO_TEST_BUDGET = 1.5
SINGLE_TEST_BUDGET = 3.0

_ORIGINAL_GENERATE: Callable[..., Any] | None = None
_DUNGEON_CACHE: dict[tuple[int, int, int, int], Any] = {}
_MEMOIZED = False


def cheap_resample_spy(monkeypatch) -> list[int]:
    """Stub ``sound_fx._linear_resample`` and record each requested length.

    The rate-cap tests only need to prove that the capped synth buffer is
    resampled to the caller's requested length.  Returning a zero buffer of the
    requested size skips the expensive per-sample interpolation while keeping
    the length contract observable.
    """
    from src.render import sound_fx

    lengths: list[int] = []

    def spy(samples, length):
        target = int(length)
        lengths.append(target)
        return array.array("h", [0]) * target

    monkeypatch.setattr(sound_fx, "_linear_resample", spy)
    return lengths


def memoize_dungeon_generation() -> None:
    """Patch the names imported by ``game_app`` and ``save_system``.

    Generation is expensive and deterministic for a given key, while callers
    mutate the result, so the cache stores one instance and hands out deep
    copies.  Calling this more than once is a no-op.
    """
    global _ORIGINAL_GENERATE, _MEMOIZED
    if _MEMOIZED:
        return

    from src.core import dungeon_gen, save_system
    from src.core.dungeon_gen import generate_dungeon_level

    _ORIGINAL_GENERATE = generate_dungeon_level

    def memoized_generate_dungeon_level(
        level_index: int,
        master_seed: int,
        grid_w: int = 6,
        grid_h: int = 6,
    ) -> Any:
        key = (int(level_index), int(master_seed), int(grid_w), int(grid_h))
        cached = _DUNGEON_CACHE.get(key)
        if cached is None:
            assert _ORIGINAL_GENERATE is not None
            cached = _ORIGINAL_GENERATE(
                level_index=level_index,
                master_seed=master_seed,
                grid_w=grid_w,
                grid_h=grid_h,
            )
            _DUNGEON_CACHE[key] = cached
        return copy.deepcopy(cached)

    from src.render import game_app

    game_app.generate_dungeon_level = memoized_generate_dungeon_level
    save_system.generate_dungeon_level = memoized_generate_dungeon_level
    dungeon_gen.generate_dungeon_level = memoized_generate_dungeon_level
    _MEMOIZED = True


def measure(label: str, fn: Callable[[], Any], repeat: int = 1) -> tuple[float, Any]:
    """Return the best wall-clock seconds for ``fn`` plus its last result."""
    best = float("inf")
    result: Any = None
    for _ in range(max(1, int(repeat))):
        start = time.perf_counter()
        result = fn()
        best = min(best, time.perf_counter() - start)
    return best, result
