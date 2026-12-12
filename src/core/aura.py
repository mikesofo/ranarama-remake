"""Sorcerer's Aura: matching four-school spell tiers grant speed and energy perks.

Pure standard-library module. The aura is active only when every one of the four
spell categories is equipped with a spell of the same non-zero tier.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

CATEGORIES: tuple[str, ...] = ("power", "offensive", "defensive", "effect")
MAX_AURA_TIER = 8
BASE_SPEED_MULTIPLIER = 1.10
BASE_DRAIN_MULTIPLIER = 0.85


@dataclass(frozen=True, slots=True)
class AuraState:
    active: bool = False
    tier: int = 0
    speed_multiplier: float = 1.0
    drain_multiplier: float = 1.0


def matching_tier(
    equipped: Mapping[str, str], spells_db: Mapping[str, Mapping[str, Any]]
) -> int:
    """Return the common tier of all four equipped schools, or 0 if unmatched."""
    tiers: list[int] = []
    for category in CATEGORIES:
        spell_id = equipped.get(category)
        if not spell_id:
            return 0
        spell = spells_db.get(spell_id)
        if spell is None:
            return 0
        try:
            tier = int(spell["tier"])
        except (KeyError, TypeError, ValueError):
            return 0
        if tier <= 0:
            return 0
        tiers.append(tier)
    if len(set(tiers)) != 1:
        return 0
    return tiers[0]


def determine_aura(loadout: Any) -> AuraState:
    """Derive the aura state for an ``EnergyLoadoutState``-like object."""
    tier = matching_tier(loadout.equipped, loadout.spells_db)
    if tier <= 0:
        return AuraState()
    effective = min(tier, MAX_AURA_TIER)
    speed = BASE_SPEED_MULTIPLIER + 0.01 * (effective - 1)
    drain = BASE_DRAIN_MULTIPLIER - 0.01 * (effective - 1)
    return AuraState(
        active=True,
        tier=effective,
        speed_multiplier=speed,
        drain_multiplier=drain,
    )
