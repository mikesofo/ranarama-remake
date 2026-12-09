from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pygame

SAMPLE_RATE = 22050


def _envelope(num_samples: int, attack_s: float = 0.005, release_s: float = 0.04) -> np.ndarray:
    env = np.ones(num_samples, dtype=np.float32)
    attack_n = min(num_samples, max(1, int(attack_s * SAMPLE_RATE)))
    release_n = min(num_samples, max(1, int(release_s * SAMPLE_RATE)))
    env[:attack_n] = np.linspace(0.0, 1.0, attack_n, dtype=np.float32)
    env[-release_n:] = np.linspace(1.0, 0.0, release_n, dtype=np.float32)
    return env


def _to_sound(mono_wave: np.ndarray, volume: float = 0.35) -> pygame.mixer.Sound:
    clipped = np.clip(mono_wave * volume, -1.0, 1.0)
    pcm16 = (clipped * 32767.0).astype(np.int16)
    stereo = np.column_stack((pcm16, pcm16))
    return pygame.sndarray.make_sound(stereo)


def _synth_sweep(
    f_start: float,
    f_end: float,
    duration_s: float,
    waveform: str = "square",
    duty: float = 0.5,
) -> np.ndarray:
    n = max(1, int(duration_s * SAMPLE_RATE))
    freqs = np.linspace(f_start, f_end, n, dtype=np.float32)
    phase = np.cumsum(freqs / SAMPLE_RATE)

    if waveform == "square":
        wave = np.where((phase % 1.0) < duty, 1.0, -1.0).astype(np.float32)
    elif waveform == "saw":
        wave = (2.0 * (phase % 1.0) - 1.0).astype(np.float32)
    elif waveform == "triangle":
        wave = (2.0 * np.abs(2.0 * (phase % 1.0) - 1.0) - 1.0).astype(np.float32)
    else:
        wave = np.sin(2.0 * np.pi * phase).astype(np.float32)

    return wave * _envelope(n, attack_s=0.004, release_s=min(0.04, duration_s * 0.4))


def _synth_noise_burst(duration_s: float, seed: int = 42, lowpass_step: int = 4) -> np.ndarray:
    n = max(1, int(duration_s * SAMPLE_RATE))
    rng = np.random.default_rng(seed)
    noise = rng.uniform(-1.0, 1.0, size=n).astype(np.float32)
    if lowpass_step > 1:
        kernel = np.ones(lowpass_step, dtype=np.float32) / float(lowpass_step)
        noise = np.convolve(noise, kernel, mode="same").astype(np.float32)
    decay = np.linspace(1.0, 0.05, n, dtype=np.float32) ** 1.6
    return noise * decay * _envelope(n, attack_s=0.003, release_s=0.03)


def _synth_arpeggio(
    notes_hz: list[float],
    note_duration_s: float,
    waveform: str = "square",
) -> np.ndarray:
    chunks = [
        _synth_sweep(freq, freq * 1.005, note_duration_s, waveform=waveform)
        for freq in notes_hz
    ]
    return np.concatenate(chunks) if chunks else np.zeros(1, dtype=np.float32)


@dataclass(slots=True)
class SoundSynth:
    """Procedural retro SFX bank for Ranarama with headless-safe fallback."""

    muted: bool = False
    master_volume: float = 0.35
    _sounds: dict[str, pygame.mixer.Sound] = field(default_factory=dict)
    _enabled: bool = False

    def init_bank(self) -> None:
        if not pygame.get_init():
            pygame.init()
        if not pygame.mixer.get_init():
            try:
                pygame.mixer.init(frequency=SAMPLE_RATE, size=-16, channels=2, buffer=512)
            except pygame.error:
                self._enabled = False
                return

        self._enabled = True
        self._sounds = {
            "shoot_low": _to_sound(
                _synth_sweep(780.0, 220.0, 0.09, waveform="square", duty=0.25),
                self.master_volume,
            ),
            "shoot_high": _to_sound(
                _synth_sweep(1180.0, 180.0, 0.14, waveform="saw"),
                self.master_volume,
            ),
            "effect_cast": _to_sound(
                _synth_arpeggio([330.0, 440.0, 660.0, 880.0], 0.045, waveform="triangle"),
                self.master_volume,
            ),
            "hit_enemy": _to_sound(
                _synth_sweep(240.0, 95.0, 0.07, waveform="square"),
                self.master_volume,
            ),
            "player_hurt": _to_sound(
                _synth_sweep(190.0, 65.0, 0.18, waveform="saw"),
                self.master_volume * 1.1,
            ),
            "explosion": _to_sound(
                _synth_noise_burst(0.32, seed=1987, lowpass_step=6),
                self.master_volume * 1.15,
            ),
            "crystal_pickup": _to_sound(
                _synth_arpeggio([587.33, 880.0], 0.04, waveform="triangle"),
                self.master_volume,
            ),
            "rune_pickup": _to_sound(
                _synth_arpeggio([523.25, 659.25, 783.99, 1046.5], 0.045, waveform="square"),
                self.master_volume,
            ),
            "glyph_activate": _to_sound(
                _synth_arpeggio([261.63, 329.63, 392.0, 523.25, 659.25], 0.05, waveform="triangle"),
                self.master_volume,
            ),
            "ritual_swap": _to_sound(
                _synth_sweep(440.0, 620.0, 0.055, waveform="square"),
                self.master_volume * 0.85,
            ),
            "ritual_win": _to_sound(
                _synth_arpeggio([392.0, 493.88, 587.33, 783.99, 987.77], 0.07, waveform="square"),
                self.master_volume,
            ),
            "ritual_lose": _to_sound(
                _synth_arpeggio([311.13, 277.18, 233.08, 174.61], 0.09, waveform="saw"),
                self.master_volume,
            ),
            "low_energy_pulse": _to_sound(
                _synth_sweep(140.0, 110.0, 0.08, waveform="triangle"),
                self.master_volume * 0.8,
            ),
        }

    def play(self, name: str) -> None:
        if self.muted or not self._enabled:
            return
        snd = self._sounds.get(name)
        if snd is not None:
            snd.play()
