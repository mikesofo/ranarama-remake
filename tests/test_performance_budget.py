"""Repeatable performance audit and budget gates for the test suite.

These measurements back the T1 card: the existing suite must stay far below the
final budget after the low-rate audio harness and dungeon-generation memo.
"""

from __future__ import annotations

import time

from tests.perf_tools import TRACK_TEST_RATE, measure


def test_performance_budget(request, tmp_path) -> None:
    from src.core.data_loader import load_levels
    from src.render import game_app

    config = request.config
    session_start = getattr(config, "_perf_session_start", time.perf_counter())
    prewarm_seconds = getattr(config, "_perf_prewarm_seconds", None)

    # Cheap in-process marker: the module is already imported, so this measures
    # the cached-import lookup only (no subprocess startup cost).
    import_seconds, _ = measure(
        "cached import", lambda: __import__("src.render.game_app"), repeat=5
    )

    cfg = load_levels()[0]
    args = {
        "level_index": cfg["level_index"],
        "master_seed": 1987,
        "grid_w": cfg["grid_w"],
        "grid_h": cfg["grid_h"],
    }
    game_app.generate_dungeon_level(**args)
    dungeon_seconds, _ = measure(
        "dungeon memo",
        lambda: game_app.generate_dungeon_level(**args),
        repeat=5,
    )

    from src.render import sound_fx

    keys = [
        (sound_fx.DEFAULT_SUITE, style, track, TRACK_TEST_RATE)
        for style in sound_fx.STYLES
        for track in sound_fx.TRACKS
    ]
    saved = {key: sound_fx._TRACK_CACHE.pop(key, None) for key in keys}
    try:
        audio_total = 0.0
        for suite, style, track, rate in keys:
            start = time.perf_counter()
            sound_fx.synth_track(style, track, rate, suite=suite)
            audio_total += time.perf_counter() - start
        if prewarm_seconds is None:
            six_track_seconds = audio_total
        else:
            six_track_seconds = prewarm_seconds
    finally:
        for key, value in saved.items():
            if value is not None:
                sound_fx._TRACK_CACHE[key] = value
            else:
                sound_fx._TRACK_CACHE.pop(key, None)

    app_build_seconds, app = measure(
        "GameApp build",
        lambda: game_app.GameApp(
            master_seed=1987,
            headless=True,
            save_path=tmp_path / "save.json",
            scores_path=tmp_path / "scores.json",
            settings_path=tmp_path / "settings.json",
        ),
    )
    try:
        app.step(1.0 / 60.0)
        frame_seconds, _ = measure(
            "step+render",
            lambda: (app.step(1.0 / 60.0), app.render()),
            repeat=5,
        )
    finally:
        import pygame

        pygame.quit()

    suite_elapsed = time.perf_counter() - session_start

    print(
        "\n[perf audit]"
        f" import={import_seconds * 1000:.1f}ms"
        f" dungeon_memo={dungeon_seconds * 1000:.2f}ms"
        f" six_track_synth={six_track_seconds:.2f}s"
        f" audio_call_sum={audio_total:.2f}s"
        f" game_app_build={app_build_seconds * 1000:.1f}ms"
        f" step_render={frame_seconds * 1000:.2f}ms"
        f" suite_elapsed={suite_elapsed:.2f}s"
    )

    assert dungeon_seconds < 0.020, f"memoized level fetch took {dungeon_seconds:.3f}s"
    assert six_track_seconds < 3.0, (
        f"six-track synth took {six_track_seconds:.2f}s at {TRACK_TEST_RATE} Hz "
        "(budget 3.0s, headroom for parallel-load variance)"
    )
    assert audio_total < 6.0, (
        f"cold audio call sum took {audio_total:.2f}s at {TRACK_TEST_RATE} Hz"
    )
