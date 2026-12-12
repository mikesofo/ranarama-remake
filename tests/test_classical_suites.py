"""Deterministic, loopable classical suites (GOLDBERG / BACH_TOCCATA / MOUNTAIN_KING).

Fidelity renders run at ``HIGH_RATE`` with production synth caps; the wall budget is
met by compressing musical duration via ``SUITE_TEST_TEMPO`` (tempo, not fidelity).
"""

from __future__ import annotations

import array

import pytest

from tests.perf_tools import TRACK_TEST_RATE

TOCCATA = "BACH_TOCCATA"
MOUNTAIN_KING = "MOUNTAIN_KING"
GOLDBERG = "GOLDBERG"
SUITES = (GOLDBERG, TOCCATA, MOUNTAIN_KING)
TRACKS = ("title", "dungeon", "ritual")
STYLES = ("chiptune", "metal")
NEW_SUITES = (TOCCATA, MOUNTAIN_KING)
HIGH_RATE = 2000
SUITE_TEST_TEMPO = 9600
DIGEST_TEST_TEMPO = 1200


@pytest.fixture(autouse=True)
def _fast_tempos(monkeypatch):
    from src.render import sound_fx

    monkeypatch.setattr(
        sound_fx, "CHIPTUNE_TEMPOS", {t: SUITE_TEST_TEMPO for t in sound_fx.TRACKS}
    )
    monkeypatch.setattr(
        sound_fx, "METAL_TEMPOS", {t: SUITE_TEST_TEMPO for t in sound_fx.TRACKS}
    )


@pytest.fixture(autouse=True, scope="module")
def _isolate_tempo_cache():
    from src.render import sound_fx

    saved = dict(sound_fx._TRACK_CACHE)
    sound_fx._TRACK_CACHE.clear()
    try:
        yield
    finally:
        sound_fx._TRACK_CACHE.clear()
        sound_fx._TRACK_CACHE.update(saved)


def _cheap_metal_drums(
    beats: int,
    beat: float,
    sample_rate: int,
    *,
    fill: bool = False,
    groove: str = "double_kick",
    seed: int = 900,
) -> list[int]:
    """Test-only stand-in for the shared, suite-agnostic metal kit.

    Drum timbre is covered by tests/test_headless_smoke.py; this module targets suite
    arrangement fidelity. _metal_drums puts a hi-hat on every sixteenth, so its call
    count is fixed by ``beats`` and does not shrink with tempo (it costs ~1.63 s of a
    2.37 s render even at tempo 2400). It is seeded from the movement index only, i.e.
    identical for every suite/track, so dropping it cannot create suite distinctness.
    """
    return [0] * max(1, int(beats * beat * sample_rate))


@pytest.fixture()
def _stub_shared_metal_drums(monkeypatch):
    from src.render import sound_fx

    # NEVER patch METAL_SYNTH_RATE_CAP / CHIPTUNE_SYNTH_RATE_CAP. Only the shared kit.
    monkeypatch.setattr(sound_fx, "_metal_drums", _cheap_metal_drums)


def test_toccata_specs_registered_and_shaped() -> None:
    from src.render import sound_fx

    specs = sound_fx._BACH_TOCCATA_SPECS
    assert set(specs) == set(TRACKS)
    assert sound_fx._SUITE_SPECS[TOCCATA] is specs
    assert specs is not sound_fx._MOVEMENT_SPECS

    required = {"variation", "name", "bass", "lead", "counter"}
    for track in TRACKS:
        movements = specs[track]
        assert len(movements) == len(sound_fx.MOVEMENTS) == 8
        for movement, spec in zip(sound_fx.MOVEMENTS, movements):
            assert required <= set(spec)
            assert len(spec["bass"]) == sound_fx.MOVEMENT_BARS == 16
            assert len(spec["lead"]) >= 4
            assert len(spec["counter"]) >= 4
            assert isinstance(spec["variation"], str) and spec["variation"]
            arrangement = sound_fx.suite_arrangement(TOCCATA, track)
            record = arrangement[movement]
            assert len(record["roots"]) == sound_fx.MOVEMENT_BEATS
            assert len(record["leads"]) == sound_fx.MOVEMENT_BEATS * 2
            assert len(record["counter"]) == sound_fx.MOVEMENT_BEATS * 2
            assert len(record["bass"]) == sound_fx.MOVEMENT_BARS


