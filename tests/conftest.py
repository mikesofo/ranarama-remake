from __future__ import annotations

import os
import time

import pytest

from tests.perf_tools import SUITE_SERIAL_BUDGET, TRACK_TEST_RATE

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")


_DEFAULT_RATE_INSTALLED = False
_FAST_QUIT_INSTALLED = False


def _install_fast_pygame_quit() -> None:
    """Skip pygame's expensive full teardown between headless tests.

    Every app calls ``pygame.quit()`` in teardown; re-initialising SDL costs
    far more than the assertions themselves.  The real quit runs once at
    session finish.
    """
    global _FAST_QUIT_INSTALLED
    if _FAST_QUIT_INSTALLED:
        return
    import pygame

    pygame._perf_original_quit = pygame.quit
    pygame.quit = lambda: None
    _FAST_QUIT_INSTALLED = True


def pytest_sessionfinish(session: pytest.Session, exitstatus: int) -> None:
    import pygame

    original = getattr(pygame, "_perf_original_quit", None)
    if original is not None:
        pygame.quit = original
        original()

    config = session.config
    if hasattr(config, "workerinput"):
        # Workers only see their partition of the suite; the controller owns the
        # wall-clock budget so a slow shard cannot fail the run on a partial time.
        return

    start = getattr(config, "_perf_session_start", None)
    if start is None:
        return
    elapsed = time.perf_counter() - start
    collected = getattr(session, "testscollected", 0)
    if collected >= 300 and elapsed > SUITE_SERIAL_BUDGET:
        print(
            f"\n[perf gate] full suite wall {elapsed:.2f}s exceeds "
            f"{SUITE_SERIAL_BUDGET:.1f}s budget"
        )
        session.exitstatus = 1


def pytest_sessionstart(session: pytest.Session) -> None:
    if hasattr(session.config, "workerinput"):
        return
    session.config._perf_session_start = time.perf_counter()


def _install_default_track_rate() -> None:
    """Make implicit full-track synthesis use the low test rate.

    Production still defaults to ``SAMPLE_RATE``; explicit rates in tests are
    passed through unchanged.
    """
    global _DEFAULT_RATE_INSTALLED
    if _DEFAULT_RATE_INSTALLED:
        return
    from src.render import sound_fx

    original = sound_fx.synth_track

    def low_rate_synth_track(
        style: str, track: str, sample_rate: int = TRACK_TEST_RATE, **kwargs
    ):
        return original(style, track, sample_rate, **kwargs)

    sound_fx.synth_track = low_rate_synth_track
    _DEFAULT_RATE_INSTALLED = True


def _prewarm_audio_cache() -> None:
    from src.render import sound_fx

    for style in sound_fx.STYLES:
        for track in sound_fx.TRACKS:
            sound_fx.synth_track(style, track, TRACK_TEST_RATE)


def pytest_configure(config: pytest.Config) -> None:
    from tests.perf_tools import memoize_dungeon_generation

    memoize_dungeon_generation()
    config._perf_prewarm_seconds = None


def pytest_collection_modifyitems(
    config: pytest.Config, items: list[pytest.Item]
) -> None:
    from tests.perf_tools import memoize_dungeon_generation

    memoize_dungeon_generation()
    _install_default_track_rate()
    _install_fast_pygame_quit()
    start = time.perf_counter()
    _prewarm_audio_cache()
    config._perf_prewarm_seconds = time.perf_counter() - start


@pytest.fixture(scope="session")
def audio_cache():
    from src.render import sound_fx

    _prewarm_audio_cache()
    return sound_fx


@pytest.fixture(scope="session")
def spells_db() -> dict:
    from src.core.data_loader import load_spells
    return load_spells()
