from __future__ import annotations

import math
from dataclasses import dataclass, field
from pathlib import Path

import pygame

PALETTE: dict[str, tuple[int, int, int, int]] = {
    ".": (0, 0, 0, 0),
    "K": (16, 16, 24, 255),
    "W": (244, 244, 248, 255),
    "S": (148, 156, 172, 255),
    "D": (76, 82, 98, 255),
    "G": (64, 216, 96, 255),
    "g": (32, 136, 64, 255),
    "Y": (248, 216, 56, 255),
    "O": (232, 128, 32, 255),
    "R": (224, 48, 64, 255),
    "B": (56, 144, 248, 255),
    "C": (72, 232, 232, 255),
    "P": (176, 72, 232, 255),
    "p": (104, 36, 148, 255),
    "M": (136, 84, 52, 255),
}

# Cold slate-blue / limestone keep masonry, deliberately distinct from the warm
# sandy-ochre flagstone floor ramp below. Kept separate from PALETTE so entity
# colours and the HUD are untouched.
_KEEP_WALL: tuple[tuple[int, int, int], ...] = (
    (64, 74, 92),
    (58, 68, 86),
    (70, 80, 98),
    (60, 70, 88),
    (66, 76, 94),
    (54, 64, 82),
    (72, 82, 100),
    (62, 72, 90),
)
_WARM_FLOOR: tuple[tuple[int, int, int], ...] = (
    (116, 96, 70),
    (108, 90, 66),
    (124, 104, 78),
    (112, 94, 68),
    (120, 100, 74),
    (104, 86, 62),
    (126, 106, 80),
    (110, 92, 66),
)
_CARPET_TINTS: dict[str, tuple[tuple[int, int, int], tuple[int, int, int]]] = {
    "crimson": ((122, 26, 38), (72, 14, 24)),
    "blue": ((32, 52, 132), (16, 26, 84)),
}
_GOLD: tuple[int, int, int] = (212, 172, 64)
_HERALDIC_COLORS: dict[str, tuple[tuple[int, int, int], tuple[int, int, int]]] = {
    "crimson": ((150, 30, 44), (92, 18, 28)),
    "blue": ((32, 64, 156), (18, 36, 96)),
    "gold": ((196, 152, 44), (128, 96, 26)),
    "emerald": ((28, 132, 78), (16, 82, 48)),
}

# Ambient / additive lighting palette (render-only; consumed by game_app).
AMBIENT_INDIGO: tuple[int, int, int] = (24, 18, 48)
AMBIENT_MAX_ALPHA: int = 150
LIGHT_WARM: tuple[int, int, int] = (255, 168, 72)
PLAYER_LIGHT_DIM: float = 0.55  # 45% reduction in added RGB peak
LIGHT_WARM_PLAYER: tuple[int, int, int] = (140, 92, 40)  # round(LIGHT_WARM * 0.55)
# Enemy halo: a dimmer, smaller pool for Warlocks/minions (≈35% of the warm pool).
LIGHT_WARM_ENEMY: tuple[int, int, int] = (89, 59, 25)
LIGHT_POOL_RADII: dict[str, int] = {
    "player": 36,
    "sconce": 22,
    "brazier": 30,
    "glyph": 20,
    "projectile": 16,
    "enemy": 13,
}

# Shared dungeon scale for Mervyn's overworld sprite (consumed by game_app).
MERVYN_DUNGEON_SCALE: float = 0.82
# Upward offset of Mervyn's personal light pool so it sits on torso/head
# rather than his feet (consumed by game_app).
MERVYN_LIGHT_RAISE_PX: int = 11


def lowest_opaque_row(surface: pygame.Surface) -> int:
    """Bottom-most 0-based row with any alpha > 0; -1 when fully transparent."""
    for y in range(surface.get_height() - 1, -1, -1):
        for x in range(surface.get_width()):
            if surface.get_at((x, y)).a > 0:
                return y
    return -1

# Ritual duel geometry in absolute 640x360 screen coordinates.
RITUAL_MERVYN_HAND: tuple[int, int] = (182, 196)
RITUAL_WARLOCK_STAFF: tuple[int, int] = (456, 196)
RITUAL_CLASH_BASE: tuple[int, int] = (320, 196)
RITUAL_BEAM_RECT: pygame.Rect = pygame.Rect(40, 136, 560, 128)
# Four wall niches that light the duel chamber; braziers sit centred inside them.
RITUAL_NICHE_XS: tuple[int, ...] = (96, 224, 416, 544)
RITUAL_NICHE_CY: int = 195
# The two inner niches are raised above the bolt spine so their braziers clear it.
RITUAL_NICHE_INNER_XS: tuple[int, ...] = (224, 416)
RITUAL_NICHE_INNER_CY: int = 132


def ritual_niche_cy(x: int) -> int:
    """Vertical centre of the wall niche that holds the brazier at ``x``."""
    return RITUAL_NICHE_INNER_CY if x in RITUAL_NICHE_INNER_XS else RITUAL_NICHE_CY


_RITUAL_TIER_COLORS: tuple[tuple[int, int, int], ...] = (
    (96, 232, 120),
    (72, 224, 248),
    (128, 160, 255),
    (248, 128, 32),
    (248, 224, 56),
    (232, 64, 232),
    (255, 64, 80),
    (255, 255, 255),
)

def _center_grid(rows: list[str], width: int = 24, height: int = 24) -> list[str]:
    """Pad short ASCII rows and rows-count out to a fixed ``width`` x ``height``."""
    out: list[str] = []
    for row in rows:
        row = row[:width]
        left = (width - len(row)) // 2
        out.append("." * left + row + "." * (width - left - len(row)))
    pad_top = (height - len(out)) // 2
    pad_bottom = height - len(out) - pad_top
    return ["." * width] * max(0, pad_top) + out + ["." * width] * max(0, pad_bottom)


# Mervyn the Frog is authored on a 24x24 source grid (rendered through ``scale``).
# A 3/4-perspective wizard-frog: black eyes with yellow pupils, a spotted green
# back and webbed feet, so every facing reads distinctly once oriented.
# Mervyn the Frog Sorcerer (24x24): directional grids for Front (S), Back (N),
# and Side Profile (W, mirrored for E) so his pointed wizard hat, golden eyes,
# purple cloak with gold trim, and crystal staff read from all sides.
_FROG_SOUTH_IDLE = [
    "...........KK...........",
    "..........KPPK..........",
    ".........KpPPPK.........",
    "........KPPYPPPK........",
    ".......KpPPPPPPpK.......",
    ".....KKKYYYYYYYYKKK.....",
    "....KppKKKKKKKKKKppK....",
    "...KGGKWWKGGGGKWWKGGK...",
    "...KGGKYYKGGGGKYYKGGK...",
    "...KGGGGGGGGGGGGGGGGK...",
    "..KGGgGGGGGGGGGGGGgGGK..",
    "..KPPPpGGGGGGGGGGpPPPK..",
    ".KPPpPPpGGGGGGGGpPPpPPK.",
    ".KPPpPPKggggggggKPPpPPK.",
    ".KGGKPPKYYYYYYYYKPPKGGK.",
    ".KGGKppKKKKKKKKKKppKGGK.",
    "..KKK..KGGGGGGGGK..KKK..",
    "......KggK....KggK......",
    ".....KGGGK....KGGGK.....",
    ".....KKKKK....KKKKK.....",
]

_FROG_SOUTH_STEP_L = [
    "...........KK...........",
    "..........KPPK..........",
    ".........KpPPPK.........",
    "........KPPYPPPK........",
    ".......KpPPPPPPpK.......",
    ".....KKKYYYYYYYYKKK.....",
    "....KppKKKKKKKKKKppK....",
    "...KGGKWWKGGGGKWWKGGK...",
    "...KGGKYYKGGGGKYYKGGK...",
    "...KGGGGGGGGGGGGGGGGK...",
    "..KGGgGGGGGGGGGGGGgGGK..",
    "..KPPPpGGGGGGGGGGpPPPK..",
    ".KPPpPPpGGGGGGGGpPPpPPK.",
    "KGGKpPPKggggggggKPPpPPK.",
    "KGGKppPKYYYYYYYYKPPKGGK.",
    ".KKK.ppKKKKKKKKKKppKKK..",
    ".......KGGGGGGGGK.......",
    ".....KggK......KggK.....",
    "....KGGGK.......KKKK....",
    "....KKKKK...............",
]

_FROG_SOUTH_STEP_R = [
    "...........KK...........",
    "..........KPPK..........",
    ".........KpPPPK.........",
    "........KPPYPPPK........",
    ".......KpPPPPPPpK.......",
    ".....KKKYYYYYYYYKKK.....",
    "....KppKKKKKKKKKKppK....",
    "...KGGKWWKGGGGKWWKGGK...",
    "...KGGKYYKGGGGKYYKGGK...",
    "...KGGGGGGGGGGGGGGGGK...",
    "..KGGgGGGGGGGGGGGGgGGK..",
    "..KPPPpGGGGGGGGGGpPPPK..",
    ".KPPpPPpGGGGGGGGpPPpPPK.",
    ".KPPpPPKggggggggKPPpKGGK",
    ".KGGKPPKYYYYYYYYKpPPKGGK",
    "..KKKppKKKKKKKKKKpp.KKK.",
    ".......KGGGGGGGGK.......",
    ".....KggK......KggK.....",
    "....KKKK.......KGGGK....",
    "...............KKKKK....",
]

_FROG_NORTH_IDLE = [
    "...........KK...........",
    "..........KPPK..........",
    ".........KpPPPK.........",
    "........KPPPPPPK........",
    ".......KpPPPPPPpK.......",
    ".....KKKYYYYYYYYKKK.....",
    "....KppKKKKKKKKKKppK....",
    "....KGGGGGGGGGGGGGGK....",
    "....KGGgGGGGGGGGgGGK....",
    "...KGGGGGGGGGGGGGGGGK...",
    "..KPPPPPPPPPPPPPPPPPPK..",
    ".KPPpPPPPPPPPPPPPPPpPPK.",
    ".KPPpPPPPPPPPPPPPPPpPPK.",
    ".KPPpPPPPPPPPPPPPPPpPPK.",
    ".KPPpPPPPPPPPPPPPPPpPPK.",
    ".KYYYYYYYYYYYYYYYYYYYYK.",
    "..KKKKKKKKKKKKKKKKKKKK..",
    "......KggK....KggK......",
    ".....KGGGK....KGGGK.....",
    ".....KKKKK....KKKKK.....",
]

_FROG_NORTH_STEP_L = [
    "...........KK...........",
    "..........KPPK..........",
    ".........KpPPPK.........",
    "........KPPPPPPK........",
    ".......KpPPPPPPpK.......",
    ".....KKKYYYYYYYYKKK.....",
    "....KppKKKKKKKKKKppK....",
    "....KGGGGGGGGGGGGGGK....",
    "....KGGgGGGGGGGGgGGK....",
    "...KGGGGGGGGGGGGGGGGK...",
    "..KPPPPPPPPPPPPPPPPPPK..",
    ".KPPpPPPPPPPPPPPPPPpPPK.",
    ".KPPpPPPPPPPPPPPPPPpPPK.",
    ".KPPpPPPPPPPPPPPPPPpPPK.",
    ".KPPpPPPPPPPPPPPPPPpPPK.",
    ".KYYYYYYYYYYYYYYYYYYYYK.",
    "..KKKKKKKKKKKKKKKKKKKK..",
    ".....KggK......KggK.....",
    "....KGGGK.......KKKK....",
    "....KKKKK...............",
]

_FROG_NORTH_STEP_R = [
    "...........KK...........",
    "..........KPPK..........",
    ".........KpPPPK.........",
    "........KPPPPPPK........",
    ".......KpPPPPPPpK.......",
    ".....KKKYYYYYYYYKKK.....",
    "....KppKKKKKKKKKKppK....",
    "....KGGGGGGGGGGGGGGK....",
    "....KGGgGGGGGGGGgGGK....",
    "...KGGGGGGGGGGGGGGGGK...",
    "..KPPPPPPPPPPPPPPPPPPK..",
    ".KPPpPPPPPPPPPPPPPPpPPK.",
    ".KPPpPPPPPPPPPPPPPPpPPK.",
    ".KPPpPPPPPPPPPPPPPPpPPK.",
    ".KPPpPPPPPPPPPPPPPPpPPK.",
    ".KYYYYYYYYYYYYYYYYYYYYK.",
    "..KKKKKKKKKKKKKKKKKKKK..",
    ".....KggK......KggK.....",
    "....KKKK.......KGGGK....",
    "...............KKKKK....",
]

_FROG_WEST_IDLE = [
    "..........KK............",
    ".........KPPK...........",
    "........KpPPPK..........",
    ".......KPPYPPPK.........",
    "......KpPPPPPPpK........",
    "....KKKYYYYYYYYKK.......",
    "...KppKKKKKKKKKKppK.....",
    "..KGGKWWKGGGGGGGGK......",
    "..KGGKYYKGGGGGGGGK......",
    ".KGGGGGGGGGGGGGGGK......",
    "..KGGGGGGGGGGpPPPK......",
    "...KgggggGGGGpPPpPK.....",
    "..KCKKGGGGGGGpPPpPPK....",
    ".KWCWKMMGGGGKpPPpPPK....",
    "..KCK..KMMGGKpPPpPPK....",
    "........KMMKKpPPpPPK....",
    "........KGGGGKYYYYYK....",
    ".......KggKKggKKKKK.....",
    "......KGGGK.KKKK........",
    "......KKKKK.............",
]

_FROG_WEST_STEP_L = [
    "..........KK............",
    ".........KPPK...........",
    "........KpPPPK..........",
    ".......KPPYPPPK.........",
    "......KpPPPPPPpK........",
    "....KKKYYYYYYYYKK.......",
    "...KppKKKKKKKKKKppK.....",
    "..KGGKWWKGGGGGGGGK......",
    "..KGGKYYKGGGGGGGGK......",
    ".KGGGGGGGGGGGGGGGK......",
    "..KGGGGGGGGGGpPPPK......",
    "...KgggggGGGGpPPpPK.....",
    "..KCKKGGGGGGGpPPpPPK....",
    ".KWCWKMMGGGGKpPPpPPK....",
    "..KCK..KMMGGKpPPpPPK....",
    "........KMMKKpPPpPPK....",
    "........KGGGGKYYYYYK....",
    ".....KggK...KggKKKK.....",
    "....KGGGK....KKKK.......",
    "....KKKKK...............",
]

_FROG_WEST_STEP_R = [
    "..........KK............",
    ".........KPPK...........",
    "........KpPPPK..........",
    ".......KPPYPPPK.........",
    "......KpPPPPPPpK........",
    "....KKKYYYYYYYYKK.......",
    "...KppKKKKKKKKKKppK.....",
    "..KGGKWWKGGGGGGGGK......",
    "..KGGKYYKGGGGGGGGK......",
    ".KGGGGGGGGGGGGGGGK......",
    "..KGGGGGGGGGGpPPPK......",
    "...KgggggGGGGpPPpPK.....",
    "..KCKKGGGGGGGpPPpPPK....",
    ".KWCWKMMGGGGKpPPpPPK....",
    "..KCK..KMMGGKpPPpPPK....",
    "........KMMKKpPPpPPK....",
    "........KGGGGKYYYYYK....",
    "........KggK..KggKK.....",
    "........KKKK...KGGGK....",
    "...............KKKKK....",
]

def _shift_grid_down(rows: list[str]) -> list[str]:
    return ["." * len(rows[0])] + rows[:-1]

_FROG_PLAYER_FRAMES: tuple[list[str], ...] = (
    _center_grid(_FROG_SOUTH_IDLE),
    _center_grid(_FROG_SOUTH_STEP_L),
    _shift_grid_down(_center_grid(_FROG_SOUTH_IDLE)),
    _center_grid(_FROG_SOUTH_STEP_R),
)

_FROG_DIRECTIONAL_FRAMES: dict[str, tuple[list[str], ...]] = {
    "S": _FROG_PLAYER_FRAMES,
    "N": (
        _center_grid(_FROG_NORTH_IDLE),
        _center_grid(_FROG_NORTH_STEP_L),
        _shift_grid_down(_center_grid(_FROG_NORTH_IDLE)),
        _center_grid(_FROG_NORTH_STEP_R),
    ),
    "W": (
        _center_grid(_FROG_WEST_IDLE),
        _center_grid(_FROG_WEST_STEP_L),
        _shift_grid_down(_center_grid(_FROG_WEST_IDLE)),
        _center_grid(_FROG_WEST_STEP_R),
    ),
}