def test_mountain_king_specs_registered_and_shaped() -> None:
    from src.render import sound_fx

    specs = sound_fx._MOUNTAIN_KING_SPECS
    assert set(specs) == set(TRACKS)
    assert sound_fx._SUITE_SPECS[MOUNTAIN_KING] is specs
    assert specs is not sound_fx._MOVEMENT_SPECS
    assert specs is not sound_fx._BACH_TOCCATA_SPECS

    required = {"variation", "name", "bass", "lead", "counter"}
    for track in TRACKS:
        movements = specs[track]
        assert len(movements) == len(sound_fx.MOVEMENTS) == 8
        for movement, spec in zip(sound_fx.MOVEMENTS, movements):
            assert required <= set(spec)
            assert len(spec["bass"]) == sound_fx.MOVEMENT_BARS == 16
            assert len(spec["lead"]) >= 4
            assert len(spec["counter"]) >= 4
            assert isinstance(spec["variation"], str) and spec["variation"]
            arrangement = sound_fx.suite_arrangement(MOUNTAIN_KING, track)
            record = arrangement[movement]
            assert len(record["roots"]) == sound_fx.MOVEMENT_BEATS
            assert len(record["leads"]) == sound_fx.MOVEMENT_BEATS * 2
            assert len(record["counter"]) == sound_fx.MOVEMENT_BEATS * 2
            assert len(record["bass"]) == sound_fx.MOVEMENT_BARS


def _assert_int16_nonempty_deterministic(style: str, suite: str, track: str) -> bytes:
    from src.render import sound_fx

    samples = sound_fx.synth_track(style, track, HIGH_RATE, suite=suite)
    again = sound_fx.synth_track(style, track, HIGH_RATE, suite=suite)
    assert isinstance(samples, array.array)
    assert samples.typecode == "h"
    assert len(samples) > HIGH_RATE
    assert samples.tobytes() == again.tobytes()
    assert max(abs(value) for value in samples) > 0
    assert -32768 <= min(samples) and max(samples) <= 32767
    return samples.tobytes()


def test_metal_fidelity_at_high_rate(_stub_shared_metal_drums) -> None:
    blobs = {
        (suite, track): _assert_int16_nonempty_deterministic("metal", suite, track)
        for suite in NEW_SUITES
        for track in TRACKS
    }
    assert len(set(blobs.values())) == len(NEW_SUITES) * len(TRACKS) == 6
    for track in TRACKS:
        assert blobs[(TOCCATA, track)] != blobs[(MOUNTAIN_KING, track)], track


def test_chiptune_fidelity_at_high_rate() -> None:
    from src.render import sound_fx

    blobs = {}
    for suite in NEW_SUITES:
        for track in TRACKS:
            blobs[(suite, track)] = _assert_int16_nonempty_deterministic(
                "chiptune", suite, track
            )
            samples = sound_fx.synth_track("chiptune", track, HIGH_RATE, suite=suite)
            assert abs(samples[0]) <= 600, (suite, track)
            assert abs(samples[-1]) <= 600, (suite, track)
    assert len(set(blobs.values())) == len(NEW_SUITES) * len(TRACKS) == 6
    for track in TRACKS:
        assert blobs[(TOCCATA, track)] != blobs[(MOUNTAIN_KING, track)], track


def test_all_suites_styles_tracks_have_unique_digests(monkeypatch) -> None:
    from src.render import sound_fx

    monkeypatch.setattr(
        sound_fx, "CHIPTUNE_TEMPOS", {t: DIGEST_TEST_TEMPO for t in sound_fx.TRACKS}
    )
    monkeypatch.setattr(
        sound_fx, "METAL_TEMPOS", {t: DIGEST_TEST_TEMPO for t in sound_fx.TRACKS}
    )

    digests: dict[bytes, tuple[str, str, str]] = {}
    for suite in SUITES:
        for style in STYLES:
            for track in TRACKS:
                samples = sound_fx.synth_track(
                    style, track, TRACK_TEST_RATE, suite=suite
                )
                blob = samples.tobytes()
                assert blob not in digests, (suite, style, track, digests[blob])
                digests[blob] = (suite, style, track)
    assert len(digests) == len(SUITES) * len(STYLES) * len(TRACKS) == 18


def test_suite_constants_are_the_three_named_suites() -> None:
    from src.render import sound_fx

    assert set(sound_fx.SUITES) == {GOLDBERG, TOCCATA, MOUNTAIN_KING}
    assert sound_fx.SUITES[0] == GOLDBERG
    assert sound_fx.DEFAULT_SUITE == GOLDBERG


