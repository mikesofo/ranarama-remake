"""Deterministic, asset-free PCM synthesis for soundtracks and sound effects.

Synthesis uses only the Python standard library (``math``, ``array``, ``random``).
``pygame`` is touched only at the mixer boundary inside :class:`SoundFX`, so the
pure functions stay fast to test headless and never read audio files.
"""

from __future__ import annotations

import argparse
import array
import hashlib
import json
import math
import os
import random
import sys
import threading
import wave
from collections.abc import Callable
from pathlib import Path

import pygame

from src.core import paths
from src.core.difficulty import MUSIC_SUITES

SAMPLE_RATE = 22050
SUITES: tuple[str, ...] = MUSIC_SUITES
DEFAULT_SUITE = SUITES[0]
DEFAULT_CACHE_DIR: Path = paths.default_audio_cache_dir()
ASSET_RATE = SAMPLE_RATE
ASSETS_AUDIO_DIR: Path = Path(__file__).resolve().parents[2] / "assets" / "audio"
MANIFEST_NAME = "manifest.json"
ASSET_FORMAT = 1
STYLES: tuple[str, ...] = ("chiptune", "metal")
TRACKS: tuple[str, ...] = ("title", "dungeon", "ritual")
METAL_BARS: int = 128
METAL_BEATS_PER_BAR: int = 4
METAL_TEMPOS: dict[str, int] = {"title": 138, "dungeon": 152, "ritual": 188}
METAL_SYNTH_RATE_CAP: int = 11025

CHIPTUNE_BARS: int = 128
CHIPTUNE_BEATS_PER_BAR: int = 4
CHIPTUNE_SYNTH_RATE_CAP: int = 11025
CHIPTUNE_TEMPOS: dict[str, int] = {"title": 150, "dungeon": 120, "ritual": 160}

# Eight-movement (8 x 16-bar) through-composed Goldberg suite.
MOVEMENT_BARS: int = 16
MOVEMENT_BEATS: int = MOVEMENT_BARS * 4
MOVEMENTS: tuple[str, ...] = ("M1", "M2", "M3", "M4", "M5", "M6", "M7", "M8")
# Per-track movement gain curve (quiet -> loud arcs; varied but deterministic).
_MOVEMENT_GAINS: dict[str, tuple[float, ...]] = {
    "title": (0.55, 0.72, 0.82, 0.90, 0.98, 0.88, 0.78, 1.10),
    "dungeon": (0.70, 0.80, 1.00, 0.90, 1.05, 0.85, 0.75, 1.15),
    "ritual": (0.65, 0.85, 0.95, 1.00, 1.05, 0.70, 1.10, 1.25),
}
# Aria ground bass (one note per bar): G F# E D B C D G.
GOLDBERG_ARIA_BASS: tuple[int, ...] = (43, 42, 40, 38, 35, 36, 38, 43)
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
        "room_jump",
        "footstep",
    }
)

_TRACK_CACHE: dict[tuple[str, str, str, int], array.array] = {}
_SFX_CACHE: dict[tuple[str, int], array.array] = {}
_TRACK_LOCK = threading.RLock()
_SOURCE_DIGEST: bytes | None = None


def _movement(
    variation: str,
    name: str,
    bass: tuple[int, ...],
    lead: tuple[int, ...],
    counter: tuple[int, ...],
    *,
    twin: bool = False,
    climax: bool = False,
    arpeggio: bool = False,
    fill: bool = False,
    texture: str = "eighths",
    full_band_from_bar: int = 0,
) -> dict[str, object]:
    """Compact per-movement authoring record consumed by ``_expand_movement``.

    ``full_band_from_bar`` is a sparse-intro contract: bars ``0..n-1`` render a
    solo lead over a quiet bass, and bars ``n..`` render the full stack. ``0``
    means the full band plays from the first bar.
    """
    return {
        "variation": variation,
        "name": name,
        "bass": bass,
        "lead": lead,
        "counter": counter,
        "twin": twin,
        "climax": climax,
        "arpeggio": arpeggio,
        "fill": fill,
        "texture": texture,
        "full_band_from_bar": int(full_band_from_bar),
    }


_ARIA_BASS_16: tuple[int, ...] = GOLDBERG_ARIA_BASS * 2

# Eight distinct movement specs per track; ``_expand_movement`` tiles the short
# lead/counter motifs to 128 eighths and expands the 16-bar bass to 64 beatt roots.
_MOVEMENT_SPECS: dict[str, tuple[dict[str, object], ...]] = {
    "title": (
        _movement(
            "Aria", "Aria", _ARIA_BASS_16,
            (74, 76, 78, 79, 81, 79, 78, 76),
            (62, 64, 65, 67, 65, 64, 62, 60),
            full_band_from_bar=8,
        ),
        _movement(
            "Var.1", "Var.1", (43, 43, 45, 47, 43, 45, 47, 48, 43, 45, 47, 48, 47, 45, 43, 42),
            (76, 78, 79, 81, 83, 81, 79, 78, 76, 78, 79, 81, 83, 84, 83, 81),
            (60, 62, 64, 65, 67, 65, 64, 62, 60, 62, 64, 65, 64, 62, 60, 59),
        ),
        _movement(
            "Var.7", "Siciliana", (38, 40, 41, 43, 45, 43, 41, 40, 38, 40, 41, 43, 41, 40, 38, 36),
            (81, 83, 84, 86, 84, 83, 81, 79, 81, 83, 84, 86, 88, 86, 84, 83),
            (57, 59, 60, 62, 60, 59, 57, 55, 57, 59, 60, 62, 60, 59, 57, 56),
            texture="siciliana",
        ),
        _movement(
            "Var.10", "Fughetta",
            (43, 45, 47, 48, 50, 48, 47, 45, 43, 45, 47, 45, 43, 41, 40, 38),
            (74, 76, 77, 79, 81, 82, 84, 86, 84, 82, 81, 79, 77, 76, 74, 72),
            (50, 52, 53, 55, 57, 55, 53, 52, 50, 52, 53, 55, 53, 52, 50, 48),
            fill=True, texture="fughetta",
        ),
        _movement(
            "Var.13", "Ornate soprano",
            (40, 41, 43, 45, 47, 45, 43, 41, 40, 41, 43, 45, 43, 41, 40, 38),
            (86, 88, 89, 91, 89, 88, 86, 84, 86, 88, 89, 91, 93, 91, 89, 88),
            (53, 55, 57, 59, 57, 55, 53, 52, 53, 55, 57, 59, 57, 55, 53, 52),
            texture="ornate",
        ),
        _movement(
            "Var.21", "G-minor canon",
            (43, 41, 40, 38, 41, 43, 45, 43, 40, 38, 36, 38, 40, 41, 43, 45),
            (79, 77, 76, 74, 77, 79, 81, 79, 76, 74, 72, 74, 76, 77, 79, 81),
            (55, 53, 52, 50, 53, 55, 57, 55, 52, 50, 48, 50, 52, 53, 55, 57),
            texture="canon",
        ),
        _movement(
            "Var.30", "Quodlibet",
            (43, 45, 47, 43, 48, 47, 45, 43, 41, 43, 45, 41, 47, 45, 43, 41),
            (74, 77, 79, 81, 79, 77, 74, 72, 74, 77, 79, 81, 84, 81, 79, 77),
            (50, 53, 55, 57, 55, 53, 50, 48, 50, 53, 55, 57, 53, 50, 48, 47),
            texture="quodlibet",
        ),
        _movement(
            "Aria da capo", "Harmonized Aria da Capo", _ARIA_BASS_16,
            (74, 76, 78, 79, 81, 83, 81, 79, 78, 76, 74, 76, 78, 79, 81, 83),
            (62, 64, 65, 67, 69, 67, 65, 64, 62, 64, 65, 67, 65, 64, 62, 60),
            fill=True,
        ),
    ),
    "dungeon": (
        _movement(
            "Var.2", "Var.2",
            (38, 38, 36, 36, 34, 34, 38, 38, 38, 40, 41, 43, 38, 40, 41, 43),
            (62, 64, 65, 67, 69, 71, 72, 74, 72, 71, 69, 67, 65, 64, 62, 60),
            (50, 52, 53, 55, 53, 52, 50, 48, 50, 52, 53, 55, 53, 52, 50, 48),
            fill=True, texture="sixteenths",
        ),
        _movement(
            "Var.4", "Var.4",
            (38, 40, 41, 43, 38, 40, 41, 43, 36, 38, 40, 41, 36, 38, 40, 41),
            (64, 65, 67, 69, 71, 72, 74, 76, 74, 72, 71, 69, 67, 65, 64, 62),
            (55, 53, 52, 50, 52, 53, 55, 57, 55, 53, 52, 50, 52, 53, 55, 56),
            texture="sixteenths",
        ),
        _movement(
            "Var.8", "Cross-hand 16ths",
            (34, 34, 36, 38, 34, 34, 41, 38, 34, 36, 38, 40, 41, 40, 38, 36),
            (67, 69, 71, 72, 74, 76, 77, 79, 77, 76, 74, 72, 71, 69, 67, 65),
            (48, 50, 52, 53, 52, 50, 48, 47, 48, 50, 52, 53, 52, 50, 48, 47),
            fill=True, texture="cross_hand",
        ),
        _movement(
            "Var.12", "Inverted canon",
            (43, 43, 41, 41, 38, 38, 36, 36, 43, 41, 40, 38, 36, 38, 40, 43),
            (65, 67, 69, 71, 72, 74, 76, 77, 76, 74, 72, 71, 69, 67, 65, 64),
            (57, 55, 53, 52, 53, 55, 57, 59, 57, 55, 53, 52, 53, 55, 57, 58),
            texture="canon",
        ),
        _movement(
            "Var.15", "G-minor chromatic canon",
            (43, 42, 41, 40, 39, 38, 37, 36, 43, 42, 41, 40, 41, 42, 43, 45),
            (67, 66, 65, 64, 63, 62, 61, 60, 61, 62, 63, 64, 65, 66, 67, 68),
            (52, 51, 50, 49, 48, 49, 50, 51, 52, 53, 54, 55, 54, 53, 52, 51),
            texture="chromatic_canon",
        ),
        _movement(
            "Var.18", "Rhythmic canon",
            (38, 38, 40, 40, 41, 41, 43, 43, 38, 40, 41, 43, 41, 40, 38, 36),
            (62, 64, 65, 67, 69, 71, 72, 74, 76, 74, 72, 71, 69, 67, 65, 64),
            (50, 53, 55, 53, 50, 48, 47, 48, 50, 53, 55, 53, 50, 48, 47, 45),
            texture="rhythmic_canon",
        ),
        _movement(
            "Var.22", "Alla breve",
            (36, 36, 38, 38, 40, 40, 41, 41, 43, 43, 41, 41, 40, 40, 38, 38),
            (60, 62, 64, 65, 67, 69, 71, 72, 71, 69, 67, 65, 64, 62, 60, 59),
            (45, 47, 48, 50, 48, 47, 45, 43, 45, 47, 48, 50, 48, 47, 45, 44),
            texture="alla_breve",
        ),
        _movement(
            "Var.26", "Rhythmic build",
            (38, 40, 41, 43, 45, 43, 41, 40, 38, 40, 41, 43, 47, 45, 43, 41),
            (62, 64, 65, 67, 69, 71, 72, 74, 76, 77, 76, 74, 72, 71, 69, 67),
            (55, 57, 59, 60, 59, 57, 55, 53, 55, 57, 59, 60, 62, 60, 59, 57),
            fill=True, texture="build",
        ),
    ),
    "ritual": (
        _movement(
            "Var.5", "Var.5",
            (38, 40, 41, 43, 38, 40, 41, 43, 45, 43, 41, 40, 38, 40, 41, 43),
            (74, 76, 77, 79, 81, 83, 84, 86, 88, 89, 91, 93, 91, 89, 88, 86),
            (62, 64, 65, 67, 65, 64, 62, 60, 62, 64, 65, 67, 65, 64, 62, 60),
            texture="sixteenths",
        ),
        _movement(
            "Var.11", "Var.11",
            (41, 43, 45, 47, 41, 43, 45, 47, 48, 47, 45, 43, 41, 43, 45, 47),
            (76, 77, 79, 81, 83, 84, 86, 88, 89, 91, 93, 94, 93, 91, 89, 88),
            (67, 65, 64, 62, 64, 65, 67, 69, 67, 65, 64, 62, 64, 65, 67, 68),
            texture="triplets",
        ),
        _movement(
            "Var.14", "Var.14",
            (43, 43, 45, 45, 41, 41, 38, 40, 43, 43, 45, 45, 47, 47, 45, 43),
            (79, 81, 83, 84, 86, 88, 89, 91, 93, 94, 96, 98, 96, 94, 93, 91),
            (60, 62, 64, 65, 64, 62, 60, 59, 60, 62, 64, 65, 64, 62, 60, 59),
            fill=True, texture="trills",
        ),
        _movement(
            "Var.17", "Arpeggio duel",
            (38, 38, 40, 40, 43, 43, 45, 47, 38, 40, 41, 43, 45, 43, 41, 40),
            (74, 76, 79, 81, 86, 84, 81, 79, 74, 76, 81, 83, 88, 86, 83, 81),
            (69, 67, 65, 64, 65, 67, 69, 71, 69, 67, 65, 64, 65, 67, 69, 70),
            arpeggio=True, texture="arpeggio",
        ),
        _movement(
            "Var.20", "Cross-hand",
            (45, 43, 41, 40, 38, 40, 41, 43, 45, 47, 48, 47, 45, 43, 41, 40),
            (86, 84, 83, 81, 79, 77, 76, 74, 72, 74, 76, 77, 79, 81, 83, 84),
            (55, 57, 59, 60, 59, 57, 55, 53, 55, 57, 59, 60, 59, 57, 55, 53),
            texture="cross_hand",
        ),
        _movement(
            "Var.25", "Half-time adagio",
            (38, 40, 41, 43, 41, 40, 38, 36, 38, 40, 41, 43, 41, 40, 38, 36),
            (74, 76, 77, 79, 81, 79, 77, 76, 74, 72, 71, 69, 71, 72, 74, 76),
            (50, 52, 53, 55, 53, 52, 50, 48, 50, 52, 53, 55, 53, 52, 50, 48),
            texture="adagio",
        ),
        _movement(
            "Var.28", "Trill storm",
            (43, 45, 43, 45, 47, 45, 47, 48, 43, 45, 43, 45, 41, 43, 41, 45),
            (81, 84, 81, 84, 86, 84, 86, 88, 81, 84, 81, 84, 79, 81, 79, 84),
            (72, 74, 72, 74, 76, 74, 76, 77, 72, 74, 72, 74, 71, 72, 71, 74),
            fill=True, texture="trills",
        ),
        _movement(
            "Var.29", "Toccata",
            (38, 38, 40, 40, 43, 43, 45, 47, 48, 47, 45, 43, 40, 40, 38, 38),
            (74, 76, 77, 79, 81, 83, 84, 86, 88, 89, 91, 93, 94, 93, 91, 89),
            (57, 59, 60, 62, 60, 59, 57, 55, 57, 59, 60, 62, 64, 62, 60, 59),
            twin=True, climax=True, arpeggio=True, fill=True, texture="toccata",
        ),
    ),
}


