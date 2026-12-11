"""Deterministic, asset-free PCM synthesis for soundtracks and sound effects.

Synthesis uses only the Python standard library (``math``, ``array``, ``random``).
``pygame`` is touched only at the mixer boundary inside :class:`SoundFX`, so the
pure functions stay fast to test headless and never read audio files.
"""

from __future__ import annotations

import array
import math
import random

import pygame

SAMPLE_RATE = 22050
STYLES: tuple[str, ...] = ("chiptune", "metal")
TRACKS: tuple[str, ...] = ("title", "dungeon", "ritual")
METAL_BARS: int = 32
METAL_BEATS_PER_BAR: int = 4
METAL_SECTIONS: tuple[str, ...] = ("A", "A2", "B", "C")
METAL_SECTION_BARS: int = 8
METAL_TEMPOS: dict[str, int] = {"title": 138, "dungeon": 152, "ritual": 188}
METAL_SYNTH_RATE_CAP: int = 11025
_METAL_SECTION_BEATS: int = METAL_SECTION_BARS * METAL_BEATS_PER_BAR
# Aria ground bass (one note per bar): G F# E D B C D G.
GOLDBERG_ARIA_BASS: tuple[int, ...] = (43, 42, 40, 38, 35, 36, 38, 43)

CHIPTUNE_BARS: int = 32
CHIPTUNE_BEATS_PER_BAR: int = 4
CHIPTUNE_SECTION_BARS: int = 8
CHIPTUNE_SYNTH_RATE_CAP: int = 11025
CHIPTUNE_TEMPOS: dict[str, int] = {"title": 150, "dungeon": 120, "ritual": 160}
SONG_SECTIONS: tuple[str, ...] = ("A", "A2", "B", "C")
PERCUSSION_SUBDIVISION: int = 16
STYLE_VOICES: dict[str, tuple[str, ...]] = {
    "chiptune": ("lead", "counter", "bass", "rhythm", "percussion"),
    "metal": ("lead", "counter", "bass", "rhythm", "percussion"),
}
SFX_NAMES: frozenset[str] = frozenset(
    {
        "spell_cast",
        "hit_enemy",
        "enemy_defeat",
        "pickup_item",
        "glyph_activate",
        "ritual_swap",
        "ritual_lock",
        "ritual_win",
        "ritual_lose",
        "player_hurt",
    }
)

_TRACK_CACHE: dict[tuple[str, str, int], array.array] = {}
_SFX_CACHE: dict[tuple[str, int], array.array] = {}


def _hz(midi: float) -> float:
    return 440.0 * (2.0 ** ((midi - 69.0) / 12.0))


def _shape(waveform: str, phase: float, duty: float) -> float:
    p = phase % 1.0
    if waveform == "pulse":
        return 1.0 if p < duty else -1.0
    if waveform == "triangle":
        return 4.0 * abs(p - 0.5) - 1.0
    if waveform == "saw":
        return 2.0 * p - 1.0
    return math.sin(2.0 * math.pi * p)


