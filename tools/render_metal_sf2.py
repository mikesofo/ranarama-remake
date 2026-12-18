#!/home/michails/Projects/ranarama-remake/.venv/bin/python
"""Offline MIDI -> FluidSynth -> FFmpeg renderer for Ranarama metal OGG tracks."""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import shutil
import struct
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.render import sound_fx as sfx  # noqa: E402

DEFAULT_SF2_CANDIDATES = (
    *sorted((ROOT / "assets" / "soundfonts").glob("*.sf2")),
    Path("/usr/share/soundfonts/GeneralUser.sf2"),
    Path("/usr/share/soundfonts/FluidR3_GM.sf2"),
    Path("/usr/share/soundfonts/default.sf2"),
)

# GM Program numbers (0-indexed)
GM_DISTORTION_GUITAR = 30
GM_OVERDRIVEN_GUITAR = 29
GM_ELECTRIC_BASS_PICK = 34
GM_SYNTH_STRINGS = 50
GM_POWER_DRUM_BANK = 128  # Bank 128, Program 16 = Power Kit in FluidR3_GM (fallback 0)

# GM Percussion notes (Channel 9)
DRUM_KICK = 36
DRUM_SNARE = 38
DRUM_CLOSED_HAT = 42
DRUM_OPEN_HAT = 46
DRUM_CRASH = 49
DRUM_RIDE = 51
DRUM_LOW_TOM = 45
DRUM_MID_TOM = 47
DRUM_HIGH_TOM = 50


def find_soundfont(explicit: Path | None) -> Path:
    if explicit is not None:
        if not explicit.is_file():
            raise FileNotFoundError(f"SoundFont not found: {explicit}")
        return explicit
    for candidate in DEFAULT_SF2_CANDIDATES:
        if candidate.is_file():
            return candidate
    raise FileNotFoundError(
        "No GM SoundFont found. Install `soundfont-fluid` (`sudo pacman -S soundfont-fluid`) "
        "or pass --sf2 /path/to/soundfont.sf2"
    )


def _vlq(value: int) -> bytes:
    """Encode an integer as a MIDI variable-length quantity."""
    value = max(0, int(value))
    chunks = [value & 0x7F]
    value >>= 7
    while value:
        chunks.append((value & 0x7F) | 0x80)
        value >>= 7
    chunks.reverse()
    return bytes(chunks)


class MidiTrackBuilder:
    def __init__(self) -> None:
        # list of (tick, priority, raw_bytes)
        self.events: list[tuple[int, int, bytes]] = []

    def tempo(self, tick: int, bpm: int) -> None:
        us_per_beat = int(round(60_000_000 / max(20, int(bpm))))
        data = b"\xFF\x51\x03" + us_per_beat.to_bytes(3, "big")
        self.events.append((tick, 0, data))

    def program_change(self, tick: int, channel: int, program: int, bank_msb: int = 0) -> None:
        self.events.append((tick, 1, bytes([0xB0 | channel, 0x00, bank_msb & 0x7F])))
        self.events.append((tick, 1, bytes([0xB0 | channel, 0x20, 0x00])))
        self.events.append((tick, 2, bytes([0xC0 | channel, program & 0x7F])))

    def cc(self, tick: int, channel: int, controller: int, value: int) -> None:
        self.events.append((tick, 2, bytes([0xB0 | channel, controller & 0x7F, value & 0x7F])))

    def note(self, start_tick: int, duration_ticks: int, channel: int, pitch: int, velocity: int) -> None:
        pitch = max(0, min(127, int(round(pitch))))
        vel = max(1, min(127, int(round(velocity))))
        end_tick = max(start_tick + 1, int(start_tick + duration_ticks))
        self.events.append((start_tick, 4, bytes([0x90 | channel, pitch, vel])))
        self.events.append((end_tick, 3, bytes([0x80 | channel, pitch, 0])))

    def to_chunk(self) -> bytes:
        self.events.sort(key=lambda item: (item[0], item[1]))
        body = bytearray()
        last_tick = 0
        for tick, _, payload in self.events:
            delta = max(0, tick - last_tick)
            last_tick = tick
            body.extend(_vlq(delta))
            body.extend(payload)
        body.extend(b"\x00\xFF\x2F\x00")  # End of track
        return b"MTrk" + struct.pack(">I", len(body)) + bytes(body)