# Passacaglia in C minor (BWV 582) eight-bar ground bass (one note per bar),
# repeated to fill the 16-bar movement form: C G C Eb | F G Ab G ...
_PASSACAGLIA_OSTINATO: tuple[int, ...] = (
    36, 43, 36, 39, 41, 43, 44, 43,
    36, 43, 36, 39, 41, 43, 44, 43,
)


# J.S. Bach Toccata & Fugue in D minor (BWV 565) / Passacaglia in C minor
# (BWV 582) / Little Fugue in G minor (BWV 578) + Toccata presto. Eight
# movements per track, each authored as a compact `_movement(...)` record:
# `bass` is 16 bars, `lead`/`counter` are short motifs `_expand_movement` tiles
# to 128 eighths. Title paraphrases the BWV 565 toccata gesture and D-minor
# fugue subject; dungeon repeats the BWV 582 C-minor ostinato under changing
# variations; ritual drives BWV 578 scalar runs into a late toccata climax.
_BACH_TOCCATA_SPECS: dict[str, tuple[dict[str, object], ...]] = {
    "title": (
        _movement(
            "Toccata", "Toccata (A pedal)",
            (45, 45, 45, 45, 45, 45, 43, 45, 45, 45, 45, 45, 41, 43, 45, 45),
            (69, 67, 69, 74, 72, 74, 69, 67),
            (62, 64, 65, 67, 65, 64, 62, 61),
            full_band_from_bar=8, texture="toccata",
        ),
        _movement(
            "Toccata II", "Toccata diminished",
            (38, 38, 38, 38, 38, 39, 41, 38, 38, 38, 38, 38, 49, 45, 43, 41),
            (62, 65, 69, 74, 72, 69, 65, 62),
            (50, 53, 57, 62, 60, 57, 53, 50),
            arpeggio=True, fill=True, texture="arpeggio",
        ),
        _movement(
            "Fugue", "Fugue subject",
            (38, 38, 40, 41, 43, 41, 40, 38, 38, 40, 41, 43, 45, 43, 41, 40),
            (62, 64, 65, 67, 69, 67, 65, 64, 62, 64, 65, 67, 65, 64, 62, 60),
            (50, 52, 53, 55, 57, 55, 53, 52, 50, 52, 53, 55, 53, 52, 50, 48),
            texture="eighths",
        ),
        _movement(
            "Fugue answer", "Fugue answer",
            (45, 45, 43, 41, 40, 41, 43, 45, 45, 43, 41, 40, 38, 40, 41, 43),
            (69, 70, 72, 74, 76, 74, 72, 70, 69, 70, 72, 74, 72, 70, 69, 67),
            (57, 58, 60, 62, 64, 62, 60, 58, 57, 58, 60, 62, 60, 58, 57, 55),
            texture="canon",
        ),
        _movement(
            "Episode", "Fugue episode",
            (43, 43, 41, 41, 40, 40, 38, 38, 43, 43, 41, 41, 40, 40, 38, 38),
            (67, 69, 70, 72, 74, 72, 70, 69, 67, 69, 70, 72, 70, 69, 67, 65),
            (55, 57, 58, 60, 62, 60, 58, 57, 55, 57, 58, 60, 58, 57, 55, 53),
            fill=True, texture="sixteenths",
        ),
        _movement(
            "Stretto", "Fugue stretto",
            (38, 40, 41, 43, 45, 43, 41, 40, 38, 40, 41, 43, 45, 43, 41, 40),
            (74, 72, 70, 69, 67, 69, 70, 72, 74, 76, 74, 72, 70, 69, 67, 65),
            (62, 60, 58, 57, 55, 57, 58, 60, 62, 64, 62, 60, 58, 57, 55, 53),
            texture="chromatic_canon",
        ),
        _movement(
            "Recitative", "Recitative",
            (38, 38, 41, 41, 43, 43, 41, 41, 38, 38, 41, 41, 40, 40, 38, 38),
            (74, 73, 74, 72, 70, 72, 74, 76, 74, 73, 74, 72, 70, 69, 67, 65),
            (62, 61, 62, 60, 58, 60, 62, 64, 62, 61, 62, 60, 58, 57, 55, 53),
            texture="adagio",
        ),
        _movement(
            "Coda", "Toccata coda",
            (38, 38, 40, 41, 43, 45, 43, 41, 38, 40, 41, 43, 45, 46, 48, 50),
            (62, 64, 65, 67, 69, 70, 72, 74, 76, 74, 72, 70, 69, 67, 65, 62),
            (50, 52, 53, 55, 57, 58, 60, 62, 64, 62, 60, 58, 57, 55, 53, 50),
            twin=True, climax=True, fill=True, texture="toccata",
        ),
    ),
    "dungeon": (
        _movement(
            "Passacaglia", "Passacaglia theme",
            _PASSACAGLIA_OSTINATO,
            (72, 71, 72, 67, 68, 67, 65, 63),
            (60, 58, 56, 55, 53, 55, 56, 58),
            full_band_from_bar=8, texture="eighths",
        ),
        _movement(
            "Var.1", "Ostinato Var.1",
            _PASSACAGLIA_OSTINATO,
            (60, 62, 63, 65, 67, 68, 70, 71, 72, 71, 70, 68, 67, 65, 63, 62),
            (48, 50, 51, 53, 55, 56, 58, 59, 60, 59, 58, 56, 55, 53, 51, 50),
            fill=True, texture="sixteenths",
        ),
        _movement(
            "Var.2", "Ostinato arpeggio",
            _PASSACAGLIA_OSTINATO,
            (72, 68, 72, 67, 68, 63, 68, 67, 65, 60, 65, 63, 63, 59, 63, 62),
            (60, 56, 60, 55, 56, 51, 56, 55, 53, 48, 53, 51, 51, 47, 51, 50),
            arpeggio=True, texture="arpeggio",
        ),
        _movement(
            "Var.3", "Ostinato canon",
            _PASSACAGLIA_OSTINATO,
            (60, 62, 63, 65, 67, 68, 70, 72, 70, 68, 67, 65, 63, 62, 60, 59),
            (48, 50, 51, 53, 55, 56, 58, 60, 58, 56, 55, 53, 51, 50, 48, 47),
            texture="canon",
        ),
        _movement(
            "Var.4", "Ostinato chromatic",
            _PASSACAGLIA_OSTINATO,
            (72, 71, 70, 68, 67, 65, 63, 62, 60, 62, 63, 65, 67, 68, 70, 71),
            (60, 59, 58, 56, 55, 53, 51, 50, 48, 50, 51, 53, 55, 56, 58, 59),
            texture="chromatic_canon",
        ),
        _movement(
            "Var.5", "Ostinato rhythmic",
            (36, 36, 43, 43, 36, 36, 39, 39, 41, 41, 43, 43, 44, 43, 43, 43),
            (72, 72, 68, 68, 72, 72, 67, 67, 65, 65, 63, 63, 63, 62, 62, 62),
            (60, 60, 56, 56, 60, 60, 55, 55, 53, 53, 51, 51, 51, 50, 50, 50),
            fill=True, texture="rhythmic_canon",
        ),
        _movement(
            "Var.6", "Ostinato adagio",
            _PASSACAGLIA_OSTINATO,
            (72, 70, 68, 67, 65, 63, 62, 60, 62, 63, 65, 67, 68, 70, 72, 71),
            (60, 58, 56, 55, 53, 51, 50, 48, 50, 51, 53, 55, 56, 58, 60, 59),
            texture="adagio",
        ),
        _movement(
            "Var.7", "Ostinato climax",
            (36, 43, 36, 39, 41, 43, 44, 43, 36, 43, 36, 39, 41, 43, 46, 48),
            (72, 74, 75, 74, 72, 71, 70, 68, 67, 68, 70, 72, 75, 72, 70, 68),
            (48, 50, 51, 53, 55, 56, 58, 59, 60, 62, 63, 62, 60, 59, 58, 56),
            climax=True, fill=True, texture="build",
        ),
    ),
    "ritual": (
        _movement(
            "Little Fugue", "Little Fugue subject",
            (43, 43, 45, 43, 46, 43, 45, 43, 43, 43, 45, 43, 50, 48, 46, 43),
            (67, 74, 70, 67, 62, 65, 67, 70, 72, 70, 67, 65, 63, 62, 60, 58),
            (55, 62, 58, 55, 50, 53, 55, 58, 60, 58, 55, 53, 51, 50, 48, 46),
            full_band_from_bar=8, texture="eighths",
        ),
        _movement(
            "Presto up", "Toccata presto rising",
            (43, 45, 46, 48, 50, 48, 46, 45, 43, 45, 46, 48, 50, 53, 55, 53),
            (55, 57, 58, 60, 62, 63, 65, 67, 65, 63, 62, 60, 58, 57, 55, 53),
            (43, 45, 46, 48, 50, 51, 53, 55, 53, 51, 50, 48, 46, 45, 43, 41),
            fill=True, texture="sixteenths",
        ),
        _movement(
            "Presto down", "Toccata presto falling",
            (55, 53, 51, 50, 48, 46, 45, 43, 55, 53, 51, 50, 48, 46, 45, 43),
            (79, 77, 75, 74, 72, 70, 69, 67, 75, 74, 72, 70, 69, 67, 65, 63),
            (67, 65, 63, 62, 60, 58, 57, 55, 63, 62, 60, 58, 57, 55, 53, 51),
            fill=True, texture="sixteenths",
        ),
        _movement(
            "Fugue answer", "Fugue answer (D)",
            (50, 50, 48, 46, 45, 46, 48, 50, 50, 48, 46, 45, 43, 45, 46, 48),
            (74, 81, 77, 74, 69, 72, 74, 77, 79, 77, 74, 72, 70, 69, 67, 65),
            (62, 69, 65, 62, 57, 60, 62, 65, 67, 65, 62, 60, 58, 57, 55, 53),
            texture="canon",
        ),
        _movement(
            "Stretto", "Fugue stretto",
            (43, 43, 46, 46, 48, 48, 50, 50, 43, 43, 46, 46, 48, 48, 50, 53),
            (67, 69, 70, 72, 74, 72, 70, 69, 67, 70, 72, 74, 77, 74, 72, 70),
            (55, 57, 58, 60, 62, 60, 58, 57, 55, 58, 60, 62, 65, 62, 60, 58),
            texture="rhythmic_canon",
        ),
        _movement(
            "Arpeggio", "Episode arpeggio",
            (43, 46, 48, 50, 53, 50, 48, 46, 43, 46, 48, 50, 53, 55, 53, 50),
            (67, 70, 74, 79, 77, 74, 70, 67, 69, 72, 77, 81, 79, 77, 72, 69),
            (55, 58, 62, 67, 65, 62, 58, 55, 57, 60, 65, 69, 67, 65, 60, 57),
            arpeggio=True, fill=True, texture="arpeggio",
        ),
        _movement(
            "Trill storm", "Toccata trills",
            (43, 45, 43, 45, 46, 48, 46, 48, 50, 48, 50, 53, 55, 53, 55, 50),
            (79, 81, 79, 81, 82, 84, 82, 84, 86, 84, 86, 89, 91, 89, 91, 86),
            (67, 69, 67, 69, 70, 72, 70, 72, 74, 72, 74, 77, 79, 77, 79, 74),
            fill=True, texture="trills",
        ),
        _movement(
            "Climax", "Toccata climax",
            (43, 45, 46, 48, 50, 51, 53, 55, 43, 45, 46, 48, 50, 53, 55, 58),
            (79, 81, 82, 84, 86, 84, 82, 81, 79, 77, 75, 74, 72, 70, 69, 67),
            (55, 57, 58, 60, 62, 63, 65, 67, 69, 67, 65, 63, 62, 60, 58, 57),
            twin=True, climax=True, fill=True, texture="toccata",
        ),
    ),
}

