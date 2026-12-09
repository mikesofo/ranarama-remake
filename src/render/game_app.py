from __future__ import annotations

import random
from pathlib import Path

import pygame

from src.core.data_loader import load_levels, load_spells
from src.core.dungeon_gen import PLAYFIELD_H, PLAYFIELD_W, DungeonLevel, generate_dungeon_level
from src.core.energy_system import EnergyLoadoutState
from src.core.save_system import DEFAULT_SAVE_PATH, load_game_from_file, save_game_to_file
from src.render.hud_renderer import HudRenderer
from src.render.overlay_renderer import CATEGORIES, OverlayRenderer
from src.render.sound_synth import SoundSynth
from src.render.sprite_factory import SpriteFactory
from src.systems.combat_sim import PlayerSimState, Projectile, step_room_simulation
from src.systems.glyph_system import (
    activate_floor_glyph,
    cast_active_effect_spell,
    craft_or_equip_spell,
    find_nearby_glyph,
)
from src.systems.ritual_combat import RitualSession, scatter_warlock_runes

LOGICAL_W = 640
LOGICAL_H = 360


class GameApp:
    def __init__(
        self,
        master_seed: int = 1987,
        headless: bool = False,
        start_on_title: bool | None = None,
        save_path: Path = DEFAULT_SAVE_PATH,
    ) -> None:
        if not pygame.get_init():
            pygame.init()

        flags = 0 if headless else (pygame.SCALED | pygame.RESIZABLE)
        self.screen = pygame.display.set_mode((LOGICAL_W, LOGICAL_H), flags)
        if not headless:
            pygame.display.set_caption("Ranarama Remake")

        self.clock = pygame.time.Clock()
        self.save_path = save_path
        self.spells_db = load_spells()
        self.level_configs = load_levels()

        self.sprites = SpriteFactory(scale=1)
        self.sound = SoundSynth(muted=headless)
        self.sound.init_bank()
        self.hud = HudRenderer(self.sprites)
        self.overlays = OverlayRenderer()

        self.font_sm = pygame.font.SysFont("monospace", 11, bold=True)
        self.font_md = pygame.font.SysFont("monospace", 15, bold=True)
        self.font_xl = pygame.font.SysFont("monospace", 32, bold=True)

        self.seed_input = str(master_seed)
        self.status_banner = ""
        self.status_timer = 0.0

        self._init_new_run(master_seed)
        show_title = (not headless) if start_on_title is None else start_on_title
        self.mode = "TITLE" if show_title else "EXPLORE"
        self.ticks = 0
        self.running = True

    def _init_new_run(self, master_seed: int) -> None:
        self.master_seed = master_seed
        self.rng = random.Random(master_seed)
        self.levels: dict[int, DungeonLevel] = {
            cfg["level_index"]: generate_dungeon_level(
                level_index=cfg["level_index"],
                master_seed=master_seed,
                grid_w=cfg["grid_w"],
                grid_h=cfg["grid_h"],
            )
            for cfg in self.level_configs
        }
        self.current_level_idx = 0
        self.loadout = EnergyLoadoutState(spells_db=self.spells_db)
        self.player = PlayerSimState(room_coord=self.current_level.spawn_coord)
        self.projectiles: list[Projectile] = []
        self.ritual: RitualSession | None = None
        self.sorcery_cat_idx = 0
        self.sorcery_tier_idx = 0
        self.travel_sel_idx = 0

    @property
    def current_level(self) -> DungeonLevel:
        return self.levels[self.current_level_idx]

    @property
    def total_remaining_warlocks(self) -> int:
        return sum(lvl.remaining_warlocks for lvl in self.levels.values())

    def _set_banner(self, msg: str, duration: float = 2.5) -> None:
        self.status_banner = msg
        self.status_timer = duration

    def handle_event(self, event: pygame.event.Event) -> None:
        if event.type == pygame.QUIT:
            self.running = False
            return
        if event.type != pygame.KEYDOWN:
            return

        key = event.key

        if self.mode == "TITLE":
            if key in (pygame.K_RETURN, pygame.K_SPACE):
                chosen_seed = int(self.seed_input) if self.seed_input.isdigit() else 1987
                self._init_new_run(chosen_seed)
                self.sound.play("glyph_activate")
                self.mode = "EXPLORE"
            elif key == pygame.K_BACKSPACE:
                self.seed_input = self.seed_input[:-1]
            elif key == pygame.K_r:
                self.seed_input = str(random.randint(1000, 999999))
            elif key == pygame.K_F9 and self.save_path.exists():
                self._load_saved_run()
            elif event.unicode.isdigit() and len(self.seed_input) < 9:
                self.seed_input += event.unicode
            return

        if self.mode in ("GAME_OVER", "VICTORY"):
            if key in (pygame.K_RETURN, pygame.K_SPACE):
                self.mode = "TITLE"
            elif key == pygame.K_ESCAPE:
                self.running = False
            return

        if self.mode == "RITUAL" and self.ritual is not None:
            if key in (pygame.K_LEFT, pygame.K_a):
                self.ritual.move_cursor(-1)
            elif key in (pygame.K_RIGHT, pygame.K_d):
                self.ritual.move_cursor(1)
            elif key in (pygame.K_e, pygame.K_SPACE, pygame.K_RETURN):
                res = self.ritual.press_action()
                if res in ("SELECTED", "SWAPPED"):
                    self.sound.play("ritual_swap")
                elif res == "WON":
                    self._resolve_ritual_win()
            return

        if self.mode == "SORCERY":
            if key == pygame.K_ESCAPE:
                self.mode = "EXPLORE"
            elif key == pygame.K_F5:
                save_game_to_file(
                    self.save_path,
                    self.master_seed,
                    self.current_level_idx,
                    self.levels,
                    self.player,
                    self.loadout,
                )
                self.sound.play("rune_pickup")
                self._set_banner("QUEST SAVED TO GRIMOIRE")
            elif key == pygame.K_F9 and self.save_path.exists():
                self._load_saved_run()
                self.mode = "EXPLORE"
            elif key in (pygame.K_LEFT, pygame.K_a):
                self.sorcery_cat_idx = (self.sorcery_cat_idx - 1) % len(CATEGORIES)
            elif key in (pygame.K_RIGHT, pygame.K_d):
                self.sorcery_cat_idx = (self.sorcery_cat_idx + 1) % len(CATEGORIES)
            elif key in (pygame.K_UP, pygame.K_w):
                self.sorcery_tier_idx = (self.sorcery_tier_idx - 1) % 8
            elif key in (pygame.K_DOWN, pygame.K_s):
                self.sorcery_tier_idx = (self.sorcery_tier_idx + 1) % 8
            elif key in (pygame.K_e, pygame.K_RETURN):
                cat = CATEGORIES[self.sorcery_cat_idx]
                cat_spells = sorted(
                    [s for s in self.spells_db.values() if s["category"] == cat],
                    key=lambda s: int(s["tier"]),
                )
                chosen = cat_spells[self.sorcery_tier_idx]
                if craft_or_equip_spell(chosen["id"], self.loadout, self.player):
                    self.sound.play("glyph_activate")
                    self._set_banner(f"EQUIPPED {chosen['name'].upper()}")
            return

        if self.mode == "SEEING":
            if key in (pygame.K_ESCAPE, pygame.K_e, pygame.K_RETURN):
                self.mode = "EXPLORE"
            return

        if self.mode == "TRAVEL":
            if key == pygame.K_ESCAPE:
                self.mode = "EXPLORE"
            elif key in (pygame.K_UP, pygame.K_w):
                self.travel_sel_idx = (self.travel_sel_idx - 1) % len(self.levels)
            elif key in (pygame.K_DOWN, pygame.K_s):
                self.travel_sel_idx = (self.travel_sel_idx + 1) % len(self.levels)
            elif key in (pygame.K_e, pygame.K_RETURN):
                self.current_level_idx = self.travel_sel_idx
                self.player.room_coord = self.current_level.spawn_coord
                self.player.x = PLAYFIELD_W * 0.5
                self.player.y = PLAYFIELD_H * 0.5
                self.projectiles.clear()
                self.sound.play("glyph_activate")
                self.mode = "EXPLORE"
            return

        if key in (pygame.K_e, pygame.K_RETURN):
            room = self.current_level.rooms[self.player.room_coord]
            glyph = find_nearby_glyph(room, self.player.x, self.player.y)
            if glyph is not None:
                res = activate_floor_glyph(glyph, room, self.player)
                if res.handled:
                    self.sound.play("glyph_activate")
                    if res.message:
                        self._set_banner(res.message.upper())
                    if res.open_overlay is not None:
                        self.travel_sel_idx = self.current_level_idx
                        self.mode = res.open_overlay
        elif key in (pygame.K_x, pygame.K_LSHIFT, pygame.K_RSHIFT):
            msg = cast_active_effect_spell(self.current_level, self.player, self.loadout, self.rng)
            self.sound.play("effect_cast")
            self._set_banner(msg.upper())

    def _load_saved_run(self) -> None:
        (
            self.master_seed,
            self.current_level_idx,
            self.levels,
            self.player,
            self.loadout,
        ) = load_game_from_file(self.save_path, self.spells_db, self.level_configs)
        self.projectiles.clear()
        self.ritual = None
        self.sound.play("glyph_activate")
        self._set_banner("SAVED QUEST RESTORED")

    def step(self, dt: float) -> None:
        self.ticks += 1
        if self.status_timer > 0.0:
            self.status_timer = max(0.0, self.status_timer - dt)

        if self.mode in ("TITLE", "GAME_OVER", "VICTORY"):
            return

        if self.mode == "RITUAL" and self.ritual is not None:
            outcome = self.ritual.tick(dt)
            if outcome == "WON":
                self._resolve_ritual_win()
            elif outcome == "LOST":
                self.sound.play("ritual_lose")
                self.loadout.trigger_power_burnout()
                self.player.x = PLAYFIELD_W * 0.5
                self.player.y = PLAYFIELD_H - 48.0
                self.ritual = None
                self.mode = "GAME_OVER" if self.loadout.game_over else "EXPLORE"
            return

        if self.mode != "EXPLORE":
            return

        keys = pygame.key.get_pressed()
        mx = float(keys[pygame.K_RIGHT] or keys[pygame.K_d]) - float(
            keys[pygame.K_LEFT] or keys[pygame.K_a]
        )
        my = float(keys[pygame.K_DOWN] or keys[pygame.K_s]) - float(
            keys[pygame.K_UP] or keys[pygame.K_w]
        )
        fire = bool(keys[pygame.K_SPACE] or keys[pygame.K_z])

        weapon_stats = self.loadout.get_spell("offensive")
        events = step_room_simulation(
            level=self.current_level,
            player=self.player,
            projectiles=self.projectiles,
            move_x=mx,
            move_y=my,
            fire_pressed=fire,
            weapon_stats=weapon_stats,
            rng=self.rng,
            dt=dt,
        )

        if events.fired:
            self.sound.play("shoot_high" if int(weapon_stats["tier"]) >= 4 else "shoot_low")
            self.loadout.spend_energy(events.energy_spent)
        if events.energy_gained > 0.0:
            self.sound.play("crystal_pickup")
            self.loadout.restore_energy(events.energy_gained)
        if events.runes_collected:
            self.sound.play("rune_pickup")
        if events.minions_killed > 0:
            self.sound.play("hit_enemy")
            for _ in range(events.minions_killed):
                self.loadout.on_minion_killed()
        if events.nests_destroyed > 0:
            self.sound.play("explosion")
        if events.damage_taken > 0.0:
            self.sound.play("player_hurt")
            self.loadout.apply_damage(events.damage_taken)

        self.loadout.tick_passive(dt)
        if self.loadout.game_over:
            self.sound.play("explosion")
            self.mode = "GAME_OVER"
            return

        if events.triggered_warlock is not None:
            self.ritual = RitualSession.start(events.triggered_warlock, self.rng)
            self.mode = "RITUAL"

    def _resolve_ritual_win(self) -> None:
        if self.ritual is None:
            return
        self.sound.play("ritual_win")
        room = self.current_level.rooms[self.player.room_coord]
        scatter_warlock_runes(room, self.ritual.warlock.x, self.ritual.warlock.y, self.rng)
        self.player.score += 500 * self.ritual.warlock.tier
        self.ritual = None

        if self.total_remaining_warlocks == 0:
            self.player.score += 10000
            self.mode = "VICTORY"
        else:
            self.mode = "EXPLORE"

    def render(self) -> None:
        if self.mode == "TITLE":
            self._render_title_screen()
            pygame.display.flip()
            return

        if self.mode == "VICTORY":
            self._render_victory_screen()
            pygame.display.flip()
            return

        room = self.current_level.rooms[self.player.room_coord]
        tile = self.sprites.build_room_floor_tile(self.current_level_idx, tile_size=16)

        for ty in range(0, int(PLAYFIELD_H), 16):
            for tx in range(0, int(PLAYFIELD_W), 16):
                self.screen.blit(tile, (tx, ty))

        pygame.draw.rect(
            self.screen, (88, 96, 118), pygame.Rect(0, 0, int(PLAYFIELD_W), int(PLAYFIELD_H)), 16
        )
        open_dirs = set(room.doors) | (
            room.secret_doors if self.player.secret_doors_revealed else set()
        )
        if "N" in open_dirs:
            pygame.draw.rect(self.screen, (24, 26, 36), pygame.Rect(216, 0, 48, 16))
        if "S" in open_dirs:
            pygame.draw.rect(self.screen, (24, 26, 36), pygame.Rect(216, 344, 48, 16))
        if "W" in open_dirs:
            pygame.draw.rect(self.screen, (24, 26, 36), pygame.Rect(0, 156, 16, 48))
        if "E" in open_dirs:
            pygame.draw.rect(self.screen, (24, 26, 36), pygame.Rect(464, 156, 16, 48))

        for glyph in room.glyphs:
            spr = self.sprites.get_glyph_sprite(glyph.glyph_type, used=glyph.used)
            self.screen.blit(spr, spr.get_rect(center=(int(glyph.x), int(glyph.y))))

        for crystal in room.crystals:
            if not crystal.collected:
                spr = self.sprites.get_crystal_sprite()
                self.screen.blit(spr, spr.get_rect(center=(int(crystal.x), int(crystal.y))))

        for drop in room.active_runes:
            if not drop.collected:
                spr = self.sprites.get_rune_sprite(drop.rune_type)
                self.screen.blit(spr, spr.get_rect(center=(int(drop.x), int(drop.y))))

        for gen in room.generators:
            if gen.alive:
                spr = self.sprites.get_nest_sprite()
                self.screen.blit(spr, spr.get_rect(center=(int(gen.x), int(gen.y))))

        anim_idx = (self.ticks // 14) % 2
        for minion in room.minions:
            if minion.alive:
                spr = self.sprites.get_minion_sprite(
                    minion.archetype, frightened=self.player.foolsbane_timer > 0.0
                )
                self.screen.blit(spr, spr.get_rect(center=(int(minion.x), int(minion.y))))

        if room.warlock is not None and not room.warlock.defeated:
            w_spr = self.sprites.get_warlock_frames(room.warlock.tier)[anim_idx]
            self.screen.blit(w_spr, w_spr.get_rect(center=(int(room.warlock.x), int(room.warlock.y))))

        p_spr = self.sprites.get_player_frames(flashing=self.loadout.is_low_energy)[anim_idx]
        self.screen.blit(p_spr, p_spr.get_rect(center=(int(self.player.x), int(self.player.y))))

        p_tier = int(self.loadout.get_spell("offensive")["tier"])
        proj_spr = self.sprites.get_projectile_sprite(p_tier)
        for proj in self.projectiles:
            self.screen.blit(proj_spr, proj_spr.get_rect(center=(int(proj.x), int(proj.y))))

        self.hud.draw(self.screen, self.current_level, self.player, self.loadout, self.ticks)

        if self.mode == "RITUAL" and self.ritual is not None:
            self.overlays.draw_ritual(self.screen, self.ritual)
        elif self.mode == "SORCERY":
            self.overlays.draw_sorcery(
                self.screen, self.loadout, self.player, self.sorcery_cat_idx, self.sorcery_tier_idx
            )
            save_hint = self.font_sm.render("[F5] SAVE QUEST   [F9] LOAD QUEST", True, (248, 216, 64))
            self.screen.blit(save_hint, save_hint.get_rect(centerx=240, y=322))
        elif self.mode == "SEEING":
            show_w = self.loadout.get_spell("effect").get("special") == "show_warlocks_on_map"
            self.overlays.draw_seeing(
                self.screen, self.current_level, self.player, show_warlocks=show_w
            )
        elif self.mode == "TRAVEL":
            self.overlays.draw_travel(self.screen, self.current_level_idx, self.travel_sel_idx)
        elif self.mode == "GAME_OVER":
            msg = self.font_md.render("MORTAL POWER DEPLETED - GAME OVER", True, (232, 48, 64))
            sub = self.font_sm.render("[ENTER] TITLE SCREEN   [ESC] QUIT", True, (220, 224, 235))
            self.screen.blit(msg, msg.get_rect(center=(240, 170)))
            self.screen.blit(sub, sub.get_rect(center=(240, 196)))

        if self.status_timer > 0.0 and self.status_banner:
            banner = self.font_sm.render(self.status_banner, True, (248, 216, 64))
            self.screen.blit(banner, banner.get_rect(centerx=240, y=20))

        pygame.display.flip()

    def _render_title_screen(self) -> None:
        self.screen.fill((16, 18, 28))
        pygame.draw.rect(self.screen, (72, 232, 232), pygame.Rect(24, 20, LOGICAL_W - 48, LOGICAL_H - 40), 2)

        title = self.font_xl.render("R A N A R A M A", True, (64, 216, 96))
        subtitle = self.font_sm.render(
            "GRAFTGOLD 1987 TRIBUTE - PYTHON / PYGAME-CE EDITION", True, (248, 216, 64)
        )
        self.screen.blit(title, title.get_rect(centerx=LOGICAL_W // 2, y=48))
        self.screen.blit(subtitle, subtitle.get_rect(centerx=LOGICAL_W // 2, y=92))

        anim_idx = (self.ticks // 18) % 2
        frog = pygame.transform.scale(self.sprites.get_player_frames()[anim_idx], (48, 48))
        warlock = pygame.transform.scale(self.sprites.get_warlock_frames(1)[anim_idx], (48, 48))
        self.screen.blit(frog, frog.get_rect(center=(LOGICAL_W // 2 - 64, 152)))
        self.screen.blit(warlock, warlock.get_rect(center=(LOGICAL_W // 2 + 64, 152)))

        seed_box = pygame.Rect(LOGICAL_W // 2 - 120, 198, 240, 28)
        pygame.draw.rect(self.screen, (32, 36, 52), seed_box)
        pygame.draw.rect(self.screen, (248, 216, 64), seed_box, 1)
        seed_lbl = self.font_md.render(f"DUNGEON SEED: {self.seed_input}_", True, (240, 244, 252))
        self.screen.blit(seed_lbl, seed_lbl.get_rect(center=seed_box.center))

        lines = [
            "[0-9] EDIT SEED   [R] RANDOMIZE SEED",
            "[ENTER] BEGIN QUEST",
            "[WASD/ARROWS] MOVE  [SPACE] FIRE  [X] EFFECT  [E] GLYPH",
        ]
        if self.save_path.exists():
            lines.append("[F9] CONTINUE SAVED QUEST")

        for idx, line in enumerate(lines):
            color = (96, 232, 136) if "ENTER" in line or "F9" in line else (176, 188, 212)
            txt = self.font_sm.render(line, True, color)
            self.screen.blit(txt, txt.get_rect(centerx=LOGICAL_W // 2, y=244 + idx * 20))

    def _render_victory_screen(self) -> None:
        self.screen.fill((14, 22, 24))
        pygame.draw.rect(self.screen, (248, 216, 64), pygame.Rect(24, 20, LOGICAL_W - 48, LOGICAL_H - 40), 2)

        heading = self.font_xl.render("CURSE BROKEN!", True, (248, 216, 64))
        sub = self.font_md.render(
            "ALL WARLOCKS DEFEATED - MERVYN IS HUMAN ONCE MORE", True, (96, 232, 136)
        )
        score_txt = self.font_md.render(
            f"FINAL SCORE: {self.player.score:07d}   (SEED {self.master_seed})",
            True,
            (240, 244, 252),
        )
        prompt = self.font_sm.render("[ENTER] RETURN TO TITLE   [ESC] QUIT", True, (176, 188, 212))

        self.screen.blit(heading, heading.get_rect(centerx=LOGICAL_W // 2, y=72))
        self.screen.blit(sub, sub.get_rect(centerx=LOGICAL_W // 2, y=132))
        self.screen.blit(score_txt, score_txt.get_rect(centerx=LOGICAL_W // 2, y=184))
        self.screen.blit(prompt, prompt.get_rect(centerx=LOGICAL_W // 2, y=256))

    def run(self) -> None:
        dt = 1.0 / 60.0
        while self.running:
            for event in pygame.event.get():
                self.handle_event(event)
            self.step(dt)
            self.render()
            self.clock.tick(60)
        pygame.quit()