def build_metal_midi(suite: str, track: str, midi_path: Path) -> float:
    """Compile a 128-bar arrangement from ``sound_fx.suite_arrangement`` into an SMF."""
    tpq = 480  # ticks per quarter note
    tempo = sfx.METAL_TEMPOS[track]
    arrangement = sfx.suite_arrangement(suite, track)
    gains = sfx._MOVEMENT_GAINS[track]

    conductor = MidiTrackBuilder()
    conductor.tempo(0, tempo)

    rhythm_l = MidiTrackBuilder()   # Ch 0: Rhythm Guitar L (Distortion)
    rhythm_r = MidiTrackBuilder()   # Ch 1: Rhythm Guitar R (Overdriven/Distortion double)
    lead_gtr = MidiTrackBuilder()   # Ch 2: Lead Guitar
    twin_gtr = MidiTrackBuilder()   # Ch 3: Harmony / Counter Guitar
    bass_gtr = MidiTrackBuilder()   # Ch 4: Picked Electric Bass
    pad_syn = MidiTrackBuilder()    # Ch 5: Dark Synth Choir/Strings glue
    drums = MidiTrackBuilder()      # Ch 9: Power Drum Kit

    # Channel setup (Pan, Volume, Reverb/Chorus sends)
    rhythm_l.program_change(0, 0, GM_DISTORTION_GUITAR)
    rhythm_l.cc(0, 0, 10, 24)   # Pan hard-ish Left
    rhythm_l.cc(0, 0, 7, 118)
    rhythm_l.cc(0, 0, 91, 25)   # Subtle room reverb

    rhythm_r.program_change(0, 1, GM_OVERDRIVEN_GUITAR)
    rhythm_r.cc(0, 1, 10, 104)  # Pan hard-ish Right
    rhythm_r.cc(0, 1, 7, 115)
    rhythm_r.cc(0, 1, 91, 25)

    lead_gtr.program_change(0, 2, GM_DISTORTION_GUITAR)
    lead_gtr.cc(0, 2, 10, 64)   # Center
    lead_gtr.cc(0, 2, 7, 122)
    lead_gtr.cc(0, 2, 91, 45)   # Lead delay/reverb tail
    lead_gtr.cc(0, 2, 93, 30)   # Chorus width

    twin_gtr.program_change(0, 3, GM_OVERDRIVEN_GUITAR)
    twin_gtr.cc(0, 3, 10, 82)
    twin_gtr.cc(0, 3, 7, 96)
    twin_gtr.cc(0, 3, 91, 40)

    bass_gtr.program_change(0, 4, GM_ELECTRIC_BASS_PICK)
    bass_gtr.cc(0, 4, 10, 64)
    bass_gtr.cc(0, 4, 7, 124)
    bass_gtr.cc(0, 4, 91, 10)

    pad_syn.program_change(0, 5, GM_SYNTH_STRINGS)
    pad_syn.cc(0, 5, 10, 64)
    pad_syn.cc(0, 5, 7, 68)
    pad_syn.cc(0, 5, 91, 55)

    drums.program_change(0, 9, 16, bank_msb=0)  # GM Power Kit (Program 16)
    drums.cc(0, 9, 7, 127)
    drums.cc(0, 9, 91, 35)

    beats_per_bar = sfx.METAL_BEATS_PER_BAR
    bar_ticks = beats_per_bar * tpq
    eighth_ticks = tpq // 2
    sixteenth_ticks = tpq // 4

    for m_idx, movement in enumerate(sfx.MOVEMENTS):
        data = arrangement[movement]
        mov_gain = float(gains[m_idx % len(gains)])
        dyn_scale = max(0.65, min(1.18, mov_gain))
        mov_start_bar = m_idx * sfx.MOVEMENT_BARS
        mov_start_tick = mov_start_bar * bar_ticks

        roots = [float(x) for x in data["roots"]]     # 64 quarter-note roots
        leads = [float(x) for x in data["leads"]]     # 128 eighth-note pitches
        counter = [float(x) for x in data["counter"]] # 128 eighth-note pitches
        bass_bar = [float(x) for x in data["bass"]]   # 16 bar roots
        texture = str(data["texture"])
        twin = bool(data["twin"])
        climax = bool(data["climax"])
        fill = bool(data["fill"])
        arpeggio = bool(data["arpeggio"])
        split_bar = int(data.get("full_band_from_bar", 0) or 0)
        groove = sfx._METAL_GROOVES.get(texture, "double_kick")

        # Section crash at movement entry (except sparse bar-0 intro)
        if split_bar == 0 or m_idx > 0:
            drums.note(mov_start_tick, tpq * 2, 9, DRUM_CRASH, int(112 * dyn_scale))

        for bar in range(sfx.MOVEMENT_BARS):
            bar_tick = mov_start_tick + bar * bar_ticks
            full_band = bar >= split_bar
            if bar == split_bar and split_bar > 0:
                drums.note(bar_tick, tpq * 2, 9, DRUM_CRASH, int(118 * dyn_scale))

            root = bass_bar[bar]
            # Keep power chords in heavy drop/low register (MIDI 40..54 = E2..F#3)
            chord_root = root
            while chord_root < 40:
                chord_root += 12
            while chord_root > 54:
                chord_root -= 12

            # 1. Lead melody (8 eighths per bar)
            for e in range(8):
                idx = bar * 8 + e
                pitch = leads[idx]
                while pitch < 60:
                    pitch += 12
                vel = int((106 if e % 2 == 0 else 94) * dyn_scale)
                gate = int(eighth_ticks * (0.95 if climax else 0.86))
                lead_gtr.note(bar_tick + e * eighth_ticks, gate, 2, pitch, vel)

                if full_band:
                    c_pitch = counter[idx]
                    while c_pitch < 55:
                        c_pitch += 12
                    twin_gtr.note(bar_tick + e * eighth_ticks, int(eighth_ticks * 0.82), 3, c_pitch, int(74 * dyn_scale))
                    if twin:
                        # Fifth harmony lead on climax/toccata sections
                        lead_gtr.note(bar_tick + e * eighth_ticks, gate, 2, pitch + 7, int(86 * dyn_scale))

            # 2. Bass guitar (driving eighth-note root/octave lock)
            bass_root = chord_root - 12
            while bass_root < 28:
                bass_root += 12
            for e in range(8):
                note_pitch = bass_root + (12 if (e in (3, 7) and full_band) else 0)
                vel = int((108 if full_band else 78) * dyn_scale)
                bass_gtr.note(bar_tick + e * eighth_ticks, int(eighth_ticks * 0.88), 4, note_pitch, vel)

            if not full_band:
                continue

            # 3. Double-tracked Rhythm Guitars (palm-muted chugs on dungeon, open power chords on ritual/climax)
            if track == "dungeon" and not climax:
                # 16th-note gallop / palm-mute chug pattern
                chug_steps = (0, 2, 3, 4, 6, 7, 8, 10, 11, 12, 14)
                for s in chug_steps:
                    st = bar_tick + s * sixteenth_ticks
                    accent = s in (0, 4, 8, 12)
                    vel = int((114 if accent else 86) * dyn_scale)
                    dur = int(sixteenth_ticks * (0.95 if accent else 0.62))
                    for interval in (0, 7, 12):
                        rhythm_l.note(st, dur, 0, chord_root + interval, vel)
                        rhythm_r.note(st + 6, dur, 1, chord_root + interval, vel - 4)
            else:
                # Driving quarter/eighth power chord riff
                for b in range(beats_per_bar):
                    bt = bar_tick + b * tpq
                    for interval in (0, 7, 12):
                        rhythm_l.note(bt, int(tpq * 0.90), 0, chord_root + interval, int(112 * dyn_scale))
                        rhythm_r.note(bt + 8, int(tpq * 0.90), 1, chord_root + interval, int(108 * dyn_scale))

            # 4. Dark symphonic pad on sustained bar root
            pad_syn.note(bar_tick, int(bar_ticks * 0.96), 5, chord_root + 12, int(62 * dyn_scale))
            pad_syn.note(bar_tick, int(bar_ticks * 0.96), 5, chord_root + 19, int(56 * dyn_scale))

            # 5. Optional arpeggio flourish on twin guitar
            if arpeggio or climax:
                arp_deg = (0, 3, 7, 12, 15, 12, 7, 3)
                for e in range(8):
                    twin_gtr.note(
                        bar_tick + e * eighth_ticks,
                        int(eighth_ticks * 0.85),
                        3,
                        chord_root + 12 + arp_deg[e],
                        int(82 * dyn_scale),
                    )

            # 6. Metal Drums (16 sixteenth steps per bar)
            is_fill_bar = fill and (bar == sfx.MOVEMENT_BARS - 1)
            for s in range(16):
                st = bar_tick + s * sixteenth_ticks
                # Hat / Ride
                if s % 2 == 0:
                    hat_note = DRUM_RIDE if (climax or track == "ritual") else DRUM_CLOSED_HAT
                    if s == 14 and not is_fill_bar:
                        hat_note = DRUM_OPEN_HAT
                    drums.note(st, sixteenth_ticks, 9, hat_note, int((92 if s % 4 == 0 else 74) * dyn_scale))

                if is_fill_bar and s >= 8:
                    tom_seq = (DRUM_SNARE, DRUM_SNARE, DRUM_HIGH_TOM, DRUM_HIGH_TOM, DRUM_MID_TOM, DRUM_MID_TOM, DRUM_LOW_TOM, DRUM_LOW_TOM)
                    drums.note(st, sixteenth_ticks, 9, tom_seq[s - 8], int((102 + (s - 8) * 3) * dyn_scale))
                    if s % 2 == 0:
                        drums.note(st, sixteenth_ticks, 9, DRUM_KICK, int(106 * dyn_scale))
                    continue

                if groove == "half_time":
                    kick = s in (0, 6, 10)
                    snare = s == 8
                elif groove == "blast":
                    kick = s % 2 == 0
                    snare = s % 4 == 2
                else:
                    # Double-bass thrash/power metal groove
                    kick = (s % 2 == 0) if (climax or track == "ritual") else (s in (0, 2, 4, 6, 8, 10, 12, 14))
                    snare = s in (4, 12)

                if kick:
                    drums.note(st, sixteenth_ticks, 9, DRUM_KICK, int((116 if s % 4 == 0 else 98) * dyn_scale))
                if snare:
                    drums.note(st, eighth_ticks, 9, DRUM_SNARE, int(122 * dyn_scale))

    tracks_bin = [
        conductor.to_chunk(),
        rhythm_l.to_chunk(),
        rhythm_r.to_chunk(),
        lead_gtr.to_chunk(),
        twin_gtr.to_chunk(),
        bass_gtr.to_chunk(),
        pad_syn.to_chunk(),
        drums.to_chunk(),
    ]
    header = b"MThd" + struct.pack(">IHHH", 6, 1, len(tracks_bin), tpq)
    midi_path.write_bytes(header + b"".join(tracks_bin))

    total_beats = sfx.METAL_BARS * beats_per_bar
    return total_beats * (60.0 / tempo)