# Edvard Grieg Peer Gynt suite material. Eight movements per track authored as
# compact `_movement(...)` records: `bass` is 16 bars, `lead`/`counter` are short
# motifs `_expand_movement` tiles to 128 eighths. Title paraphrases the
# "Morning Mood" (Morgenstemning) E-major horn theme opening; dungeon combines
# "Anitra's Dance" (D minor) with "Aase's Death" (B minor); ritual drives the
# "In the Hall of the Mountain King" B-minor theme through an accelerating
# staccato build (`climax` late) that crests on the final movements.
_MOUNTAIN_KING_SPECS: dict[str, tuple[dict[str, object], ...]] = {
    "title": (
        _movement(
            "Dawn", "Morning Mood (dawn)",
            (40, 40, 47, 47, 40, 40, 44, 44, 40, 40, 47, 47, 45, 44, 42, 40),
            (64, 64, 68, 66, 64, 63, 64, 66),
            (52, 52, 56, 54, 52, 51, 52, 54),
            full_band_from_bar=8, texture="siciliana",
        ),
        _movement(
            "Sunrise", "Morning Mood (sunrise)",
            (40, 45, 47, 44, 40, 45, 47, 42, 40, 45, 47, 44, 45, 44, 42, 40),
            (66, 68, 71, 73, 71, 68, 66, 64),
            (54, 56, 59, 61, 59, 56, 54, 52),
            texture="eighths",
        ),
        _movement(
            "Horn call", "Horn call",
            (40, 47, 44, 47, 40, 47, 45, 42, 40, 47, 44, 47, 45, 47, 44, 40),
            (71, 73, 75, 76, 75, 73, 71, 68),
            (59, 61, 63, 64, 63, 61, 59, 56),
            texture="ornate",
        ),
        _movement(
            "Meadow", "Meadow theme",
            (42, 42, 45, 45, 40, 40, 44, 44, 42, 42, 45, 45, 47, 45, 42, 40),
            (64, 66, 68, 71, 68, 66, 64, 63, 64, 68, 71, 73, 71, 68, 66, 64),
            (52, 54, 56, 59, 56, 54, 52, 51, 52, 56, 59, 61, 59, 56, 54, 52),
            texture="siciliana",
        ),
        _movement(
            "Pastoral", "Pastoral canon",
            (40, 44, 47, 44, 40, 44, 47, 45, 40, 44, 47, 44, 45, 47, 44, 40),
            (68, 71, 73, 75, 73, 71, 68, 66, 68, 71, 73, 76, 75, 73, 71, 68),
            (56, 59, 61, 63, 61, 59, 56, 54, 56, 59, 61, 64, 63, 61, 59, 56),
            texture="canon",
        ),
        _movement(
            "Birdsong", "Birdsong trills",
            (40, 45, 47, 45, 40, 45, 47, 44, 40, 45, 47, 45, 44, 42, 40, 40),
            (76, 75, 73, 71, 73, 75, 76, 78, 76, 75, 73, 71, 68, 66, 64, 63),
            (64, 63, 61, 59, 61, 63, 64, 66, 64, 63, 61, 59, 56, 54, 52, 51),
            fill=True, texture="trills",
        ),
        _movement(
            "Broad day", "Broad day",
            (40, 47, 40, 44, 45, 44, 42, 40, 40, 47, 40, 44, 47, 45, 44, 42),
            (64, 68, 71, 73, 75, 73, 71, 68, 66, 68, 71, 73, 71, 68, 66, 64),
            (52, 56, 59, 61, 63, 61, 59, 56, 54, 56, 59, 61, 59, 56, 54, 52),
            texture="eighths",
        ),
        _movement(
            "Noon", "Morning Mood (noon climax)",
            (40, 47, 44, 47, 45, 44, 42, 40, 40, 47, 44, 47, 45, 47, 44, 40),
            (68, 71, 73, 75, 76, 75, 73, 71, 68, 71, 73, 76, 78, 76, 75, 73),
            (56, 59, 61, 63, 64, 63, 61, 59, 56, 59, 61, 64, 66, 64, 63, 61),
            twin=True, climax=True, fill=True, texture="toccata",
        ),
    ),
    "dungeon": (
        _movement(
            "Anitra", "Anitra's Dance theme",
            (38, 38, 45, 45, 38, 38, 41, 41, 38, 38, 45, 45, 43, 41, 38, 36),
            (62, 65, 69, 74, 72, 69, 65, 62),
            (50, 53, 57, 62, 60, 57, 53, 50),
            full_band_from_bar=8, texture="sixteenths",
        ),
        _movement(
            "Anitra ornate", "Anitra's Dance (ornate)",
            (38, 41, 45, 41, 38, 41, 45, 43, 38, 41, 45, 41, 43, 41, 38, 36),
            (74, 72, 69, 65, 69, 72, 74, 77, 74, 72, 69, 65, 62, 65, 69, 72),
            (62, 60, 57, 53, 57, 60, 62, 65, 62, 60, 57, 53, 50, 53, 57, 60),
            arpeggio=True, texture="arpeggio",
        ),
        _movement(
            "Anitra staccato", "Anitra's Dance (staccato)",
            (38, 38, 41, 41, 45, 45, 41, 41, 38, 38, 41, 41, 43, 45, 41, 38),
            (62, 62, 65, 65, 69, 69, 65, 65, 62, 62, 65, 65, 67, 69, 65, 62),
            (50, 50, 53, 53, 57, 57, 53, 53, 50, 50, 53, 53, 55, 57, 53, 50),
            fill=True, texture="sixteenths",
        ),
        _movement(
            "Aase", "Aase's Death",
            (35, 35, 42, 42, 35, 35, 38, 38, 35, 35, 42, 42, 40, 38, 35, 34),
            (59, 62, 66, 67, 66, 62, 59, 58),
            (47, 50, 54, 55, 54, 50, 47, 46),
            texture="adagio",
        ),
        _movement(
            "Grief", "Aase's Death (grief)",
            (35, 42, 40, 38, 35, 42, 40, 38, 35, 42, 40, 38, 40, 38, 35, 35),
            (66, 64, 62, 59, 62, 64, 66, 67, 66, 64, 62, 59, 58, 57, 59, 62),
            (54, 52, 50, 47, 50, 52, 54, 55, 54, 52, 50, 47, 46, 45, 47, 50),
            texture="adagio",
        ),
        _movement(
            "Anitra return", "Anitra's Dance (return)",
            (38, 45, 41, 45, 38, 45, 41, 43, 38, 45, 41, 45, 43, 45, 41, 38),
            (69, 72, 74, 77, 74, 72, 69, 65, 69, 72, 74, 77, 79, 77, 74, 72),
            (57, 60, 62, 65, 62, 60, 57, 53, 57, 60, 62, 65, 67, 65, 62, 60),
            fill=True, texture="canon",
        ),
        _movement(
            "Aase crest", "Aase's Death (crest)",
            (35, 42, 38, 42, 35, 42, 38, 40, 35, 42, 38, 42, 40, 42, 38, 35),
            (59, 62, 66, 69, 71, 69, 66, 62, 59, 62, 66, 69, 71, 74, 71, 69),
            (47, 50, 54, 57, 59, 57, 54, 50, 47, 50, 54, 57, 59, 62, 59, 57),
            fill=True, texture="build",
        ),
        _movement(
            "Dusk", "Dungeon finale",
            (38, 41, 45, 48, 45, 41, 38, 36, 38, 41, 45, 48, 45, 43, 41, 38),
            (62, 65, 69, 74, 72, 69, 65, 62, 62, 65, 69, 74, 77, 74, 72, 69),
            (50, 53, 57, 62, 60, 57, 53, 50, 50, 53, 57, 62, 65, 62, 60, 57),
            twin=True, climax=True, fill=True, texture="toccata",
        ),
    ),
    "ritual": (
        _movement(
            "Theme", "Mountain King theme",
            (35, 37, 38, 40, 38, 35, 37, 38, 40, 42, 40, 38, 37, 35, 35, 35),
            (71, 73, 74, 76, 74, 71, 73, 74),
            (59, 61, 62, 64, 62, 59, 61, 62),
            full_band_from_bar=8, texture="eighths",
        ),
        _movement(
            "March", "Mountain King march",
            (35, 38, 40, 42, 35, 38, 40, 42, 35, 38, 40, 42, 40, 38, 37, 35),
            (71, 73, 74, 76, 78, 76, 74, 73, 71, 73, 74, 76, 74, 73, 71, 71),
            (59, 61, 62, 64, 66, 64, 62, 61, 59, 61, 62, 64, 62, 61, 59, 59),
            texture="sixteenths",
        ),
        _movement(
            "Faster", "Mountain King (faster)",
            (35, 35, 38, 38, 40, 40, 42, 42, 35, 35, 38, 38, 40, 40, 42, 43),
            (71, 74, 76, 78, 80, 78, 76, 74, 71, 74, 76, 78, 80, 82, 80, 78),
            (59, 62, 64, 66, 68, 66, 64, 62, 59, 62, 64, 66, 68, 70, 68, 66),
            fill=True, texture="sixteenths",
        ),
        _movement(
            "Climb", "Mountain King climb",
            (38, 38, 40, 40, 42, 42, 43, 43, 38, 38, 40, 40, 42, 42, 43, 45),
            (74, 76, 78, 80, 82, 80, 78, 76, 74, 76, 78, 80, 82, 83, 82, 80),
            (62, 64, 66, 68, 70, 68, 66, 64, 62, 64, 66, 68, 70, 71, 70, 68),
            texture="chromatic_canon",
        ),
        _movement(
            "Stall", "Mountain King stall",
            (35, 38, 40, 42, 43, 42, 40, 38, 35, 38, 40, 42, 43, 45, 43, 42),
            (76, 78, 80, 82, 83, 82, 80, 78, 76, 78, 80, 82, 83, 85, 83, 82),
            (64, 66, 68, 70, 71, 70, 68, 66, 64, 66, 68, 70, 71, 73, 71, 70),
            fill=True, texture="trills",
        ),
        _movement(
            "Pursuit", "Mountain King pursuit",
            (38, 41, 43, 45, 38, 41, 43, 45, 38, 41, 43, 45, 46, 45, 43, 41),
            (74, 77, 79, 80, 82, 80, 79, 77, 74, 77, 79, 80, 82, 84, 82, 80),
            (62, 65, 67, 68, 70, 68, 67, 65, 62, 65, 67, 68, 70, 72, 70, 68),
            fill=True, texture="sixteenths",
        ),
        _movement(
            "Frenzy", "Mountain King frenzy",
            (35, 37, 38, 40, 42, 40, 38, 37, 35, 37, 38, 40, 42, 43, 42, 40),
            (78, 80, 82, 83, 85, 83, 82, 80, 78, 80, 82, 83, 85, 86, 85, 83),
            (66, 68, 70, 71, 73, 71, 70, 68, 66, 68, 70, 71, 73, 74, 73, 71),
            fill=True, texture="trills",
        ),
        _movement(
            "Climax", "Hall of the Mountain King (climax)",
            (35, 38, 40, 42, 43, 45, 43, 42, 35, 38, 40, 42, 43, 45, 46, 47),
            (71, 74, 76, 78, 80, 82, 83, 85, 86, 85, 83, 82, 80, 78, 76, 74),
            (59, 62, 64, 66, 68, 70, 71, 73, 74, 73, 71, 70, 68, 66, 64, 62),
            twin=True, climax=True, arpeggio=True, fill=True, texture="toccata",
        ),
    ),
}

