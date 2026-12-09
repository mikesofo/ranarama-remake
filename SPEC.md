# Project Specification: Ranarama Remake (Python 3.12+ / pygame-ce)

## 1. Agent Execution Protocol (For Kilo Orchestrator)
This specification defines a modern desktop remake of Graftgold's 1987 top-down dungeon action-RPG **Ranarama**, built in **Python 3.12+** using **`pygame-ce`** and verified via **`pytest`**.

Execute this build sequentially through strict phase gates:
1. **Planner / Architect:** Initialize the Python environment (`uv` or `venv` + `pyproject.toml`), establish strict separation between **headless domain logic** (`src/core/`, `src/systems/` - zero `pygame` imports) and **presentation/input** (`src/render/`, `src/app.py`), and define the JSON data schemas.
2. **Coder:** Implement one milestone at a time using Python 3.12+ type hints (`dataclasses`, `Enum`, `typing`), deterministic seeded RNG (`random.Random`), and data-driven configs (`data/*.json`).
3. **Debugger / Verifier:** After each milestone, run `pytest -v` (including headless SDL smoke tests via `SDL_VIDEODRIVER=dummy SDL_AUDIODRIVER=dummy`) and fix all failures, linter warnings (`ruff`), or state-transition bugs before advancing.

---

## 2. Tech Stack, Environment & Architecture Rules
* **Python Version:** Python 3.12+ (use `dataclass(slots=True)`, `StrEnum`, structural pattern matching).
* **Core Dependencies:**
  * `pygame-ce>=2.5.0` (rendering, audio mixer, gamepad/keyboard input, `FRect` sub-pixel movement)
  * `numpy>=2.0.0` (procedural retro PCM sound synthesis via `pygame.sndarray` & procedural pixel surface generation)
  * `pytest>=8.0.0` & `ruff` (dev dependencies for testing and linting)
* **Strict Headless Separation Rule:**
  * Modules under `src/core/` and `src/systems/` **MUST NOT** import `pygame`. All simulation state, collision math, energy drain, dungeon graph generation, and ritual word-puzzle logic must run in pure Python so `pytest` can execute thousands of ticks per second without a display server.
* **Display & Scaling:**
  * Logical canvas: `640x360` (`480x360` playfield + `160x360` right-side HUD panel).
  * Window scaling: `pygame.SCALED | pygame.RESIZABLE` with `nearest`-neighbor crisp pixel rendering, 60 FPS fixed-timestep accumulator (`dt = 1/60`).

---

## 3. Core Game Loop & Mechanics

### 3.1 Premise & Objective
* **Protagonist:** Mervyn, a sorcerer's apprentice transformed into a frog after a botched potion.
* **Goal:** Descend through 8 interconnected dungeon levels, destroy minion generators, defeat all Warlocks in ritual magic combat, gather their scattered runes to craft stronger spells at Glyphs of Sorcery, and clear Level 8 to restore Mervyn's human form.

### 3.2 Dungeon & Room Graph Structure
* **Hierarchy:** 8 Dungeon Levels (`level_index` 0 to 7), each generated deterministically from a master seed as a connected `6x6` to `8x8` room grid with cardinal doors (`N`, `S`, `E`, `W`) plus secret passages revealed by the **Find** spell.
* **Fog of War & Room Activation:** Unvisited rooms are blacked out on the automap. Entering a room reveals it, activates its local entity simulation, and pauses inactive rooms.
* **Room Entities:**
  * **Minions:** Chase, patrol, or erratically bounce; deal contact/projectile damage.
  * **Weapon Generators (Nests):** Stationary destructible spawners that emit minions or spinning blades every `spawn_interval` seconds until destroyed.
  * **Energy Crystals:** Pickups that restore `energy_value` to the currently equipped Power Spell.
  * **Warlocks:** Room guardians. Colliding with a Warlock triggers **Ritual Combat**.
  * **Floor Glyphs:** Interactive magical floor tiles triggered when Mervyn stands over them and presses the Interact key.