def render_track(
    sf2_path: Path,
    suite: str,
    track: str,
    out_dir: Path,
    *,
    render_rate: int = 44100,
    desktop_rate: int = 22050,
    pygbag_rate: int = 22050,
) -> tuple[Path, Path]:
    with tempfile.TemporaryDirectory(prefix="ranarama_metal_") as tmpdir:
        tmp = Path(tmpdir)
        mid_path = tmp / f"{suite}-metal-{track}.mid"
        raw_wav = tmp / "raw.wav"
        duration_sec = build_metal_midi(suite, track, mid_path)

        # 1. FluidSynth render to 44.1 kHz stereo WAV
        subprocess.run(
            [
                "fluidsynth",
                "-ni",
                "-o",
                "audio.driver=file",
                "-g",
                "1.45",
                "-R",
                "1",
                "-C",
                "1",
                "-r",
                str(render_rate),
                "-F",
                str(raw_wav),
                str(sf2_path),
                str(mid_path),
            ],
            check=True,
            stdout=subprocess.DEVNULL,
        )

        # 2. FFmpeg metal mastering chain:
        #    - trim reverb tail to exact loop duration with tiny 15ms loop crossfade-safe edge
        #    - tighten sub-bass (<75Hz), scoop 420Hz mud, add 2.6kHz guitar crunch & 6kHz pick/cymbal air
        #    - bus compression + peak limiter so drums & guitars punch cleanly
        af_chain = (
            f"atrim=0:{duration_sec:.6f},"
            "highpass=f=65,"
            "equalizer=f=850:t=q:w=0.9:g=5.0,"
            "aeval=atan(val(0)*3.8)/atan(3.8)|atan(val(1)*3.8)/atan(3.8),"
            "lowpass=f=5400,"
            "equalizer=f=105:t=q:w=1.1:g=4.5,"
            "equalizer=f=380:t=q:w=1.5:g=-6.0,"
            "equalizer=f=2400:t=q:w=1.2:g=5.5,"
            "equalizer=f=4600:t=q:w=1.1:g=3.0,"
            "acompressor=threshold=-18dB:ratio=4.0:attack=5:release=80:makeup=4.0,"
            "alimiter=limit=0.96,"
            f"afade=t=in:st=0:d=0.015,afade=t=out:st={max(0.0, duration_sec - 0.02):.6f}:d=0.02"
        )

        desktop_ogg = out_dir / f"{suite}-metal-{track}.ogg"
        pygbag_ogg = out_dir / f"{suite}-metal-{track}-pygbag.ogg"

        subprocess.run(
            [
                "ffmpeg",
                "-y",
                "-loglevel",
                "error",
                "-i",
                str(raw_wav),
                "-af",
                af_chain,
                "-ar",
                str(desktop_rate),
                "-ac",
                "2",
                "-c:a",
                "libvorbis",
                "-q:a",
                "6",
                str(desktop_ogg),
            ],
            check=True,
        )

        subprocess.run(
            [
                "ffmpeg",
                "-y",
                "-loglevel",
                "error",
                "-i",
                str(raw_wav),
                "-af",
                af_chain,
                "-ar",
                str(pygbag_rate),
                "-ac",
                "2",
                "-c:a",
                "libvorbis",
                "-q:a",
                "4",
                str(pygbag_ogg),
            ],
            check=True,
        )

        return desktop_ogg, pygbag_ogg