# Suite -> per-track compact movement specs. In T1 the two new suites aliased
# the Goldberg material; T2 replaces BACH_TOCCATA, T3 replaces MOUNTAIN_KING.
_SUITE_SPECS: dict[str, dict[str, tuple[dict[str, object], ...]]] = {
    "GOLDBERG": _MOVEMENT_SPECS,
    "BACH_TOCCATA": _BACH_TOCCATA_SPECS,
    "MOUNTAIN_KING": _MOUNTAIN_KING_SPECS,
}


# Movement texture -> baroque ornament applied to every lead note (richer set).
_ORNAMENT_TEXTURES: dict[str, str] = {
    "siciliana": "grace",
    "fughetta": "turn",
    "ornate": "turn",
    "quodlibet": "grace",
    "chromatic_canon": "mordent",
    "trills": "mordent",
    "arpeggio": "mordent",
    "toccata": "turn",
}
# Movement texture -> single leading ornament flourish for textures without a
# per-note ornament above. Together these cover all 24 movements exactly once.
_FALLBACK_ORNAMENTS: dict[str, str] = {
    "eighths": "grace",
    "sixteenths": "mordent",
    "cross_hand": "grace",
    "canon": "turn",
    "rhythmic_canon": "mordent",
    "alla_breve": "grace",
    "build": "mordent",
    "triplets": "grace",
    "adagio": "grace",
}
# Movement texture -> (percussion subdivision, volume) for the chip groove.
_CHIPTUNE_GROOVES: dict[str, tuple[int, float]] = {
    "adagio": (8, 0.14),
    "alla_breve": (8, 0.20),
    "cross_hand": (16, 0.20),
    "triplets": (12, 0.18),
    "arpeggio": (12, 0.16),
    "trills": (16, 0.16),
    "chromatic_canon": (12, 0.16),
    "toccata": (16, 0.22),
}
# Movement texture -> metal drum groove variant.
_METAL_GROOVES: dict[str, str] = {
    "adagio": "half_time",
    "alla_breve": "half_time",
    "build": "blast",
    "toccata": "blast",
    "trills": "blast",
}


def _movement_ornament(texture: str) -> str:
    """Pick the baroque ornament for a movement texture.

    Every known movement texture resolves to a real ornament: a per-note
    ornament from ``_ORNAMENT_TEXTURES`` when designated, otherwise a single
    leading flourish from ``_FALLBACK_ORNAMENTS`` so no movement is bare.
    """
    rich = _ORNAMENT_TEXTURES.get(texture)
    if rich is not None:
        return rich
    return _FALLBACK_ORNAMENTS.get(texture, "grace")


def _ornament_flourish(midi: float, sample_rate: int, ornament: str) -> list[int]:
    """Short deterministic leading ornament (<= 0.05 s) for one pitch."""
    if ornament == "none":
        return []
    return _baroque_ornament_lead(
        [float(midi)],
        0.04,
        sample_rate,
        ornament=ornament,
        waveform="pulse",
        duty=0.25,
        volume=0.14,
    )


def _stack_parts(parts: list[list[int]]) -> list[int]:
    """Mix a movement segment's voice parts (one spying point for tests)."""
    return _mix(*parts)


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
    groove: str = "double_kick",
    seed: int = 900,
) -> list[int]:
    """Metal kit: sixteenth hi-hat grid, double-kick, backbeat snare and fill.

    Every sixteenth subdivision gets a hi-hat, so the shared ``_overlay`` grid
    matches the chiptune subdivision. ``groove`` selects the kick/snare
    pattern (``double_kick`` eighth-note kick, ``half_time`` sparse adagio,
    ``blast`` doubled snare) and ``fill`` adds a sixteenth snare/tom run over
    the final bar.
    """
    total = max(1, int(beats * beat * sample_rate))
    out = [0] * total
    step_beats = 0.25
    steps = max(1, round(beats / step_beats))
    for s in range(steps):
        start = int(s * step_beats * beat * sample_rate)
        accent = 0.03 if s % 4 == 0 else 0.0
        _overlay(out, start, _metal_hat(sample_rate, seed=seed + s, volume=0.16 + accent))
        if groove == "half_time":
            kick = s % 4 == 0
            snare = s % 16 == 8
        elif groove == "blast":
            kick = s % 2 == 0
            snare = s % 4 == 2
        else:
            kick = s % 2 == 0
            snare = s % 8 == 4
        if kick:
            _overlay(out, start, _metal_kick(sample_rate, seed=seed + 1000 + s))
        if snare:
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
    """Sample offsets where each of the eight metal movements starts.

    ``tempo`` defaults to the title-track tempo so the bare contract call still
    returns usable boundaries; callers splitting a specific track pass its tempo.
    """
    rate = METAL_TEMPOS["title"] if tempo is None else int(tempo)
    beat = 60.0 / rate
    step = int(MOVEMENT_BARS * METAL_BEATS_PER_BAR * beat * sample_rate)
    return [i * step for i in range(len(MOVEMENTS))]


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
    """Sample offsets where each of a track's eight 16-bar movements starts."""
    if style == "chiptune":
        tempos, beats_per_bar = CHIPTUNE_TEMPOS, CHIPTUNE_BEATS_PER_BAR
    elif style == "metal":
        tempos, beats_per_bar = METAL_TEMPOS, METAL_BEATS_PER_BAR
    else:
        raise ValueError(f"unknown style: {style!r}")
    if track not in TRACKS:
        raise ValueError(f"unknown track: {track!r}")
    beat = 60.0 / tempos[track]
    step = int(MOVEMENT_BARS * beats_per_bar * beat * sample_rate)
    return [i * step for i in range(len(MOVEMENTS))]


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