def _restore_track_cache(sound_fx, saved: dict) -> None:
    sound_fx._TRACK_CACHE.clear()
    sound_fx._TRACK_CACHE.update(saved)


def test_preload_all_tracks_warms_3x2x3_with_live_priority(monkeypatch) -> None:
    from src.render import sound_fx

    saved = dict(sound_fx._TRACK_CACHE)
    sound_fx._TRACK_CACHE.clear()
    monkeypatch.setattr(
        sound_fx, "_build_track", lambda *args: array.array("h", [0, 0])
    )
    try:
        completed = sound_fx.preload_all_tracks(
            sample_rate=HIGH_RATE,
            cache_dir=None,
            priority=lambda: (MOUNTAIN_KING, "metal", "ritual"),
        )
        assert completed[0] == (MOUNTAIN_KING, "metal", "ritual", HIGH_RATE), (
            "the live 3-tuple priority must be warmed first"
        )
        assert len(completed) == len(SUITES) * len(STYLES) * len(TRACKS) == 18
        assert set(sound_fx._TRACK_CACHE) == {
            (suite, style, track, HIGH_RATE)
            for suite in sound_fx.SUITES
            for style in sound_fx.STYLES
            for track in sound_fx.TRACKS
        }
    finally:
        _restore_track_cache(sound_fx, saved)


def test_disk_cache_is_suite_keyed(monkeypatch, tmp_path) -> None:
    from src.render import sound_fx

    saved = dict(sound_fx._TRACK_CACHE)
    sound_fx._TRACK_CACHE.clear()
    builds: list[tuple[str, str, str, int]] = []
    real_build = sound_fx._build_track

    def counting_build(suite, style, track, sample_rate):
        builds.append((suite, style, track, sample_rate))
        return real_build(suite, style, track, sample_rate)

    monkeypatch.setattr(sound_fx, "_build_track", counting_build)
    try:
        goldberg = (GOLDBERG, "chiptune", "title", TRACK_TEST_RATE)
        sound_fx.preload_track(
            "chiptune", "title", TRACK_TEST_RATE, tmp_path, suite=GOLDBERG
        )
        assert builds == [goldberg]

        sound_fx._TRACK_CACHE.clear()
        sound_fx.preload_track(
            "chiptune", "title", TRACK_TEST_RATE, tmp_path, suite=GOLDBERG
        )
        assert builds == [goldberg], "the same-suite disk entry must hit"

        sound_fx.preload_track(
            "chiptune", "title", TRACK_TEST_RATE, tmp_path, suite=TOCCATA
        )
        assert builds[-1] == (TOCCATA, "chiptune", "title", TRACK_TEST_RATE), (
            "a different suite must miss the same style/track/rate entry"
        )
        assert len(builds) == 2
    finally:
        _restore_track_cache(sound_fx, saved)


def test_game_app_preload_thread_fills_eighteen_keys(monkeypatch, tmp_path) -> None:
    import threading

    import pygame

    from src.render import sound_fx
    from src.render.game_app import GameApp

    saved = dict(sound_fx._TRACK_CACHE)
    sound_fx._TRACK_CACHE.clear()
    monkeypatch.setattr(
        sound_fx, "_build_track", lambda *args: array.array("h", [0, 0])
    )
    app = None
    thread = None
    try:
        app = GameApp(
            headless=True,
            start_on_title=True,
            preload_audio=True,
            audio_sample_rate=TRACK_TEST_RATE,
            audio_cache_dir=tmp_path,
            save_path=tmp_path / "save.json",
            scores_path=tmp_path / "scores.json",
            settings_path=tmp_path / "settings.json",
        )
        thread = app._preload_thread
        assert isinstance(thread, threading.Thread)
        thread.join(timeout=60)
        assert not thread.is_alive(), "preloader did not finish within the timeout"
        expected = {
            (suite, style, track, TRACK_TEST_RATE)
            for suite in sound_fx.SUITES
            for style in sound_fx.STYLES
            for track in sound_fx.TRACKS
        }
        assert len(expected) == 18
        assert expected <= set(sound_fx._TRACK_CACHE), (
            "the app preloader must warm all eighteen suite/style/track keys"
        )
    finally:
        if thread is not None and thread.is_alive():
            thread.join(timeout=60)
        if app is not None:
            app.sound.stop_track()
        pygame.quit()
        _restore_track_cache(sound_fx, saved)