def main() -> int:
    parser = argparse.ArgumentParser(description="Render Ranarama metal OGG tracks via FluidSynth + SoundFont.")
    parser.add_argument("--sf2", type=Path, default=None, help="Path to GM/Metal .sf2 SoundFont.")
    parser.add_argument("--out-dir", type=Path, default=ROOT / "assets" / "audio", help="Output audio directory.")
    parser.add_argument("--suite", choices=sfx.SUITES, default=None, help="Render only one suite (default: all).")
    parser.add_argument("--track", choices=sfx.TRACKS, default=None, help="Render only one track (default: all).")
    args = parser.parse_args()

    for tool in ("fluidsynth", "ffmpeg"):
        if shutil.which(tool) is None:
            raise SystemExit(f"Missing required tool `{tool}` on PATH.")

    sf2_path = find_soundfont(args.sf2)
    args.out_dir.mkdir(parents=True, exist_ok=True)
    suites = (args.suite,) if args.suite else sfx.SUITES
    tracks = (args.track,) if args.track else sfx.TRACKS

    print(f"[info] Using SoundFont: {sf2_path}")
    for suite in suites:
        for track in tracks:
            d_ogg, p_ogg = render_track(sf2_path, suite, track, args.out_dir)
            print(f"[ok] Rendered {d_ogg.name} ({d_ogg.stat().st_size // 1024} KB) & {p_ogg.name} ({p_ogg.stat().st_size // 1024} KB)")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