def _baroque_ornament_lead(
    midis: list[float],
    duration: float,
    sample_rate: int,
    *,
    ornament: str = "none",
    waveform: str = "pulse",
    duty: float = 0.25,
    volume: float = 0.2,
) -> list[int]:
    """Lead line with short deterministic baroque ornaments.

    ``none`` plays each note once; ``grace`` slides a whole tone up into the
    note; ``mordent`` trills note/lower-neighbour/note; ``turn`` surrounds the
    note with upper and lower neighbours. Grace tones are capped at 0.04 s so
    ornaments stay cheap even at low test sample rates. Ornament time is
    reserved inside each note's ``duration`` (the main tone is shortened) and
    every note is trimmed/padded to exactly its own length, so an ornamented
    lead never renders longer than an unornamented one.
    """
    grace = min(0.04, max(0.02, duration * 0.5))
    tone_kwargs = {
        "waveform": waveform,
        "duty": duty,
        "volume": volume,
        "release": 0.02,
        "decay": 0.12,
    }
    note_len = max(1, int(duration * sample_rate))
    out: list[int] = []
    for midi in midis:
        base = _hz(midi)
        note: list[int] = []
        if ornament == "grace":
            note.extend(
                _sweep(
                    _hz(midi - 2),
                    base,
                    grace,
                    sample_rate,
                    waveform=waveform,
                    duty=duty,
                    volume=volume * 0.8,
                    release=0.01,
                )
            )
            note.extend(
                _tone([base], max(0.0, duration - grace), sample_rate, **tone_kwargs)
            )
        elif ornament == "mordent":
            note.extend(
                _tone(
                    [base], max(0.0, duration - 2 * grace), sample_rate, **tone_kwargs
                )
            )
            note.extend(_tone([_hz(midi - 1)], grace, sample_rate, **tone_kwargs))
            note.extend(_tone([base], grace, sample_rate, **tone_kwargs))
        elif ornament == "turn":
            note.extend(_tone([_hz(midi + 1)], grace, sample_rate, **tone_kwargs))
            note.extend(_tone([base], grace, sample_rate, **tone_kwargs))
            note.extend(_tone([_hz(midi - 1)], grace, sample_rate, **tone_kwargs))
            note.extend(
                _tone(
                    [base], max(0.0, duration - 3 * grace), sample_rate, **tone_kwargs
                )
            )
        else:
            note.extend(_tone([base], duration, sample_rate, **tone_kwargs))
        out.extend(_fit(note, note_len))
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


def _apply_movement_dynamics(
    samples: list[int],
    bars: int,
    beat: float,
    sample_rate: int,
    *,
    gains: list[float] | tuple[float, ...] | None = None,
    beats_per_bar: int = 4,
    bars_per_movement: int = MOVEMENT_BARS,
) -> list[int]:
    """Shape each movement by its gain, with a gentle intra-movement swell.

    ``gains`` holds one value per movement (the per-track ``_MOVEMENT_GAINS``);
    each bar additionally ramps from 82% to 100% of the movement gain so per-bar
    RMS varies while the whole movement still follows its dynamic arc.
    """
    out = list(samples)
    bar_len = int(beats_per_bar * beat * sample_rate)
    movement_count = max(1, math.ceil(bars / bars_per_movement))
    if gains is None:
        curve = [(0.60, 0.75, 0.90, 1.05)[i % 4] for i in range(movement_count)]
    else:
        curve = [float(gains[i % len(gains)]) for i in range(movement_count)]
    for movement in range(movement_count):
        gain = curve[movement]
        first_bar = movement * bars_per_movement
        last_bar = min(bars, first_bar + bars_per_movement)
        span = max(1, last_bar - first_bar - 1)
        for bar in range(first_bar, last_bar):
            bar_gain = gain * (0.82 + 0.18 * ((bar - first_bar) / span))
            start = bar * bar_len
            end = min(len(out), start + bar_len)
            for i in range(start, end):
                out[i] = int(out[i] * bar_gain)
    return out


def _chiptune_section(
    movement: str,
    data: dict[str, object],
    beat: float,
    sample_rate: int,
    *,
    track: str,
    seed: int,
) -> list[int]:
    """Render one 16-bar movement with the baroque chip palette.

    Every movement carries its own ``data["bass"]`` on the warm triangle bass,
    its own lead and its explicit ``data["counter"]`` on the plucked dual-pulse
    harpsichord, plus a light sixteenth percussion grid. Title paraphrases the
    Aria in eighths; dungeon drives sixteenth counterpoint (``leads * 2``);
    ritual plays the toccata in sixteenths with an optional fifth twin.

    A movement record may set ``full_band_from_bar`` for a sparse intro: bars
    before that split render the lead over a quiet bass only, then the full
    stack enters. Title M1 uses an 8-bar solo Aria intro.
    """
    leads = [float(midi) for midi in data["leads"]]  # type: ignore[union-attr]
    bass_notes = [float(note) for note in data["bass"]]  # type: ignore[union-attr]
    counter = [float(midi) for midi in data["counter"]]  # type: ignore[union-attr]
    twin = bool(data["twin"])
    fill = bool(data["fill"])
    texture = str(data["texture"])
    ornament = _movement_ornament(texture)
    rich = texture in _ORNAMENT_TEXTURES
    split = int(data.get("full_band_from_bar", 0) or 0)  # type: ignore[arg-type]
    subdivision, percussion_volume = _CHIPTUNE_GROOVES.get(
        texture, (PERCUSSION_SUBDIVISION, 0.18)
    )

    def _segment(start_bar: int, end_bar: int, full: bool) -> list[int]:
        seg_leads = leads[start_bar * 8 : end_bar * 8]
        seg_counter = counter[start_bar * 8 : end_bar * 8]
        seg_bass = bass_notes[start_bar:end_bar]
        seg_beats = (end_bar - start_bar) * CHIPTUNE_BEATS_PER_BAR
        bass_volume = 0.26 if full else 0.16
        parts: list[list[int]] = [
            _triangle_bass(seg_bass, beat, sample_rate, volume=bass_volume)
        ]
        if track == "title":
            if rich:
                lead = _baroque_ornament_lead(
                    seg_leads,
                    beat * 0.5,
                    sample_rate,
                    ornament=ornament,
                    waveform="pulse",
                    duty=0.25,
                    volume=0.18,
                )
            else:
                lead = _harpsichord(seg_leads, beat * 0.5, sample_rate)
        else:
            sixteenth = [midi for midi in seg_leads for _ in range(2)]
            if rich:
                lead = _baroque_ornament_lead(
                    sixteenth,
                    beat * 0.25,
                    sample_rate,
                    ornament=ornament,
                    waveform="pulse",
                    duty=0.25,
                    volume=0.18,
                )
            else:
                lead = _harpsichord(sixteenth, beat * 0.25, sample_rate)
        if start_bar == 0 and not rich:
            lead = _mix(lead, _ornament_flourish(seg_leads[0], sample_rate, ornament))
        parts.append(lead)
        if full:
            if track == "title":
                parts.append(_harpsichord(seg_counter, beat * 0.5, sample_rate, volume=0.12))
            else:
                counter16 = [midi for midi in seg_counter for _ in range(2)]
                parts.append(
                    _harpsichord(counter16, beat * 0.25, sample_rate, volume=0.12)
                )
                if twin:
                    parts.append(
                        _harpsichord(
                            [midi + 7.0 for midi in sixteenth],
                            beat * 0.25,
                            sample_rate,
                            volume=0.12,
                        )
                    )
            parts.append(
                _percussion(
                    seg_beats,
                    beat,
                    sample_rate,
                    subdivision=subdivision,
                    volume=percussion_volume,
                    fill=fill,
                    seed=seed,
                )
            )
        return _stack_parts(parts)

    slot = int(MOVEMENT_BARS * CHIPTUNE_BEATS_PER_BAR * beat * sample_rate)
    if split:
        audio = _segment(0, split, False) + _segment(split, MOVEMENT_BARS, True)
    else:
        audio = _segment(0, MOVEMENT_BARS, True)
    return _fit(audio, slot)


def _chiptune_suite(
    track: str, sample_rate: int, suite: str = DEFAULT_SUITE
) -> array.array:
    """Render the 128-bar Goldberg suite, capped synth then resampled.

    Movements synthesize at ``min(sample_rate, CHIPTUNE_SYNTH_RATE_CAP)`` to bound
    CPU, then the buffer is linearly resampled to the exact requested length.
    """
    tempo = CHIPTUNE_TEMPOS[track]
    beat = 60.0 / tempo
    target_total = int(CHIPTUNE_BARS * CHIPTUNE_BEATS_PER_BAR * beat * sample_rate)
    synth_rate = min(int(sample_rate), CHIPTUNE_SYNTH_RATE_CAP)
    synth_total = int(CHIPTUNE_BARS * CHIPTUNE_BEATS_PER_BAR * beat * synth_rate)
    offsets = track_section_offsets("chiptune", track, synth_rate)
    arrangement = suite_arrangement(suite, track)
    buffer = [0] * synth_total
    for index, movement in enumerate(MOVEMENTS):
        start = offsets[index]
        end = offsets[index + 1] if index + 1 < len(offsets) else synth_total
        audio = _chiptune_section(
            movement,
            arrangement[movement],
            beat,
            synth_rate,
            track=track,
            seed=100 + index,
        )
        _overlay(buffer, start, _fit(audio, end - start))
    buffer = _apply_movement_dynamics(
        buffer, CHIPTUNE_BARS, beat, synth_rate, gains=_MOVEMENT_GAINS[track]
    )
    fade = max(1, int(0.01 * synth_rate))
    for i in range(min(fade, len(buffer))):
        scale = i / fade
        buffer[i] = int(buffer[i] * scale)
        buffer[-1 - i] = int(buffer[-1 - i] * scale)
    return _clamp(_linear_resample(buffer, target_total))


