"""Tests for the pre-baked audio asset loader (plan F-20261212 T1)."""

from __future__ import annotations

import array
import hashlib
import json
import time
import wave
from pathlib import Path

import pytest

from src.render import sound_fx

TINY_RATE = 4000
TINY_FRAMES = 16
SAMPLE_VALUE = 1234


@pytest.fixture(autouse=True)
def _clear_track_cache():
    saved = dict(sound_fx._TRACK_CACHE)
    sound_fx._TRACK_CACHE.clear()
    try:
        yield
    finally:
        sound_fx._TRACK_CACHE.clear()
        sound_fx._TRACK_CACHE.update(saved)


def _write_wav(path: Path, rate: int, nframes: int, value: int = SAMPLE_VALUE) -> str:
    samples = array.array("h", [value] * nframes)
    with wave.open(str(path), "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(rate)
        handle.writeframes(samples.tobytes())
    return hashlib.sha256(samples.tobytes()).hexdigest()


def _build_assets(
    root: Path, rate: int, *, nframes: int = TINY_FRAMES, value: int = SAMPLE_VALUE
) -> dict:
    root.mkdir(parents=True, exist_ok=True)
    entries: dict[str, dict[str, object]] = {}
    for suite in sound_fx.SUITES:
        for style in sound_fx.STYLES:
            for track in sound_fx.TRACKS:
                name = f"{suite}-{style}-{track}.ogg"
                digest = _write_wav(root / name, rate, nframes, value)
                entries[f"{suite}/{style}/{track}"] = {
                    "file": name,
                    "nframes": nframes,
                    "sha256": digest,
                }
    manifest = {
        "format": 1,
        "generator": "src.render.sound_fx",
        "source_sha256": sound_fx._source_digest().hex(),
        "sample_rate": rate,
        "channels": 1,
        "sample_width": 2,
        "entries": entries,
    }
    (root / sound_fx.MANIFEST_NAME).write_text(json.dumps(manifest), encoding="utf-8")
    return manifest


def _install_build_counter(monkeypatch) -> dict[str, int]:
    calls = {"n": 0}

    def fake(suite, style, track, rate):
        calls["n"] += 1
        return array.array("h", [7, 7, 7, 7])

    monkeypatch.setattr(sound_fx, "_build_track", fake)
    return calls


def test_valid_asset_loads_without_build(tmp_path, monkeypatch) -> None:
    assets = tmp_path / "assets"
    _build_assets(assets, TINY_RATE)
    calls = _install_build_counter(monkeypatch)

    samples = sound_fx.preload_track(
        "chiptune", "title", TINY_RATE, None, asset_dir=assets
    )

    assert list(samples) == [SAMPLE_VALUE] * TINY_FRAMES
    assert calls["n"] == 0
    assert ("GOLDBERG", "chiptune", "title", TINY_RATE) in sound_fx._TRACK_CACHE


@pytest.mark.parametrize(
    "breakage",
    ["stale_digest", "missing_file", "bad_nframes", "bad_format", "bad_json", "bad_wav"],
)
def test_invalid_asset_falls_back_without_raising(tmp_path, breakage) -> None:
    assets = tmp_path / "assets"
    manifest = _build_assets(assets, TINY_RATE)
    entry = manifest["entries"]["GOLDBERG/chiptune/title"]

    if breakage == "stale_digest":
        manifest["source_sha256"] = "0" * 64
    elif breakage == "missing_file":
        (assets / str(entry["file"])).unlink()
    elif breakage == "bad_nframes":
        entry["nframes"] = TINY_FRAMES + 5
    elif breakage == "bad_format":
        manifest["format"] = 2
    elif breakage == "bad_json":
        (assets / sound_fx.MANIFEST_NAME).write_text("{not json", encoding="utf-8")
    elif breakage == "bad_wav":
        (assets / str(entry["file"])).write_bytes(b"not a wav file at all")

    if breakage != "bad_json":
        (assets / sound_fx.MANIFEST_NAME).write_text(
            json.dumps(manifest), encoding="utf-8"
        )

    assert (
        sound_fx._load_track_asset(
            "GOLDBERG", "chiptune", "title", TINY_RATE, assets
        )
        is None
    )


def test_assets_enabled_bypass_rule(tmp_path) -> None:
    assets = tmp_path / "assets"

    assert sound_fx._assets_enabled(sound_fx.SAMPLE_RATE, sound_fx.DEFAULT_CACHE_DIR, None)
    assert not sound_fx._assets_enabled(TINY_RATE, sound_fx.DEFAULT_CACHE_DIR, None)
    assert not sound_fx._assets_enabled(
        sound_fx.SAMPLE_RATE, tmp_path / "cache", None
    )
    assert sound_fx._assets_enabled(TINY_RATE, tmp_path / "cache", assets)


def test_custom_cache_dir_bypasses_default_assets(tmp_path, monkeypatch) -> None:
    assets = tmp_path / "assets"
    _build_assets(assets, sound_fx.SAMPLE_RATE, nframes=8)
    monkeypatch.setattr(sound_fx, "ASSETS_AUDIO_DIR", assets)
    calls = _install_build_counter(monkeypatch)

    sound_fx.preload_track("chiptune", "title", sound_fx.SAMPLE_RATE, tmp_path / "cache")

    assert calls["n"] == 1
    assert ("GOLDBERG", "chiptune", "title", sound_fx.SAMPLE_RATE) in sound_fx._TRACK_CACHE


def test_preload_all_tracks_warms_18_from_assets(tmp_path, monkeypatch) -> None:
    assets = tmp_path / "assets"
    _build_assets(assets, TINY_RATE)
    calls = _install_build_counter(monkeypatch)

    completed = sound_fx.preload_all_tracks(TINY_RATE, None, asset_dir=assets)

    assert len(completed) == 18
    assert calls["n"] == 0
    assert len(sound_fx._TRACK_CACHE) == 18


def test_asset_load_is_fast(tmp_path) -> None:
    assets = tmp_path / "assets"
    _build_assets(assets, TINY_RATE)

    start = time.perf_counter()
    samples = sound_fx._load_track_asset(
        "GOLDBERG", "chiptune", "title", TINY_RATE, assets
    )
    elapsed = time.perf_counter() - start

    assert samples is not None
    assert elapsed < 0.05


def test_sound_fx_defers_to_assets_without_worker(tmp_path, monkeypatch) -> None:
    assets = tmp_path / "assets"
    _build_assets(assets, sound_fx.SAMPLE_RATE, nframes=64)
    calls = _install_build_counter(monkeypatch)

    manager = sound_fx.SoundFX(
        defer_missing_tracks=True,
        track_sample_rate=sound_fx.SAMPLE_RATE,
        asset_dir=assets,
    )
    manager.init()
    try:
        assert manager.enabled
        manager.play_track("title")
        assert manager.current_track == "title"
        assert manager._playing is not None
        assert manager._track_sounds[("GOLDBERG", "chiptune", "title")] is not None

        manager.cycle_style()
        manager.cycle_style()
        assert manager.current_track == "title"
        assert manager._track_sounds[("GOLDBERG", "metal", "title")] is not None
        assert calls["n"] == 0
    finally:
        manager.stop_track()


def test_sound_fx_low_rate_without_assets_stays_deferred(monkeypatch) -> None:
    calls = _install_build_counter(monkeypatch)
    manager = sound_fx.SoundFX(
        defer_missing_tracks=True,
        track_sample_rate=TINY_RATE,
        asset_dir=None,
    )

    assert manager._track_sound("title") is None
    assert calls["n"] == 0


def _install_build_stub(monkeypatch, values: list[int]) -> dict[str, int]:
    calls = {"n": 0}

    def fake(suite, style, track, rate):
        calls["n"] += 1
        return array.array("h", values)

    monkeypatch.setattr(sound_fx, "_build_track", fake)
    return calls


def _read_wav_samples(path: Path) -> list[int]:
    with wave.open(str(path), "rb") as handle:
        blob = handle.readframes(handle.getnframes())
    samples = array.array("h")
    samples.frombytes(blob)
    return list(samples)


def test_build_assets_writes_18_wavs_and_manifest(tmp_path, monkeypatch) -> None:
    values = [11, -22, 33, -44, 55, -66, 77, -88]
    calls = _install_build_stub(monkeypatch, values)

    manifest_path = sound_fx.build_assets(tmp_path / "assets", sample_rate=TINY_RATE)

    assert manifest_path == tmp_path / "assets" / sound_fx.MANIFEST_NAME
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    assert len(manifest["entries"]) == 18
    assert calls["n"] == 18

    for suite in sound_fx.SUITES:
        for style in sound_fx.STYLES:
            for track in sound_fx.TRACKS:
                entry = manifest["entries"][f"{suite}/{style}/{track}"]
                wav_path = manifest_path.parent / entry["file"]
                assert wav_path.is_file()
                assert _read_wav_samples(wav_path) == values
                reloaded = sound_fx._load_track_asset(
                    suite, style, track, TINY_RATE, manifest_path.parent
                )
                assert reloaded is not None
                assert list(reloaded) == values


def test_build_assets_manifest_digest_rate_and_nframes(tmp_path, monkeypatch) -> None:
    values = [101, -202, 303]
    _install_build_stub(monkeypatch, values)

    manifest_path = sound_fx.build_assets(tmp_path / "assets", sample_rate=TINY_RATE)
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))

    assert manifest["format"] == sound_fx.ASSET_FORMAT
    assert manifest["generator"] == "src.render.sound_fx"
    assert manifest["source_sha256"] == sound_fx._source_digest().hex()
    assert manifest["sample_rate"] == TINY_RATE
    assert manifest["channels"] == 1
    assert manifest["sample_width"] == 2

    for entry in manifest["entries"].values():
        with wave.open(str(manifest_path.parent / entry["file"]), "rb") as handle:
            assert handle.getnchannels() == 1
            assert handle.getsampwidth() == 2
            assert handle.getframerate() == TINY_RATE
            assert handle.getnframes() == entry["nframes"] == len(values)