# A hooded dark sorcerer authored on a 24x24 source grid: a pointed cowl, a
# recessed shadowed face with two glowing eyes, layered tier-tinted robe folds
# widening to the hem, and a staff on the right rising to a crystal orb. Rows 0
# and 23 and the outer columns stay transparent so the 1px hover shift and the
# outline never clip the art.
_WARLOCK_BASE: tuple[str, ...] = (
    "........................",
    "...........K............",
    ".........KPPK...........",
    "........KpPPPK..........",
    ".......KPPPpPPK.........",
    ".......KPPKDDKPPKCWC....",
    ".......KPPKCKCKPKWWW....",
    ".......KPPKDDDKPKCWC....",
    "......KPPPpppPPPPKMD....",
    ".....KPPpPHPPPpPPKMD....",
    "....KPpPPPHPPpPPPKMD....",
    "....KPPpPPPPPPpPPKMD....",
    "...KPpPPPPHPpPPPPKMD....",
    "...KPPpPPPPPPpPPPKMD....",
    "..KPpPPPPPPpHPPPPKMD....",
    "..KPPpPPHPpPPPPPPKMD....",
    ".KPpPPPPPpPHPPPPPKMD....",
    "..KPPpPPpPPpPHPpPKMD....",
    "..KPpPPPPpPPpPPPpKMD....",
    ".KPpPPpPPPpPPpHPpKMD....",
    ".KpppppppppppppppKMD....",
    "..KKKKKKKKKKKKKKK.......",
    "........................",
    "........................",
)

# How far each tier's primary robe colour is mixed toward white for the lit
# fold highlights (the ``H`` grid cells). ``highlight = c + (255 - c) * mix``.
WARLOCK_ROBE_HIGHLIGHT_MIX: float = 0.35

# Source-grid pixel centre of the staff's crystal orb; used to anchor the
# procedural pulse glow every frame.
_WARLOCK_ORB_CENTER: tuple[int, int] = (18, 6)

# Four frames: alternating eye colours (C/Y), a W glint under each eye, a
# breathing robe-fold swap and a pulsing orb (varied size/alpha in render).
_WARLOCK_EYES: tuple[tuple[str, str], ...] = (
    ("C", "C"),
    ("Y", "C"),
    ("C", "Y"),
    ("Y", "Y"),
)
_WARLOCK_FOLD_OVERRIDES: tuple[tuple[tuple[int, int, str], ...], ...] = (
    (),
    ((12, 6, "p"), (16, 9, "P")),
    ((13, 11, "p"), (17, 8, "P")),
    ((12, 9, "p"), (14, 6, "p")),
)
# Per-frame vertical hover (in source-grid rows); shared with the duel combatant
# so the baked orb can be anchored on the beam despite the breathing offset.
_WARLOCK_HOVER_OFFSETS: tuple[int, ...] = (0, -1, 0, 1)


def _build_warlock_grids() -> tuple[tuple[str, ...], ...]:
    """Build the four deterministic 24x24 warlock frames from ``_WARLOCK_BASE``."""
    grids: list[tuple[str, ...]] = []
    for idx, (left_eye, right_eye) in enumerate(_WARLOCK_EYES):
        rows = [list(row) for row in _WARLOCK_BASE]
        rows[6][11] = left_eye
        rows[6][13] = right_eye
        rows[7][11] = "W"
        rows[7][13] = "W"
        for row_idx, col_idx, char in _WARLOCK_FOLD_OVERRIDES[idx]:
            rows[row_idx][col_idx] = char
        grids.append(tuple("".join(row) for row in rows))
    return tuple(grids)


_WARLOCK_GRIDS: tuple[tuple[str, ...], ...] = _build_warlock_grids()

_MINION_RAT = [
    "................",
    "................",
    "................",
    "......KK..KK....",
    ".....KPPKKPPK...",
    "....KMMMMMMMMK..",
    "..KKMMMMMMMMRMK.",
    ".KMMMMMMMMMMMMWK",
    "KMMKMMMMMMMMMMKK",
    "KK.KMMMMMMMMKK..",
    "...KK.KKKK.KK...",
    "................",
]

_MINION_SKULL = [
    "....KKKKKKKK....",
    "...KWWWWWWWWK...",
    "..KWWWWWWWWWWK..",
    "..KWKKKWWKKKWK..",
    "..KWRKKWWKKRWK..",
    "..KWWWWKKWWWWK..",
    "...KWWWWWWWWK...",
    "....KWKWKWKWK...",
    "....KWWWWWWWK...",
    ".....KKKKKKK....",
    "................",
    "................",
]

_MINION_BLOB = [
    "................",
    "......KKKK......",
    "....KKGGGGKK....",
    "...KGGGGGGGGK...",
    "..KGGWWGGWWGGK..",
    "..KGGWKGGWKGGK..",
    ".KGGGGGGGGGGGGK.",
    "KGGGGggggggGGGGK",
    "KGGGggggggggGGGK",
    ".KKKKKKKKKKKKKK.",
    "................",
    "................",
]

_MINION_BAT = [
    "....KK....KK....",
    "....KPK..KPK....",
    ".KK.KPPKKPPK.KK.",
    "KPPKKPRPPPRPKKPP",
    "KPPPPPPPPPPPPPPK",
    ".KPPKPPPPPPKPPK.",
    "..KK.KPPPPK.KK..",
    "......KWWK......",
    ".......KK.......",
    "................",
    "................",
    "................",
]

_MINION_BLADE = [
    ".......KK.......",
    "......KCCK......",
    "..KK..KCCK..KK..",
    ".KCCKKWWWWKKCCK.",
    "..KKWWWWWWWWKK..",
    "KKKKWWKRRKWWKKKK",
    "KCCKWWKRRKWWKCCK",
    "KKKKWWWWWWWWKKKK",
    "..KKWWWWWWWWKK..",
    ".KCCKKWWWWKKCCK.",
    "..KK..KCCK..KK..",
    "......KCCK......",
]

_MINION_ARCHER = [
    "....KKKKKK......",
    "...KggggggK..KK.",
    "..KggYYYYggKKYK.",
    "..KgKYYYYKgKYKK.",
    "..KggggggggKYK..",
    "...KggggggKKYK..",
    "..KgGGGGGGgKYK..",
    "..KgGGGGGGgKYK..",
    "..KggggggggKYK..",
    "...KMMKKMMKKYK..",
    "....KK..KK..KK..",
    "................",
]

_MINION_WRAITH = [
    ".....KKKKKK.....",
    "....KDDDDDDK....",
    "...KDDCCCCDDK...",
    "...KDCWCCWCDK...",
    "...KDDCCCCDDK...",
    "..KDDDDCCCCDDK..",
    "..KDDCCCCCCCCK..",
    "...KDDCCCCCCK...",
    "....KDDCCCCK....",
    ".....KDCCDK.....",
    "......KDCK......",
    ".......KK.......",
]

_MINION_GOLEM = [
    "....KKKKKKKK....",
    "...KSSSSSSSSK...",
    "..KSSYSSSSYSSK..",
    ".KKSSSSSSSSSSKK.",
    "KDDSSSSSSSSSSDDK",
    "KDDKSSSSSSSSKDDK",
    "KDDKSSSSSSSSKDDK",
    "KDDKSSSSSSSSKDDK",
    ".KK.KSSSSSSK.KK.",
    "....KDDKKDDK....",
    "....KDDKKDDK....",
    "....KKKKKKKK....",
]

_MINION_GRIDS: dict[str, list[str]] = {
    "rat": _MINION_RAT,
    "skull": _MINION_SKULL,
    "blob": _MINION_BLOB,
    "bat": _MINION_BAT,
    "blade": _MINION_BLADE,
    "archer": _MINION_ARCHER,
    "wraith": _MINION_WRAITH,
    "golem": _MINION_GOLEM,
}

_NEST_SPAWNER = [
    "....KKKKKKKK....",
    "..KKDDDDDDDDKK..",
    ".KDDSSSSSSSSDDK.",
    "KDSSKKKKKKKKSSDK",
    "KDSKKRRRRRRKKSDK",
    "KDSKRRYYYYRRKSDK",
    "KDSKRRYYYYRRKSDK",
    "KDSKKRRRRRRKKSDK",
    "KDSSKKKKKKKKSSDK",
    ".KDDSSSSSSSSDDK.",
    "..KKDDDDDDDDKK..",
    "....KKKKKKKK....",
]

_CRYSTAL = [
    ".....KK.....",
    "....KCCK....",
    "...KCWWCK...",
    "..KCWWWWCK..",
    ".KCWWCCWWCK.",
    ".KCWCCCCWCK.",
    "..KCWWWWCK..",
    "...KCWWCK...",
    "....KCCK....",
    ".....KK.....",
]

_RUNE_BASE = [
    "....KKKK....",
    "..KKXXXXKK..",
    ".KXXXXXXXXK.",
    "KXXXWWWWXXXK",
    "KXXWXXXXWXXK",
    "KXXWXXXXWXXK",
    "KXXXWWWWXXXK",
    ".KXXXXXXXXK.",
    "..KKXXXXKK..",
    "....KKKK....",
]


def _render_ascii_grid(
    rows: list[str],
    palette: dict[str, tuple[int, int, int, int]] = PALETTE,
    scale: int = 1,
) -> pygame.Surface:
    height = len(rows)
    width = max(len(r) for r in rows) if height else 1
    surf = pygame.Surface((width, height), flags=pygame.SRCALPHA)
    surf.fill((0, 0, 0, 0))

    for y, row in enumerate(rows):
        for x, ch in enumerate(row):
            color = palette.get(ch)
            if color and color[3] > 0:
                surf.set_at((x, y), color)

    if scale > 1:
        surf = pygame.transform.scale(surf, (width * scale, height * scale))
    return surf


def _draw_cracks(
    surf: pygame.Surface,
    color: tuple[int, int, int],
    seed: int,
    size: int,
) -> None:
    """Draw three deterministic short crack segments onto ``surf``."""
    v = seed
    for _ in range(3):
        v = (v * 1103515245 + 12345) & 0x7FFFFFFF
        x0 = 4 + v % (size - 8)
        v = (v * 1103515245 + 12345) & 0x7FFFFFFF
        y0 = 4 + v % (size - 8)
        v = (v * 1103515245 + 12345) & 0x7FFFFFFF
        x1 = max(1, min(size - 2, x0 + (v % 9) - 4))
        v = (v * 1103515245 + 12345) & 0x7FFFFFFF
        y1 = max(1, min(size - 2, y0 + (v % 9) - 4))
        pygame.draw.line(surf, color, (x0, y0), (x1, y1))


def _alcove_arch_contains(
    x: int, y: int, x0: int, x1: int, y0: int, y1: int
) -> bool:
    """Return True when ``(x, y)`` lies inside an equilateral pointed Gothic arch.

    The arch is a straight-sided body under two circular arcs that spring from
    the side walls and meet at a cusp on the centre line.
    """
    if x < x0 or x > x1 or y < y0 or y > y1:
        return False
    span = max(1, x1 - x0)
    spring_y = y0 + int(span * 0.866)
    if spring_y > y1:
        spring_y = max(y0, y1 - 1)
    if y >= spring_y:
        return True
    mid = (x0 + x1) / 2.0
    cx = float(x1) if x <= mid else float(x0)
    dx = x - cx
    dy = y - spring_y
    return dx * dx + dy * dy <= span * span


_STAIRWAY_GRID: tuple[str, ...] = (
    "..FFFFFFFFFFFF..",
    ".FBBBBBBBBBBBBF.",
    ".FB##########BF.",
    ".FB#HHHHHHHH#BF.",
    ".FB#TTTTTTTT#BF.",
    ".FB#RRRRRRRR#BF.",
    ".FB#HHHHHHHH#BF.",
    ".FB#TTTTTTTT#BF.",
    ".FB#RRRRRRRR#BF.",
    ".FB##HHHHHH##BF.",
    ".FB##TTTTTT##BF.",
    ".FB##RRRRRR##BF.",
    ".FB###KKKK###BF.",
    ".FB##########BF.",
    ".FBBBBBBBBBBBBF.",
    "..FFFFFFFFFFFF..",
)


