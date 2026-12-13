from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Literal

DrainRating = Literal["REGEN", "MINIMAL", "LOW", "MODERATE", "HIGH", "VAST"]
SpellCategory = Literal["power", "offensive", "defensive", "effect"]

DEFAULT_LOADOUT: dict[SpellCategory, str] = {
    "power": "power_1_mortal",
    "offensive": "off_1_lap",
    "defensive": "def_1_protect",
    "effect": "eff_1_find",
}


@dataclass(slots=True)
class EnergyLoadoutState:
    spells_db: dict[str, dict[str, Any]]
    equipped: dict[SpellCategory, str] = field(default_factory=lambda: dict(DEFAULT_LOADOUT))
    unlocked: set[str] = field(default_factory=lambda: set(DEFAULT_LOADOUT.values()))
    current_energy: float = 100.0
    max_energy: float = 100.0
    game_over: bool = False
    health_multiplier: float = 1.0
    drain_multiplier: float = 1.0
    allow_power_regen: bool = True

    def __post_init__(self) -> None:
        power_spell = self.spells_db[self.equipped["power"]]
        self.max_energy = float(power_spell["power_capacity"]) * self.health_multiplier
        self.current_energy = self.max_energy

    def get_spell(self, category: SpellCategory) -> dict[str, Any]:
        return self.spells_db[self.equipped[category]]

    def equip_spell(self, spell_id: str) -> None:
        spell = self.spells_db[spell_id]
        cat: SpellCategory = spell["category"]
        self.unlocked.add(spell_id)
        self.equipped[cat] = spell_id
        if cat == "power":
            self.max_energy = float(spell["power_capacity"]) * self.health_multiplier
            self.current_energy = self.max_energy

    @property
    def total_passive_drain(self) -> float:
        return sum(
            float(self.spells_db[sid].get("passive_drain", 0.0))
            for sid in self.equipped.values()
        )

    @property
    def supply_rating(self) -> float:
        return float(self.get_spell("power").get("supply_rating", 3.0))

    @property
    def effective_drain_per_sec(self) -> float:
        base = self.total_passive_drain
        supply = max(0.5, self.supply_rating)
        surplus_threshold = supply * 0.30
        if self.allow_power_regen and base < surplus_threshold:
            regen = min(2.5, (surplus_threshold - base) * 0.35)
            return -regen
        if base <= supply:
            drain = base * 0.55
        else:
            overload = base - supply
            drain = base * 0.55 + (overload ** 1.35) * 0.85
        return max(0.0, drain * self.drain_multiplier)

    @property
    def drain_rating(self) -> DrainRating:
        if self.effective_drain_per_sec < 0.0:
            return "REGEN"
        ratio = self.total_passive_drain / max(0.5, self.supply_rating)
        if ratio <= 0.45:
            return "MINIMAL"
        if ratio <= 0.80:
            return "LOW"
        if ratio <= 1.15:
            return "MODERATE"
        if ratio <= 1.55:
            return "HIGH"
        return "VAST"

    @property
    def is_low_energy(self) -> bool:
        return self.max_energy > 0.0 and (self.current_energy / self.max_energy) < 0.15

    def tick_passive(self, dt: float) -> bool:
        """Applies passive energy drain (or regeneration when drain is negative)."""
        if self.game_over:
            return False
        self.current_energy = min(
            self.max_energy, self.current_energy - self.effective_drain_per_sec * dt
        )
        if self.current_energy <= 0.0:
            return self.trigger_power_burnout()
        return False

    def spend_energy(self, amount: float) -> bool:
        """Spends active cast energy. Returns True if Power Spell burned out."""
        if self.game_over or amount <= 0.0:
            return False
        self.current_energy -= amount
        if self.current_energy <= 0.0:
            return self.trigger_power_burnout()
        return False

    def restore_energy(self, amount: float) -> None:
        if self.game_over or amount <= 0.0:
            return
        power = self.get_spell("power")
        mult = 1.15 if power.get("special") == "crystal_boost_15pct" else 1.0
        self.current_energy = min(self.max_energy, self.current_energy + amount * mult)

    def on_minion_killed(self) -> None:
        siphon = float(self.get_spell("power").get("siphon_per_kill", 0.0))
        if siphon > 0.0:
            self.current_energy = min(self.max_energy, self.current_energy + siphon)

    def apply_damage(self, raw_damage: float, is_blade: bool = False) -> bool:
        """Mitigates incoming damage via active Defensive spell. Returns True on burnout."""
        if self.game_over or raw_damage <= 0.0:
            return False
        defense = self.get_spell("defensive")
        if is_blade and defense.get("special") == "blade_immunity":
            return False
        mitigation = float(defense.get("mitigation_factor", 0.0))
        net_damage = raw_damage * max(0.05, 1.0 - mitigation)
        self.current_energy -= net_damage
        if self.current_energy <= 0.0:
            return self.trigger_power_burnout()
        return False

    def trigger_power_burnout(self) -> bool:
        """Burns out active Power Spell and reverts to Mortal; Mortal burnout ends game."""
        active_power_id = self.equipped["power"]
        power_spell = self.spells_db[active_power_id]
        if power_spell.get("is_fatal_on_burnout", False) or active_power_id == "power_1_mortal":
            self.current_energy = 0.0
            self.game_over = True
            return True

        self.unlocked.discard(active_power_id)
        self.equipped["power"] = "power_1_mortal"
        mortal = self.spells_db["power_1_mortal"]
        self.max_energy = float(mortal["power_capacity"]) * self.health_multiplier
        self.current_energy = self.max_energy * 0.75
        return True