def test_main_build_assets_returns_zero(tmp_path, monkeypatch) -> None:
    _install_build_stub(monkeypatch, [5, -5, 5, -5])

    exit_code = sound_fx.main(["--build-assets", "--output-dir", str(tmp_path / "out")])

    assert exit_code == 0
    assert (tmp_path / "out" / sound_fx.MANIFEST_NAME).is_file()


def test_main_without_build_assets_returns_usage_error(tmp_path) -> None:
    exit_code = sound_fx.main(["--output-dir", str(tmp_path)])

    assert exit_code != 0
    assert not (tmp_path / sound_fx.MANIFEST_NAME).exists()


def test_build_assets_rerun_overwrites_atomically(tmp_path, monkeypatch) -> None:
    assets = tmp_path / "assets"
    _install_build_stub(monkeypatch, [1, 2, 3])
    sound_fx.build_assets(assets, sample_rate=TINY_RATE)

    sound_fx._TRACK_CACHE.clear()
    _install_build_stub(monkeypatch, [9, 8, 7, 6, 5])
    manifest_path = sound_fx.build_assets(assets, sample_rate=TINY_RATE)

    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    assert len(manifest["entries"]) == 18
    assert not list(assets.glob("*.tmp"))
    reloaded = sound_fx._load_track_asset(
        sound_fx.SUITES[0], sound_fx.STYLES[0], "title", TINY_RATE, assets
    )
    assert reloaded is not None
    assert list(reloaded) == [9, 8, 7, 6, 5]