def _chiptune_title(
    sample_rate: int, suite: str = DEFAULT_SUITE
) -> array.array:
    return _chiptune_suite("title", sample_rate, suite)


def _chiptune_dungeon(
    sample_rate: int, suite: str = DEFAULT_SUITE
) -> array.array:
    return _chiptune_suite("dungeon", sample_rate, suite)


def _chiptune_ritual(
    sample_rate: int, suite: str = DEFAULT_SUITE
) -> array.array:
    return _chiptune_suite("ritual", sample_rate, suite)


def _metal_section(
    movement: str,
    roots: list[float],
    lead_midis: list[float],
    beat: float,
    sample_rate: int,
    drive: float,
    *,
    counter_notes: list[float] | None = None,
    bass_notes: list[float] | None = None,
    twin_lead: bool = False,
    climax: bool = False,
    fill: bool = False,
    clean_arpeggio: bool = False,
    palm_mute: bool | None = None,
    seed: int = 900,
    texture: str = "eighths",
    full_band_from_bar: int = 0,
) -> list[int]:
    """Four-plus metal voices: guitar, lead, counter, bass, rhythm, drums.

    The movement flags replace the old A/A2/B/C branches: ``climax`` selects the
    slide lead and a sixteenth arpeggio; ``fill`` deepens the lead vibrato and
    adds the drum fill; ``twin_lead`` adds a parallel lead a fifth up for the
    Variation 29 toccata. ``counter_notes`` is the movement's explicit counter
    line (rendered through ``_counter_melody``), while ``bass_notes`` optionally
    replaces the roots-derived gallop with one note per bar. ``texture`` picks a
    baroque ornament for ornate movements and a drum groove variant; ``seed``
    derives the kit from the movement index. ``full_band_from_bar`` gives a
    sparse intro: bars before it play the lead over a quiet bass only.
    """
    palm = False if palm_mute is None else palm_mute
    ornament = _movement_ornament(texture)
    rich = texture in _ORNAMENT_TEXTURES
    groove = _METAL_GROOVES.get(texture, "double_kick")
    lead_notes = [float(midi) for midi in lead_midis]
    counter_source = [float(midi) for midi in (counter_notes or lead_midis)]
    bar_bass = [float(note) for note in bass_notes] if bass_notes else None
    split = int(full_band_from_bar or 0)

    def _segment(start_bar: int, end_bar: int, full: bool) -> list[int]:
        seg_roots = roots[start_bar * METAL_BEATS_PER_BAR : end_bar * METAL_BEATS_PER_BAR]
        seg_leads = lead_notes[start_bar * 8 : end_bar * 8]
        seg_counter = counter_source[start_bar * 8 : end_bar * 8]
        seg_bass = bar_bass[start_bar:end_bar] if bar_bass is not None else None
        seg_bar_roots = seg_roots[::METAL_BEATS_PER_BAR]
        parts: list[list[int]] = []
        if full:
            guitar: list[int] = []
            for root in seg_roots:
                guitar.extend(
                    _power_chord(root, beat, sample_rate, drive=drive, palm_muted=palm)
                )
            parts.append(guitar)
        if climax:
            lead = _slide_lead(seg_leads, beat * 0.5, sample_rate, volume=0.18)
        elif rich:
            lead = _baroque_ornament_lead(
                seg_leads,
                beat * 0.5,
                sample_rate,
                ornament=ornament,
                waveform="pulse",
                duty=0.25,
                volume=0.18,
            )
        else:
            lead = _detuned_lead(
                seg_leads,
                beat * 0.5,
                sample_rate,
                volume=0.18,
                vibrato_hz=5.5 if fill else 4.0,
                vibrato_depth=0.012 if fill else 0.006,
            )
        if start_bar == 0 and (not rich or climax):
            lead = _mix(lead, _ornament_flourish(seg_leads[0], sample_rate, ornament))
        parts.append(lead)
        if full:
            parts.append(
                _counter_melody(
                    seg_counter,
                    beat * 0.5,
                    sample_rate,
                    intervals=(3, 4),
                    waveform="pulse",
                    volume=0.09,
                )
            )
        bass_volume = 0.18 if full else 0.12
        if seg_bass is not None:
            bass: list[int] = []
            half_bar = beat * METAL_BEATS_PER_BAR * 0.5
            for index, note in enumerate(seg_bass):
                high = note + (12 if index % 2 else 0)
                bass.extend(
                    _electric_bass([high], half_bar, sample_rate, volume=bass_volume)
                )
                bass.extend(
                    _electric_bass(
                        [note], half_bar, sample_rate, volume=bass_volume * 0.85
                    )
                )
        else:
            bass = _gallop_bass(seg_roots, beat, sample_rate, volume=bass_volume)
        parts.append(bass)
        if full:
            parts.append(
                _chord_rhythm(
                    seg_bar_roots,
                    beat,
                    sample_rate,
                    beats_per_bar=METAL_BEATS_PER_BAR,
                    triad=(0, 7, 12),
                    waveform="saw",
                    duty=0.5,
                    volume=0.09,
                )
            )
            parts.append(
                _metal_drums(
                    len(seg_roots), beat, sample_rate, fill=fill, groove=groove, seed=seed
                )
            )
            if twin_lead:
                parts.append(
                    _detuned_lead(
                        [midi + 7 for midi in seg_leads],
                        beat * 0.5,
                        sample_rate,
                        volume=0.12,
                        detune_cents=11.0,
                        vibrato_hz=6.0,
                        vibrato_depth=0.010,
                    )
                )
            if clean_arpeggio or climax:
                parts.append(_arpeggio(seg_bar_roots, beat, sample_rate, volume=0.13))
        return _stack_parts(parts)

    slot = int(MOVEMENT_BARS * METAL_BEATS_PER_BAR * beat * sample_rate)
    if split:
        audio = _segment(0, split, False) + _segment(split, MOVEMENT_BARS, True)
    else:
        audio = _segment(0, MOVEMENT_BARS, True)
    return _fit(audio, slot)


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


def _metal_suite(
    track: str,
    arrangement: dict[str, dict[str, object]],
    drive: float,
    sample_rate: int,
) -> array.array:
    """Render the 128-bar Goldberg suite, capped-rate synth then resampled.

    Movement synthesis and crash/dynamics run at ``min(sample_rate,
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
    for index, movement in enumerate(MOVEMENTS):
        data = arrangement[movement]
        start = offsets[index]
        end = offsets[index + 1] if index + 1 < len(offsets) else synth_total
        audio = _metal_section(
            movement,
            data["roots"],  # type: ignore[arg-type]
            data["leads"],  # type: ignore[arg-type]
            beat,
            synth_rate,
            drive,
            counter_notes=data["counter"],  # type: ignore[arg-type]
            bass_notes=data["bass"] if track == "title" else None,  # type: ignore[arg-type]
            twin_lead=bool(data["twin"]),
            climax=bool(data["climax"]),
            fill=bool(data["fill"]),
            clean_arpeggio=(track == "title" or bool(data["arpeggio"])),
            palm_mute=(track == "dungeon"),
            seed=900 + index * 37,
            texture=str(data["texture"]),
            full_band_from_bar=int(data["full_band_from_bar"]),
        )
        _overlay(buffer, start, _fit(audio, end - start))
    buffer = _apply_movement_dynamics(
        buffer, METAL_BARS, beat, synth_rate, gains=_MOVEMENT_GAINS[track]
    )
    for offset in offsets:
        _overlay(buffer, offset, crash)
    return _clamp(_linear_resample(buffer, target_total))


def _tile_motif(values: object, length: int) -> list[float]:
    """Tile a short motif to exactly ``length`` floats."""
    motif = [float(value) for value in values]  # type: ignore[union-attr]
    return [motif[i % len(motif)] for i in range(length)]


def _expand_movement(spec: dict[str, object]) -> dict[str, object]:
    """Expand a compact movement spec into the full 128-bar record."""
    bass = [float(note) for note in spec["bass"]]  # type: ignore[union-attr]
    roots = [note for note in bass for _ in range(METAL_BEATS_PER_BAR)]
    eighths = MOVEMENT_BEATS * 2
    return {
        "variation": str(spec["variation"]),
        "name": str(spec["name"]),
        "roots": roots,
        "leads": _tile_motif(spec["lead"], eighths),
        "bass": bass,
        "counter": _tile_motif(spec["counter"], eighths),
        "twin": bool(spec["twin"]),
        "climax": bool(spec["climax"]),
        "arpeggio": bool(spec["arpeggio"]),
        "fill": bool(spec["fill"]),
        "texture": str(spec["texture"]),
        "full_band_from_bar": int(spec["full_band_from_bar"]),
    }


def suite_arrangement(
    suite: str, track: str
) -> dict[str, dict[str, object]]:
    """Explicit movement note data for one suite/track pair.

    Each movement carries ``roots`` (one per beat, 64), ``leads`` (one per eighth,
    128), ``bass`` (one per bar, 16), an independent ``counter`` line (128) and
    the ``twin``/``climax``/``arpeggio``/``fill``/``texture`` flags.
    """
    if suite not in SUITES:
        raise ValueError(f"unknown suite: {suite!r}")
    if track not in TRACKS:
        raise ValueError(f"unknown track: {track!r}")
    return {
        movement: _expand_movement(spec)
        for movement, spec in zip(MOVEMENTS, _SUITE_SPECS[suite][track])
    }


def goldberg_arrangement(track: str) -> dict[str, dict[str, object]]:
    """Explicit J.S. Bach Goldberg Variations note data for the eight movements.

    Each movement carries ``roots`` (one per beat, 64), ``leads`` (one per eighth,
    128), ``bass`` (one per bar, 16), an independent ``counter`` line (128) and
    the ``twin``/``climax``/``arpeggio``/``fill``/``texture`` flags. The title
    paraphrases the Aria over the descending ground bass; the dungeon combines the
    syncopated sixteenth counterpoint of Variation 1 with Variation 4; the ritual
    drives Variation 5 scalar runs and the Variation 29 toccata with twin leads.
    """
    return suite_arrangement(DEFAULT_SUITE, track)


def _metal_title(
    sample_rate: int, suite: str = DEFAULT_SUITE
) -> array.array:
    return _metal_suite(
        "title", suite_arrangement(suite, "title"), drive=1.8, sample_rate=sample_rate
    )


def _metal_dungeon(
    sample_rate: int, suite: str = DEFAULT_SUITE
) -> array.array:
    return _metal_suite(
        "dungeon",
        suite_arrangement(suite, "dungeon"),
        drive=1.6,
        sample_rate=sample_rate,
    )


def _metal_ritual(
    sample_rate: int, suite: str = DEFAULT_SUITE
) -> array.array:
    return _metal_suite(
        "ritual", suite_arrangement(suite, "ritual"), drive=1.9, sample_rate=sample_rate
    )


def _build_track(
    suite: str, style: str, track: str, sample_rate: int
) -> array.array:
    if style == "chiptune":
        if track == "title":
            return _chiptune_title(sample_rate, suite)
        if track == "dungeon":
            return _chiptune_dungeon(sample_rate, suite)
        return _chiptune_ritual(sample_rate, suite)
    if track == "title":
        return _metal_title(sample_rate, suite)
    if track == "dungeon":
        return _metal_dungeon(sample_rate, suite)
    return _metal_ritual(sample_rate, suite)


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
    elif name == "room_jump":
        hop = _melody(
            [60, 67, 72, 79], 0.032, sample_rate, waveform="triangle", volume=0.32, release=0.02
        )
        whoosh = _sweep(220.0, 660.0, 0.13, sample_rate, "pulse", duty=0.25, volume=0.18)
        samples = _mix(hop, whoosh)
    elif name == "footstep":
        thud = _sweep(155.0, 82.0, 0.036, sample_rate, "triangle", volume=0.15, attack=0.002, release=0.018)
        tap = _noise_burst(0.026, sample_rate, seed=31, volume=0.09, attack=0.001, release=0.012, decay=2.2)
        samples = _mix(thud, tap)
    else:
        raise ValueError(f"unknown sound effect: {name!r}")
    return _clamp(samples)


def synth_track(
    style: str,
    track: str,
    sample_rate: int = SAMPLE_RATE,
    *,
    suite: str = DEFAULT_SUITE,
) -> array.array:
    """Render a soundtrack loop to mono signed-16-bit PCM, caching by parameters.

    The returned ``array.array`` may be the cached instance shared with all callers,
    so treat it as read-only; mutate a copy if you need to modify samples.
    """
    if suite not in SUITES:
        raise ValueError(f"unknown suite: {suite!r}")
    if style not in STYLES:
        raise ValueError(f"unknown style: {style!r}")
    if track not in TRACKS:
        raise ValueError(f"unknown track: {track!r}")
    sample_rate = int(sample_rate)
    key = (suite, style, track, sample_rate)
    with _TRACK_LOCK:
        cached = _TRACK_CACHE.get(key)
        if cached is not None:
            return cached
        samples = _build_track(suite, style, track, sample_rate)
        _TRACK_CACHE[key] = samples
        return samples


def _source_digest() -> bytes:
    """SHA-256 of this module's source, cached; ``b""`` when unavailable."""
    global _SOURCE_DIGEST
    if _SOURCE_DIGEST is None:
        try:
            _SOURCE_DIGEST = hashlib.sha256(Path(__file__).read_bytes()).digest()
        except OSError:
            _SOURCE_DIGEST = b""
    return _SOURCE_DIGEST


