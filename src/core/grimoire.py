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
            "[FLOORS 1-2, 6-8] A chattering skull that bobs through the air. "
            "Frail but relentless; it gnaws at Mervyn's life force whenever it closes in.",
        ),
        GrimoireEntry(
            "PLAGUE RAT",
            "[FLOORS 1-3] A bloated vermin that scampers swiftly in packs. "
            "Fragile alone, dangerous when swarming.",
        ),
        GrimoireEntry(
            "BOG SLIME",
            "[FLOORS 1-4] A bubbling green ooze that absorbs heavy punishment. "
            "Tougher than a skull and best burned down at range.",
        ),
        GrimoireEntry(
            "CAVE BAT",
            "[FLOORS 1-8] A leathery swooper that weaves erratically as it closes in. "
            "Quick and agile, best answered with area magic.",
        ),
        GrimoireEntry(
            "WHIRLING DISC",
            "[FLOORS 2-8] A spinning arcane blade conjured in deeper halls. "
            "Fast and jagged, it punishes careless movement.",
        ),
        GrimoireEntry(
            "BONE ARCHER",
            "[FLOORS 3-8] A skeletal marksman that holds mid-range distance and strafes "
            "around Mervyn's fire.",
        ),
        GrimoireEntry(
            "GRAVE WRAITH",
            "[FLOORS 4-8] A shrieking deep-dungeon shade that weaves through the dark "
            "and deals heavy spectral damage.",
        ),
        GrimoireEntry(
            "IRON GOLEM",
            "[FLOORS 5-8] A hulking suit of animated armour guarding the lowest depths. "
            "Slow but massively armoured and lethal on contact.",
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
            "Stone stairway set into a distant chamber on each floor (alongside the three "
            "arcane glyphs). On Warlock difficulty and above, stairs connect adjacent "
            "floors (up from entry, down from the exit stair).",
        ),
    ),
)

_RUNES = GrimoireSection(
    title="RUNES",
    entries=(
        GrimoireEntry(
            "RED RUNE",
            "A crimson arcane shard pried from defeated Warlocks. Spent at "
            "Sorcery glyphs to weave and empower Mervyn's spells.",
        ),
        GrimoireEntry(
            "BLUE RUNE",
            "A cobalt arcane shard dropped after a ritual victory. Combined at "
            "Sorcery glyphs to forge higher-tier incantations.",
        ),
        GrimoireEntry(
            "GREEN RUNE",
            "An emerald arcane shard reclaimed from fallen Warlocks. Used at "
            "Sorcery glyphs to unlock and upgrade spell tiers.",
        ),
        GrimoireEntry(
            "GOLD RUNE",
            "A radiant golden shard held by Warlock lords. Required at Sorcery "
            "glyphs to craft Mervyn's most potent spells.",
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
    _RUNES,
    _SCHOOLS,
    _KEYBINDS,
)