### 3.3 The Energy & Power-Drain Economy (Critical System)
* Mervyn has **no separate health bar** - a single **Energy Pool** supplied by the currently active **Power Spell** acts as both mana and life force.
* **Continuous & Combat Drain:**
  * Every equipped **Offensive**, **Defensive**, and **Effect** spell has a numeric `drain_cost`.
  * Moving, firing projectiles, taking damage (mitigated by the active Defensive spell's `mitigation_factor`), and sustaining high-tier spells continuously deplete Energy.
  * When `total_equipped_drain > active_power_supply`, passive decay accelerates non-linearly, reflected on the HUD as `MINIMAL`, `LOW`, `MODERATE`, `HIGH`, or `VAST`.
* **Burnout & Respawn:**
  * Below 15% energy, Mervyn's sprite flashes red/yellow and triggers a low-energy pulse tone.
  * At `energy <= 0`, the active **Power Spell burns out** (lost permanently until re-crafted), Mervyn explodes, and respawns in a safe explored room with baseline **Mortal** power. If **Mortal** power hits `0`, transition to `GAME_OVER`.

### 3.4 Four Magic Disciplines & 8-Tier Spell Matrix
Mervyn equips **one active spell per category** (4 active slots). Spells are crafted/activated at a **Glyph of Sorcery** using 4 rune types: `RED`, `BLUE`, `GREEN`, `GOLD`.

| Tier | School | Power Spell (Energy Pool) | Offensive Spell (Weapon) | Defensive Spell (Armor/Ward) | Effect Spell (Active Utility) |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **1** | Base Magic | **Mortal** (Baseline life force) | **Lap** (Short-range tongue/bolt) | **Protect** (Baseline armor) | **Find** (Reveals secret doors) |
| **2** | Mysticism | **Psychic** (Mental reserve) | **Missile** (Fast single bolt) | **Shield** (Reduces hit drain) | **See** (Marks Warlocks on map) |
| **3** | Witchcraft | **Symbiotic** (Siphons enemy life) | **Plasma Bolt** (High-velocity bolt) | **Wall** (Blocks contact damage) | **Jump** (Random room teleport) |
| **4** | Magecraft | **Electra** (Electromagnetic core) | **Fireball** (Explosive impact) | **Aura** (Deflects light shots) | **Demon** (Spawns friendly AI ally) |
| **5** | Runecraft | **Elemental** (Elemental surge) | **Bullball** (Piercing electric orb) | **Ward** (High damage absorption) | **Foolsbane** (Makes minions flee) |
| **6** | Runelore | **Ley** (Taps dungeon leylines) | **Annihilate** (Heavy rapid beam) | **Aegis** (Near-immune to blades) | **Electrocute** (Room lightning AoE) |
| **7** | High Magic | **Entropy** (Temporal energy) | **Disintegrate** (Vaporizes nests) | **Sanctuary** (Reflects projectiles) | **Conflagrate** (Massive room fire) |
| **8** | Sorcery | **Arcana** (Vast reservoir) | **Nova** (8-way spread blast) | **Invulnerable** (Minimal hit drain) | **Apocalypse** (Clears room + reveals) |

### 3.5 Floor Glyphs (4 Types)
1. **Glyph of Sorcery (Triangle):** Opens the 5-page Grimoire overlay to view equipped spells, rune counts, and craft/equip new spells.
2. **Glyph of Power (Star):** Triggers an immediate room-clearing shockwave that destroys active minions in the room (single-use per glyph).
3. **Glyph of Seeing (Eye):** Opens the current level's automap; shows Warlock positions in red if **See** is active.
4. **Glyph of Travel (Diamond):** Opens the 8-level dungeon cross-section to ascend or descend between unlocked levels.

### 3.6 Ritual Warlock Combat (Anagram Word Puzzle)
* **Trigger:** Colliding with a Warlock transitions state to `RITUAL_COMBAT`.
* **Mechanic:**
  * Displays the 8 scrambled letters of `R A N A R A M A` and a shrinking **Ritual Timer Bar**.
  * Player moves a selector cursor left/right across the 8 slots and presses **Interact/Fire** to pick a first letter, then presses again on a second slot to swap them.
  * Higher-level Warlocks scramble more letter positions and drain the ritual timer faster.
* **Outcome:**
  * **Win (`"".join(slots) == "RANARAMA"` before timer hits 0):** Warlock is defeated and scatters **4 Runes** toward the 4 corners of the room. Mervyn has **10.0 seconds** to collect them before they despawn (weapon firing is locked while uncollected runes exist in the room).
  * **Lose (`ritual_timer <= 0`):** Mervyn is knocked back, immediately loses his active **Power Spell**, and drops to **Mortal** (or triggers `GAME_OVER` if already on **Mortal**).

---

## 4. HUD & Controls

### 4.1 Right-Side HUD (`x = 480..640, y = 0..360`)
* **Top (`y = 0..70`):** Score, Dungeon Level (`LVL 1-8`), Warlocks remaining on level.
* **Upper-Mid (`y = 70..170`):** Active **Power Spell** name + vertical **Energy Bar** (yellow; flashes red below 15%).
* **Lower-Mid (`y = 170..270`):** Equipped **Offence**, **Defence**, and **Effect** names + color-coded **Drain Indicator** (`MINIMAL` -> `VAST`).
* **Bottom (`y = 270..360`):** 4 Rune counters (`RED`, `BLUE`, `GREEN`, `GOLD` icons + counts) + compact room-door mini-indicator.

### 4.2 Controls (Keyboard + SDL Gamepad)
* **8-Directional Movement:** `WASD` / `Arrow Keys` / Gamepad Left Stick or D-Pad.
* **Fire Offensive Spell:** `Space` / `Z` / Gamepad `A` (autofire when held).
* **Cast Effect Spell:** `X` / `Shift` / Gamepad `B`.
* **Activate Glyph / Select & Swap Ritual Letters:** `E` / `Enter` / Gamepad `X`.
* **Menu Navigation / Cancel:** `Arrow Keys` + `Esc` / Gamepad `B`.

---

## 5. Directory Structure

```text
ranarama-remake/
├── pyproject.toml                 # Python >=3.12, pygame-ce, numpy, pytest, ruff
├── SPEC.md
├── main.py                        # Entry point: CLI flags (--seed, --headless-smoke), game loop
├── data/
│   ├── spells.json                # All 32 spells (8 tiers x 4 categories), rune recipes, stats
│   ├── enemies.json               # Minion types, spawner nests, Warlock ritual difficulties
│   └── levels.json                # 8 dungeon level configs, grid dimensions, glyph quotas
├── src/
│   ├── core/                      # PURE PYTHON (No pygame imports allowed)
│   │   ├── data_loader.py         # JSON schema validation & PyInstaller-safe lookup tables
│   │   ├── energy_system.py       # Power supply vs. drain math, hit mitigation, burnout logic
│   │   ├── dungeon_gen.py         # Seeded connected room-graph & entity placement generator
│   │   └── save_system.py         # JSON save/load run persistence
│   ├── systems/                   # PURE PYTHON (No pygame imports allowed)
│   │   ├── combat_sim.py          # Room movement, AABB/circle collisions, projectile & spawner ticks
│   │   ├── ritual_combat.py       # RANARAMA letter scrambler, cursor swap state, countdown timer
│   │   └── glyph_system.py        # Sorcery crafting, Power blast, Seeing map, Travel level-hop
│   └── render/                    # PYGAME-CE LAYER
│       ├── sprite_factory.py      # Procedural 16x16 / 24x24 pixel-art surfaces & animations
│       ├── sound_synth.py         # Procedural retro PCM SFX & low-energy pulse via numpy
│       ├── hud_renderer.py        # Right-panel HUD renderer
│       ├── overlay_renderer.py    # Grimoire, Ritual Combat, Seeing Automap, Travel overlays
│       └── game_app.py            # Main pygame-ce loop, fixed-dt step, input mapping
└── tests/
    ├── conftest.py                # Shared fixtures (seeded world, dummy SDL env setup)
    ├── test_dungeon_gen.py        # Verifies graph connectivity, solvable paths, determinism
    ├── test_energy_and_glyphs.py  # Tests drain tiers, mitigation, burnout, crafting, glyphs
    ├── test_ritual_and_combat.py  # Tests scramble, swap mechanics, win rune drop, weapon lockout
    ├── test_save_system.py        # Tests JSON save/load round-trip serialization
    └── test_headless_smoke.py     # Boots GameApp with SDL_VIDEODRIVER=dummy for 180 ticks
```

---

## 6. Phased Implementation Plan & Pytest Gates

### Milestone 1: Project Skeleton, Data Schemas & Pure-Python Core
* Create `pyproject.toml`, directory tree, and populate `data/spells.json` (all 32 spells with balanced rune recipes), `data/enemies.json`, and `data/levels.json`.
* Implement `src/core/data_loader.py`, `src/core/energy_system.py`, `src/core/dungeon_gen.py`, and `src/core/save_system.py`.
* **Pytest Gate 1:** Verify all 32 spells load cleanly, energy drain & burnout math work, and save/load round-trips cleanly.

### Milestone 2: Ritual Combat, Room Simulation & Glyphs
* Implement `src/systems/ritual_combat.py`, `src/systems/combat_sim.py`, and `src/systems/glyph_system.py`.
* **Pytest Gate 2:** Verify deterministic dungeon graph connectivity, ritual anagram solving, rune scatter & weapon lockout, and glyph interactions.

### Milestone 3: Procedural Pixel Sprites, Audio Synth & Pygame-CE App
* Implement `src/render/sprite_factory.py`, `src/render/sound_synth.py`, `src/render/hud_renderer.py`, `src/render/overlay_renderer.py`, `src/render/game_app.py`, and `main.py`.
* **Pytest Gate 3 (`SDL_VIDEODRIVER=dummy SDL_AUDIODRIVER=dummy pytest -v`):** Confirm 100% test pass rate and zero `ruff` lint errors.