def _disk_entry_paths(
    suite: str, style: str, track: str, sample_rate: int, cache_dir: Path
) -> tuple[Path, Path]:
    """Content-addressed ``(<key>.pcm, <key>.json)`` paths for one track."""
    payload = (
        _source_digest()
        + suite.encode("utf-8")
        + b"\x00"
        + style.encode("utf-8")
        + b"\x00"
        + track.encode("utf-8")
        + b"\x00"
        + str(int(sample_rate)).encode("ascii")
    )
    key = hashlib.sha256(payload).hexdigest()
    return cache_dir / f"{key}.pcm", cache_dir / f"{key}.json"


def _assets_enabled(
    sample_rate: int, cache_dir: Path | None, asset_dir: Path | None
) -> bool:
    """Whether pre-baked assets should be consulted for this request.

    An explicit ``asset_dir`` always opts in. Otherwise assets are only tried
    for the production rate with the default cache dir, so custom-rate or
    custom-cache callers (tests, low-rate previews) keep the pure synth path.
    """
    if asset_dir is not None:
        return True
    return int(sample_rate) == SAMPLE_RATE and cache_dir == DEFAULT_CACHE_DIR


def _load_track_asset(
    suite: str,
    style: str,
    track: str,
    sample_rate: int,
    asset_dir: Path | None = None,
) -> array.array | None:
    """Load a pre-baked WAV described by ``manifest.json``; ``None`` on any miss.

    Validation covers the manifest format, rate/channels/width, the current
    ``source_sha256`` (stale), entry presence, file existence and frame count.
    The per-file ``sha256`` is intentionally not re-hashed here: the hot load
    path must stay well under the synthesis budget. Never raises.
    """
    root = ASSETS_AUDIO_DIR if asset_dir is None else asset_dir
    try:
        manifest = json.loads((root / MANIFEST_NAME).read_text(encoding="utf-8"))
        if not isinstance(manifest, dict):
            return None
        if int(manifest.get("format", -1)) != ASSET_FORMAT:
            return None
        if int(manifest.get("sample_rate", -1)) != int(sample_rate):
            return None
        if int(manifest.get("channels", -1)) != 1:
            return None
        if int(manifest.get("sample_width", -1)) != 2:
            return None
        if manifest.get("source_sha256") != _source_digest().hex():
            return None
        entries = manifest.get("entries")
        if not isinstance(entries, dict):
            return None
        entry = entries.get(f"{suite}/{style}/{track}")
        if not isinstance(entry, dict):
            return None
        name = entry.get("file")
        if not isinstance(name, str) or not name:
            return None
        nframes = int(entry.get("nframes", 0))
        if nframes <= 0:
            return None
        asset_path = root / name
        if asset_path.suffix.lower() == ".ogg":
            if pygame is None:
                return None
            did_init = False
            if not pygame.mixer.get_init():
                pygame.mixer.init(frequency=int(sample_rate), size=-16, channels=1, buffer=512)
                did_init = True
            try:
                mixer_info = pygame.mixer.get_init()
                if not mixer_info or mixer_info[0] != int(sample_rate):
                    return None
                snd = pygame.mixer.Sound(file=str(asset_path))
                raw = snd.get_raw()
                samples = array.array("h")
                samples.frombytes(raw)
                channels = mixer_info[2]
                if channels > 1:
                    samples = samples[::channels]
                if abs(len(samples) - nframes) > 2:
                    return None
                if len(samples) > nframes:
                    del samples[nframes:]
                elif len(samples) < nframes:
                    samples.extend([0] * (nframes - len(samples)))
                return samples
            finally:
                if did_init:
                    pygame.mixer.quit()
        with wave.open(str(asset_path), "rb") as handle:
            if handle.getframerate() != int(sample_rate):
                return None
            if handle.getnchannels() != 1 or handle.getsampwidth() != 2:
                return None
            if handle.getnframes() != nframes:
                return None
            blob = handle.readframes(nframes)
        if len(blob) != nframes * 2:
            return None
        samples = array.array("h")
        samples.frombytes(blob)
        if sys.byteorder != "little":
            samples.byteswap()
        if len(samples) != nframes:
            return None
        return samples
    except (OSError, ValueError, TypeError, KeyError, EOFError, wave.Error):
        return None


def _load_track_disk(
    suite: str, style: str, track: str, sample_rate: int, cache_dir: Path | None
) -> array.array | None:
    """Load and validate a cached track; ``None`` on any mismatch or IO error."""
    if cache_dir is None:
        return None
    try:
        pcm_path, header_path = _disk_entry_paths(
            suite, style, track, sample_rate, cache_dir
        )
        header = json.loads(header_path.read_text(encoding="utf-8"))
        if not isinstance(header, dict):
            return None
        if header.get("suite") != suite:
            return None
        if header.get("style") != style or header.get("track") != track:
            return None
        if int(header.get("sample_rate", -1)) != int(sample_rate):
            return None
        if header.get("source_sha256") != _source_digest().hex():
            return None
        n_samples = int(header.get("n_samples", 0))
        if n_samples <= 0:
            return None
        blob = pcm_path.read_bytes()
        if len(blob) != n_samples * 2:
            return None
        samples = array.array("h")
        samples.frombytes(blob)
        if sys.byteorder != "little":
            samples.byteswap()
        if len(samples) != n_samples:
            return None
        return samples
    except (OSError, ValueError, TypeError):
        return None


def _store_track_disk(
    suite: str,
    style: str,
    track: str,
    sample_rate: int,
    samples: array.array,
    cache_dir: Path | None,
) -> None:
    """Atomically persist a track; cache IO is best-effort and never raises."""
    if cache_dir is None:
        return
    try:
        pcm_path, header_path = _disk_entry_paths(
            suite, style, track, sample_rate, cache_dir
        )
        cache_dir.mkdir(parents=True, exist_ok=True)
        raw = array.array("h", samples)
        if sys.byteorder != "little":
            raw.byteswap()
        pcm_tmp = pcm_path.with_name(pcm_path.name + ".tmp")
        pcm_tmp.write_bytes(raw.tobytes())
        os.replace(pcm_tmp, pcm_path)
        header = {
            "suite": suite,
            "style": style,
            "track": track,
            "sample_rate": int(sample_rate),
            "n_samples": len(samples),
            "source_sha256": _source_digest().hex(),
        }
        header_tmp = header_path.with_name(header_path.name + ".tmp")
        header_tmp.write_text(json.dumps(header), encoding="utf-8")
        os.replace(header_tmp, header_path)
    except (OSError, ValueError, TypeError):
        return


def preload_track(
    style: str,
    track: str,
    sample_rate: int = SAMPLE_RATE,
    cache_dir: Path | None = DEFAULT_CACHE_DIR,
    *,
    suite: str = DEFAULT_SUITE,
    asset_dir: Path | None = None,
) -> array.array:
    """Return a track from memory, else the asset, else the disk cache, else synth.

    Only the requested key's critical section is held, so concurrent batches
    interleave per key instead of blocking on a whole run.
    """
    if suite not in SUITES:
        raise ValueError(f"unknown suite: {suite!r}")
    if style not in STYLES:
        raise ValueError(f"unknown style: {style!r}")
    if track not in TRACKS:
        raise ValueError(f"unknown track: {track!r}")
    sample_rate = int(sample_rate)
    key = (suite, style, track, sample_rate)
    with _TRACK_LOCK:
        cached = _TRACK_CACHE.get(key)
        if cached is not None:
            return cached
        if _assets_enabled(sample_rate, cache_dir, asset_dir):
            samples = _load_track_asset(suite, style, track, sample_rate, asset_dir)
            if samples is not None:
                _TRACK_CACHE[key] = samples
                return samples
        samples = _load_track_disk(suite, style, track, sample_rate, cache_dir)
        if samples is not None:
            _TRACK_CACHE[key] = samples
            return samples
        samples = _build_track(suite, style, track, sample_rate)
        _TRACK_CACHE[key] = samples
        _store_track_disk(suite, style, track, sample_rate, samples, cache_dir)
        return samples