def _tone(
    freqs: list[float],
    duration: float,
    sample_rate: int,
    waveform: str = "pulse",
    duty: float = 0.5,
    volume: float = 0.25,
    attack: float = 0.004,
    release: float = 0.05,
    vibrato_hz: float = 0.0,
    vibrato_depth: float = 0.0,
    decay: float = 0.0,
) -> list[int]:
    n = max(1, int(duration * sample_rate))
    a = max(1, int(attack * sample_rate))
    r = max(1, min(n // 2, int(release * sample_rate)))
    steps = [f / sample_rate for f in freqs]
    phases = [0.0 for _ in freqs]
    scale = volume / len(freqs) * 32767.0
    out = [0] * n
    for i in range(n):
        if i < a:
            env = i / a
        elif i >= n - r:
            env = max(0.0, (n - 1 - i) / r)
        else:
            env = 1.0
        if decay:
            env *= (1.0 - i / n) ** decay
        vib = 1.0
        if vibrato_depth:
            vib = 1.0 + vibrato_depth * math.sin(
                2.0 * math.pi * vibrato_hz * i / sample_rate
            )
        total = 0.0
        for k, step in enumerate(steps):
            phases[k] += step * vib
            total += _shape(waveform, phases[k], duty)
        out[i] = int(total * scale * env)
    return out


def _sweep(
    f_start: float,
    f_end: float,
    duration: float,
    sample_rate: int,
    waveform: str = "pulse",
    duty: float = 0.5,
    volume: float = 0.3,
    attack: float = 0.004,
    release: float = 0.03,
) -> list[int]:
    n = max(1, int(duration * sample_rate))
    a = max(1, int(attack * sample_rate))
    r = max(1, min(n // 2, int(release * sample_rate)))
    span = max(1, n - 1)
    phase = 0.0
    scale = volume * 32767.0
    out = [0] * n
    for i in range(n):
        f = f_start + (f_end - f_start) * (i / span)
        phase += f / sample_rate
        if i < a:
            env = i / a
        elif i >= n - r:
            env = max(0.0, (n - 1 - i) / r)
        else:
            env = 1.0
        out[i] = int(_shape(waveform, phase, duty) * scale * env)
    return out


def _noise_burst(
    duration: float,
    sample_rate: int,
    seed: int = 1,
    volume: float = 0.3,
    attack: float = 0.002,
    release: float = 0.03,
    decay: float = 1.5,
) -> list[int]:
    n = max(1, int(duration * sample_rate))
    a = max(1, int(attack * sample_rate))
    r = max(1, min(n // 2, int(release * sample_rate)))
    rng = random.Random(seed)
    scale = volume * 32767.0
    out = [0] * n
    for i in range(n):
        if i < a:
            env = i / a
        elif i >= n - r:
            env = max(0.0, (n - 1 - i) / r)
        else:
            env = 1.0
        falloff = (1.0 - i / n) ** decay
        out[i] = int((rng.random() * 2.0 - 1.0) * scale * env * falloff)
    return out


def _melody(midis: list[float], duration: float, sample_rate: int, **kwargs) -> list[int]:
    out: list[int] = []
    for midi in midis:
        freqs = [_hz(m) for m in midi] if isinstance(midi, (list, tuple)) else [_hz(midi)]
        out.extend(_tone(freqs, duration, sample_rate, **kwargs))
    return out


def _mix(*tracks: list[int]) -> list[int]:
    length = max((len(t) for t in tracks), default=0)
    out = [0] * length
    for track in tracks:
        for i, value in enumerate(track):
            out[i] += value
    return out


def _overlay(dst: list[int], start: int, src: list[int]) -> None:
    for i, value in enumerate(src):
        j = start + i
        if 0 <= j < len(dst):
            dst[j] += value


def _fit(samples: list[int], length: int) -> list[int]:
    if len(samples) >= length:
        return samples[:length]
    return samples + [0] * (length - len(samples))


def _saturate(samples: list[int], drive: float = 1.6) -> list[int]:
    out = [0] * len(samples)
    for i, value in enumerate(samples):
        out[i] = int(math.tanh(value / 32767.0 * drive) * 32767.0)
    return out


def _clamp(samples: list[int]) -> array.array:
    out = array.array("h")
    for value in samples:
        if value > 32767:
            value = 32767
        elif value < -32768:
            value = -32768
        out.append(value)
    return out


def _karplus_strong(
    freq: float,
    duration: float,
    sample_rate: int,
    *,
    pick: float = 0.18,
    damping: float = 0.995,
    seed: int = 1,
    volume: float = 0.3,
    muted: bool = False,
    vibrato_hz: float = 0.0,
    vibrato_depth: float = 0.0,
) -> list[int]:
    """Plucked string via a Karplus-Strong delay line.

    Noise is shaped by a pick-position comb and fed through a fractional
    averaged-feedback delay, so the loop length (and thus the pitch) tracks
    ``freq`` closely. ``muted`` uses a much faster decay and heavier feedback
    loss for a tight palm-mute; otherwise the line rings with a long sustain.
    The excitation comes from a seeded PRNG, so output is fully deterministic.
    """
    freq = max(1.0, float(freq))
    n = max(1, int(duration * sample_rate))
    period = max(2.0, sample_rate / freq)
    if period > n:
        period = max(2.0, n * 0.5)
    # The one-pole averaging filter adds half a sample of group delay.
    base = max(1.0, period - 0.5)
    line_len = math.ceil(base) + 2
    rng = random.Random(seed)
    buf = [rng.random() * 2.0 - 1.0 for _ in range(line_len)]
    comb = max(1, round(pick * base))
    for i in range(comb, line_len):
        buf[i] -= pick * buf[i - comb]
    peak = max((abs(value) for value in buf), default=1.0) or 1.0
    buf = [value / peak for value in buf]

    feedback = 0.90 if muted else max(0.0, min(0.9999, damping))
    decay = 18.0 if muted else 2.4
    attack = max(1, int(0.002 * sample_rate))
    scale = volume * 32767.0
    out = [0] * n
    write = 0
    for i in range(n):
        delay = base
        if vibrato_depth and vibrato_hz:
            delay = base * (
                1.0 + vibrato_depth * math.sin(2.0 * math.pi * vibrato_hz * i / sample_rate)
            )
            delay = max(1.0, min(delay, line_len - 2.0))
        read = (write - delay) % line_len
        index = int(read)
        frac = read - index
        s0 = buf[index]
        s1 = buf[(index + 1) % line_len]
        sample = s0 + (s1 - s0) * frac
        buf[write] = feedback * 0.5 * (s0 + s1)
        write = (write + 1) % line_len
        env = math.exp(-decay * i / n)
        if i < attack:
            env *= i / attack
        out[i] = int(sample * scale * env)
    return out


def _tube_overdrive(samples: list[int], *, drive: float = 2.2) -> list[int]:
    """Asymmetric ``tanh`` valve-style gain staging, bounded to int16.

    The negative half sees slightly less drive, adding even harmonics, while
    the saturating transfer curve shaves peaks to lower the crest factor.
    """
    drive = max(0.01, float(drive))
    pos_norm = math.tanh(drive) or 1.0
    neg_norm = math.tanh(drive * 0.85) or 1.0
    out = [0] * len(samples)
    for i, value in enumerate(samples):
        x = value / 32767.0
        if x >= 0.0:
            y = math.tanh(drive * x) / pos_norm
        else:
            y = math.tanh(drive * 0.85 * x) / neg_norm
        sample = int(y * 32767.0)
        if sample > 32767:
            sample = 32767
        elif sample < -32768:
            sample = -32768
        out[i] = sample
    return out


def _cabinet_lpf(
    samples: list[int],
    sample_rate: int,
    *,
    cutoff_hz: float = 3200.0,
    q: float = 0.7071,
) -> list[int]:
    """Two-pole (biquad) guitar-cabinet low-pass.

    The cutoff is clamped below ``0.45 * sample_rate`` so the RBJ coefficients
    stay stable at low sample rates.
    """
    rate = max(1, int(sample_rate))
    cutoff = max(20.0, min(float(cutoff_hz), 0.45 * rate))
    q = max(0.05, float(q))
    w0 = 2.0 * math.pi * cutoff / rate
    cos_w0 = math.cos(w0)
    sin_w0 = math.sin(w0)
    alpha = sin_w0 / (2.0 * q)
    a0 = 1.0 + alpha
    b0 = (1.0 - cos_w0) / 2.0 / a0
    b1 = (1.0 - cos_w0) / a0
    b2 = b0
    a1 = -2.0 * cos_w0 / a0
    a2 = (1.0 - alpha) / a0
    x1 = x2 = y1 = y2 = 0.0
    out = [0] * len(samples)
    for i, value in enumerate(samples):
        x0 = value / 32767.0
        y0 = b0 * x0 + b1 * x1 + b2 * x2 - a1 * y1 - a2 * y2
        x2, x1 = x1, x0
        y2, y1 = y1, y0
        sample = int(y0 * 32767.0)
        if sample > 32767:
            sample = 32767
        elif sample < -32768:
            sample = -32768
        out[i] = sample
    return out


def _electric_guitar(
    midis: list[float],
    duration: float,
    sample_rate: int,
    *,
    muted: bool = False,
    drive: float = 2.2,
    pickup: float = 0.18,
    cabinet_hz: float = 3200.0,
    vibrato_hz: float = 0.0,
    vibrato_depth: float = 0.0,
    seed: int = 1,
    volume: float = 0.3,
) -> list[int]:
    """Overdriven electric guitar: plucked strings -> valve gain -> cabinet."""
    n = max(1, int(duration * sample_rate))
    if not midis:
        return [0] * n
    per_voice = 1.0 / len(midis)
    strings = [
        _karplus_strong(
            _hz(midi),
            duration,
            sample_rate,
            pick=pickup,
            seed=seed + index,
            volume=per_voice,
            muted=muted,
            vibrato_hz=vibrato_hz,
            vibrato_depth=vibrato_depth,
        )
        for index, midi in enumerate(midis)
    ]
    driven = _tube_overdrive(_mix(*strings), drive=drive)
    filtered = _cabinet_lpf(driven, sample_rate, cutoff_hz=cabinet_hz)
    return [max(-32768, min(32767, int(value * volume))) for value in filtered]


def _electric_bass(
    midis: list[float],
    duration: float,
    sample_rate: int,
    *,
    drive: float = 1.4,
    sub: float = 0.35,
    cutoff_hz: float = 1100.0,
    seed: int = 1,
    volume: float = 0.3,
) -> list[int]:
    """Electric bass: low plucked string, one-octave sub sine and low-pass."""
    n = max(1, int(duration * sample_rate))
    if not midis:
        return [0] * n
    per_voice = 1.0 / len(midis)
    strings = [
        _karplus_strong(
            _hz(midi),
            duration,
            sample_rate,
            pick=0.12,
            damping=0.997,
            seed=seed + index,
            volume=per_voice,
        )
        for index, midi in enumerate(midis)
    ]
    pluck = _mix(*strings)
    sub_tone = _tone(
        [_hz(midi - 12.0) for midi in midis],
        duration,
        sample_rate,
        waveform="sine",
        volume=sub * per_voice,
        release=0.05,
    )
    driven = _tube_overdrive(_mix(pluck, sub_tone), drive=drive)
    filtered = _cabinet_lpf(driven, sample_rate, cutoff_hz=cutoff_hz)
    return [max(-32768, min(32767, int(value * volume))) for value in filtered]


def _metal_kick(sample_rate: int, *, seed: int = 1, volume: float = 0.5) -> list[int]:
    """Resonant kick: pitch-dropping body plus a short beater click."""
    n = max(1, int(0.14 * sample_rate))
    rng = random.Random(seed)
    click_len = max(1, int(0.004 * sample_rate))
    ramp = max(1, int(0.0005 * sample_rate))
    scale = volume * 32767.0
    out = [0] * n
    phase = 0.0
    for i in range(n):
        t = i / n
        freq = 150.0 * math.exp(-6.0 * t) + 48.0
        phase += freq / sample_rate
        body = math.sin(2.0 * math.pi * phase)
        click = (rng.random() * 2.0 - 1.0) if i < click_len else 0.0
        env = math.exp(-9.0 * t) * min(1.0, i / ramp)
        out[i] = int((body * 0.85 + click * 0.5) * env * scale)
    return out


def _metal_snare(sample_rate: int, *, seed: int = 1, volume: float = 0.4) -> list[int]:
    """Snare: noise crack over a short tuned body, plus a short room tail.

    The direct crack/body is unchanged over its 130 ms window. A deterministic
    room follows it: two decaying early-reflection noise taps (~17 ms and
    ~31 ms) and a diffuse seeded noise tail that decays slowly to the end of the
    220 ms buffer, so snare energy is still present well past 60 ms.
    """
    body_n = max(1, int(0.13 * sample_rate))
    n = max(body_n, int(0.22 * sample_rate))
    rng = random.Random(seed)
    ramp = max(1, int(0.0005 * sample_rate))
    scale = volume * 32767.0
    out = [0] * n
    for i in range(body_n):
        t = i / body_n
        env = math.exp(-16.0 * t) * min(1.0, i / ramp)
        noise = rng.random() * 2.0 - 1.0
        body = math.sin(2.0 * math.pi * 185.0 * i / sample_rate)
        out[i] = int((noise * 0.7 + body * 0.45) * env * scale)

    reflection_len = max(1, int(0.02 * sample_rate))
    for delay in (int(0.017 * sample_rate), int(0.031 * sample_rate)):
        for k in range(reflection_len):
            j = delay + k
            if j >= n:
                break
            env = math.exp(-60.0 * k / reflection_len) * 0.18
            out[j] += int((rng.random() * 2.0 - 1.0) * env * scale)

    tail_start = min(n, int(0.04 * sample_rate))
    tail_span = max(1, n - tail_start)
    for i in range(tail_start, n):
        tt = (i - tail_start) / tail_span
        env = math.exp(-3.5 * tt) * 0.22
        out[i] += int((rng.random() * 2.0 - 1.0) * env * scale)
    return out


def _metal_hat(sample_rate: int, *, seed: int = 1, volume: float = 0.2) -> list[int]:
    """Tight metallic hi-hat from high-passed noise plus inharmonic partials."""
    n = max(1, int(0.035 * sample_rate))
    rng = random.Random(seed)
    scale = volume * 32767.0
    partial = min(0.4 * sample_rate, 7200.0)
    ramp = max(1, int(0.0005 * sample_rate))
    out = [0] * n
    previous = 0.0
    for i in range(n):
        t = i / n
        env = math.exp(-45.0 * t) * min(1.0, i / ramp)
        raw = rng.random() * 2.0 - 1.0
        high = raw - previous
        previous = raw
        ring = math.sin(2.0 * math.pi * partial * i / sample_rate)
        out[i] = int((high * 0.55 + ring * 0.25) * env * scale)
    return out


def _metal_drums(
    beats: int,
    beat: float,
    sample_rate: int,
    *,
    fill: bool = False,
    seed: int = 900,
) -> list[int]:
    """Metal kit: sixteenth hi-hat grid, double-kick, backbeat snare and fill.

    Every sixteenth subdivision gets a hi-hat, so the shared ``_overlay`` grid
    matches the chiptune subdivision. Kick lands on eighths, the snare on the
    backbeat, and ``fill`` adds a sixteenth snare/tom run over the final bar.
    """
    total = max(1, int(beats * beat * sample_rate))
    out = [0] * total
    step_beats = 0.25
    steps = max(1, round(beats / step_beats))
    for s in range(steps):
        start = int(s * step_beats * beat * sample_rate)
        accent = 0.03 if s % 4 == 0 else 0.0
        _overlay(out, start, _metal_hat(sample_rate, seed=seed + s, volume=0.16 + accent))
        if s % 2 == 0:
            _overlay(out, start, _metal_kick(sample_rate, seed=seed + 1000 + s))
        if s % 8 == 4:
            _overlay(out, start, _metal_snare(sample_rate, seed=seed + 2000 + s))
        if fill and s >= steps - 16:
            _overlay(
                out,
                start,
                _metal_snare(sample_rate, seed=seed + 3000 + s, volume=0.30 + 0.02 * (s % 4)),
            )
    return out


def _gallop_bass(
    roots: list[float], beat: float, sample_rate: int, volume: float = 0.18
) -> list[int]:
    """Metal bass: octave jumps and stepwise walks on the electric bass voice."""
    out: list[int] = []
    for index, root in enumerate(roots):
        high = root + (12 if index % 2 else 0)
        walk = root + (2 if index % 4 < 2 else -2)
        out.extend(_electric_bass([high], beat * 0.5, sample_rate, volume=volume))
        out.extend(
            _electric_bass([walk], beat * 0.5, sample_rate, volume=volume * 0.85)
        )
    return out


def metal_section_offsets(sample_rate: int, tempo: int | None = None) -> list[int]:
    """Sample offsets where each of the four metal sections starts.

    ``tempo`` defaults to the title-track tempo so the bare contract call still
    returns usable boundaries; callers splitting a specific track pass its tempo.
    """
    rate = METAL_TEMPOS["title"] if tempo is None else int(tempo)
    beat = 60.0 / rate
    return [int(i * _METAL_SECTION_BEATS * beat * sample_rate) for i in range(4)]


def _power_chord(
    root: float,
    duration: float,
    sample_rate: int,
    drive: float = 1.8,
    *,
    palm_muted: bool = False,
) -> list[int]:
    """Root/fifth/octave power chord on the overdriven electric guitar voice."""
    return _electric_guitar(
        [root, root + 7, root + 12],
        duration,
        sample_rate,
        muted=palm_muted,
        drive=drive,
        pickup=0.18,
        cabinet_hz=3200.0,
        volume=0.35,
    )


def _crash(sample_rate: int, *, seed: int = 4242, volume: float = 0.30) -> list[int]:
    """Long-decay, deterministic cymbal hit (>= 0.3 s) used at section changes."""
    n = max(1, int(0.45 * sample_rate))
    a = max(1, int(0.005 * sample_rate))
    rng = random.Random(seed)
    scale = volume * 32767.0
    out = [0] * n
    for i in range(n):
        env = i / a if i < a else 1.0
        falloff = (1.0 - i / n) ** 1.4
        shimmer = 0.6 + 0.4 * abs(math.sin(2.0 * math.pi * 7.0 * i / sample_rate))
        out[i] = int((rng.random() * 2.0 - 1.0) * scale * env * falloff * shimmer)
    return out


def track_section_offsets(style: str, track: str, sample_rate: int) -> list[int]:
    """Sample offsets where each of a track's four A/A2/B/C sections starts."""
    if style == "chiptune":
        tempos, bars, beats_per_bar = CHIPTUNE_TEMPOS, CHIPTUNE_BARS, CHIPTUNE_BEATS_PER_BAR
    elif style == "metal":
        tempos, bars, beats_per_bar = METAL_TEMPOS, METAL_BARS, METAL_BEATS_PER_BAR
    else:
        raise ValueError(f"unknown style: {style!r}")
    if track not in TRACKS:
        raise ValueError(f"unknown track: {track!r}")
    beat = 60.0 / tempos[track]
    section_bars = bars // len(SONG_SECTIONS)
    section_beats = section_bars * beats_per_bar
    return [int(i * section_beats * beat * sample_rate) for i in range(len(SONG_SECTIONS))]


def _detuned_lead(
    midis: list[float],
    duration: float,
    sample_rate: int,
    *,
    waveform: str = "pulse",
    duty: float = 0.25,
    volume: float = 0.2,
    detune_cents: float = 7.0,
    vibrato_hz: float = 4.0,
    vibrato_depth: float = 0.008,
    release: float = 0.03,
) -> list[int]:
    """Two slightly detuned oscillators plus vibrato for a wide chip lead."""
    ratio = 2.0 ** (detune_cents / 1200.0)
    out: list[int] = []
    for midi in midis:
        base = _hz(midi)
        out.extend(
            _tone(
                [base, base * ratio],
                duration,
                sample_rate,
                waveform=waveform,
                duty=duty,
                volume=volume,
                release=release,
                vibrato_hz=vibrato_hz,
                vibrato_depth=vibrato_depth,
            )
        )
    return out


def _slide_lead(
    midis: list[float],
    duration: float,
    sample_rate: int,
    *,
    waveform: str = "pulse",
    duty: float = 0.25,
    volume: float = 0.2,
    release: float = 0.03,
) -> list[int]:
    """Chained portamento sweeps from each note to the next."""
    out: list[int] = []
    prev = _hz(midis[0]) if midis else 0.0
    for midi in midis:
        target = _hz(midi)
        out.extend(
            _sweep(
                prev,
                target,
                duration,
                sample_rate,
                waveform,
                duty,
                volume,
                release=release,
            )
        )
        prev = target
    return out


def _counter_melody(
    midis: list[float],
    duration: float,
    sample_rate: int,
    *,
    intervals: tuple[int, ...] = (3, 4),
    waveform: str = "pulse",
    duty: float = 0.5,
    volume: float = 0.1,
    release: float = 0.03,
) -> list[int]:
    """Harmonised line that alternates direction for contrary motion."""
    out: list[int] = []
    for index, midi in enumerate(midis):
        interval = intervals[index % len(intervals)]
        sign = 1 if index % 2 == 0 else -1
        out.extend(
            _tone(
                [_hz(midi + sign * interval)],
                duration,
                sample_rate,
                waveform=waveform,
                duty=duty,
                volume=volume,
                release=release,
            )
        )
    return out


def _walking_bass(
    roots: list[float],
    beat: float,
    sample_rate: int,
    *,
    waveform: str = "triangle",
    volume: float = 0.28,
    step: float = 2.0,
    release: float = 0.05,
) -> list[int]:
    """Octave jumps and stepwise walks, two eighths per root beat."""
    out: list[int] = []
    for index, root in enumerate(roots):
        high = root + (12 if index % 2 else 0)
        walk = root + (step if index % 4 < 2 else -step)
        out.extend(
            _tone(
                [_hz(high)],
                beat * 0.5,
                sample_rate,
                waveform=waveform,
                volume=volume,
                release=release,
            )
        )
        out.extend(
            _tone(
                [_hz(walk)],
                beat * 0.5,
                sample_rate,
                waveform=waveform,
                volume=volume * 0.85,
                release=release,
            )
        )
    return out


def _harpsichord(
    midis: list[float],
    duration: float,
    sample_rate: int,
    *,
    volume: float = 0.18,
    decay: float = 0.12,
    release: float = 0.02,
) -> list[int]:
    """Plucked dual-pulse harpsichord: two narrow pulses mixed per note."""
    out: list[int] = []
    for midi in midis:
        freq = _hz(midi)
        out.extend(
            _mix(
                _tone(
                    [freq],
                    duration,
                    sample_rate,
                    waveform="pulse",
                    duty=0.125,
                    volume=volume,
                    release=release,
                    decay=decay,
                ),
                _tone(
                    [freq],
                    duration,
                    sample_rate,
                    waveform="pulse",
                    duty=0.25,
                    volume=volume,
                    release=release,
                    decay=decay,
                ),
            )
        )
    return out


def _triangle_bass(
    bass_notes: list[float],
    beat: float,
    sample_rate: int,
    *,
    volume: float = 0.26,
    release: float = 0.08,
) -> list[int]:
    """Warm triangle bass: one full bar of triangle tone per ground-bass note."""
    duration = CHIPTUNE_BEATS_PER_BAR * beat
    out: list[int] = []
    for note in bass_notes:
        out.extend(
            _tone(
                [_hz(note)],
                duration,
                sample_rate,
                waveform="triangle",
                volume=volume,
                release=release,
            )
        )
    return out


def _chord_rhythm(
    roots: list[float],
    beat: float,
    sample_rate: int,
    *,
    beats_per_bar: int = CHIPTUNE_BEATS_PER_BAR,
    triad: tuple[int, ...] = (0, 3, 7),
    waveform: str = "pulse",
    duty: float = 0.5,
    volume: float = 0.1,
    hits: tuple[float, ...] = (0.0, 1.5, 2.5, 3.5),
    stab: float = 0.35,
    release: float = 0.03,
) -> list[int]:
    """Syncopated triad stabs, one root per bar."""
    bar_len = int(beats_per_bar * beat * sample_rate)
    out = [0] * (bar_len * len(roots))
    for bar, root in enumerate(roots):
        freqs = [_hz(root + interval) for interval in triad]
        base = bar * bar_len
        for hit in hits:
            _overlay(
                out,
                base + int(hit * beat * sample_rate),
                _tone(
                    freqs,
                    beat * stab,
                    sample_rate,
                    waveform=waveform,
                    duty=duty,
                    volume=volume,
                    release=release,
                ),
            )
    return out


def _arpeggio(
    roots: list[float],
    beat: float,
    sample_rate: int,
    *,
    beats_per_bar: int = CHIPTUNE_BEATS_PER_BAR,
    subdivision: int = PERCUSSION_SUBDIVISION,
    degrees: tuple[int, ...] = (0, 3, 7, 12, 15, 19, 24, 27),
    waveform: str = "pulse",
    duty: float = 0.25,
    volume: float = 0.13,
    release: float = 0.02,
) -> list[int]:
    """Sixteenth chord-tone run spanning two octaves, one bar per root."""
    step = beat * beats_per_bar / subdivision
    out: list[int] = []
    for root in roots:
        for index in range(subdivision):
            degree = degrees[index % len(degrees)]
            out.extend(
                _tone(
                    [_hz(root + degree)],
                    step,
                    sample_rate,
                    waveform=waveform,
                    duty=duty,
                    volume=volume,
                    release=release,
                )
            )
    return out


def _percussion(
    beats: int,
    beat: float,
    sample_rate: int,
    *,
    subdivision: int = PERCUSSION_SUBDIVISION,
    volume: float = 0.28,
    seed: int = 7000,
    fill: bool = False,
) -> list[int]:
    """Sixteenth hat/ride grid with kick, snare and an optional tom fill."""
    total = int(beats * beat * sample_rate)
    out = [0] * total
    step_beats = 4.0 / subdivision
    steps = round(beats / step_beats)
    steps_per_beat = max(1, subdivision // 4)
    for s in range(steps):
        start = int(s * step_beats * beat * sample_rate)
        _overlay(
            out,
            start,
            _noise_burst(
                0.02,
                sample_rate,
                seed=seed + s,
                volume=volume * 0.18,
                attack=0.0005,
                release=0.004,
                decay=2.0,
            ),
        )
        if s % steps_per_beat == 0:
            _overlay(
                out,
                start,
                _sweep(140.0, 45.0, 0.08, sample_rate, "sine", volume=volume * 0.5),
            )
        if s % (steps_per_beat * 2) == steps_per_beat:
            _overlay(
                out,
                start,
                _noise_burst(
                    0.10,
                    sample_rate,
                    seed=seed + 500 + s,
                    volume=volume * 0.45,
                    decay=1.4,
                ),
            )
        if fill and s >= steps - steps_per_beat:
            _overlay(
                out,
                start,
                _sweep(
                    220.0 + (s % 4) * 40.0,
                    90.0,
                    0.06,
                    sample_rate,
                    "sine",
                    volume=volume * 0.4,
                ),
            )
    return out


def _default_bar_gains(bars: int) -> list[float]:
    base = (0.55, 0.70, 0.85, 1.0)
    return [base[index % len(base)] for index in range(bars)]


def _apply_bar_dynamics(
    samples: list[int],
    bars: int,
    beat: float,
    sample_rate: int,
    *,
    gains: list[float] | None = None,
    beats_per_bar: int = CHIPTUNE_BEATS_PER_BAR,
) -> list[int]:
    """Shape each bar by a gain curve so per-bar RMS follows the arrangement."""
    curve = _default_bar_gains(bars) if gains is None else list(gains)
    bar_len = int(beats_per_bar * beat * sample_rate)
    out = list(samples)
    for bar in range(bars):
        gain = curve[bar % len(curve)]
        if gain == 1.0:
            continue
        start = bar * bar_len
        end = min(len(out), start + bar_len)
        for i in range(start, end):
            out[i] = int(out[i] * gain)
    return out


def _chiptune_section(
    section: str,
    data: dict[str, object],
    beat: float,
    sample_rate: int,
    *,
    track: str,
    seed: int,
) -> list[int]:
    """Render one eight-bar Goldberg section with the baroque chip palette.

    Every track carries the shared ``data["bass"]`` on the warm triangle bass and
    a light sixteenth percussion grid. The lead material is voiced on the plucked
    dual-pulse harpsichord: title paraphrases the Aria in eighths; dungeon drives
    the Variation 1/4 sixteenth counterpoint (``leads * 2``); ritual plays the
    Variation 5/29 toccata in sixteenths with an optional fifth twin.
    """
    leads = [float(midi) for midi in data["leads"]]  # type: ignore[union-attr]
    bass_notes = [float(note) for note in data["bass"]]  # type: ignore[union-attr]
    twin = bool(data["twin"])
    section_beats = CHIPTUNE_SECTION_BARS * CHIPTUNE_BEATS_PER_BAR
    parts: list[list[int]] = [_triangle_bass(bass_notes, beat, sample_rate)]
    if track == "title":
        parts.append(_harpsichord(leads, beat * 0.5, sample_rate))
        parts.append(
            _harpsichord([midi - 12.0 for midi in leads], beat * 0.5, sample_rate, volume=0.12)
        )
    elif track == "dungeon":
        sixteenth = [midi for midi in leads for _ in range(2)]
        parts.append(_harpsichord(sixteenth, beat * 0.25, sample_rate))
        parts.append(
            _harpsichord(
                [midi - 7.0 for midi in sixteenth], beat * 0.25, sample_rate, volume=0.12
            )
        )
    else:
        sixteenth = [midi for midi in leads for _ in range(2)]
        parts.append(_harpsichord(sixteenth, beat * 0.25, sample_rate))
        if twin:
            parts.append(
                _harpsichord(
                    [midi + 7.0 for midi in sixteenth], beat * 0.25, sample_rate, volume=0.12
                )
            )
    parts.append(
        _percussion(
            section_beats,
            beat,
            sample_rate,
            volume=0.18,
            fill=section == "B",
            seed=seed,
        )
    )
    return _mix(*parts)


def _chiptune_32bar(track: str, sample_rate: int) -> array.array:
    """Render the 32-bar Goldberg arrangement, capped synth then resampled.

    Sections synthesize at ``min(sample_rate, CHIPTUNE_SYNTH_RATE_CAP)`` to bound
    CPU, then the buffer is linearly resampled to the exact requested length.
    """
    tempo = CHIPTUNE_TEMPOS[track]
    beat = 60.0 / tempo
    target_total = int(CHIPTUNE_BARS * CHIPTUNE_BEATS_PER_BAR * beat * sample_rate)
    synth_rate = min(int(sample_rate), CHIPTUNE_SYNTH_RATE_CAP)
    synth_total = int(CHIPTUNE_BARS * CHIPTUNE_BEATS_PER_BAR * beat * synth_rate)
    offsets = track_section_offsets("chiptune", track, synth_rate)
    arrangement = goldberg_arrangement(track)
    buffer = [0] * synth_total
    for index, section in enumerate(SONG_SECTIONS):
        start = offsets[index]
        end = offsets[index + 1] if index + 1 < len(offsets) else synth_total
        audio = _chiptune_section(
            section,
            arrangement[section],
            beat,
            synth_rate,
            track=track,
            seed=100 + index,
        )
        _overlay(buffer, start, _fit(audio, end - start))
    buffer = _apply_bar_dynamics(buffer, CHIPTUNE_BARS, beat, synth_rate)
    fade = max(1, int(0.01 * synth_rate))
    for i in range(min(fade, len(buffer))):
        scale = i / fade
        buffer[i] = int(buffer[i] * scale)
        buffer[-1 - i] = int(buffer[-1 - i] * scale)
    return _clamp(_linear_resample(buffer, target_total))


def _chiptune_title(sample_rate: int) -> array.array:
    return _chiptune_32bar("title", sample_rate)


def _chiptune_dungeon(sample_rate: int) -> array.array:
    return _chiptune_32bar("dungeon", sample_rate)


def _chiptune_ritual(sample_rate: int) -> array.array:
    return _chiptune_32bar("ritual", sample_rate)


def _metal_section(
    section: str,
    roots: list[float],
    lead_midis: list[float],
    beat: float,
    sample_rate: int,
    drive: float,
    *,
    bass_notes: list[float] | None = None,
    twin_lead: bool = False,
    palm_mute: bool | None = None,
    clean_arpeggio: bool = False,
) -> list[int]:
    """Four-plus metal voices: guitar, lead, counter, bass, rhythm, drums.

    ``bass_notes`` optionally replaces the roots-derived gallop with one note per
    bar (the Aria ground bass). ``twin_lead`` adds a parallel lead a fifth up for
    the interlocking Variation 29 toccata texture. ``palm_mute`` overrides the
    legacy section-A palm-mute rule when set; ``clean_arpeggio`` mixes the clean
    ``_arpeggio`` voice in every section (section C already carries its own, so
    it is not doubled). Section C is the bridge climax: a slide lead and a
    sixteenth-note arpeggio over the section roots, with the shared percussive
    grid. The eight-bar B section carries the snare/tom fill that leads into it.
    """
    palm = section == "A" if palm_mute is None else palm_mute
    guitar: list[int] = []
    for root in roots:
        guitar.extend(_power_chord(root, beat, sample_rate, drive=drive, palm_muted=palm))

    bar_roots = roots[::METAL_BEATS_PER_BAR]

    if section == "C":
        lead = _slide_lead(lead_midis, beat * 0.5, sample_rate, volume=0.18)
    else:
        lead = _detuned_lead(
            lead_midis,
            beat * 0.5,
            sample_rate,
            volume=0.18,
            vibrato_hz=5.5 if section == "B" else 4.0,
            vibrato_depth=0.012 if section == "B" else 0.006,
        )
    counter = _counter_melody(
        lead_midis,
        beat * 0.5,
        sample_rate,
        intervals=(3, 4),
        waveform="pulse",
        volume=0.09,
    )
    if bass_notes:
        bass = []
        for index, note in enumerate(bass_notes):
            high = note + (12 if index % 2 else 0)
            half_bar = beat * METAL_BEATS_PER_BAR * 0.5
            bass.extend(_electric_bass([high], half_bar, sample_rate, volume=0.18))
            bass.extend(_electric_bass([note], half_bar, sample_rate, volume=0.15))
    else:
        bass = _gallop_bass(roots, beat, sample_rate, volume=0.18)
    rhythm = _chord_rhythm(
        bar_roots,
        beat,
        sample_rate,
        beats_per_bar=METAL_BEATS_PER_BAR,
        triad=(0, 7, 12),
        waveform="saw",
        duty=0.5,
        volume=0.09,
    )
    seed = 900 + METAL_SECTIONS.index(section) * 37
    drums = _metal_drums(
        len(roots), beat, sample_rate, fill=section == "B", seed=seed
    )

    parts = [guitar, lead, counter, bass, rhythm, drums]
    if twin_lead:
        parts.append(
            _detuned_lead(
                [midi + 7 for midi in lead_midis],
                beat * 0.5,
                sample_rate,
                volume=0.12,
                detune_cents=11.0,
                vibrato_hz=6.0,
                vibrato_depth=0.010,
            )
        )
    if clean_arpeggio and section != "C":
        parts.append(
            _arpeggio(bar_roots, beat, sample_rate, volume=0.13)
        )
    if section == "C":
        parts.append(
            _arpeggio(bar_roots, beat, sample_rate, volume=0.13)
        )
    return _mix(*parts)


def _linear_resample(samples: list[int], length: int) -> list[int]:
    """Linearly resample ``samples`` to exactly ``length`` integer samples."""
    target = max(0, int(length))
    n = len(samples)
    if target == 0:
        return []
    if n == 0:
        return [0] * target
    if n == target:
        return list(samples)
    if target == 1:
        return [samples[0]]
    step = (n - 1) / (target - 1)
    out = [0] * target
    last = n - 1
    for i in range(target):
        pos = i * step
        index = int(pos)
        if index >= last:
            out[i] = samples[last]
            continue
        frac = pos - index
        out[i] = int(samples[index] + (samples[index + 1] - samples[index]) * frac)
    return out


def _metal_32bar(
    track: str,
    arrangement: dict[str, dict[str, object]],
    drive: float,
    sample_rate: int,
) -> array.array:
    """Render a 32-bar Goldberg arrangement, capped-rate synth then resampled.

    Section synthesis and crash/dynamics run at ``min(sample_rate,
    METAL_SYNTH_RATE_CAP)`` to bound CPU, then the buffer is linearly resampled
    to the exact length the caller requested.
    """
    tempo = METAL_TEMPOS[track]
    beat = 60.0 / tempo
    target_total = int(METAL_BARS * METAL_BEATS_PER_BAR * beat * sample_rate)
    synth_rate = min(int(sample_rate), METAL_SYNTH_RATE_CAP)
    synth_total = int(METAL_BARS * METAL_BEATS_PER_BAR * beat * synth_rate)
    offsets = metal_section_offsets(synth_rate, tempo)
    crash = _crash(synth_rate)
    buffer = [0] * synth_total
    for index, section in enumerate(METAL_SECTIONS):
        data = arrangement[section]
        start = offsets[index]
        end = offsets[index + 1] if index + 1 < len(offsets) else synth_total
        bass_notes = data["bass"] if track == "title" else None
        audio = _metal_section(
            section,
            data["roots"],  # type: ignore[arg-type]
            data["leads"],  # type: ignore[arg-type]
            beat,
            synth_rate,
            drive,
            bass_notes=bass_notes,  # type: ignore[arg-type]
            twin_lead=bool(data["twin"]),
            palm_mute=(track == "dungeon"),
            clean_arpeggio=(track == "title"),
        )
        _overlay(buffer, start, _fit(audio, end - start))
    buffer = _apply_bar_dynamics(
        buffer, METAL_BARS, beat, synth_rate, beats_per_bar=METAL_BEATS_PER_BAR
    )
    for offset in offsets:
        _overlay(buffer, offset, crash)
    return _clamp(_linear_resample(buffer, target_total))


def _section_roots(bass: list[int]) -> list[int]:
    """Expand one root per bar to one root per beat (32 entries)."""
    return [note for note in bass for _ in range(METAL_BEATS_PER_BAR)]


def goldberg_arrangement(track: str) -> dict[str, dict[str, object]]:
    """Explicit J.S. Bach Goldberg Variations note data for the metal tracks.

    Each section carries ``roots`` (one per beat, 32), ``leads`` (one per eighth,
    64), ``bass`` (one per bar, 8) and a ``twin`` flag. The title paraphrases the
    Aria over the descending ground bass; the dungeon combines the syncopated
    sixteenth counterpoint of Variation 1 with Variation 4; the ritual drives
    Variation 5 scalar runs and the Variation 29 toccata with twin leads.
    """
    if track not in TRACKS:
        raise ValueError(f"unknown track: {track!r}")
    if track == "title":
        bass = list(GOLDBERG_ARIA_BASS)
        roots = _section_roots(bass)
        leads = {
            # Ornate Aria soprano: stepwise ornaments around the ground bass.
            "A": [74, 76, 78, 79, 81, 79, 78, 76] * 8,
            "A2": [79, 81, 83, 84, 86, 84, 83, 81] * 8,
            "B": [81, 83, 84, 86, 88, 86, 84, 83] * 8,
            "C": [74, 76, 78, 79, 81, 83, 81, 79] * 8,
        }
        return {
            section: {
                "roots": list(roots),
                # The Aria ground bass is the bass in every section.
                "bass": list(bass),
                "leads": list(leads[section]),
                "twin": False,
            }
            for section in METAL_SECTIONS
        }
    if track == "dungeon":
        bass = {
            "A": [38, 38, 36, 36, 34, 34, 38, 38],
            "A2": [38, 40, 41, 43, 38, 40, 41, 43],
            "B": [34, 34, 36, 38, 34, 34, 41, 38],
            "C": [36, 36, 34, 34, 31, 31, 34, 36],
        }
        # Variation 1 syncopated sixteenth counterpoint / Variation 4 material:
        # fast stepwise scalar runs with a wide pitch span.
        leads = {
            "A": [62, 64, 65, 67, 69, 71, 72, 74, 72, 71, 69, 67, 65, 64, 62, 60] * 4,
            "A2": [64, 65, 67, 69, 71, 72, 74, 76, 74, 72, 71, 69, 67, 65, 64, 62] * 4,
            "B": [67, 69, 71, 72, 74, 76, 77, 79, 77, 76, 74, 72, 71, 69, 67, 65] * 4,
            "C": [65, 67, 69, 71, 72, 74, 76, 77, 76, 74, 72, 71, 69, 67, 65, 64] * 4,
        }
        return {
            section: {
                "roots": _section_roots(list(bass[section])),
                "bass": list(bass[section]),
                "leads": list(leads[section]),
                "twin": False,
            }
            for section in METAL_SECTIONS
        }
    bass = {
        "A": [38, 40, 41, 43, 38, 40, 41, 43],
        "A2": [41, 43, 45, 47, 41, 43, 45, 43],
        "B": [43, 43, 45, 45, 41, 41, 38, 40],
        "C": [38, 38, 40, 40, 43, 43, 45, 47],
    }
    # Variation 5 blazing sixteenth scalar runs + Variation 29 toccata: twin
    # leads interlock a fifth apart over a driving bass.
    leads = {
        "A": [74, 76, 77, 79, 81, 83, 84, 86, 88, 89, 91, 93, 91, 89, 88, 86] * 4,
        "A2": [76, 77, 79, 81, 83, 84, 86, 88, 89, 91, 93, 94, 93, 91, 89, 88] * 4,
        "B": [79, 81, 83, 84, 86, 88, 89, 91, 93, 94, 96, 98, 96, 94, 93, 91] * 4,
        "C": [74, 76, 77, 79, 81, 83, 84, 86, 88, 89, 91, 93, 94, 93, 91, 89] * 4,
    }
    return {
        section: {
            "roots": _section_roots(list(bass[section])),
            "bass": list(bass[section]),
            "leads": list(leads[section]),
            "twin": True,
        }
        for section in METAL_SECTIONS
    }


def _metal_title(sample_rate: int) -> array.array:
    return _metal_32bar(
        "title", goldberg_arrangement("title"), drive=1.8, sample_rate=sample_rate
    )


def _metal_dungeon(sample_rate: int) -> array.array:
    return _metal_32bar(
        "dungeon", goldberg_arrangement("dungeon"), drive=1.6, sample_rate=sample_rate
    )


def _metal_ritual(sample_rate: int) -> array.array:
    return _metal_32bar(
        "ritual", goldberg_arrangement("ritual"), drive=1.9, sample_rate=sample_rate
    )


def _build_track(style: str, track: str, sample_rate: int) -> array.array:
    if style == "chiptune":
        if track == "title":
            return _chiptune_title(sample_rate)
        if track == "dungeon":
            return _chiptune_dungeon(sample_rate)
        return _chiptune_ritual(sample_rate)
    if track == "title":
        return _metal_title(sample_rate)
    if track == "dungeon":
        return _metal_dungeon(sample_rate)
    return _metal_ritual(sample_rate)


def _build_sfx(name: str, sample_rate: int) -> array.array:
    if name == "spell_cast":
        samples = _melody(
            [62, 67, 71, 74],
            0.05,
            sample_rate,
            waveform="pulse",
            duty=0.25,
            volume=0.30,
            release=0.02,
        )
    elif name == "hit_enemy":
        samples = _sweep(260.0, 90.0, 0.12, sample_rate, "pulse", duty=0.5, volume=0.35)
    elif name == "enemy_defeat":
        tone = _sweep(220.0, 50.0, 0.22, sample_rate, "saw", volume=0.30)
        noise = _noise_burst(0.22, sample_rate, seed=77, volume=0.28, decay=1.3)
        samples = _mix(tone, noise)
    elif name == "pickup_item":
        samples = _melody(
            [74, 81], 0.07, sample_rate, waveform="triangle", volume=0.30, release=0.03
        )
    elif name == "glyph_activate":
        samples = _melody(
            [55, 62, 67, 74, 79],
            0.06,
            sample_rate,
            waveform="triangle",
            volume=0.28,
            release=0.03,
        )
    elif name == "ritual_swap":
        samples = _sweep(330.0, 520.0, 0.09, sample_rate, "pulse", duty=0.25, volume=0.28)
    elif name == "ritual_lock":
        samples = _melody(
            [50, 50], 0.06, sample_rate, waveform="pulse", duty=0.5, volume=0.32, release=0.03
        )
    elif name == "ritual_win":
        samples = _melody(
            [62, 65, 69, 74, 77, 81, 86],
            0.07,
            sample_rate,
            waveform="pulse",
            duty=0.25,
            volume=0.30,
            release=0.03,
        )
    elif name == "ritual_lose":
        samples = _melody(
            [55, 52, 48, 43], 0.10, sample_rate, waveform="saw", volume=0.30, release=0.04
        )
    elif name == "player_hurt":
        samples = _sweep(200.0, 60.0, 0.20, sample_rate, "saw", volume=0.35)
    else:
        raise ValueError(f"unknown sound effect: {name!r}")
    return _clamp(samples)


def synth_track(style: str, track: str, sample_rate: int = SAMPLE_RATE) -> array.array:
    """Render a soundtrack loop to mono signed-16-bit PCM, caching by parameters.

    The returned ``array.array`` may be the cached instance shared with all callers,
    so treat it as read-only; mutate a copy if you need to modify samples.
    """
    if style not in STYLES:
        raise ValueError(f"unknown style: {style!r}")
    if track not in TRACKS:
        raise ValueError(f"unknown track: {track!r}")
    sample_rate = int(sample_rate)
    key = (style, track, sample_rate)
    cached = _TRACK_CACHE.get(key)
    if cached is not None:
        return cached
    samples = _build_track(style, track, sample_rate)
    _TRACK_CACHE[key] = samples
    return samples


def synth_sfx(name: str, sample_rate: int = SAMPLE_RATE) -> array.array:
    """Render a sound effect to mono signed-16-bit PCM, caching by parameters.

    The returned ``array.array`` may be the cached instance shared with all callers,
    so treat it as read-only; mutate a copy if you need to modify samples.
    """
    sample_rate = int(sample_rate)
    key = (name, sample_rate)
    cached = _SFX_CACHE.get(key)
    if cached is not None:
        return cached
    samples = _build_sfx(name, sample_rate)
    _SFX_CACHE[key] = samples
    return samples


class SoundFX:
    """Owns the pygame mixer and exposes mute/style/track controls.

    Construction is side-effect free; :meth:`init` takes ownership of the mixer.
    When the mixer cannot be initialized every play/stop operation is a safe
    no-op while the desired track and style are still recorded for tests.
    """

    def __init__(self, *, muted: bool = False, style: str = "chiptune") -> None:
        if style not in STYLES:
            raise ValueError(f"unknown style: {style!r}")
        self.muted = bool(muted)
        self._style = style
        self._enabled = False
        self._current_track: str | None = None
        self._playing: pygame.mixer.Sound | None = None
        self._music_channel: pygame.mixer.Channel | None = None
        self._sfx_sounds: dict[str, pygame.mixer.Sound] = {}
        self._track_sounds: dict[tuple[str, str], pygame.mixer.Sound] = {}

    @property
    def enabled(self) -> bool:
        return self._enabled

    @property
    def music_channel_busy(self) -> bool:
        if not self._enabled or self._music_channel is None:
            return False
        if pygame.mixer.get_init() is None:
            return False
        try:
            return bool(self._music_channel.get_busy())
        except pygame.error:
            return False

    @property
    def style(self) -> str:
        return self._style

    @property
    def current_track(self) -> str | None:
        return self._current_track

    def init(self) -> None:
        self._stop_loop()
        self._enabled = False
        self._music_channel = None
        self._playing = None
        self._sfx_sounds = {}
        self._track_sounds = {}
        try:
            if not pygame.get_init():
                pygame.init()
            if pygame.mixer.get_init() != (SAMPLE_RATE, -16, 1):
                if pygame.mixer.get_init() is not None:
                    pygame.mixer.quit()
                pygame.mixer.init(frequency=SAMPLE_RATE, size=-16, channels=1, buffer=512)
            pygame.mixer.set_reserved(1)
            music_channel = pygame.mixer.Channel(0)
            sfx_sounds = {name: self._to_sound(synth_sfx(name)) for name in SFX_NAMES}
        except pygame.error:
            self._enabled = False
            self._music_channel = None
            self._playing = None
            self._sfx_sounds = {}
            self._track_sounds = {}
            return
        self._music_channel = music_channel
        self._sfx_sounds = sfx_sounds
        self._enabled = True

    def set_style(self, style: str) -> None:
        if style not in STYLES:
            raise ValueError(f"unknown style: {style!r}")
        if style == self._style:
            return
        was_playing = self._playing is not None
        if was_playing:
            self._stop_loop()
        self._style = style
        self._track_sounds.clear()
        if was_playing:
            self._start_current()

    def cycle_style(self) -> str:
        index = STYLES.index(self._style)
        new_style = STYLES[(index + 1) % len(STYLES)]
        self.set_style(new_style)
        return new_style

    def set_muted(self, muted: bool) -> None:
        muted = bool(muted)
        if muted == self.muted:
            if muted:
                self._stop_loop()
            return
        self.muted = muted
        if muted:
            self._stop_loop()
        else:
            self._start_current()

    def toggle_mute(self) -> bool:
        self.set_muted(not self.muted)
        return self.muted

    def play_track(self, name: str | None) -> None:
        if name is None:
            self.stop_track()
            return
        if name not in TRACKS:
            raise ValueError(f"unknown track: {name!r}")
        if name == self._current_track and self._playing is not None:
            return
        self._current_track = name
        if self._enabled and not self.muted:
            self._start_current()

    def stop_track(self) -> None:
        self._stop_loop()
        self._current_track = None

    def play_sfx(self, name: str) -> None:
        if not self._enabled or self.muted:
            return
        sound = self._sfx_sounds.get(name)
        if sound is None:
            if name not in SFX_NAMES:
                return
            try:
                sound = self._to_sound(synth_sfx(name))
            except pygame.error:
                self._enabled = False
                return
            self._sfx_sounds[name] = sound
        try:
            sound.play()
        except pygame.error:
            self._enabled = False

    def _start_current(self) -> None:
        if not self._enabled or self.muted or self._current_track is None:
            return
        self._stop_loop()
        if not self._enabled or pygame.mixer.get_init() is None:
            return
        channel = self._music_channel
        if channel is None:
            return
        try:
            sound = self._track_sound(self._current_track)
            channel.play(sound, loops=-1)
        except pygame.error:
            self._enabled = False
            self._playing = None
            return
        self._playing = sound

    def _stop_loop(self) -> None:
        self._playing = None
        channel = self._music_channel
        if channel is None or not self._enabled:
            return
        if pygame.mixer.get_init() is None:
            return
        try:
            channel.stop()
        except pygame.error:
            self._enabled = False

    def _track_sound(self, name: str) -> pygame.mixer.Sound:
        key = (self._style, name)
        sound = self._track_sounds.get(key)
        if sound is None:
            sound = self._to_sound(synth_track(self._style, name))
            self._track_sounds[key] = sound
        return sound

    def _to_sound(self, samples: array.array) -> pygame.mixer.Sound:
        info = pygame.mixer.get_init()
        if info is not None and info[2] == 2:
            stereo = array.array("h")
            for sample in samples:
                stereo.append(sample)
                stereo.append(sample)
            return pygame.mixer.Sound(buffer=stereo.tobytes())
        return pygame.mixer.Sound(buffer=samples.tobytes())