@dataclass(slots=True)
class SpriteFactory:
    """Procedural pixel-art sprite generator and cache for Ranarama."""

    scale: int = 1
    _cache: dict[tuple[str, int], pygame.Surface] = field(default_factory=dict)

    @staticmethod
    def _orient(surf: pygame.Surface, facing: str) -> pygame.Surface:
        """Reorient for a compass facing with flips plus a subtle 1px lean.

        No 90/180-degree rotation is used: each facing is a distinct combination of
        horizontal/vertical flip and a deterministic sub-tile shift, so all eight
        facings keep unique first frames.
        """
        params: dict[str, tuple[bool, bool, int, int]] = {
            "S": (False, False, 0, 1),
            "N": (False, True, 0, -1),
            "E": (True, False, 1, 0),
            "W": (True, True, -1, 0),
            "NE": (True, False, 1, -1),
            "NW": (False, True, -1, -1),
            "SE": (False, False, 1, 1),
            "SW": (True, True, -1, 1),
        }
        flip_x, flip_y, dx, dy = params.get(facing, (False, False, 0, 0))
        out = pygame.transform.flip(surf, flip_x, flip_y) if (flip_x or flip_y) else surf.copy()
        if dx or dy:
            shifted = pygame.Surface(surf.get_size(), flags=pygame.SRCALPHA)
            shifted.blit(out, (dx, dy))
            out = shifted
        return out

    @staticmethod
    def _burst_surface(size: int, color: tuple[int, int, int, int]) -> pygame.Surface:
        """An 8-point star flash used for cast muzzles and pulses."""
        surf = pygame.Surface((size, size), flags=pygame.SRCALPHA)
        cx = cy = size // 2
        outer = size // 2
        inner = max(2, size // 6)
        pts: list[tuple[int, int]] = []
        for i in range(16):
            r = outer if i % 2 == 0 else inner
            ang = (i / 16.0) * math.tau
            pts.append((cx + int(math.cos(ang) * r), cy + int(math.sin(ang) * r)))
        pygame.draw.polygon(surf, color, pts)
        pygame.draw.circle(surf, (255, 255, 255, 235), (cx, cy), max(1, inner // 2))
        return surf

    @staticmethod
    def _outline(
        surf: pygame.Surface, color: tuple[int, int, int, int] = (16, 16, 24, 255)
    ) -> pygame.Surface:
        """Return a copy with a 1px dark border around non-dark opaque pixels.

        Pixels already bordered by the existing dark ``K`` art are left alone so the
        outline never thickens an existing border to 2px.
        """
        w, h = surf.get_size()
        out = pygame.Surface((w + 2, h + 2), flags=pygame.SRCALPHA)
        out.blit(surf, (1, 1))
        ow, oh = out.get_size()

        def _is_lit(px: pygame.Color) -> bool:
            return px.a > 0 and (px.r + px.g + px.b) >= 128

        for y in range(oh):
            for x in range(ow):
                if out.get_at((x, y)).a != 0:
                    continue
                for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                    nx, ny = x + dx, y + dy
                    if 0 <= nx < ow and 0 <= ny < oh and _is_lit(out.get_at((nx, ny))):
                        out.set_at((x, y), color)
                        break
        return out

    @staticmethod
    def _finish_entity(surf: pygame.Surface) -> pygame.Surface:
        """Apply the standard entity outline to ``surf``."""
        return SpriteFactory._outline(surf)

    def build_ground_shadow(self, w: int, h: int) -> pygame.Surface:
        """A soft dark SRCALPHA ellipse drawn beneath entities."""
        w = max(4, int(w))
        h = max(3, int(h))
        key = (f"ground_shadow_{w}x{h}", 1)
        if key not in self._cache:
            surf = pygame.Surface((w, h), flags=pygame.SRCALPHA)
            pygame.draw.ellipse(surf, (0, 0, 0, 92), pygame.Rect(0, 0, w, h))
            pygame.draw.ellipse(
                surf, (0, 0, 0, 70), pygame.Rect(w // 6, h // 6, max(2, w * 2 // 3),
                                                 max(2, h * 2 // 3))
            )
            self._cache[key] = surf
        return self._cache[key]

    def build_contact_shadow(self, w: int) -> pygame.Surface:
        """A small, dark SRCALPHA ellipse sitting directly under an entity."""
        w = max(4, int(w))
        h = max(3, w // 2)
        key = (f"contact_shadow_{w}", 1)
        if key not in self._cache:
            surf = pygame.Surface((w, h), flags=pygame.SRCALPHA)
            pygame.draw.ellipse(surf, (0, 0, 0, 150), pygame.Rect(0, 0, w, h))
            pygame.draw.ellipse(
                surf,
                (0, 0, 0, 190),
                pygame.Rect(w // 5, h // 5, max(2, w * 3 // 5), max(2, h * 3 // 5)),
            )
            self._cache[key] = surf
        return self._cache[key]

    def build_cast_shadow(self, length: int, width: int) -> pygame.Surface:
        """A soft, elongated SRCALPHA shadow fading to zero at both long ends."""
        length = max(3, int(length))
        width = max(2, int(width))
        key = (f"cast_shadow_{length}x{width}", 1)
        if key not in self._cache:
            surf = pygame.Surface((length, width), flags=pygame.SRCALPHA)
            surf.fill((0, 0, 0, 0))
            span = max(1, length - 1)
            for x in range(length):
                along = math.sin(math.pi * x / span)
                for y in range(width):
                    across = math.sin(math.pi * (y + 0.5) / width)
                    alpha = round(70 * along * (0.55 + 0.45 * across))
                    if alpha > 0:
                        surf.set_at((x, y), (0, 0, 0, alpha))
            self._cache[key] = surf
        return self._cache[key]

    def _load_turnaround_quadrants(self) -> dict[str, pygame.Surface] | None:
        """Load optional 2x2 character turnaround sheet (Front, Back, Left, Right)."""
        cache_key = ("mervyn_turnaround_quadrants", self.scale)
        if cache_key in self._cache:
            return self._cache[cache_key]  # type: ignore[return-value]
        sheet_path = (
            Path(__file__).resolve().parents[2]
            / "assets"
            / "sprites"
            / "mervyn_turnaround.png"
        )
        if not sheet_path.is_file():
            return None
        try:
            raw = pygame.image.load(str(sheet_path))
            if pygame.display.get_surface() is not None:
                raw = raw.convert_alpha()
        except pygame.error:
            return None
        sw, sh = raw.get_size()
        hw, hh = sw // 2, sh // 2
        quad_rects = {
            "S": pygame.Rect(0, 0, hw, hh),
            "N": pygame.Rect(hw, 0, hw, hh),
            "W": pygame.Rect(0, hh, hw, hh),
            "E": pygame.Rect(hw, hh, hw, hh),
        }
        target_side = 28 * max(1, self.scale)
        quads: dict[str, pygame.Surface] = {}
        for direction, rect in quad_rects.items():
            sub = raw.subsurface(rect).copy()
            # Strip near-white background if opaque JPEG/PNG was saved
            w, h = sub.get_size()
            clean = pygame.Surface((w, h), flags=pygame.SRCALPHA)
            for y in range(h):
                for x in range(w):
                    c = sub.get_at((x, y))
                    if c.a > 0 and not (c.r > 238 and c.g > 238 and c.b > 238):
                        clean.set_at((x, y), c)
            bbox = clean.get_bounding_rect()
            if bbox.width > 0 and bbox.height > 0:
                clean = clean.subsurface(bbox).copy()
            scale_ratio = min(
                target_side / max(1, clean.get_width()),
                target_side / max(1, clean.get_height()),
            )
            nw = max(1, round(clean.get_width() * scale_ratio))
            nh = max(1, round(clean.get_height() * scale_ratio))
            fitted = pygame.Surface((target_side, target_side), flags=pygame.SRCALPHA)
            scaled = pygame.transform.scale(clean, (nw, nh))
            fitted.blit(scaled, ((target_side - nw) // 2, (target_side - nh) // 2))
            quads[direction] = fitted
        self._cache[cache_key] = quads  # type: ignore[assignment]
        return quads

    def _dir_grids_and_transform(
        self, facing: str
    ) -> tuple[tuple[list[str], ...], bool, int]:
        if facing == "N":
            return _FROG_DIRECTIONAL_FRAMES["N"], False, 0
        if facing == "NE":
            return _FROG_DIRECTIONAL_FRAMES["N"], True, -12
        if facing == "NW":
            return _FROG_DIRECTIONAL_FRAMES["N"], False, 12
        if facing == "E":
            return _FROG_DIRECTIONAL_FRAMES["W"], True, 0
        if facing == "SE":
            return _FROG_DIRECTIONAL_FRAMES["W"], True, -12
        if facing == "W":
            return _FROG_DIRECTIONAL_FRAMES["W"], False, 0
        if facing == "SW":
            return _FROG_DIRECTIONAL_FRAMES["W"], False, 12
        return _FROG_DIRECTIONAL_FRAMES["S"], False, 0

    def get_player_frames(
        self,
        facing: str = "S",
        moving: bool = False,
        flashing: bool = False,
        attacking: bool = False,
    ) -> list[pygame.Surface]:
        facing = (facing or "S").upper()
        if facing not in ("N", "S", "E", "W", "NE", "NW", "SE", "SW"):
            facing = "S"

        quads = self._load_turnaround_quadrants()
        if quads is not None:
            base_dir = (
                "N" if facing in ("N", "NE", "NW")
                else "E" if facing in ("E", "SE")
                else "W" if facing in ("W", "SW")
                else "S"
            )
            frames = []
            scale = max(1, self.scale)
            for idx in range(4):
                key = (f"player_sheet_{idx}_{facing}_{int(flashing)}_{int(attacking)}", self.scale)
                if key not in self._cache:
                    sprite = quads[base_dir].copy()
                    if flashing:
                        sprite = self._white_flash(sprite)
                    if attacking:
                        self._draw_cast_bolt(sprite, idx, moving)
                    w, h = sprite.get_size()
                    bob = pygame.Surface((w, h), flags=pygame.SRCALPHA)
                    dy = (0, -scale, 0, -scale)[idx] if moving else (0, 0, -scale, 0)[idx]
                    bob.blit(sprite, (0, dy))
                    self._cache[key] = bob
                frames.append(self._cache[key])
            return frames

        dir_grids, flip_x, tilt_deg = self._dir_grids_and_transform(facing)
        frames = []
        if attacking:
            for idx in range(4):
                key = (f"player_cast_{idx}_{facing}_{int(flashing)}", self.scale)
                if key not in self._cache:
                    pal = dict(PALETTE)
                    if flashing:
                        pal["G"] = (248, 64, 64, 255)
                        pal["g"] = (248, 224, 64, 255)
                    surf = _render_ascii_grid(dir_grids[0], pal, self.scale)
                    self._draw_cast_bolt(surf, idx, moving)
                    finished = self._finish_entity(surf)
                    if flip_x:
                        finished = pygame.transform.flip(finished, True, False)
                    if tilt_deg:
                        w, h = finished.get_size()
                        rot = pygame.transform.rotate(finished, tilt_deg)
                        finished = pygame.transform.scale(rot, (w, h))
                    self._cache[key] = finished
                frames.append(self._cache[key])
            return frames

        for idx, grid in enumerate(dir_grids):
            key = (f"player_{idx}_{facing}_{int(flashing)}", self.scale)
            if key not in self._cache:
                pal = dict(PALETTE)
                if flashing:
                    pal["G"] = (248, 64, 64, 255)
                    pal["g"] = (248, 224, 64, 255)
                base = self._finish_entity(_render_ascii_grid(grid, pal, self.scale))
                if flip_x:
                    base = pygame.transform.flip(base, True, False)
                if tilt_deg:
                    w, h = base.get_size()
                    rot = pygame.transform.rotate(base, tilt_deg)
                    base = pygame.transform.scale(rot, (w, h))
                self._cache[key] = base
            frames.append(self._cache[key])
        return frames

    def get_mervyn_dungeon_frames(
        self,
        facing: str = "S",
        moving: bool = False,
        flashing: bool = False,
        attacking: bool = False,
    ) -> list[pygame.Surface]:
        """Mervyn's dungeon frames scaled to ``MERVYN_DUNGEON_SCALE`` (0.82x)."""
        facing = (facing or "S").upper()
        if facing not in ("N", "S", "E", "W", "NE", "NW", "SE", "SW"):
            facing = "S"
        key = (
            f"mervyn_dungeon_{facing}_{int(moving)}_{int(flashing)}_{int(attacking)}",
            self.scale,
        )
        if key not in self._cache:
            frames: list[pygame.Surface] = []
            for frame in self.get_player_frames(facing, moving, flashing, attacking):
                w, h = frame.get_size()
                size = (
                    max(1, round(w * MERVYN_DUNGEON_SCALE)),
                    max(1, round(h * MERVYN_DUNGEON_SCALE)),
                )
                frames.append(pygame.transform.scale(frame, size))
            self._cache[key] = frames
        return self._cache[key]

    def _draw_cast_bolt(self, surf: pygame.Surface, idx: int, moving: bool) -> None:
        """Draw a south-facing arcane bolt on an entity surface (before orienting)."""
        w, h = surf.get_size()
        scale = max(1, self.scale)
        cx = w // 2
        base_y = h - 10 * scale
        lengths = (2, 5, 7, 4)
        length = lengths[idx % 4] * scale
        if moving:
            length += scale
        color = (96, 244, 240, 255) if idx != 2 else (248, 216, 64, 255)
        if idx == 3:
            color = (144, 220, 220, 200)
        pygame.draw.line(surf, color, (cx, base_y), (cx, base_y + length), max(1, scale))
        pygame.draw.circle(
            surf, (255, 255, 255, 235), (cx, base_y + length), max(1, scale)
        )
        if idx in (1, 2):
            for side in (-1, 1):
                pygame.draw.line(
                    surf,
                    (96, 244, 240, 200),
                    (cx + side * 2 * scale, base_y + length - 2 * scale),
                    (cx + side * 4 * scale, base_y + length),
                    max(1, scale),
                )

    def get_cast_flash(self, tier: int = 1) -> pygame.Surface:
        key = (f"cast_flash_t{tier}", self.scale)
        if key not in self._cache:
            tier_colors = [
                (96, 232, 120, 255),
                (72, 224, 248, 255),
                (128, 160, 255, 255),
                (248, 128, 32, 255),
                (248, 224, 56, 255),
                (232, 64, 232, 255),
                (255, 64, 80, 255),
                (255, 255, 255, 255),
            ]
            color = tier_colors[(max(1, tier) - 1) % len(tier_colors)]
            self._cache[key] = self._burst_surface(14 * self.scale, color)
        return self._cache[key]

    @staticmethod
    def _white_flash(frame: pygame.Surface) -> pygame.Surface:
        """Return a brightened copy used for the brief damage hit-flash."""
        out = frame.copy()
        out.fill((120, 120, 120), special_flags=pygame.BLEND_RGB_ADD)
        return out

    def get_enemy_frames(
        self, archetype: str, frightened: bool = False, hit: bool = False
    ) -> list[pygame.Surface]:
        key = (f"enemy_frames_{archetype}_{int(frightened)}_{int(hit)}", self.scale)
        if key in self._cache:
            return self._cache[key]

        pal = dict(PALETTE)
        if frightened:
            for ch in ("R", "G", "g", "P", "p", "M", "S", "D", "Y", "O", "C"):
                pal[ch] = (72, 168, 248, 255)
            pal["W"] = (176, 228, 255, 255)

        grid = _MINION_GRIDS.get(archetype, _MINION_SKULL)
        base = self._finish_entity(_render_ascii_grid(grid, pal, self.scale))
        w, h = base.get_size()
        scale = max(1, self.scale)

        frames: list[pygame.Surface]
        if archetype == "blade":
            frames = []
            for angle in (0, 30, 60, 90):
                rotated = pygame.transform.rotate(base, angle)
                rotated = pygame.transform.scale(rotated, (w, h))
                if angle:
                    motion = pygame.Surface((w, h), flags=pygame.SRCALPHA)
                    pygame.draw.circle(
                        motion,
                        (196, 240, 255, 90),
                        (w // 2, h // 2),
                        max(2, w // 2 - scale),
                        width=max(1, scale),
                    )
                    motion.blit(rotated, (0, 0))
                    rotated = motion
                frames.append(rotated)
        elif archetype == "blob":
            scales = ((1.0, 1.0), (1.16, 0.86), (0.88, 1.14), (1.08, 0.92))
            frames = []
            for i, (sx, sy) in enumerate(scales):
                squished = pygame.transform.scale(
                    base, (max(1, int(w * sx)), max(1, int(h * sy)))
                )
                bw, bh = squished.get_size()
                bubble = squished.copy()
                for b in range(2):
                    bx = (bw // 4) + (i * scale + b * 3 * scale) % max(1, bw // 2)
                    by = max(2, bh // 3 - (b + i) % 3 * scale)
                    pygame.draw.circle(
                        bubble, (240, 255, 240, 190), (bx, by), max(1, scale)
                    )
                frames.append(bubble)
        elif archetype == "bat":
            wing_scales = ((1.0, 1.0), (0.86, 1.12), (0.72, 1.22), (0.86, 1.12))
            y_offsets = (0, -scale, scale, -scale)
            frames = []
            for (sx, sy), dy in zip(wing_scales, y_offsets, strict=True):
                flap = pygame.Surface((w, h), flags=pygame.SRCALPHA)
                scaled = pygame.transform.scale(
                    base, (max(1, int(w * sx)), max(1, int(h * sy)))
                )
                flap.blit(scaled, ((w - scaled.get_width()) // 2, dy))
                frames.append(flap)
        elif archetype == "rat":
            frames = []
            for i in range(4):
                scamper = pygame.Surface((w, h), flags=pygame.SRCALPHA)
                dx = (-scale, 0, scale, 0)[i]
                dy = (0, -scale, 0, scale)[i]
                scamper.blit(base, (dx, dy))
                frames.append(scamper)
        elif archetype == "archer":
            frames = []
            for i in range(4):
                aim = pygame.Surface((w, h), flags=pygame.SRCALPHA)
                aim.blit(base, (0, (0, -scale, 0, scale)[i]))
                if i in (1, 2):
                    arrow_x = int(w * (0.72 if i == 1 else 0.84))
                    arrow_y = int(h * 0.48)
                    pygame.draw.line(
                        aim,
                        (248, 232, 96, 255),
                        (int(w * 0.45), arrow_y),
                        (arrow_x, arrow_y),
                        max(1, scale),
                    )
                frames.append(aim)
        elif archetype == "wraith":
            frames = []
            for i in range(4):
                drift = pygame.Surface((w, h), flags=pygame.SRCALPHA)
                dx = (0, scale, 0, -scale)[i]
                dy = (-scale, 0, scale, 0)[i]
                drift.blit(base, (dx, dy))
                frames.append(drift)
        elif archetype == "golem":
            frames = []
            for i in range(4):
                stomp = pygame.Surface((w, h), flags=pygame.SRCALPHA)
                dx = (-scale, 0, scale, 0)[i]
                dy = (-scale, scale, 0, scale)[i]
                stomp.blit(base, (dx, dy))
                frames.append(stomp)
        else:
            frames = []
            for i in range(4):
                bobbing = pygame.Surface((w, h), flags=pygame.SRCALPHA)
                dx = (0, -scale, scale, 0)[i]
                dy = (0, -scale, 0, scale)[i]
                bobbing.blit(base, (dx, dy))
                frames.append(bobbing)

        if hit:
            frames = [self._white_flash(frame) for frame in frames]
        self._cache[key] = frames
        return frames

    def get_minion_sprite(self, archetype: str, frightened: bool = False) -> pygame.Surface:
        return self.get_enemy_frames(archetype, frightened)[0]

    def get_warlock_frames(self, tier: int = 1) -> list[pygame.Surface]:
        robe_colors = [
            ((176, 72, 232, 255), (104, 36, 148, 255)),
            ((56, 144, 248, 255), (28, 72, 148, 255)),
            ((224, 48, 64, 255), (128, 20, 32, 255)),
            ((64, 216, 96, 255), (28, 112, 48, 255)),
            ((248, 200, 48, 255), (156, 112, 24, 255)),
        ]
        primary, secondary = robe_colors[(max(1, tier) - 1) % len(robe_colors)]
        highlight = tuple(
            round(c + (255 - c) * WARLOCK_ROBE_HIGHLIGHT_MIX) for c in primary[:3]
        ) + (primary[3],)
        orb_sizes = (10, 13, 16, 13)
        orb_alphas = (190, 220, 245, 220)
        hover_offsets = _WARLOCK_HOVER_OFFSETS
        frames: list[pygame.Surface] = []
        for idx in range(4):
            key = (f"warlock_t{tier}_{idx}", self.scale)
            if key not in self._cache:
                pal = dict(PALETTE)
                pal["P"] = primary
                pal["p"] = secondary
                pal["H"] = highlight
                base = _render_ascii_grid(
                    list(_WARLOCK_GRIDS[idx]), pal, self.scale
                )
                w, h = base.get_size()
                hover = pygame.Surface((w, h), flags=pygame.SRCALPHA)
                hover.blit(base, (0, hover_offsets[idx] * max(1, self.scale)))
                glow = self._burst_surface(
                    orb_sizes[idx] * self.scale,
                    (primary[0], primary[1], primary[2], orb_alphas[idx]),
                )
                orb_x = _WARLOCK_ORB_CENTER[0] * self.scale
                orb_y = _WARLOCK_ORB_CENTER[1] * self.scale
                glow_rect = glow.get_rect(center=(orb_x, orb_y))
                hover.blit(glow, glow_rect)
                # A hot near-white core keeps the crystal reading as a bright
                # focus even against dark dungeon tiles.
                core_r = max(1, (2 + idx % 2) * max(1, self.scale))
                pygame.draw.circle(
                    hover, (255, 252, 240, 245), (orb_x, orb_y), core_r
                )
                self._cache[key] = self._finish_entity(hover)
            frames.append(self._cache[key])
        return frames

    def get_nest_sprite(self, damaged: bool = False) -> pygame.Surface:
        key = (f"nest_{int(damaged)}", self.scale)
        if key not in self._cache:
            pal = dict(PALETTE)
            if damaged:
                pal["Y"] = (255, 255, 255, 255)
                pal["R"] = (255, 140, 40, 255)
            self._cache[key] = self._finish_entity(
                _render_ascii_grid(_NEST_SPAWNER, pal, self.scale)
            )
        return self._cache[key]

    def get_crystal_sprite(self) -> pygame.Surface:
        key = ("crystal", self.scale)
        if key not in self._cache:
            self._cache[key] = self._finish_entity(
                _render_ascii_grid(_CRYSTAL, PALETTE, self.scale)
            )
        return self._cache[key]

    def get_heal_pedestal_sprite(self, frame: int = 0) -> pygame.Surface:
        """A stepped stone pedestal cradling a pulsing green heal crystal.

        Deterministic for a given ``frame`` (phase 0..3); the crystal glow and
        size pulse breathe across the four frames.
        """
        idx = frame % 4
        key = (f"heal_pedestal_{idx}", self.scale)
        if key not in self._cache:
            s = max(1, self.scale)
            size = 24 * s
            surf = pygame.Surface((size, size), flags=pygame.SRCALPHA)
            cx = size // 2
            stone = (118, 110, 98)
            stone_hi = (166, 156, 138)
            stone_lo = (74, 68, 60)
            # Stepped base and short column.
            pygame.draw.rect(surf, stone, pygame.Rect(4 * s, size - 6 * s, size - 8 * s, 5 * s))
            pygame.draw.line(
                surf, stone_hi, (4 * s, size - 6 * s), (size - 5 * s, size - 6 * s)
            )
            pygame.draw.rect(surf, stone, pygame.Rect(7 * s, 12 * s, size - 14 * s, size - 18 * s))
            pygame.draw.line(surf, stone_hi, (7 * s, 12 * s), (7 * s, size - 6 * s))
            pygame.draw.line(surf, stone_lo, (size - 8 * s, 12 * s), (size - 8 * s, size - 6 * s))
            pygame.draw.rect(surf, stone, pygame.Rect(5 * s, 9 * s, size - 10 * s, 4 * s))
            # Breathing green heal crystal above the column.
            pulse = (0, 1, 2, 1)[idx]
            orb_y = 7 * s
            halo_r = int((7 + pulse) * s)
            halo = self._burst_surface(
                halo_r * 2, (72, 232, 152, 120 + pulse * 20)
            )
            surf.blit(halo, halo.get_rect(center=(cx, orb_y)))
            radius = int((3 + pulse // 2) * s)
            pygame.draw.polygon(
                surf,
                (72, 232, 152, 255),
                [
                    (cx, orb_y - radius * 2),
                    (cx + radius, orb_y),
                    (cx, orb_y + radius),
                    (cx - radius, orb_y),
                ],
            )
            pygame.draw.line(
                surf, (200, 255, 224, 235), (cx, orb_y - radius), (cx, orb_y + radius // 2)
            )
            self._cache[key] = self._finish_entity(surf)
        return self._cache[key]

    def get_rune_sprite(self, rune_type: str) -> pygame.Surface:
        return self.get_spell_rune_sprite(None, rune_type)

    def get_spell_rune_sprite(
        self, spell_id: str | None, rune_type: str = "GOLD"
    ) -> pygame.Surface:
        rune_key = rune_type.upper()
        sid_key = (spell_id or f"base_{rune_key}").lower()
        key = (f"spell_rune_{sid_key}_{rune_key}", self.scale)
        if key not in self._cache:
            color_map = {
                "RED": (236, 56, 72, 255),
                "BLUE": (64, 152, 252, 255),
                "GREEN": (64, 220, 96, 255),
                "GOLD": (248, 212, 52, 255),
            }
            dark_map = {
                "RED": (112, 20, 32, 255),
                "BLUE": (24, 56, 124, 255),
                "GREEN": (22, 92, 40, 255),
                "GOLD": (116, 88, 16, 255),
            }
            fg = color_map.get(rune_key, (224, 224, 232, 255))
            sh = dark_map.get(rune_key, (64, 68, 84, 255))
            sigil_col = (255, 250, 224, 255)
            slate = (22, 26, 38, 255)
            ink = (10, 12, 18, 255)

            # 12x12 carved 1987 Graftgold rune tablet with unique 6x6 sigil per spell
            surf = pygame.Surface((12, 12), flags=pygame.SRCALPHA)
            for y in range(12):
                for x in range(12):
                    edge = x in (0, 11) or y in (0, 11)
                    corner = (x in (0, 11)) and (y in (0, 11))
                    if corner:
                        continue
                    if edge:
                        surf.set_at((x, y), ink)
                    elif x in (1, 10) or y in (1, 10):
                        surf.set_at((x, y), fg if (x == 1 or y == 1) else sh)
                    else:
                        surf.set_at((x, y), slate)

            # Deterministic 6x6 Graftgold rune sigil inside (3..8, 3..8)
            h = 2166136261
            for ch in sid_key:
                h = ((h ^ ord(ch)) * 16777619) & 0xFFFFFFFF

            # Vertical / diagonal stem + symmetric arcane branches
            pattern = h % 8
            if pattern == 0:
                # Trident / pitchfork rune
                for y in range(3, 9):
                    surf.set_at((5, y), sigil_col)
                    surf.set_at((6, y), sigil_col)
                for y in range(3, 6):
                    surf.set_at((3, y), sigil_col)
                    surf.set_at((8, y), sigil_col)
                surf.set_at((4, 5), sigil_col)
                surf.set_at((7, 5), sigil_col)
            elif pattern == 1:
                # Hourglass / Othala diamond rune
                for i in range(6):
                    surf.set_at((3 + i, 3), sigil_col)
                    surf.set_at((3 + i, 8), sigil_col)
                    surf.set_at((3 + i, 3 + i), sigil_col)
                    surf.set_at((8 - i, 3 + i), sigil_col)
            elif pattern == 2:
                # Crown / Ansuz twin-barb rune
                for y in range(3, 9):
                    surf.set_at((4, y), sigil_col)
                surf.set_at((5, 3), sigil_col)
                surf.set_at((6, 4), sigil_col)
                surf.set_at((7, 5), sigil_col)
                surf.set_at((5, 6), sigil_col)
                surf.set_at((6, 7), sigil_col)
                surf.set_at((7, 8), sigil_col)
            elif pattern == 3:
                # Solar cross / wheel rune
                for i in range(3, 9):
                    surf.set_at((5, i), sigil_col)
                    surf.set_at((i, 5), sigil_col)
                surf.set_at((4, 4), sigil_col)
                surf.set_at((7, 4), sigil_col)
                surf.set_at((4, 7), sigil_col)
                surf.set_at((7, 7), sigil_col)
            elif pattern == 4:
                # Lightning / Sowilo zigzag rune
                for pt in ((7, 3), (6, 3), (5, 4), (4, 5), (5, 5), (6, 6), (7, 7), (6, 8), (5, 8), (4, 8)):
                    surf.set_at(pt, sigil_col)
            elif pattern == 5:
                # Chalice / Algiz elk-horn rune
                for y in range(4, 9):
                    surf.set_at((5, y), sigil_col)
                    surf.set_at((6, y), sigil_col)
                surf.set_at((3, 3), sigil_col)
                surf.set_at((4, 4), sigil_col)
                surf.set_at((8, 3), sigil_col)
                surf.set_at((7, 4), sigil_col)
            elif pattern == 6:
                # Ingwaz / twin-chevron ward rune
                for pt in ((5, 3), (6, 3), (4, 4), (7, 4), (3, 5), (8, 5), (4, 6), (7, 6), (5, 7), (6, 7), (4, 8), (7, 8)):
                    surf.set_at(pt, sigil_col)
            else:
                # Spiral / Jera twin-hook rune
                for pt in ((4, 3), (5, 3), (6, 3), (3, 4), (3, 5), (5, 5), (6, 6), (8, 6), (8, 7), (5, 8), (6, 8), (7, 8)):
                    surf.set_at(pt, sigil_col)

            # Tier/variant accent pips so all 32 spell IDs remain visually distinct
            bit_slots = ((3, 3), (8, 3), (3, 8), (8, 8), (5, 4), (6, 7))
            for b_idx, (bx, by) in enumerate(bit_slots):
                if (h >> (b_idx + 4)) & 1:
                    surf.set_at((bx, by), fg)

            if self.scale == 1:
                self._cache[key] = surf
            else:
                self._cache[key] = pygame.transform.scale(
                    surf, (12 * self.scale, 12 * self.scale)
                )
        return self._cache[key]

    def get_glyph_sprite(
        self, glyph_type: str, used: bool = False, frame: int = 0
    ) -> pygame.Surface:
        g_type = glyph_type.upper()
        idx = frame % 4
        key = (f"glyph_{g_type}_{int(used)}_{idx}", self.scale)
        if key not in self._cache:
            size = 24 * self.scale
            surf = pygame.Surface((size, size), flags=pygame.SRCALPHA)
            cx = size // 2
            cy = size // 2
            pulse = (0, 1, 2, 1)[idx]
            r = int(size * 0.42) + pulse * max(1, self.scale // 2)

            fg = (96, 104, 120, 200) if used else (248, 216, 64, 255)
            accent = (64, 72, 84, 180) if used else (96, 244, 240, 255)
            border = (32, 36, 48, 255)

            pygame.draw.circle(surf, border, (cx, cy), r + 2)
            pygame.draw.circle(surf, (44, 48, 64, 235), (cx, cy), r)
            if not used and pulse:
                ring = r + 2 + pulse
                pygame.draw.circle(surf, (*accent[:3], 120), (cx, cy), ring, width=1)
            pygame.draw.circle(surf, fg, (cx, cy), r, width=max(1, self.scale))

            inner = int(r * 0.68)
            if g_type == "SORCERY":
                pts = [
                    (cx, cy - inner),
                    (cx - inner, cy + int(inner * 0.75)),
                    (cx + inner, cy + int(inner * 0.75)),
                ]
                pygame.draw.polygon(surf, accent, pts, width=max(1, self.scale))
            elif g_type == "POWER":
                pts_up = [
                    (cx, cy - inner),
                    (cx - int(inner * 0.85), cy + int(inner * 0.5)),
                    (cx + int(inner * 0.85), cy + int(inner * 0.5)),
                ]
                pts_dn = [
                    (cx, cy + inner),
                    (cx - int(inner * 0.85), cy - int(inner * 0.5)),
                    (cx + int(inner * 0.85), cy - int(inner * 0.5)),
                ]
                pygame.draw.polygon(surf, accent, pts_up, width=max(1, self.scale))
                pygame.draw.polygon(surf, accent, pts_dn, width=max(1, self.scale))
            elif g_type == "SEEING":
                rect = pygame.Rect(cx - inner, cy - inner // 2, inner * 2, inner)
                pygame.draw.ellipse(surf, accent, rect, width=max(1, self.scale))
                pygame.draw.circle(surf, fg, (cx, cy), max(2, inner // 3))
            elif g_type == "TRAVEL":
                # 16x16 exact floor-tile stone stairwell matching dungeon slate masonry
                stair_pal = dict(PALETTE)
                stair_pal.update(
                    {
                        "F": (108, 92, 70, 200),     # Subtle floor-tile blend rim
                        "B": (48, 56, 74, 255),      # Chiseled slate stairwell border
                        "#": (16, 20, 28, 255),      # Deep stone mortar shadow
                        "H": (88, 102, 128, 255),    # Crisp chiseled top step edge
                        "T": (56, 66, 88, 255),      # Dark slate stone step tread
                        "R": (30, 36, 50, 255),      # Recessed stone step riser
                        "K": (12, 14, 20, 255),      # Dark lower shaft opening
                    }
                )
                stair_surf = _render_ascii_grid(_STAIRWAY_GRID, stair_pal, self.scale)
                self._cache[key] = stair_surf
                return stair_surf
            elif g_type == "RESET":
                # Counter-clockwise circular arrow: a near-full ring with a
                # triangular head, reading as "restore / refill".
                arc = pygame.Rect(
                    cx - inner, cy - inner, inner * 2, inner * 2
                )
                pygame.draw.arc(
                    surf, accent, arc, 0.55, math.tau - 0.45, max(1, self.scale)
                )
                head = max(2, inner // 3)
                hx = cx + int(inner * math.cos(0.55))
                hy = cy + int(inner * math.sin(0.55))
                pygame.draw.polygon(
                    surf,
                    accent,
                    [
                        (hx + head, hy - head),
                        (hx - head, hy),
                        (hx + head, hy + head),
                    ],
                )

            self._cache[key] = self._finish_entity(surf)
        return self._cache[key]

    def get_projectile_sprite(self, tier: int = 1, frame: int = 0) -> pygame.Surface:
        idx = frame % 6
        key = (f"proj_t{tier}_f{idx}", self.scale)
        if key not in self._cache:
            tier_colors = [
                (96, 232, 120, 255),
                (72, 224, 248, 255),
                (128, 160, 255, 255),
                (248, 128, 32, 255),
                (248, 224, 56, 255),
                (232, 64, 232, 255),
                (255, 64, 80, 255),
                (255, 255, 255, 255),
            ]
            color = tier_colors[(max(1, tier) - 1) % len(tier_colors)]
            radius = (3 + min(3, tier // 3)) * self.scale
            pad = max(1, self.scale)
            size = radius * 2 + pad * 2
            surf = pygame.Surface((size, size), flags=pygame.SRCALPHA)
            cx = cy = size // 2
            ring = radius + pad - 1
            # Soft outer glow + rotating rune ring.
            pygame.draw.circle(surf, (*color[:3], 80), (cx, cy), radius + 2)
            pygame.draw.circle(surf, (*color[:3], 190), (cx, cy), ring, width=max(1, self.scale))
            for i in range(4):
                ang = math.tau * (i / 4.0 + idx / 24.0)
                dx = int(math.cos(ang) * ring)
                dy = int(math.sin(ang) * ring)
                pygame.draw.circle(surf, (255, 255, 255, 235), (cx + dx, cy + dy), pad)
            # Bright core.
            pygame.draw.circle(surf, color, (cx, cy), radius)
            pygame.draw.circle(surf, (255, 255, 255, 255), (cx, cy), max(1, radius // 2))
            self._cache[key] = surf
        return self._cache[key]

    def build_room_floor_tile(self, level_index: int = 0, tile_size: int = 16) -> pygame.Surface:
        key = (f"floor_{level_index}_{tile_size}", self.scale)
        if key not in self._cache:
            tints = [
                (34, 38, 52),
                (44, 34, 48),
                (30, 46, 44),
                (48, 40, 32),
                (36, 36, 58),
                (52, 32, 36),
                (28, 42, 54),
                (46, 44, 34),
            ]
            base = tints[level_index % len(tints)]
            size = tile_size * self.scale
            surf = pygame.Surface((size, size))
            surf.fill(base)
            border_dark = tuple(max(0, c - 10) for c in base)
            highlight = tuple(min(255, c + 8) for c in base)
            pygame.draw.rect(surf, border_dark, pygame.Rect(0, 0, size, size), width=1)
            pygame.draw.line(surf, highlight, (1, 1), (size - 2, 1))
            for idx in range(3):
                px = int((math.sin(idx * 2.1 + level_index) * 0.35 + 0.5) * (size - 4)) + 2
                py = int((math.cos(idx * 1.7 + level_index) * 0.35 + 0.5) * (size - 4)) + 2
                surf.set_at((px, py), border_dark)
            self._cache[key] = surf
        return self._cache[key]

    def build_stone_wall_tile(
        self, level_index: int = 0, variant: int = 0
    ) -> pygame.Surface:
        """A cold 32x32 slate ashlar block: offset courses, charcoal mortar.

        Top/left edges catch a silver-grey bevel while the bottom/right edges sink
        into shade, and a heavy crenellated cap crowns the block so walls read as
        raised cold masonry above the warm floor.
        """
        key = (f"stone_wall_{level_index}_{variant}", 1)
        if key not in self._cache:
            size = 32
            base = _KEEP_WALL[(level_index + variant) % len(_KEEP_WALL)]
            surf = pygame.Surface((size, size))
            surf.fill(base)
            mortar = (18, 20, 26)
            hi = (168, 176, 192)
            hi2 = tuple(min(255, c + 22) for c in base)
            lo = tuple(max(0, c - 30) for c in base)
            lo2 = tuple(max(0, c - 46) for c in base)
            # 1px charcoal mortar frame.
            pygame.draw.rect(surf, mortar, pygame.Rect(0, 0, size, size), 1)
            # Top-left silver highlight, bottom-right shade.
            pygame.draw.line(surf, hi, (1, 1), (size - 2, 1))
            pygame.draw.line(surf, hi2, (1, 1), (1, size - 2))
            pygame.draw.line(surf, lo, (1, size - 2), (size - 2, size - 2))
            pygame.draw.line(surf, lo2, (size - 2, 1), (size - 2, size - 2))
            # Staggered offset course: mid mortar line + a vertical joint per course.
            mid = size // 2
            pygame.draw.line(surf, mortar, (1, mid), (size - 2, mid))
            upper_joint = size // 4 if variant % 2 == 0 else (3 * size) // 4
            pygame.draw.line(surf, mortar, (upper_joint, 1), (upper_joint, mid))
            lower_joint = (3 * size) // 4 if variant % 2 == 0 else size // 4
            pygame.draw.line(surf, mortar, (lower_joint, mid), (lower_joint, size - 2))
            # Heavy crenellated cap: an iron-stone band with raised merlons.
            cap_h = 5
            pygame.draw.rect(surf, (40, 44, 54), pygame.Rect(1, 1, size - 2, cap_h))
            pygame.draw.line(surf, hi, (1, 1), (size - 2, 1))
            pygame.draw.line(surf, lo2, (1, 1 + cap_h), (size - 2, 1 + cap_h))
            for mx in range(2, size - 3, 7):
                pygame.draw.rect(surf, (52, 58, 70), pygame.Rect(mx, 1, 4, cap_h + 1))
                pygame.draw.line(surf, hi2, (mx, 1), (mx + 3, 1))
            crack = (34, 38, 48)
            _draw_cracks(surf, crack, level_index * 131 + variant * 977 + 17, size)
            self._cache[key] = surf
        return self._cache[key]

    def build_pillar_cap(self, variant: int = 0) -> pygame.Surface:
        """A 32x32 SRCALPHA cold slate cap with a bright silver-grey top bevel."""
        key = (f"pillar_cap_{variant}", 2)
        if key not in self._cache:
            size = 32
            surf = pygame.Surface((size, size), flags=pygame.SRCALPHA)
            stone = _KEEP_WALL[variant % len(_KEEP_WALL)]
            hi = (150, 160, 182)
            silver = (204, 210, 224)
            lo = tuple(max(0, c - 26) for c in stone)
            # Chamfered cap slab across the top third.
            cap_h = 12
            pygame.draw.rect(surf, (*stone, 255), pygame.Rect(1, 3, size - 2, cap_h))
            # Bright silver-grey top row reads lighter than the slate body.
            pygame.draw.rect(surf, (*silver, 255), pygame.Rect(1, 0, size - 2, 3))
            pygame.draw.line(surf, hi, (1, 3), (size - 2, 3))
            pygame.draw.line(surf, lo, (1, 3 + cap_h), (size - 2, 3 + cap_h))
            pygame.draw.line(surf, hi, (1, 3), (1, 3 + cap_h))
            pygame.draw.line(surf, lo, (size - 2, 3), (size - 2, 3 + cap_h))
            # Three merlons poking up above the silver cap.
            merlon_w = 6
            for i in range(3):
                mx = 2 + i * (size - 4 - merlon_w) // 2
                pygame.draw.rect(surf, (*stone, 255), pygame.Rect(mx, 0, merlon_w, 4))
                pygame.draw.line(surf, (*silver, 255), (mx, 0), (mx + merlon_w - 1, 0))
            # Decorative arrow-slit shadow under the cap.
            slit_x = size // 2 + (1 if variant % 2 else -1)
            pygame.draw.line(surf, (*lo, 255), (slit_x, 16), (slit_x, 24), 2)
            self._cache[key] = surf
        return self._cache[key]

    def build_carpet_tile(self, kind: str = "crimson", variant: int = 0) -> pygame.Surface:
        """A 32x32 woven carpet overlay with gold fringe and a border motif."""
        key = (f"carpet_{kind}_{variant}", 1)
        if key not in self._cache:
            size = 32
            field, shade = _CARPET_TINTS.get(kind, _CARPET_TINTS["crimson"])
            shift = (variant * 5) % 9 - 4
            field = tuple(max(0, min(255, c + shift)) for c in field)
            surf = pygame.Surface((size, size), flags=pygame.SRCALPHA)
            surf.fill((*field, 255))
            # Gold fringe border.
            pygame.draw.rect(surf, _GOLD, pygame.Rect(0, 0, size, size), 1)
            pygame.draw.rect(surf, shade, pygame.Rect(2, 2, size - 4, size - 4), 1)
            # Corner diamonds / inner medallion.
            mid = size // 2
            for cx_, cy_ in ((4, 4), (size - 5, 4), (4, size - 5), (size - 5, size - 5)):
                pygame.draw.line(surf, _GOLD, (cx_ - 1, cy_), (cx_ + 1, cy_))
                pygame.draw.line(surf, _GOLD, (cx_, cy_ - 1), (cx_, cy_ + 1))
            pygame.draw.circle(surf, shade, (mid, mid), 6)
            pygame.draw.circle(surf, _GOLD, (mid, mid), 6, 1)
            pygame.draw.line(surf, _GOLD, (mid - 3, mid), (mid + 3, mid))
            pygame.draw.line(surf, _GOLD, (mid, mid - 3), (mid, mid + 3))
            self._cache[key] = surf
        return self._cache[key]

    def build_carpet_rug(self, kind: str) -> pygame.Surface:
        """A multi-tile woven crimson rug: continuous border, gold fringes and medallion.

        ``kind`` selects the footprint: ``carpet_rug_2x2`` (64x64),
        ``carpet_runner_h`` (64x32) or ``carpet_runner_v`` (32x64). Deterministic.
        """
        sizes = {
            "carpet_rug_2x2": (64, 64),
            "carpet_runner_h": (64, 32),
            "carpet_runner_v": (32, 64),
        }
        w, h = sizes.get(kind, (64, 64))
        key = (f"carpet_rug_{kind}", 1)
        if key not in self._cache:
            field = (122, 26, 38)
            shade = (72, 14, 24)
            highlight = (156, 44, 58)
            surf = pygame.Surface((w, h), flags=pygame.SRCALPHA)
            surf.fill((*field, 255))
            # Woven weft lines.
            for yy in range(0, h, 4):
                pygame.draw.line(surf, shade, (0, yy), (w - 1, yy))
            # Continuous double border.
            pygame.draw.rect(surf, shade, pygame.Rect(0, 0, w, h), 3)
            pygame.draw.rect(surf, _GOLD, pygame.Rect(0, 0, w, h), 1)
            pygame.draw.rect(surf, _GOLD, pygame.Rect(3, 3, w - 6, h - 6), 1)
            # Gold end-fringes perpendicular to the long axis.
            if w >= h:
                for yy in range(4, h - 4, 3):
                    pygame.draw.line(surf, _GOLD, (1, yy), (3, yy))
                    pygame.draw.line(surf, _GOLD, (w - 4, yy), (w - 2, yy))
            if h >= w:
                for xx in range(4, w - 4, 3):
                    pygame.draw.line(surf, _GOLD, (xx, 1), (xx, 3))
                    pygame.draw.line(surf, _GOLD, (xx, h - 4), (xx, h - 2))
            # Central woven medallion.
            mx, my = w // 2, h // 2
            r = max(4, min(w, h) // 4)
            pygame.draw.circle(surf, shade, (mx, my), r)
            pygame.draw.circle(surf, _GOLD, (mx, my), r, 1)
            pygame.draw.circle(surf, highlight, (mx, my), max(1, r // 2))
            pygame.draw.line(surf, _GOLD, (mx - r + 2, my), (mx + r - 2, my))
            pygame.draw.line(surf, _GOLD, (mx, my - r + 2), (mx, my + r - 2))
            # Corner diamonds.
            for cx_, cy_ in ((6, 6), (w - 7, 6), (6, h - 7), (w - 7, h - 7)):
                pygame.draw.polygon(
                    surf, _GOLD, [(cx_, cy_ - 2), (cx_ + 2, cy_), (cx_, cy_ + 2), (cx_ - 2, cy_)]
                )
            self._cache[key] = surf
        return self._cache[key]

    def build_flagstone_tile(
        self, level_index: int = 0, variant: int = 0
    ) -> pygame.Surface:
        """A warm 32x32 granite paver with beveled seams and subtle variation."""
        key = (f"flagstone_{level_index}_{variant}", 1)
        if key not in self._cache:
            size = 32
            base = _WARM_FLOOR[(level_index + variant) % len(_WARM_FLOOR)]
            shift = (variant * 7) % 11 - 5
            base = tuple(max(0, min(255, c + shift)) for c in base)
            surf = pygame.Surface((size, size))
            surf.fill(base)
            hi = tuple(min(255, c + 18) for c in base)
            lo = tuple(max(0, c - 22) for c in base)
            # Beveled seam.
            pygame.draw.line(surf, hi, (2, 2), (size - 3, 2))
            pygame.draw.line(surf, hi, (2, 2), (2, size - 3))
            pygame.draw.line(surf, lo, (2, size - 3), (size - 3, size - 3))
            pygame.draw.line(surf, lo, (size - 3, 2), (size - 3, size - 3))
            pygame.draw.rect(surf, lo, pygame.Rect(0, 0, size, size), 1)
            crack = tuple(max(0, c - 30) for c in base)
            seed = level_index * 313 + variant * 661 + 29
            _draw_cracks(surf, crack, seed, size)
            # A few darker flecks for granite speckle.
            v = seed * 5 + 1
            speck = tuple(max(0, c - 16) for c in base)
            for _ in range(4):
                v = (v * 1103515245 + 12345) & 0x7FFFFFFF
                sx = 3 + v % (size - 6)
                v = (v * 1103515245 + 12345) & 0x7FFFFFFF
                sy = 3 + v % (size - 6)
                surf.set_at((sx, sy), speck)
            self._cache[key] = surf
        return self._cache[key]

    def build_wall_shadow_strip(
        self, width: int, height: int = 4
    ) -> pygame.Surface:
        """A SRCALPHA drop-shadow fading from the wall side (top) to the floor."""
        width = max(1, int(width))
        height = max(1, int(height))
        key = (f"wall_shadow_{width}x{height}", 1)
        if key not in self._cache:
            surf = pygame.Surface((width, height), flags=pygame.SRCALPHA)
            surf.fill((0, 0, 0, 0))
            denom = max(1, height - 1)
            for y in range(height):
                alpha = round(85 * (1.0 - y / float(denom)))
                if alpha <= 0:
                    continue
                pygame.draw.line(surf, (0, 0, 0, alpha), (0, y), (width - 1, y))
            self._cache[key] = surf
        return self._cache[key]

    def build_glow_halo(
        self, radius: int, color: tuple[int, int, int] = (255, 170, 60)
    ) -> pygame.Surface:
        """A soft SRCALPHA radial glow used for flame spill and portal light."""
        key = (f"glow_{radius}_{color}", 1)
        if key not in self._cache:
            size = max(2, radius * 2)
            surf = pygame.Surface((size, size), flags=pygame.SRCALPHA)
            steps = max(3, radius)
            for i in range(steps, 0, -1):
                rr = int(radius * i / steps)
                alpha = int(70 * (1.0 - i / steps) ** 1.4)
                if alpha <= 0:
                    continue
                pygame.draw.circle(surf, (*color, alpha), (radius, radius), rr)
            self._cache[key] = surf
        return self._cache[key]


    @staticmethod
    def _flame(frame: int, height: int, width: int) -> pygame.Surface:
        """A small 3-frame flame surface (caller positions it)."""
        idx = frame % 3
        surf = pygame.Surface((width * 2, height + 4), flags=pygame.SRCALPHA)
        fx = width
        sway = (idx % 3) - 1
        outer = [
            (fx - width // 2, height + 3),
            (fx - width // 2 - 1, height - height // 3),
            (fx + sway, 0),
            (fx + width // 2 + 1, height - height // 3),
            (fx + width // 2, height + 3),
        ]
        pygame.draw.polygon(surf, (230, 110, 30), outer)
        inner = [
            (fx - width // 3, height + 2),
            (fx - 1, height - height // 2),
            (fx + sway, height // 3),
            (fx + 1, height - height // 2),
            (fx + width // 3, height + 2),
        ]
        pygame.draw.polygon(surf, (250, 210, 90), inner)
        pygame.draw.circle(surf, (255, 248, 220), (fx, height - 2), 1)
        return surf

    def build_sconce_flame(self, frame: int = 0) -> pygame.Surface:
        """A compact 10x14 iron-sconce flame with three flicker frames."""
        idx = frame % 3
        key = (f"sconce_flame_{idx}", 1)
        if key not in self._cache:
            w, h = 10, 14
            surf = pygame.Surface((w, h), flags=pygame.SRCALPHA)
            cx = w // 2
            sway = (0, 1, -1)[idx]
            outer = [(cx - 3, h - 1), (cx - 4, h // 2), (cx + sway, 0),
                     (cx + 4, h // 2), (cx + 3, h - 1)]
            pygame.draw.polygon(surf, (230, 110, 30), outer)
            inner = [(cx - 1, h - 2), (cx - 2, h // 2), (cx + sway, h // 3),
                     (cx + 2, h // 2), (cx + 1, h - 2)]
            pygame.draw.polygon(surf, (250, 210, 90), inner)
            pygame.draw.circle(surf, (255, 248, 220), (cx, h - 3), 1)
            self._cache[key] = surf
        return self._cache[key]

    def build_sconce(self, frame: int = 0) -> pygame.Surface:
        """A compact iron wall bracket topped with the 10x14 sconce flame."""
        key = (f"sconce_{frame % 3}", 1)
        if key not in self._cache:
            w, h = 12, 18
            surf = pygame.Surface((w, h), flags=pygame.SRCALPHA)
            iron = (48, 46, 54)
            iron_hi = (92, 92, 104)
            # Back plate against the wall.
            pygame.draw.rect(surf, iron, pygame.Rect(5, 3, 3, 9))
            pygame.draw.line(surf, iron_hi, (6, 4), (6, 11))
            # Arm and cup.
            pygame.draw.line(surf, iron, (6, 11), (6, 14), 2)
            pygame.draw.rect(surf, iron, pygame.Rect(3, 12, 7, 3))
            pygame.draw.line(surf, iron_hi, (3, 12), (9, 12))
            flame = self.build_sconce_flame(frame)
            surf.blit(flame, flame.get_rect(midbottom=(6, 14)))
            self._cache[key] = surf
        return self._cache[key]

    def build_brazier(self, frame: int = 0) -> pygame.Surface:
        """An iron fire-bowl on a tripod with grounded feet and a 3-frame flame."""
        key = (f"brazier_{frame % 3}", 1)
        if key not in self._cache:
            w, h = 22, 30
            surf = pygame.Surface((w, h), flags=pygame.SRCALPHA)
            iron = (46, 44, 52)
            iron_hi = (96, 96, 108)
            ember = (232, 96, 32)
            # Tripod legs splaying to broad grounded feet on the bottom rows.
            pygame.draw.line(surf, iron, (11, 19), (3, h - 2), 3)
            pygame.draw.line(surf, iron, (11, 19), (19, h - 2), 3)
            pygame.draw.line(surf, iron, (11, 19), (11, h - 2), 3)
            pygame.draw.rect(surf, iron, pygame.Rect(1, h - 3, 5, 3))
            pygame.draw.rect(surf, iron, pygame.Rect(w - 6, h - 3, 5, 3))
            pygame.draw.rect(surf, iron, pygame.Rect(9, h - 3, 4, 3))
            # Bowl.
            pygame.draw.polygon(
                surf, iron, [(3, 14), (19, 14), (16, 22), (6, 22)]
            )
            pygame.draw.line(surf, iron_hi, (3, 14), (19, 14))
            pygame.draw.line(surf, ember, (6, 16), (16, 16), 2)
            flame = self._flame(frame, 14, 6)
            surf.blit(flame, flame.get_rect(midbottom=(11, 16)))
            self._cache[key] = surf
        return self._cache[key]

    def build_banner(self, kind: str = "crimson") -> pygame.Surface:
        """A hanging heraldic banner with a gold pole and crest."""
        key = (f"banner_{kind}", 1)
        if key not in self._cache:
            w, h = 18, 30
            surf = pygame.Surface((w, h), flags=pygame.SRCALPHA)
            cloth_colors = {
                "crimson": (150, 30, 44),
                "emerald": (28, 132, 78),
                "gold": (196, 152, 44),
            }
            cloth = cloth_colors.get(kind, cloth_colors["crimson"])
            shade = tuple(max(0, c - 46) for c in cloth)
            # Gold hanging pole.
            pygame.draw.rect(surf, _GOLD, pygame.Rect(1, 2, w - 2, 2))
            pygame.draw.circle(surf, (240, 220, 140), (2, 3), 1)
            pygame.draw.circle(surf, (240, 220, 140), (w - 3, 3), 1)
            # Cloth with a swallowtail bottom.
            pts = [(3, 5), (w - 3, 5), (w - 3, 24), (w // 2, 20), (3, 24)]
            pygame.draw.polygon(surf, cloth, pts)
            pygame.draw.line(surf, shade, (4, 6), (4, 23))
            pygame.draw.line(surf, shade, (w - 4, 6), (w - 4, 23))
            # Central crest diamond.
            cx, cy = w // 2, 13
            pygame.draw.polygon(
                surf, _GOLD, [(cx, cy - 4), (cx + 4, cy), (cx, cy + 4), (cx - 4, cy)]
            )
            pygame.draw.polygon(
                surf, shade, [(cx, cy - 2), (cx + 2, cy), (cx, cy + 2), (cx - 2, cy)]
            )
            self._cache[key] = surf
        return self._cache[key]

    def build_barrel(self) -> pygame.Surface:
        """A coopered wooden barrel with iron hoops."""
        key = ("barrel", 1)
        if key not in self._cache:
            w, h = 20, 24
            surf = pygame.Surface((w, h), flags=pygame.SRCALPHA)
            wood = (120, 84, 52)
            wood_hi = (156, 114, 74)
            wood_lo = (78, 54, 34)
            hoop = (74, 70, 80)
            pygame.draw.rect(surf, wood, pygame.Rect(2, 4, w - 4, h - 6))
            pygame.draw.ellipse(surf, wood, pygame.Rect(2, 1, w - 4, 8))
            pygame.draw.ellipse(surf, wood_lo, pygame.Rect(2, h - 9, w - 4, 8))
            # Staves.
            for sx in range(5, w - 3, 4):
                pygame.draw.line(surf, wood_lo, (sx, 5), (sx, h - 5))
                pygame.draw.line(surf, wood_hi, (sx + 1, 6), (sx + 1, h - 6))
            # Iron hoops.
            pygame.draw.line(surf, hoop, (2, 8), (w - 3, 8), 2)
            pygame.draw.line(surf, hoop, (2, h - 8), (w - 3, h - 8), 2)
            self._cache[key] = surf
        return self._cache[key]

    def build_bookshelf(self) -> pygame.Surface:
        """A wooden bookshelf packed with colourful spines."""
        key = ("bookshelf", 1)
        if key not in self._cache:
            w, h = 22, 28
            surf = pygame.Surface((w, h), flags=pygame.SRCALPHA)
            wood = (96, 64, 40)
            wood_hi = (132, 92, 58)
            pygame.draw.rect(surf, wood, pygame.Rect(1, 1, w - 2, h - 2))
            pygame.draw.rect(surf, wood_hi, pygame.Rect(1, 1, w - 2, h - 2), 1)
            spines = [
                (196, 60, 64),
                (72, 140, 208),
                (96, 180, 96),
                (212, 176, 64),
                (168, 96, 200),
                (220, 220, 220),
            ]
            for shelf_y in (3, 13):
                pygame.draw.line(surf, (60, 40, 26), (2, shelf_y + 8), (w - 3, shelf_y + 8), 2)
                bx = 3
                for i, color in enumerate(spines):
                    bw = 2 + (i % 2)
                    bh = 6 + (i % 3)
                    if bx + bw > w - 3:
                        break
                    pygame.draw.rect(surf, color, pygame.Rect(bx, shelf_y + 8 - bh, bw, bh))
                    bx += bw + 1
            self._cache[key] = self._finish_entity(surf)
        return self._cache[key]

    def build_pedestal(self, kind: str = "gargoyle") -> pygame.Surface:
        """A stepped stone pedestal topped with a carved gargoyle."""
        key = (f"pedestal_{kind}", 1)
        if key not in self._cache:
            w, h = 22, 30
            surf = pygame.Surface((w, h), flags=pygame.SRCALPHA)
            stone = (120, 112, 100)
            stone_hi = (168, 158, 140)
            stone_lo = (78, 72, 64)
            # Stepped base and column.
            pygame.draw.rect(surf, stone, pygame.Rect(3, h - 6, w - 6, 5))
            pygame.draw.line(surf, stone_hi, (3, h - 6), (w - 4, h - 6))
            pygame.draw.rect(surf, stone, pygame.Rect(6, 12, w - 12, h - 17))
            pygame.draw.line(surf, stone_hi, (6, 12), (6, h - 6))
            pygame.draw.line(surf, stone_lo, (w - 7, 12), (w - 7, h - 6))
            pygame.draw.rect(surf, stone, pygame.Rect(4, 9, w - 8, 4))
            # Gargoyle: hunched body, wings, glowing eyes.
            body = (92, 86, 80)
            pygame.draw.ellipse(surf, body, pygame.Rect(7, 1, w - 14, 11))
            pygame.draw.polygon(surf, stone_lo, [(6, 6), (0, 0), (7, 8)])
            pygame.draw.polygon(surf, stone_lo, [(w - 7, 6), (w - 1, 0), (w - 8, 8)])
            pygame.draw.circle(surf, (236, 84, 48), (10, 5), 1)
            pygame.draw.circle(surf, (236, 84, 48), (w - 11, 5), 1)
            self._cache[key] = surf
        return self._cache[key]

    def build_shield(self, kind: str = "crimson") -> pygame.Surface:
        """A heater shield with a gold rim and a heraldic field."""
        key = (f"shield_{kind}", 1)
        if key not in self._cache:
            w, h = 16, 20
            surf = pygame.Surface((w, h), flags=pygame.SRCALPHA)
            field, shade = _HERALDIC_COLORS.get(kind, _HERALDIC_COLORS["crimson"])
            body = [(2, 1), (w - 3, 1), (w - 3, 10), (w // 2, h - 2), (2, 10)]
            pygame.draw.polygon(surf, _GOLD, body)
            inner = [(4, 3), (w - 5, 3), (w - 5, 10), (w // 2, h - 4), (4, 10)]
            pygame.draw.polygon(surf, field, inner)
            pygame.draw.line(surf, shade, (4, 4), (4, 10))
            pygame.draw.line(surf, shade, (w - 5, 4), (w - 5, 10))
            cx = w // 2
            pygame.draw.line(surf, _GOLD, (cx, 4), (cx, h - 5), 2)
            pygame.draw.line(surf, _GOLD, (5, 8), (w - 6, 8), 2)
            self._cache[key] = self._finish_entity(surf)
        return self._cache[key]

    def build_crest(self, kind: str = "gold") -> pygame.Surface:
        """A heraldic crest medallion on a short wall plaque."""
        key = (f"crest_{kind}", 1)
        if key not in self._cache:
            w, h = 16, 18
            surf = pygame.Surface((w, h), flags=pygame.SRCALPHA)
            field, shade = _HERALDIC_COLORS.get(kind, _HERALDIC_COLORS["gold"])
            pygame.draw.rect(surf, (40, 44, 54), pygame.Rect(1, 1, w - 2, h - 2))
            pygame.draw.rect(surf, _GOLD, pygame.Rect(1, 1, w - 2, h - 2), 1)
            cx, cy = w // 2, h // 2
            pygame.draw.polygon(surf, field, [(cx, 4), (w - 4, cy), (cx, h - 4), (4, cy)])
            pygame.draw.polygon(surf, shade, [(cx, 6), (w - 6, cy), (cx, h - 6), (6, cy)], 1)
            pygame.draw.circle(surf, _GOLD, (cx, cy), 2)
            self._cache[key] = self._finish_entity(surf)
        return self._cache[key]

    def build_crossed_weapons(self) -> pygame.Surface:
        """Two crossed swords mounted on the wall."""
        key = ("crossed_weapons", 1)
        if key not in self._cache:
            w, h = 22, 20
            surf = pygame.Surface((w, h), flags=pygame.SRCALPHA)
            steel = (196, 202, 214)
            steel_lo = (118, 126, 142)
            hilt = (140, 96, 48)
            for flip in (False, True):
                x0, y0 = (2, 2) if not flip else (w - 3, 2)
                x1, y1 = (w - 3, h - 3) if not flip else (2, h - 3)
                pygame.draw.line(surf, steel, (x0, y0), (x1, y1), 2)
                pygame.draw.line(surf, steel_lo, (x0, y0 + 1), (x1, y1 + 1), 1)
                pygame.draw.line(surf, hilt, (x0, y0), (x0 + (3 if not flip else -3), y0 + 3), 3)
            pygame.draw.circle(surf, _GOLD, (w // 2, h // 2), 2)
            self._cache[key] = self._finish_entity(surf)
        return self._cache[key]

    def build_window(self, kind: str = "glass", frame: int = 0) -> pygame.Surface:
        """An arched wall window: stained glass glow or a narrow arrow slit."""
        idx = frame % 4
        key = (f"window_{kind}_{idx}", 1)
        if key not in self._cache:
            w, h = 16, 22
            surf = pygame.Surface((w, h), flags=pygame.SRCALPHA)
            stone = (150, 158, 176)
            stone_lo = (74, 80, 96)
            pygame.draw.rect(surf, stone_lo, pygame.Rect(1, 3, w - 2, h - 4))
            pygame.draw.rect(surf, stone, pygame.Rect(1, 3, w - 2, h - 4), 1)
            if kind == "slit":
                pygame.draw.rect(surf, (20, 22, 30), pygame.Rect(w // 2 - 1, 5, 2, h - 8))
                pygame.draw.line(surf, (240, 200, 90), (w // 2, 6), (w // 2, h - 5))
            else:
                glass_colors = (
                    (72, 224, 248),
                    (96, 232, 120),
                    (248, 216, 64),
                    (232, 96, 232),
                )
                glass = glass_colors[idx]
                pygame.draw.ellipse(surf, glass, pygame.Rect(3, 4, w - 6, h - 8))
                pygame.draw.ellipse(surf, stone_lo, pygame.Rect(3, 4, w - 6, h - 8), 1)
                pygame.draw.line(surf, stone_lo, (w // 2, 5), (w // 2, h - 5), 1)
                pygame.draw.line(surf, stone_lo, (4, h // 2), (w - 5, h // 2), 1)
            self._cache[key] = surf
        return self._cache[key]

    def build_cauldron(self, frame: int = 0) -> pygame.Surface:
        """An iron cauldron with a bubbling alchemical brew."""
        idx = frame % 4
        key = (f"cauldron_{idx}", 1)
        if key not in self._cache:
            w, h = 22, 22
            surf = pygame.Surface((w, h), flags=pygame.SRCALPHA)
            iron = (46, 44, 52)
            iron_hi = (96, 96, 108)
            brew = (72, 200, 96)
            pygame.draw.polygon(surf, iron, [(3, 8), (w - 3, 8), (w - 6, h - 2), (6, h - 2)])
            pygame.draw.line(surf, iron_hi, (3, 8), (w - 3, 8))
            pygame.draw.ellipse(surf, (48, 52, 40), pygame.Rect(3, 5, w - 6, 8))
            pygame.draw.ellipse(surf, brew, pygame.Rect(4, 6, w - 8, 6))
            for i in range(3):
                bx = 6 + ((i * 5 + idx * 3) % (w - 12))
                by = 8 - ((idx + i) % 3)
                pygame.draw.circle(surf, (144, 248, 160), (bx, max(3, by)), 1)
            pygame.draw.line(surf, iron, (6, h - 2), (4, h - 1), 2)
            pygame.draw.line(surf, iron, (w - 7, h - 2), (w - 5, h - 1), 2)
            self._cache[key] = self._finish_entity(surf)
        return self._cache[key]

    def build_weapon_rack(self) -> pygame.Surface:
        """A wooden rack holding spears and axes."""
        key = ("weapon_rack", 1)
        if key not in self._cache:
            w, h = 22, 22
            surf = pygame.Surface((w, h), flags=pygame.SRCALPHA)
            wood = (104, 68, 40)
            wood_hi = (144, 100, 58)
            steel = (196, 202, 214)
            pygame.draw.rect(surf, wood, pygame.Rect(2, 2, w - 4, 3))
            pygame.draw.rect(surf, wood, pygame.Rect(2, h - 6, w - 4, 3))
            pygame.draw.line(surf, wood_hi, (2, 2), (w - 3, 2))
            for sx, weapon in ((5, "spear"), (11, "axe"), (16, "spear")):
                pygame.draw.line(surf, wood, (sx, 3), (sx, h - 5), 2)
                if weapon == "spear":
                    pygame.draw.polygon(
                        surf, steel, [(sx, 0), (sx - 2, 4), (sx + 2, 4)]
                    )
                else:
                    pygame.draw.polygon(
                        surf, steel, [(sx - 3, 4), (sx + 3, 4), (sx + 2, 8), (sx - 2, 8)]
                    )
            self._cache[key] = self._finish_entity(surf)
        return self._cache[key]

    def build_chest(self) -> pygame.Surface:
        """An iron-banded wooden chest with a lock plate."""
        key = ("chest", 1)
        if key not in self._cache:
            w, h = 20, 16
            surf = pygame.Surface((w, h), flags=pygame.SRCALPHA)
            wood = (110, 72, 42)
            wood_hi = (150, 104, 62)
            iron = (70, 72, 84)
            pygame.draw.rect(surf, wood, pygame.Rect(1, 4, w - 2, h - 5))
            pygame.draw.ellipse(surf, wood_hi, pygame.Rect(1, 1, w - 2, 8))
            pygame.draw.line(surf, wood_hi, (2, 9), (w - 3, 9), 1)
            for bx in (4, w - 6):
                pygame.draw.rect(surf, iron, pygame.Rect(bx, 2, 2, h - 4))
            pygame.draw.rect(surf, iron, pygame.Rect(1, 8, w - 2, 2))
            pygame.draw.rect(surf, _GOLD, pygame.Rect(w // 2 - 2, 9, 4, 4))
            self._cache[key] = self._finish_entity(surf)
        return self._cache[key]

    def build_gargoyle(self) -> pygame.Surface:
        """A crouching stone gargoyle with folded wings and ember eyes."""
        key = ("gargoyle", 1)
        if key not in self._cache:
            w, h = 20, 22
            surf = pygame.Surface((w, h), flags=pygame.SRCALPHA)
            stone = (120, 124, 132)
            stone_hi = (168, 172, 182)
            stone_lo = (74, 78, 88)
            pygame.draw.rect(surf, stone_lo, pygame.Rect(2, h - 4, w - 4, 3))
            pygame.draw.ellipse(surf, stone, pygame.Rect(5, 4, w - 10, h - 8))
            pygame.draw.polygon(surf, stone_lo, [(5, 9), (0, 2), (7, 12)])
            pygame.draw.polygon(surf, stone_lo, [(w - 6, 9), (w - 1, 2), (w - 8, 12)])
            pygame.draw.ellipse(surf, stone_hi, pygame.Rect(7, 2, w - 14, 8))
            pygame.draw.circle(surf, (236, 84, 48), (8, 6), 1)
            pygame.draw.circle(surf, (236, 84, 48), (w - 9, 6), 1)
            self._cache[key] = self._finish_entity(surf)
        return self._cache[key]

    def build_torch_flame(self, frame: int) -> pygame.Surface:
        """An animated torch flame (with a soft baked glow) for flicker frame ``frame``."""
        idx = frame % 3
        key = (f"torch_flame_{idx}", 1)
        if key not in self._cache:
            w, h = 24, 34
            surf = pygame.Surface((w, h), flags=pygame.SRCALPHA)
            cx = w // 2
            for radius, alpha in ((13, 26), (10, 40), (7, 60)):
                glow = pygame.Surface((radius * 2, radius * 2), flags=pygame.SRCALPHA)
                pygame.draw.circle(glow, (255, 170, 60, alpha), (radius, radius), radius)
                surf.blit(glow, (cx - radius, h - 10 - radius))
            base_y = h - 6
            tip_y = 6 + (idx % 2) * 2
            sway = (idx % 3) - 1
            outer = [
                (cx - 4, base_y),
                (cx - 5, base_y - 8),
                (cx + sway, tip_y),
                (cx + 5, base_y - 8),
                (cx + 4, base_y),
            ]
            pygame.draw.polygon(surf, (230, 110, 30), outer)
            inner = [
                (cx - 2, base_y - 1),
                (cx - 3, base_y - 7),
                (cx + sway, tip_y + 6),
                (cx + 3, base_y - 7),
                (cx + 2, base_y - 1),
            ]
            pygame.draw.polygon(surf, (250, 210, 90), inner)
            pygame.draw.circle(surf, (255, 248, 210), (cx, base_y - 4), 2)
            self._cache[key] = surf
        return self._cache[key]

    def build_ritual_frame(self, w: int, h: int) -> pygame.Surface:
        """A beveled slate-and-gold ritual panel with corner runes."""
        w = max(16, int(w))
        h = max(16, int(h))
        key = (f"ritual_frame_{w}x{h}", 1)
        if key not in self._cache:
            surf = pygame.Surface((w, h), flags=pygame.SRCALPHA)
            surf.fill((0, 0, 0, 0))
            pygame.draw.rect(surf, (16, 18, 28, 236), pygame.Rect(0, 0, w, h), border_radius=10)
            # Outer stone bevel.
            pygame.draw.rect(surf, (64, 74, 92, 255), pygame.Rect(0, 0, w, h), 8, border_radius=10)
            pygame.draw.rect(surf, (150, 160, 182, 255), pygame.Rect(0, 0, w, h), 2, border_radius=10)
            # Gold trim bands.
            pygame.draw.rect(surf, (*_GOLD, 255), pygame.Rect(8, 8, w - 16, h - 16), 2, border_radius=8)
            pygame.draw.rect(surf, (90, 70, 30, 255), pygame.Rect(11, 11, w - 22, h - 22), 1, border_radius=6)
            # Inner dark recess.
            pygame.draw.rect(surf, (12, 14, 22, 210), pygame.Rect(12, 12, w - 24, h - 24), border_radius=6)
            # Corner rune sigils.
            for cx_, cy_ in ((16, 16), (w - 17, 16), (16, h - 17), (w - 17, h - 17)):
                pygame.draw.polygon(
                    surf, (*_GOLD, 255),
                    [(cx_, cy_ - 5), (cx_ + 5, cy_), (cx_, cy_ + 5), (cx_ - 5, cy_)],
                )
                pygame.draw.polygon(
                    surf, (60, 44, 20, 255),
                    [(cx_, cy_ - 2), (cx_ + 2, cy_), (cx_, cy_ + 2), (cx_ - 2, cy_)], 1,
                )
            self._cache[key] = surf
        return self._cache[key]

    def build_summoning_circle(self, radius: int, phase: int = 0) -> pygame.Surface:
        """A glowing arcane summoning circle with rotating runic ticks."""
        radius = max(8, int(radius))
        ph = int(phase) % 12
        key = (f"summon_circle_{radius}_{ph}", 1)
        if key not in self._cache:
            size = radius * 2
            surf = pygame.Surface((size, size), flags=pygame.SRCALPHA)
            cx = cy = radius
            for rr, alpha in ((radius, 30), (int(radius * 0.8), 45), (int(radius * 0.55), 55)):
                pygame.draw.circle(surf, (120, 80, 200, alpha), (cx, cy), rr)
            pygame.draw.circle(surf, (150, 120, 230, 170), (cx, cy), radius - 2, 2)
            pygame.draw.circle(surf, (96, 232, 232, 190), (cx, cy), int(radius * 0.72), 2)
            pygame.draw.circle(surf, (*_GOLD, 200), (cx, cy), int(radius * 0.45), 1)
            for i in range(12):
                ang = math.tau * (i / 12.0 + ph / 12.0)
                x1 = cx + int(math.cos(ang) * (radius - 3))
                y1 = cy + int(math.sin(ang) * (radius - 3))
                x2 = cx + int(math.cos(ang) * (radius - 8))
                y2 = cy + int(math.sin(ang) * (radius - 8))
                pygame.draw.line(surf, (248, 216, 64, 220), (x1, y1), (x2, y2), 2)
            # Inner hexagram.
            for offset in (0.0, math.pi / 3.0):
                pts = [
                    (
                        cx + int(math.cos(offset + i * math.tau / 3.0) * int(radius * 0.5)),
                        cy + int(math.sin(offset + i * math.tau / 3.0) * int(radius * 0.5)),
                    )
                    for i in range(3)
                ]
                pygame.draw.polygon(surf, (180, 150, 240, 150), pts, 1)
            self._cache[key] = surf
        return self._cache[key]

    def build_chamber_backdrop(self, w: int = 640, h: int = 360) -> pygame.Surface:
        """An opaque stone hall that fully covers the 640x360 logical screen."""
        w = max(64, int(w))
        h = max(64, int(h))
        key = (f"chamber_backdrop_{w}x{h}", 1)
        if key not in self._cache:
            surf = pygame.Surface((w, h), flags=pygame.SRCALPHA)
            surf.fill((16, 18, 26, 255))
            floor_y = int(h * 0.62)
            # Back wall brick courses.
            brick_h = 18
            row = 0
            y = 0
            while y < floor_y:
                offset = 0 if row % 2 == 0 else 24
                shade = 34 + (row % 3) * 4
                for x in range(-48 + offset, w + 48, 48):
                    rect = pygame.Rect(x + 1, y + 1, 46, brick_h - 2)
                    if rect.right > 0 and rect.left < w:
                        pygame.draw.rect(surf, (shade, shade + 2, shade + 8, 255), rect)
                pygame.draw.line(surf, (10, 12, 18, 255), (0, y), (w, y), 1)
                y += brick_h
                row += 1
            # Side pillars.
            for px in (0, w - 44):
                pygame.draw.rect(surf, (24, 26, 34, 255), pygame.Rect(px, 0, 44, floor_y))
                pygame.draw.rect(
                    surf, (52, 54, 64, 255), pygame.Rect(px + 6, 0, 32, floor_y), 2
                )
                for cy in range(40, floor_y - 20, 64):
                    pygame.draw.rect(
                        surf, (40, 42, 52, 255), pygame.Rect(px + 10, cy, 24, 36), 1
                    )
            # Beveled Gothic alcoves filled with arcane stained glass.
            alcove_w, alcove_h = 92, 120
            for ax in (int(w * 0.234), int(w * 0.5), int(w * 0.766)):
                glass_phase = (ax // 80) % 4
                alcove = self.build_alcove(alcove_w, alcove_h, glass_phase)
                surf.blit(alcove, alcove.get_rect(midtop=(ax, int(h * 0.155))))
            # Brazier niches: recessed arch enlarged to hold the 32x46 brazier
            # fully inside, with a warm ember bed for variance. Inner niches are
            # raised so their braziers clear the bolt spine.
            for bx in RITUAL_NICHE_XS:
                niche_cy = ritual_niche_cy(bx)
                niche = pygame.Rect(bx - 20, niche_cy - 28, 40, 56)
                pygame.draw.rect(surf, (10, 12, 18, 255), niche, border_radius=10)
                pygame.draw.rect(surf, (46, 48, 58, 255), niche, 2, border_radius=10)
                pygame.draw.rect(
                    surf,
                    (26, 20, 18, 255),
                    pygame.Rect(niche.centerx - 10, niche.bottom - 10, 20, 5),
                )
                pygame.draw.circle(surf, (232, 96, 32), (niche.centerx, niche.bottom - 9), 2)
                pygame.draw.circle(
                    surf, (250, 210, 90), (niche.centerx - 3, niche.bottom - 10), 1
                )
            # Floor flagstones.
            pygame.draw.rect(surf, (22, 24, 32, 255), pygame.Rect(0, floor_y, w, h - floor_y))
            for fy in range(floor_y, h, 26):
                pygame.draw.line(surf, (12, 14, 20, 255), (0, fy), (w, fy), 1)
                shift = 0 if ((fy - floor_y) // 26) % 2 == 0 else 26
                for fx in range(shift, w, 52):
                    pygame.draw.line(surf, (12, 14, 20, 255), (fx, fy), (fx, fy + 26), 1)
            self._cache[key] = surf
        return self._cache[key]

    def build_pentagram_floor(self, radius: int, phase: int = 0) -> pygame.Surface:
        """A rotating runic pentagram floor decal with gold/cyan double ring."""
        radius = max(12, int(radius))
        ph = int(phase) % 12
        key = (f"pentagram_floor_{radius}_{ph}", 1)
        if key not in self._cache:
            size = radius * 2
            surf = pygame.Surface((size, size), flags=pygame.SRCALPHA)
            cx = cy = radius
            pygame.draw.circle(surf, (90, 60, 160, 40), (cx, cy), radius)
            pygame.draw.circle(surf, (*_GOLD, 210), (cx, cy), radius - 2, 2)
            pygame.draw.circle(surf, (96, 232, 232, 200), (cx, cy), radius - 10, 2)
            # Rotating outer runic ticks.
            for i in range(16):
                ang = math.tau * (i / 16.0 + ph / 48.0)
                x1 = cx + int(math.cos(ang) * (radius - 4))
                y1 = cy + int(math.sin(ang) * (radius - 4))
                x2 = cx + int(math.cos(ang) * (radius - 12))
                y2 = cy + int(math.sin(ang) * (radius - 12))
                pygame.draw.line(surf, (*_GOLD, 200), (x1, y1), (x2, y2), 2)
            # Pentagram star.
            pts = []
            for k in range(5):
                ang = -math.pi / 2.0 + math.tau * (k * 2 % 5) / 5.0 + ph * 0.01
                pts.append(
                    (cx + int(math.cos(ang) * (radius - 18)),
                     cy + int(math.sin(ang) * (radius - 18)))
                )
            pygame.draw.polygon(surf, (180, 150, 240, 150), pts, 2)
            self._cache[key] = surf
        return self._cache[key]

    def build_plinth(self, w: int = 120, h: int = 22) -> pygame.Surface:
        """A beveled stone plinth with a lighter lit top surface."""
        w = max(24, int(w))
        h = max(8, int(h))
        key = (f"plinth_{w}x{h}", 1)
        if key not in self._cache:
            surf = pygame.Surface((w, h), flags=pygame.SRCALPHA)
            pygame.draw.rect(surf, (30, 32, 42, 255), pygame.Rect(0, 0, w, h), border_radius=3)
            pygame.draw.polygon(
                surf,
                (58, 60, 72, 255),
                [(2, 2), (w - 2, 2), (w - 8, max(3, h // 2)), (8, max(3, h // 2))],
            )
            pygame.draw.line(surf, (104, 108, 124, 255), (2, 2), (w - 2, 2), 2)
            pygame.draw.rect(surf, (16, 18, 24, 255), pygame.Rect(0, 0, w, h), 2, border_radius=3)
            self._cache[key] = surf
        return self._cache[key]

    def build_runestone(
        self,
        ch: str,
        locked: bool,
        selected: bool,
        cursor: bool,
        frame: int = 0,
    ) -> pygame.Surface:
        """A 36x42 slate rune tile: gold aura when locked, glows when focused."""
        idx = frame % 4
        key = (
            f"runestone_{ch}_{int(locked)}_{int(selected)}_{int(cursor)}_{idx}",
            1,
        )
        if key not in self._cache:
            w, h = 36, 42
            surf = pygame.Surface((w, h), flags=pygame.SRCALPHA)
            base = (54, 46, 26) if locked else (30, 34, 46)
            pygame.draw.rect(surf, (*base, 255), pygame.Rect(0, 0, w, h), border_radius=7)
            pygame.draw.rect(surf, (74, 82, 100, 255), pygame.Rect(0, 0, w, h), 2, border_radius=7)
            # Recessed stone face (a clean slab, no inner diamond outline).
            face = (22, 26, 38, 255)
            pygame.draw.rect(surf, face, pygame.Rect(4, 4, w - 8, h - 8), border_radius=5)
            pygame.draw.line(surf, (96, 104, 126, 255), (5, 5), (w - 6, 5))
            pygame.draw.line(surf, (58, 66, 84, 255), (5, 5), (5, h - 6))
            pygame.draw.line(surf, (40, 46, 60, 255), (w - 6, 5), (w - 6, h - 6))
            pygame.draw.line(surf, (12, 14, 20, 255), (5, h - 6), (w - 6, h - 6))
            if cursor:
                pygame.draw.rect(surf, (72, 232, 232, 235), pygame.Rect(0, 0, w, h), 2, border_radius=7)
            if selected:
                pygame.draw.rect(
                    surf, (248, 120, 160, 235), pygame.Rect(1, 1, w - 2, h - 2), 2, border_radius=6
                )
            if locked:
                # Emerald/gold aural glow plus sparkling corner pixels.
                pygame.draw.rect(
                    surf, (72, 232, 132, 90), pygame.Rect(1, 1, w - 2, h - 2), 3, border_radius=7
                )
                pygame.draw.rect(
                    surf, (248, 216, 64, 230), pygame.Rect(0, 0, w, h), 1 + idx % 2, border_radius=7
                )
                for cx_, cy_ in ((3, 3), (w - 4, 3), (3, h - 4), (w - 4, h - 4)):
                    pygame.draw.circle(surf, (255, 248, 200, 255), (cx_, cy_), 1 + idx % 2)
            rune_col = (
                (248, 216, 64)
                if locked
                else ((236, 240, 250) if (selected or cursor) else (190, 198, 218))
            )
            if not pygame.font.get_init():
                pygame.font.init()
            font = pygame.font.SysFont("monospace", 18, bold=True)
            shadow = font.render(ch, True, (8, 8, 14))
            glyph = font.render(ch, True, rune_col)
            gr = glyph.get_rect(center=(w // 2, h // 2))
            surf.blit(shadow, (gr.x + 1, gr.y + 2))
            surf.blit(glyph, gr)
            self._cache[key] = surf
        return self._cache[key]

    def build_ritual_beam(
        self, progress: float, time_ratio: float, frame: int = 0
    ) -> pygame.Surface:
        """A multi-layer jagged arcane bolt spanning the ``RITUAL_BEAM_RECT`` band.

        Mervyn's cyan/gold plasma and the Warlock's crimson/violet plasma meet
        near the clash point; colour and intensity shift with time and progress.
        The 3-argument call remains compatible with the previous beam sprite.
        """
        progress = max(0.0, min(1.0, float(progress)))
        time_ratio = max(0.0, min(1.0, float(time_ratio)))
        qp = round(progress * 16)
        qt = round(time_ratio * 8)
        idx = frame % 4
        key = (f"ritual_beam_{qp}_{qt}_{idx}", 1)
        if key not in self._cache:
            rect = RITUAL_BEAM_RECT
            surf = pygame.Surface((rect.width, rect.height), flags=pygame.SRCALPHA)
            spine_abs = self.ritual_beam_geometry(progress, idx)
            spine = [(x - rect.left, y - rect.top) for x, y in spine_abs]
            clash_x = self.ritual_clash_point(progress)[0] - rect.left
            low = time_ratio < 0.3
            # (colour, width, alpha) per layer: glow, mid, white-hot core.
            left_layers = [
                ((40, 120, 255), 8, 55),
                ((96, 232, 232), 4, 150),
                ((255, 248, 190), 1, 210),
            ]
            right_layers = [
                ((150, 40, 220), 8, 55),
                ((232, 64, 96), 4, 150),
                ((255, 210, 240), 1, 210),
            ]
            for li, (lcolor, width, alpha) in enumerate(left_layers):
                rcolor = right_layers[li][0]
                for i in range(len(spine) - 1):
                    x0, y0 = spine[i]
                    x1, y1 = spine[i + 1]
                    midx = (x0 + x1) / 2.0
                    color = rcolor if midx > clash_x else lcolor
                    if low:
                        color = (232, 64, 80)
                    pygame.draw.line(surf, (*color, alpha), (x0, y0), (x1, y1), width)
            self._cache[key] = surf
        return self._cache[key]

    def build_mana_bar(self, ratio: float, phase: int = 0) -> pygame.Surface:
        """A 320x16 mana bar that pulses crimson when the ritual time runs low."""
        ratio = max(0.0, min(1.0, float(ratio)))
        q = round(ratio * 40)
        ph = int(phase) % 8
        key = (f"mana_bar_{q}_{ph}", 1)
        if key not in self._cache:
            w, h = 320, 16
            surf = pygame.Surface((w, h), flags=pygame.SRCALPHA)
            pygame.draw.rect(surf, (26, 22, 34, 255), pygame.Rect(0, 0, w, h), border_radius=4)
            fill = int((w - 6) * ratio)
            if fill > 0:
                if ratio < 0.3:
                    pulse = 10 + (ph % 4) * 10
                    color = tuple(min(255, c + pulse) for c in (232, 48, 64))
                else:
                    color = (248, 216, 64)
                pygame.draw.rect(
                    surf, (*color, 255), pygame.Rect(3, 3, fill, h - 6), border_radius=2
                )
                # Crystal facet: a lit top edge and a translucent inner sheen.
                pygame.draw.line(surf, (255, 255, 255, 150), (4, 4), (2 + fill, 4))
                pygame.draw.line(
                    surf, tuple(int(c * 0.7) for c in color) + (255,), (4, h - 5), (2 + fill, h - 5)
                )
            # Segment dividers cut across the fill as recessed crystal joints.
            for seg in range(1, 10):
                sx = seg * (w // 10)
                pygame.draw.line(surf, (12, 14, 20, 220), (sx, 2), (sx, h - 3), 1)
            # Beveled metallic frame.
            pygame.draw.rect(surf, (168, 176, 196, 255), pygame.Rect(0, 0, w, h), 1, border_radius=4)
            pygame.draw.line(surf, (230, 236, 248, 200), (1, 1), (w - 2, 1))
            pygame.draw.line(surf, (72, 66, 48, 220), (1, h - 2), (w - 2, h - 2))
            for cx_ in (0, w - 1):
                pygame.draw.circle(surf, (196, 160, 64, 255), (cx_, h // 2), 2)
            self._cache[key] = surf
        return self._cache[key]

    def build_vignette(self, w: int, h: int) -> pygame.Surface:
        """A SRCALPHA radial-darkened overlay that darkens the playfield corners."""
        key = (f"vignette_{w}x{h}", 1)
        if key not in self._cache:
            surf = pygame.Surface((w, h), flags=pygame.SRCALPHA)
            cx = w / 2.0
            cy = h / 2.0
            maxd = math.hypot(cx, cy)
            for y in range(h):
                dy = y - cy
                for x in range(w):
                    d = math.hypot(x - cx, dy) / maxd
                    if d <= 0.45:
                        continue
                    alpha = int(min(1.0, (d - 0.45) / 0.55) * 215)
                    if alpha > 0:
                        surf.set_at((x, y), (0, 0, 0, alpha))
            self._cache[key] = surf
        return self._cache[key]

    # ---- Ambient & additive lighting (render-only, consumed by game_app) ----

    def build_ambient_overlay(self, w: int, h: int) -> pygame.Surface:
        """An SRCALPHA indigo wash: clear centre, dark corners for moody depth."""
        w = max(1, int(w))
        h = max(1, int(h))
        key = (f"ambient_{w}x{h}", 1)
        if key not in self._cache:
            surf = pygame.Surface((w, h), flags=pygame.SRCALPHA)
            surf.fill((0, 0, 0, 0))
            cx, cy = w / 2.0, h / 2.0
            maxd = math.hypot(cx, cy) or 1.0
            r, g, b = AMBIENT_INDIGO
            base = 30
            span = max(0, AMBIENT_MAX_ALPHA - base)
            for y in range(h):
                for x in range(w):
                    d = math.hypot(x - cx, y - cy) / maxd
                    ramp = max(0.0, min(1.0, (d - 0.30) / 0.70))
                    surf.set_at((x, y), (r, g, b, base + int(span * ramp)))
            self._cache[key] = surf
        return self._cache[key]

    def build_light_pool(
        self,
        radius: int,
        color: tuple[int, int, int] = LIGHT_WARM,
        intensity: int = 255,
    ) -> pygame.Surface:
        """A radial SRCALPHA light pool meant to be blitted with ``BLEND_RGBA_ADD``."""
        radius = max(1, int(radius))
        intensity = max(0, min(255, int(intensity)))
        key = (f"light_pool_{radius}_{color}_{intensity}", 1)
        if key not in self._cache:
            surf = pygame.Surface((radius * 2, radius * 2), flags=pygame.SRCALPHA)
            steps = max(3, radius)
            for i in range(steps, 0, -1):
                rr = int(radius * i / steps)
                if rr <= 0:
                    continue
                frac = 1.0 - i / steps
                alpha = int(intensity * (frac ** 1.2))
                if alpha <= 0:
                    continue
                rgb = tuple(int(c * frac) for c in color)
                pygame.draw.circle(surf, (*rgb, alpha), (radius, radius), rr)
            self._cache[key] = surf
        return self._cache[key]

    # ---- Ritual duel geometry ---------------------------------------------

    def ritual_clash_point(self, progress: float) -> tuple[int, int]:
        """The clash origin shifted from Mervyn's hand toward the Warlock staff."""
        p = max(0.0, min(1.0, float(progress)))
        bx, by = RITUAL_CLASH_BASE
        tx, ty = RITUAL_WARLOCK_STAFF
        return (round(bx + (tx - bx) * p), round(by + (ty - by) * p))

    def ritual_beam_geometry(
        self, progress: float, frame: int = 0
    ) -> list[tuple[int, int]]:
        """An ordered, connected spine from Mervyn's hand to the Warlock's staff.

        The spine passes through ``ritual_clash_point(progress)`` and jitters
        deterministically per ``frame`` so it reads as one jagged bolt.
        """
        p = max(0.0, min(1.0, float(progress)))
        idx = frame % 4
        ax, ay = RITUAL_MERVYN_HAND
        bx, by = RITUAL_WARLOCK_STAFF
        cx, cy = self.ritual_clash_point(p)
        n = 32
        span = bx - ax
        clash_t = (cx - ax) / span if span else 0.5
        pts: list[tuple[int, int]] = []
        for i in range(n + 1):
            t = i / n
            x = ax + span * t
            y = ay + (by - ay) * t
            env = math.sin(math.pi * t)
            jitter = round(math.sin(i * 1.7 + idx * 1.3) * 5.0 * env)
            px, py = round(x), round(y + jitter)
            if i == 0:
                px, py = ax, ay
            elif i == n:
                px, py = bx, by
            elif abs(t - clash_t) <= 0.5 / n:
                px, py = cx, cy
            pts.append((px, py))
        if (cx, cy) not in pts:
            insert_at = min(
                range(len(pts)), key=lambda k: abs((ax + span * (k / n)) - cx)
            )
            pts.insert(insert_at, (cx, cy))
        return pts

    def build_clash_orb(self, progress: float, frame: int = 0) -> pygame.Surface:
        """A bright, multi-ring clash orb whose hue shifts with progress."""
        p = max(0.0, min(1.0, float(progress)))
        idx = frame % 4
        key = (f"clash_orb_{round(p * 16)}_{idx}", 1)
        if key not in self._cache:
            size = 56
            c = size // 2
            surf = pygame.Surface((size, size), flags=pygame.SRCALPHA)
            core = (int(96 + 140 * p), int(232 - 60 * p), 255)
            for rr, alpha in ((24, 45), (18, 80), (12, 130), (7, 200), (4, 255)):
                pygame.draw.circle(surf, (*core, alpha), (c, c), rr)
            pygame.draw.circle(surf, (255, 255, 255, 255), (c, c), 3)
            for s in range(6):
                ang = math.tau * s / 6 + idx * 0.4
                sx = c + int(math.cos(ang) * 14)
                sy = c + int(math.sin(ang) * 14)
                pygame.draw.circle(surf, (255, 240, 180, 220), (sx, sy), 1)
            self._cache[key] = surf
        return self._cache[key]

    def build_ritual_combatant(
        self, kind: str, tier: int, facing: str, frame: int
    ) -> pygame.Surface:
        """A 90x96 duel combatant whose casting point sits on the beam anchor.

        Mervyn wears a small pointed wizard hat and raises lit casting hands onto
        ``RITUAL_MERVYN_HAND``; the Warlock is a hooded, layered-robe sorcerer
        holding a wooden staff with a glowing gold tip on ``RITUAL_WARLOCK_STAFF``.
        No long diagonal stick-lines are drawn, so every frame keeps clean alpha.
        """
        idx = frame % 4
        key = (f"ritual_combatant_{kind}_{tier}_{facing}_{idx}", 1)
        if key in self._cache:
            return self._cache[key]

        w, h = 90, 96
        surf = pygame.Surface((w, h), flags=pygame.SRCALPHA)
        glow_sizes = (12, 15, 18, 15)
        if kind == "warlock":
            frames = self.get_warlock_frames(tier)
            base = pygame.transform.scale(frames[idx % len(frames)], (72, 72))
            # Face left: mirror the built-in frame so its single real staff is on
            # the left. The baked orb then sits on the mirrored beam anchor.
            sprite = pygame.transform.flip(base, True, False)
            # Anchor the baked orb on RITUAL_WARLOCK_STAFF (local 11,48), deriving
            # the blit offset from the source-grid orb centre and this frame's
            # hover shift instead of hard-coding the sprite's staff pixels.
            grid_side = len(_WARLOCK_BASE[0]) * self.scale + 2  # +1px outline each side
            fit = 72 / grid_side
            orb_src_x = 1 + (_WARLOCK_ORB_CENTER[0] + 0.5) * self.scale
            orb_src_y = (
                1
                + (_WARLOCK_ORB_CENTER[1] + 0.5) * self.scale
                + _WARLOCK_HOVER_OFFSETS[idx] * self.scale
            )
            offset_x = round(11 - (72 - orb_src_x * fit))
            offset_y = round(48 - orb_src_y * fit)
            surf.blit(sprite, (offset_x, offset_y))
        else:
            frames = self.get_player_frames(facing=facing or "E")
            base = pygame.transform.scale(frames[idx % len(frames)], (72, 72))
            surf.blit(base, (9, 24))
            # Small pointed wizard hat perched over the frog's head.
            peak = (45, 12 + (0, 1, 0, -1)[idx])
            brim_y = 32
            pygame.draw.polygon(surf, (88, 60, 160), [peak, (29, brim_y), (61, brim_y)])
            pygame.draw.polygon(surf, (52, 34, 104), [peak, (45, brim_y), (61, brim_y)])
            pygame.draw.line(surf, (140, 108, 220), (peak[0], peak[1] + 1), (33, brim_y - 1))
            pygame.draw.line(surf, (36, 22, 72), (29, brim_y), (61, brim_y), 2)
            pygame.draw.circle(surf, (248, 216, 56), (45, 22), 1 + idx % 2)
            # Two raised casting hands reaching toward the beam anchor.
            pygame.draw.line(surf, (64, 216, 96), (64, 64), (77, 52), 4)
            pygame.draw.line(surf, (32, 136, 64), (58, 62), (69, 48), 3)
            pygame.draw.circle(surf, (200, 255, 200), (77, 48), 2)
            pygame.draw.circle(surf, (200, 255, 200), (69, 46), 1)
            glow = self._burst_surface(glow_sizes[idx], (120, 255, 160, 210))
            surf.blit(glow, glow.get_rect(center=(77, 48)))

        self._cache[key] = surf
        return self._cache[key]

    def build_ritual_brazier(self, frame: int = 0) -> pygame.Surface:
        """An iron tripod brazier with a flickering three-frame flame."""
        idx = frame % 3
        key = (f"ritual_brazier_{idx}", 1)
        if key not in self._cache:
            w, h = 32, 46
            surf = pygame.Surface((w, h), flags=pygame.SRCALPHA)
            iron = (46, 44, 52)
            iron_hi = (104, 104, 118)
            ember = (232, 96, 32)
            pygame.draw.line(surf, iron, (16, 30), (5, h - 2), 3)
            pygame.draw.line(surf, iron, (16, 30), (27, h - 2), 3)
            pygame.draw.line(surf, iron, (16, 30), (16, h - 2), 3)
            pygame.draw.rect(surf, iron, pygame.Rect(2, h - 3, 8, 3))
            pygame.draw.rect(surf, iron, pygame.Rect(w - 10, h - 3, 8, 3))
            pygame.draw.rect(surf, iron, pygame.Rect(12, h - 3, 8, 3))
            pygame.draw.polygon(surf, iron, [(4, 20), (28, 20), (24, 32), (8, 32)])
            pygame.draw.line(surf, iron_hi, (4, 20), (28, 20))
            pygame.draw.line(surf, ember, (8, 22), (24, 22), 2)
            flame = self._flame(idx, 20, 9)
            surf.blit(flame, flame.get_rect(midbottom=(16, 22)))
            self._cache[key] = surf
        return self._cache[key]

    def build_alcove(self, w: int, h: int, glass_phase: int = 0) -> pygame.Surface:
        """A beveled grey ashlar Gothic arch framing an indigo starfield.

        The opening is clipped to a pointed Gothic arch so the square corners
        outside the arch stay transparent, letting the chamber brickwork show
        through. A vertical midnight-indigo gradient, stone mullions and
        phase-twinkling silver/gold stars fill the glass.
        """
        w = max(16, int(w))
        h = max(16, int(h))
        ph = int(glass_phase) % 4
        key = (f"alcove_{w}x{h}_{ph}", 1)
        if key not in self._cache:
            surf = pygame.Surface((w, h), flags=pygame.SRCALPHA)
            surf.fill((0, 0, 0, 0))

            border = max(3, w // 9)
            ix0, iy0 = border, border
            ix1, iy1 = w - 1 - border, h - 1 - border
            span_x = max(1, ix1 - ix0)
            span_y = max(1, iy1 - iy0)
            mortar = (28, 30, 40)
            hi = (172, 180, 196)
            lo = (40, 44, 56)
            g_top = (12, 16, 36)
            g_bot = (22, 28, 58)

            # Stone ring (inside outer arch, outside the glass opening).
            for y in range(h):
                course = y // 7
                base = _KEEP_WALL[(course + ph) % len(_KEEP_WALL)]
                for x in range(w):
                    if _alcove_arch_contains(x, y, ix0, ix1, iy0, iy1):
                        continue
                    if not _alcove_arch_contains(x, y, 0, w - 1, 0, h - 1):
                        continue
                    if (
                        y % 7 == 0
                        or (x + (0 if course % 2 == 0 else 6)) % 12 == 0
                    ):
                        color = mortar
                    else:
                        color = base
                    shade = 0
                    if (
                        _alcove_arch_contains(x + 1, y, ix0, ix1, iy0, iy1)
                        or _alcove_arch_contains(x, y + 1, ix0, ix1, iy0, iy1)
                    ):
                        shade = 26
                    elif (
                        _alcove_arch_contains(x - 1, y, ix0, ix1, iy0, iy1)
                        or _alcove_arch_contains(x, y - 1, ix0, ix1, iy0, iy1)
                    ):
                        shade = -26
                    if shade:
                        color = tuple(max(0, min(255, c + shade)) for c in color)
                    surf.set_at((x, y), (*color, 255))

            # Midnight-indigo vertical gradient strictly inside the arch.
            for y in range(h):
                t = y / max(1, h - 1)
                gr = int(g_top[0] + (g_bot[0] - g_top[0]) * t)
                gg = int(g_top[1] + (g_bot[1] - g_top[1]) * t)
                gb = int(g_top[2] + (g_bot[2] - g_top[2]) * t)
                for x in range(w):
                    if _alcove_arch_contains(x, y, ix0, ix1, iy0, iy1):
                        surf.set_at((x, y), (gr, gg, gb, 255))

            # Subtle stone Gothic mullions: two vertical bars plus a transom.
            mullions: list[int] = []
            for frac in (1, 2):
                mx = ix0 + span_x * frac // 3
                if not _alcove_arch_contains(mx, iy0 + span_y // 2, ix0, ix1, iy0, iy1):
                    continue
                mullions.append(mx)
                for y in range(iy0, iy1 + 1):
                    if not _alcove_arch_contains(mx, y, ix0, ix1, iy0, iy1):
                        continue
                    surf.set_at((mx, y), (*_KEEP_WALL[(y // 7 + ph) % len(_KEEP_WALL)], 255))
                    if _alcove_arch_contains(mx + 1, y, ix0, ix1, iy0, iy1):
                        surf.set_at((mx + 1, y), (*lo, 255))
                    if _alcove_arch_contains(mx - 1, y, ix0, ix1, iy0, iy1):
                        surf.set_at((mx - 1, y), (*hi, 255))
            transom = iy0 + span_y * 3 // 5
            for x in range(ix0, ix1 + 1):
                if (
                    _alcove_arch_contains(x, transom, ix0, ix1, iy0, iy1)
                    and x not in mullions
                    and (x - ix0) % 3 != 0
                ):
                    surf.set_at(
                        (x, transom),
                        (*_KEEP_WALL[(transom // 7 + ph) % len(_KEEP_WALL)], 255),
                    )

            # Phase-twinkling silver/gold star specks (existing LCG idiom).
            v = (17 + ph * 131 + w * 7 + h * 11) & 0x7FFFFFFF
            bright_target = 3 + ph * 2
            silver = ((208, 214, 228), (244, 246, 255))
            gold = ((212, 172, 64), (250, 226, 140))
            placed = 0
            attempts = 0
            while placed < 26 and attempts < 240:
                attempts += 1
                v = (v * 1103515245 + 12345) & 0x7FFFFFFF
                sx = ix0 + v % span_x
                v = (v * 1103515245 + 12345) & 0x7FFFFFFF
                sy = iy0 + v % span_y
                if not _alcove_arch_contains(sx, sy, ix0, ix1, iy0, iy1):
                    continue
                if any(abs(sx - mx) <= 1 for mx in mullions):
                    continue
                pal = gold if placed % 3 == 0 else silver
                if placed < bright_target:
                    color = pal[1]
                    alpha = 255
                else:
                    color = pal[0]
                    alpha = 150 + ph * 18
                surf.set_at((sx, sy), (*color, alpha))
                placed += 1

            self._cache[key] = surf
        return self._cache[key]

    def build_ritual_header(self, w: int, h: int) -> pygame.Surface:
        """An ornate slate-and-gold plaque; the overlay draws the title text."""
        w = max(32, int(w))
        h = max(12, int(h))
        key = (f"ritual_header_{w}x{h}", 1)
        if key not in self._cache:
            surf = pygame.Surface((w, h), flags=pygame.SRCALPHA)
            pygame.draw.rect(surf, (20, 22, 34, 255), pygame.Rect(0, 0, w, h), border_radius=5)
            pygame.draw.rect(surf, (64, 74, 92, 255), pygame.Rect(0, 0, w, h), 2, border_radius=5)
            pygame.draw.rect(
                surf, (*_GOLD, 255), pygame.Rect(3, 3, w - 6, h - 6), 1, border_radius=4
            )
            pygame.draw.line(surf, (150, 160, 182, 255), (4, 4), (w - 5, 4))
            for cx_ in (6, w - 7):
                pygame.draw.polygon(
                    surf, (*_GOLD, 255),
                    [(cx_, 5), (cx_ + 4, h // 2), (cx_, h - 6), (cx_ - 4, h // 2)],
                )
                pygame.draw.circle(surf, (250, 240, 190, 255), (cx_, h // 2), 1)
            self._cache[key] = surf
        return self._cache[key]
