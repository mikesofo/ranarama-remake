from __future__ import annotations

import random
from dataclasses import dataclass

from src.core.dungeon_gen import PLAYFIELD_H, PLAYFIELD_W, DungeonLevel, FloorGlyph, RoomState
from src.core.energy_system import EnergyLoadoutState
from src.systems.combat_sim import PlayerSimState


@dataclass(slots=True)
class GlyphActionResult:
    handled: bool
    open_overlay: str | None = None  # "SORCERY" | "SEEING" | "TRAVEL" | None
    message: str = ""
    reset_practice: bool = False


def find_nearby_glyph(room: RoomState, px: float, py: float, radius: float = 22.0) -> FloorGlyph | None:
    r2 = radius * radius
    for glyph in room.glyphs:
        dx = px - glyph.x
        dy = py - glyph.y
        if dx * dx + dy * dy <= r2:
            return glyph
    return None


def activate_floor_glyph(
    glyph: FloorGlyph,
    room: RoomState,
    player: PlayerSimState,
) -> GlyphActionResult:
    gtype = glyph.glyph_type
    if gtype == "SORCERY":
        return GlyphActionResult(handled=True, open_overlay="SORCERY", message="Grimoire opened")
    if gtype == "SEEING":
        return GlyphActionResult(handled=True, open_overlay="SEEING", message="Automap revealed")
    if gtype == "TRAVEL":
        return GlyphActionResult(handled=True, open_overlay="TRAVEL", message="Stone stairway entered")
    if gtype == "RESET":
        return GlyphActionResult(
            handled=True,
            reset_practice=True,
            message="Practice chamber restored",
        )
    if gtype == "POWER":
        if glyph.used:
            return GlyphActionResult(handled=False, message="Glyph depleted")
        glyph.used = True
        killed = len(room.minions)
        room.minions.clear()
        player.score += killed * 25
        return GlyphActionResult(
            handled=True,
            open_overlay=None,
            message=f"Power blast destroyed {killed} minions",
        )
    return GlyphActionResult(handled=False)


def can_craft_spell(
    spell_id: str,
    loadout: EnergyLoadoutState,
    player: PlayerSimState,
) -> bool:
    if spell_id in loadout.unlocked:
        return True
    spell = loadout.spells_db[spell_id]
    costs: dict[str, int] = spell["rune_cost"]
    return all(player.runes.get(rune, 0) >= amt for rune, amt in costs.items())


def craft_or_equip_spell(
    spell_id: str,
    loadout: EnergyLoadoutState,
    player: PlayerSimState,
) -> bool:
    """Crafts a locked spell by deducting runes, or equips an already unlocked spell."""
    if spell_id not in loadout.unlocked:
        if not can_craft_spell(spell_id, loadout, player):
            return False
        costs: dict[str, int] = loadout.spells_db[spell_id]["rune_cost"]
        for rune, amt in costs.items():
            player.runes[rune] -= amt  # type: ignore[index]
    loadout.equip_spell(spell_id)
    return True


def cast_active_effect_spell(
    level: DungeonLevel,
    player: PlayerSimState,
    loadout: EnergyLoadoutState,
    rng: random.Random,
) -> str:
    """Executes the currently equipped Effect spell and deducts its cast cost."""
    eff = loadout.get_spell("effect")
    cost = float(eff.get("cast_cost", 2.0))
    if loadout.current_energy <= cost:
        return "INSUFFICIENT_ENERGY"

    loadout.spend_energy(cost)
    special = eff.get("special", "")
    room = level.rooms[player.room_coord]

    if special == "reveal_secret_doors":
        player.secret_doors_revealed = True
        return "Secret doors revealed"
    if special == "show_warlocks_on_map":
        return "Warlocks marked on Seeing map"
    if special == "random_room_teleport":
        explored = [c for c, r in level.rooms.items() if r.explored]
        if explored:
            player.room_coord = rng.choice(explored)
            player.x = PLAYFIELD_W * 0.5
            player.y = PLAYFIELD_H * 0.5
        return "Teleported"
    if special == "summon_familiar":
        player.demon_timer = float(eff.get("duration", 20.0))
        player.demon_fire_cooldown = 0.0
        return "Bound demon summoned"
    if special == "flee_minions":
        player.foolsbane_timer = float(eff.get("duration", 10.0))
        return "Minions flee in dread"
    if special == "room_aoe_damage_120":
        for m in room.minions:
            m.hp -= 120.0
            if m.hp <= 0.0:
                m.alive = False
                player.score += 25
        room.minions[:] = [m for m in room.minions if m.alive]
        return "Chain lightning struck room"
    if special == "room_aoe_damage_250_nests":
        for m in room.minions:
            m.alive = False
        room.minions.clear()
        for g in room.generators:
            g.hp -= 250.0
            if g.hp <= 0.0:
                g.alive = False
                player.score += 100
        return "Conflagrate scorched room"
    if special == "clear_room_and_reveal_level":
        room.minions.clear()
        for g in room.generators:
            g.alive = False
        for r in level.rooms.values():
            r.explored = True
        return "Apocalypse unleashed"

    return "Effect cast"