def test_shipped_asset_manifest_is_current(monkeypatch) -> None:
    manifest_path = sound_fx.ASSETS_AUDIO_DIR / sound_fx.MANIFEST_NAME
    if not manifest_path.is_file():
        pytest.skip("shipped assets/audio manifest is absent")

    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    assert manifest["format"] == sound_fx.ASSET_FORMAT
    assert manifest["sample_rate"] == sound_fx.SAMPLE_RATE
    assert manifest["channels"] == 1
    assert manifest["sample_width"] == 2
    assert len(manifest["entries"]) == 18

    source = Path(sound_fx.__file__).read_bytes()
    assert manifest["source_sha256"] == hashlib.sha256(source).hexdigest()

    ogg_paths = list(manifest_path.parent.glob("*.ogg"))
    assert len(ogg_paths) == 18

    total_bytes = 0
    for key, entry in manifest["entries"].items():
        ogg_path = manifest_path.parent / entry["file"]
        assert ogg_path.is_file(), key
        total_bytes += ogg_path.stat().st_size
        import pygame
        if not pygame.mixer.get_init():
            pygame.mixer.init(frequency=sound_fx.SAMPLE_RATE, size=-16, channels=1, buffer=512)
        snd = pygame.mixer.Sound(file=str(ogg_path))
        mixer_channels = pygame.mixer.get_init()[2]
        nframes = len(snd.get_raw()) // (2 * mixer_channels)
        assert nframes == entry["nframes"]

    assert total_bytes < 250 * 1024 * 1024

    def _no_disk_cache(*args, **kwargs):
        raise AssertionError("production preload must hit the shipped asset")

    monkeypatch.setattr(sound_fx, "_load_track_disk", _no_disk_cache)
    calls = _install_build_counter(monkeypatch)
    samples = sound_fx.preload_track("chiptune", "title")

    assert calls["n"] == 0
    title = manifest["entries"][f"{sound_fx.DEFAULT_SUITE}/chiptune/title"]
    assert len(samples) == title["nframes"]