def preload_all_tracks(
    sample_rate: int = SAMPLE_RATE,
    cache_dir: Path | None = DEFAULT_CACHE_DIR,
    priority: (
        tuple[str, str]
        | tuple[str, str, str]
        | Callable[[], tuple[str, str] | tuple[str, str, str] | None]
        | None
    ) = None,
    *,
    asset_dir: Path | None = None,
) -> list[tuple[str, str, str, int]]:
    """Warm every ``SUITES x STYLES x TRACKS`` track, live priority combo first.

    ``priority`` is a ``(suite, style, track)`` tuple, a legacy ``(style, track)``
    tuple meaning ``GOLDBERG``, or a zero-argument callable re-evaluated before
    each key, so a live suite/style/track change jumps the queue. Keys already in
    memory are skipped. Returns the ``(suite, style, track, sample_rate)`` keys
    warmed this call.
    """
    sample_rate = int(sample_rate)
    completed: list[tuple[str, str, str, int]] = []
    scheduled: set[tuple[str, str, str]] = set()

    def _priority_key() -> tuple[str, str, str] | None:
        candidate = priority() if callable(priority) else priority
        if not isinstance(candidate, tuple):
            return None
        if len(candidate) == 2:
            suite = DEFAULT_SUITE
            style, track = candidate
        elif len(candidate) == 3:
            suite, style, track = candidate
        else:
            return None
        if suite in SUITES and style in STYLES and track in TRACKS:
            return (suite, style, track)
        return None

    def _take(key: tuple[str, str, str]) -> None:
        suite, style, track = key
        scheduled.add(key)
        if (suite, style, track, sample_rate) in _TRACK_CACHE:
            return
        preload_track(
            style, track, sample_rate, cache_dir, suite=suite, asset_dir=asset_dir
        )
        completed.append((suite, style, track, sample_rate))

    for _ in range(len(SUITES) * len(STYLES) * len(TRACKS)):
        key = _priority_key()
        if key is None or key in scheduled:
            break
        _take(key)

    for suite in SUITES:
        for style in STYLES:
            for track in TRACKS:
                key = (suite, style, track)
                if key in scheduled:
                    continue
                jump = _priority_key()
                if jump is not None and jump not in scheduled:
                    _take(jump)
                    if key in scheduled:
                        continue
                _take(key)

    return completed


def synth_combo_step(level: int, sample_rate: int = SAMPLE_RATE) -> array.array:
    """Render a short pitch-escalating chime for a combo step-up.

    ``level`` is clamped to 1..7; each step raises the fundamental pitch by a
    whole tone from A4, so higher levels have a higher peak pitch. Uses only the
    standard library and returns mono signed-16-bit PCM.
    """
    level = max(1, min(7, int(level)))
    midi = 69 + (level - 1) * 2
    sample_rate = int(sample_rate)
    samples = _tone(
        [_hz(midi)],
        0.09,
        sample_rate,
        waveform="triangle",
        volume=0.30,
        release=0.03,
    )
    return _clamp(samples)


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

    def __init__(
        self,
        *,
        muted: bool = False,
        style: str = "chiptune",
        suite: str = DEFAULT_SUITE,
        defer_missing_tracks: bool = False,
        track_sample_rate: int = SAMPLE_RATE,
        asset_dir: Path | None = None,
    ) -> None:
        if style not in STYLES:
            raise ValueError(f"unknown style: {style!r}")
        if suite not in SUITES:
            raise ValueError(f"unknown suite: {suite!r}")
        self.muted = bool(muted)
        self.music_volume: float = 1.0
        self.sfx_volume: float = 1.0
        self._style = style
        self._suite = suite
        self._defer_missing_tracks = bool(defer_missing_tracks)
        self._track_sample_rate = int(track_sample_rate)
        self._asset_dir = Path(asset_dir) if asset_dir is not None else None
        self._enabled = False
        self._current_track: str | None = None
        self._playing: pygame.mixer.Sound | None = None
        self._music_channel: pygame.mixer.Channel | None = None
        self._sfx_sounds: dict[str, pygame.mixer.Sound] = {}
        self._combo_sounds: dict[int, pygame.mixer.Sound] = {}
        self._track_sounds: dict[tuple[str, str, str], pygame.mixer.Sound] = {}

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
    def suite(self) -> str:
        return self._suite

    @property
    def current_track(self) -> str | None:
        return self._current_track

    def init(self) -> None:
        self._stop_loop()
        self._enabled = False
        self._music_channel = None
        self._playing = None
        self._sfx_sounds = {}
        self._combo_sounds = {}
        self._track_sounds = {}
        try:
            if not pygame.get_init():
                pygame.init()
            if pygame.mixer.get_init() != (SAMPLE_RATE, -16, 1):
                if pygame.mixer.get_init() is not None:
                    pygame.mixer.quit()
                pygame.mixer.init(frequency=SAMPLE_RATE, size=-16, channels=1, buffer=2048)
            pygame.mixer.set_num_channels(16)
            pygame.mixer.set_reserved(1)
            music_channel = pygame.mixer.Channel(0)
            sfx_sounds = {name: self._to_sound(synth_sfx(name)) for name in SFX_NAMES}
        except pygame.error:
            self._enabled = False
            self._music_channel = None
            self._playing = None
            self._sfx_sounds = {}
            self._combo_sounds = {}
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
        if was_playing:
            self._start_current()

    def cycle_style(self) -> str:
        index = STYLES.index(self._style)
        new_style = STYLES[(index + 1) % len(STYLES)]
        self.set_style(new_style)
        return new_style

    def set_suite(self, suite: str) -> None:
        if suite not in SUITES:
            raise ValueError(f"unknown suite: {suite!r}")
        if suite == self._suite:
            return
        was_playing = self._playing is not None
        if was_playing:
            self._stop_loop()
        self._suite = suite
        if was_playing:
            self._start_current()

    def cycle_suite(self) -> str:
        index = SUITES.index(self._suite)
        new_suite = SUITES[(index + 1) % len(SUITES)]
        self.set_suite(new_suite)
        return new_suite

    def set_music_volume(self, volume: float) -> None:
        self.music_volume = max(0.0, min(1.0, float(volume)))
        channel = self._music_channel
        if channel is None or not self._enabled:
            return
        try:
            if pygame.mixer.get_init() is None:
                return
            channel.set_volume(self.music_volume)
        except pygame.error:
            self._enabled = False

    def set_sfx_volume(self, volume: float) -> None:
        self.sfx_volume = max(0.0, min(1.0, float(volume)))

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
        if (
            name == self._current_track
            and self._playing is not None
            and (not self._enabled or self.muted or self.music_channel_busy)
        ):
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
            sound.set_volume(self.sfx_volume)
            sound.play()
        except pygame.error:
            self._enabled = False

    def play_combo_step(self, level: int) -> None:
        """Play the pitch-escalating combo chime; a safe no-op without audio."""
        if not self._enabled or self.muted:
            return
        level = max(1, min(7, int(level)))
        sound = self._combo_sounds.get(level)
        if sound is None:
            try:
                sound = self._to_sound(synth_combo_step(level))
            except pygame.error:
                self._enabled = False
                return
            self._combo_sounds[level] = sound
        try:
            sound.set_volume(self.sfx_volume)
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
            if sound is None:
                return
            channel.set_volume(self.music_volume)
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

    def _track_sound(self, name: str) -> pygame.mixer.Sound | None:
        key = (self._suite, self._style, name)
        sound = self._track_sounds.get(key)
        if sound is not None:
            return sound
        if self._defer_missing_tracks:
            cache_key = (self._suite, self._style, name, self._track_sample_rate)
            samples = _TRACK_CACHE.get(cache_key)
            if samples is None and self._asset_dir is not None:
                samples = _load_track_asset(
                    self._suite,
                    self._style,
                    name,
                    self._track_sample_rate,
                    self._asset_dir,
                )
                if samples is not None:
                    _TRACK_CACHE[cache_key] = samples
            if samples is None:
                return None
            sound = self._to_sound(samples)
            self._track_sounds[key] = sound
            return sound
        sound = self._to_sound(synth_track(self._style, name, suite=self._suite))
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


def _write_wav_atomic(path: Path, samples: array.array, sample_rate: int) -> str:
    """Write mono signed-16-bit PCM to ``path`` atomically; return frame sha256.

    The payload is written to ``<path>.tmp`` and then moved into place with
    ``os.replace``, so a partial build never leaves a truncated WAV behind.
    """
    raw = array.array("h", samples)
    if sys.byteorder != "little":
        raw.byteswap()
    blob = raw.tobytes()
    tmp = path.with_name(path.name + ".tmp")
    with wave.open(str(tmp), "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(int(sample_rate))
        handle.writeframes(blob)
    os.replace(tmp, path)
    return hashlib.sha256(blob).hexdigest()


def build_assets(
    output_dir: Path = ASSETS_AUDIO_DIR, *, sample_rate: int = SAMPLE_RATE
) -> Path:
    """Render all suite/style/track loops to WAVs and write ``manifest.json``.

    Each WAV is written atomically and the manifest is written last, so an
    interrupted build leaves no manifest and the loader safely falls back to
    synthesis. No pygame mixer is initialized; this runs headless. Returns the
    manifest path.
    """
    output_dir = Path(output_dir)
    sample_rate = int(sample_rate)
    output_dir.mkdir(parents=True, exist_ok=True)
    entries: dict[str, dict[str, object]] = {}
    for suite in SUITES:
        for style in STYLES:
            for track in TRACKS:
                samples = synth_track(style, track, sample_rate, suite=suite)
                name = f"{suite}-{style}-{track}.wav"
                digest = _write_wav_atomic(output_dir / name, samples, sample_rate)
                entries[f"{suite}/{style}/{track}"] = {
                    "file": name,
                    "nframes": len(samples),
                    "sha256": digest,
                }
    manifest = {
        "format": ASSET_FORMAT,
        "generator": "src.render.sound_fx",
        "source_sha256": _source_digest().hex(),
        "sample_rate": sample_rate,
        "channels": 1,
        "sample_width": 2,
        "entries": entries,
    }
    manifest_path = output_dir / MANIFEST_NAME
    tmp = manifest_path.with_name(manifest_path.name + ".tmp")
    tmp.write_text(json.dumps(manifest, sort_keys=True), encoding="utf-8")
    os.replace(tmp, manifest_path)
    return manifest_path


def main(argv: list[str] | None = None) -> int:
    """Command-line entry point; ``--build-assets`` renders the asset bundle."""
    parser = argparse.ArgumentParser(
        prog="python -m src.render.sound_fx",
        description="Render deterministic soundtrack WAV assets and a manifest.",
    )
    parser.add_argument(
        "--build-assets",
        action="store_true",
        help="write all suite/style/track WAVs plus manifest.json",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=ASSETS_AUDIO_DIR,
        help=f"destination directory (default: {ASSETS_AUDIO_DIR})",
    )
    args = parser.parse_args(argv)
    if not args.build_assets:
        parser.print_help(sys.stderr)
        return 2
    print(build_assets(args.output_dir))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
