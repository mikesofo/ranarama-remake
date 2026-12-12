"""Arcane Grimoire compendium content (pure data, zero pygame).

The grimoire is a read-only in-game reference covering the bestiary, Warlock
lords, floor glyphs, spell schools and keybinds. It has no gameplay effect and
mutates no run state.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class GrimoireEntry:
    label: str
    detail: str


@dataclass(frozen=True, slots=True)
class GrimoireSection:
    title: str
    entries: tuple[GrimoireEntry, ...]


_MINIONS = GrimoireSection(
    title="MINIONS",
    entries=(
        GrimoireEntry(
            "CURSED SKULL",
            "A chattering skull that bobs through the air. Frail but relentless; "
            "it gnaws at Mervyn's life force whenever it closes in.",
        ),
        GrimoireEntry(
            "BOG SLIME",
            "A slow, gelatinous mass. Tough and patient, it oozes across the "
            "flagstones and splits apart when struck.",
        ),
        GrimoireEntry(
            "WHIRLING DISC",
            "A spinning bone blade. Fast and vicious, it ricochets around the "
            "room and punishes careless spellcasters.",
        ),
        GrimoireEntry(
            "BONE ARCHER",
            "A skeletal marksman that looses splintered arrows from a distance "
            "and retreats when cornered.",
        ),
        GrimoireEntry(
            "GRAVE WRAITH",
            "A shrieking shade that drifts through the damp. It dreads Mervyn's "
            "Foolsbane and flees while the ward holds.",
        ),
        GrimoireEntry(
            "CAVE BAT",
            "A leathery swarm that harries from above. Erratic and quick, it is "
            "best answered with area magic.",
        ),
        GrimoireEntry(
            "IRON GOLEM",
            "A hulking suit of animated armour. It strikes slowly but hits like "
            "a falling portcullis.",
        ),
        GrimoireEntry(
            "PLAGUE RAT",
            "A bloated vermin that scampers in packs and spoils the air. Weak "
            "alone, dangerous in numbers.",
        ),
    ),
)

_WARLOCKS = GrimoireSection(
    title="WARLOCKS",
    entries=(
        GrimoireEntry(
            "WIZARD WARLOCK",
            "A cautious spellcaster of the lower tiers. When Mervyn's spell tier "
            "is strictly higher it retreats rather than risk the ritual.",
        ),
        GrimoireEntry(
            "NECROMANCER WARLOCK",
            "A high-tier lord of the dead. It never retreats; it holds its ground "
            "and begins the scramble ritual whenever Mervyn draws near.",
        ),
    ),
)

_GLYPHS = GrimoireSection(
    title="GLYPHS",
    entries=(
        GrimoireEntry(
            "POWER",
            "A single-use blast that destroys every minion in the room and awards "
            "rune shards for each one.",
        ),
        GrimoireEntry(
            "SEEING",
            "Opens the automap for the current floor and reveals its passages.",
        ),
        GrimoireEntry(
            "SORCERY",
            "Opens the spell-weaving screen to craft or equip Power, Offence, "
            "Defence and Effect spells.",
        ),
        GrimoireEntry(
            "TRAVEL",
            "Opens the dungeon shaft to descend to any floor already explored.",
        ),
    ),
)

_SCHOOLS = GrimoireSection(
    title="SCHOOLS",
    entries=(
        GrimoireEntry(
            "POWER",
            "Life force itself. Higher-tier Power spells raise Mervyn's energy "
            "capacity and supply rating.",
        ),
        GrimoireEntry(
            "OFFENCE",
            "Attack spells that shape the damage, cadence and tier of Mervyn's "
            "projectiles.",
        ),
        GrimoireEntry(
            "DEFENCE",
            "Wards and shielding that blunt incoming harm and guard the life "
            "force from burnout.",
        ),
        GrimoireEntry(
            "EFFECT",
            "Utility magic: reveal secrets, mark Warlocks, teleport, and scour "
            "rooms with elemental force.",
        ),
    ),
)

_KEYBINDS = GrimoireSection(
    title="KEYBINDS",
    entries=(
        GrimoireEntry("MOVE", "W A S D or the arrow keys"),
        GrimoireEntry("FIRE", "Space or Z"),
        GrimoireEntry("INTERACT / EQUIP", "E or Return"),
        GrimoireEntry("CAST EFFECT", "X or Shift"),
        GrimoireEntry("SPELL WHEEL", "Tab / Shift+Tab (practice chamber)"),
        GrimoireEntry("SELECT", "Up / Down, Left / Right"),
        GrimoireEntry("PAUSE / BACK", "Escape"),
        GrimoireEntry("RITUAL MODE", "M"),
        GrimoireEntry("MUSIC STYLE", "T"),
        GrimoireEntry("MUTE AUDIO", "S"),
        GrimoireEntry("SAVE / LOAD RUN", "F5 / F9"),
        GrimoireEntry("DISPLAY MODE", "F11"),
    ),
)

GRIMOIRE_SECTIONS: tuple[GrimoireSection, ...] = (
    _MINIONS,
    _WARLOCKS,
    _GLYPHS,
    _SCHOOLS,
    _KEYBINDS,
)
