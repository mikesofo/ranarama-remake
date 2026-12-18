from __future__ import annotations

import math
import random
import threading
from dataclasses import dataclass
from datetime import UTC, date, datetime
from pathlib import Path

import pygame

from src import package_version
from src.core.aura import AuraState, determine_aura
from src.core.combo import ComboState
from src.core.daily import (
    DAILY_DIFFICULTY,
    daily_label,
    daily_seed,
    daily_utc_date,
)
from src.core.data_loader import load_levels, load_spells
from src.core.difficulty import (
    DIFFICULTIES,
    RITUAL_WORD_PRESETS,
    RitualWordEditor,
    tier_for,
)
from src.core.dungeon_gen import (
    DOOR_OPEN_CELLS,
    GRID_H,
    GRID_ORIGIN_Y,
    GRID_W,
    PLAYFIELD_H,
    PLAYFIELD_W,
    TILE,
    DungeonLevel,
    cell_center,
    generate_dungeon_level,
)
from src.core.energy_system import EnergyLoadoutState
from src.core.grimoire import GRIMOIRE_SECTIONS
from src.core.hazards import (
    DORMANT,
    SIGIL_RADIUS,
    SIGIL_WARNING_SECONDS,
    WARNING,
    cracked_wall_cells,
    mitigation_multiplier,
    tick_sigils,
)
from src.core.minimap import MinimapView, build_minimap
from src.core.practice import PRACTICE_SPAWN_INTERVAL_MIN, practice_runes
from src.core.save_system import (
    DEFAULT_SAVE_PATH,
    SaveGameError,
    load_game_from_file,
    save_game_to_file,
)
from src.core.scoreboard import (
    DEFAULT_SCORES_PATH,
    MAX_PLAYER_NAME_LEN,
    HighScoreEntry,
    default_player_name,
    load_high_scores,
    record_high_score,
    reset_high_scores,
    sanitize_player_name,
    update_high_score_name,
)
from src.core.settings import (
    DEFAULT_SETTINGS_PATH,
    DISPLAY_MODES,
    TRACK_PREVIEWS,
    load_settings,
    save_settings,
)
from src.render.hud_renderer import HudRenderer
from src.render.input_devices import (
    DEADZONE,
    axis_movement,
    dpad_movement,
    joystick_count,
    key_for_button,
)
from src.render.menu_renderer import MenuRenderer
from src.render.overlay_renderer import CATEGORIES, OverlayRenderer
from src.render.sound_fx import (
    ASSETS_AUDIO_DIR,
    DEFAULT_CACHE_DIR,
    SAMPLE_RATE,
    SUITES,
    SoundFX,
    preload_all_tracks,
)
from src.render.sprite_factory import (
    LIGHT_POOL_RADII,
    LIGHT_WARM,
    LIGHT_WARM_ENEMY,
    LIGHT_WARM_PLAYER,
    MERVYN_LIGHT_RAISE_PX,
    SpriteFactory,
    lowest_opaque_row,
)
from src.systems.combat_sim import (
    PlayerSimState,
    Projectile,
    rune_blink_hidden,
    secret_door_shimmer_alpha,
    step_room_simulation,
)
from src.systems.glyph_system import (
    activate_floor_glyph,
    cast_active_effect_spell,
    craft_or_equip_spell,
    find_nearby_glyph,
)
from src.systems.practice_room import (
    cycle_practice_spell,
    practice_spell_wheel,
    reset_practice_run,
    setup_practice_room,
)
from src.systems.ritual_combat import (
    RITUAL_MODE_EASY,
    RITUAL_MODE_NORMAL,
    RitualSession,
    adjacent_only_for_mode,
    normalize_ritual_mode,
    scatter_warlock_runes,
)

LOGICAL_W = 640
LOGICAL_H = 360

_TIER_COLORS: tuple[tuple[int, int, int], ...] = (
    (96, 232, 120),
    (72, 224, 248),
    (128, 160, 255),
    (248, 128, 32),
    (248, 224, 56),
    (232, 64, 232),
    (255, 64, 80),
    (255, 255, 255),
)

# Entities blit with ``midbottom`` at feet plus this offset so their feet read
# on the flagstones and their body never overdraws the wall-top band.
ENTITY_FOOT_OFFSET: int = 8

# Projectile impacts within this distance of a cracked secret-wall cell puff dust.
WALL_DUST_RADIUS: float = 40.0
WALL_DUST_COLOUR: tuple[int, int, int] = (148, 144, 138)


@dataclass(slots=True)
class _Particle:
    x: float
    y: float
    vx: float
    vy: float
    life: float
    color: tuple[int, int, int]


@dataclass(slots=True)
class _Popup:
    x: float
    y: float
    text: str
    color: tuple[int, int, int]
    life: float
    max_life: float


class GameApp:
    MAX_FRAME_DT: float = 0.05

    _RUN_TIME_MODES = frozenset({"EXPLORE", "RITUAL", "SORCERY", "SEEING", "TRAVEL"})

    def __init__(
        self,
        master_seed: int = 1987,
        headless: bool = False,
        start_on_title: bool | None = None,
        save_path: Path = DEFAULT_SAVE_PATH,
        settings_path: Path = DEFAULT_SETTINGS_PATH,
        scores_path: Path = DEFAULT_SCORES_PATH,
        preload_audio: bool | None = None,
        audio_sample_rate: int = SAMPLE_RATE,
        audio_cache_dir: Path | None = DEFAULT_CACHE_DIR,
        audio_asset_dir: Path | None = None,
    ) -> None:
        if not pygame.get_init():
            pygame.init()

        preload_audio = (not headless) if preload_audio is None else bool(preload_audio)
        self._preload_thread: threading.Thread | None = None
        self.headless = bool(headless)
        if audio_asset_dir is not None:
            resolved_asset_dir: Path | None = Path(audio_asset_dir)
        elif (
            int(audio_sample_rate) == SAMPLE_RATE
            and audio_cache_dir == DEFAULT_CACHE_DIR
        ):
            resolved_asset_dir = ASSETS_AUDIO_DIR
        else:
            resolved_asset_dir = None

        flags = 0 if headless else (pygame.SCALED | pygame.RESIZABLE)
        self.screen = pygame.display.set_mode((LOGICAL_W, LOGICAL_H), flags)
        if not headless:
            pygame.display.set_caption("Ranarama Remake")

        self.clock = pygame.time.Clock()
        self.save_path = save_path
        self.settings_path = settings_path
        self.scores_path = scores_path
        self.spells_db = load_spells()
        self.level_configs = load_levels()

        self.settings = load_settings(settings_path)
        self._track_preview_override: str | None = None
        self._apply_display_mode()

        self.sprites = SpriteFactory(scale=2)
        self.sound = SoundFX(
            muted=bool(headless or self.settings.muted),
            suite=self.settings.music_suite,
            defer_missing_tracks=preload_audio,
            track_sample_rate=int(audio_sample_rate),
            asset_dir=resolved_asset_dir,
        )
        self.sound.init()
        self.sound.set_style(self.settings.music_style)
        self.sound.set_music_volume(self.settings.music_volume)
        self.sound.set_sfx_volume(self.settings.sfx_volume)
        self.hud = HudRenderer(SpriteFactory(scale=1))
        self.overlays = OverlayRenderer()
        self.menu = MenuRenderer()

        self.font_sm = pygame.font.SysFont("monospace", 11, bold=True)
        self.font_md = pygame.font.SysFont("monospace", 15, bold=True)
        self.font_xl = pygame.font.SysFont("monospace", 32, bold=True)

        self._joysticks: list[pygame.joystick.Joystick] = []
        self._joy_axis_dir: dict[int, int] = {}
        self._init_joysticks()

        self.seed_input = str(master_seed)
        self.status_banner = ""
        self.status_timer = 0.0
        self.ritual_mode: str = RITUAL_MODE_NORMAL
        self.difficulty: str = self.settings.difficulty
        self.ritual_word: str = self.settings.ritual_word
        self.screen_flash: bool = self.settings.screen_flash
        self.title_sel = 0
        self.pause_sel = 0
        self._pause_return_mode = "EXPLORE"
        self._continue_available = False
        self.option_sel = 0
        self._options_return_mode = "TITLE"
        self.reset_scores_confirm = False
        self._scoreboard_return_mode = "TITLE"
        self.grimoire_section_idx = 0
        self.grimoire_entry_sel = 0
        self._grimoire_return_mode = "TITLE"
        self.word_editor: RitualWordEditor | None = None
        self.player_name: str = default_player_name()
        self.last_score_index: int | None = None
        self.last_score_entry: HighScoreEntry | None = None
        self.run_time = 0.0
        self._run_recorded = False
        self.is_practice = False
        self.is_daily: bool = False
        self.is_cheat: bool = False
        self.cheat_god_mode: bool = False
        self.show_cheat_help: bool = False
        self._cheat_buffer: str = ""
        self.daily_label: str | None = None
        self._run_date: date = date.today()
        self.practice_spell_idx = 0

        self._init_new_run(master_seed)
        show_title = (not headless) if start_on_title is None else start_on_title
        self.mode = "TITLE" if show_title else "EXPLORE"
        self.ticks = 0
        self.ui_tick = 0
        self.last_dt = 0.0
        self.running = True
        self._continue_available = self._has_valid_save()
        self._sync_audio_track()
        if preload_audio:
            self._preload_thread = threading.Thread(
                target=self._preload_audio_worker,
                args=(int(audio_sample_rate), audio_cache_dir, resolved_asset_dir),
                name="audio-preload",
                daemon=True,
            )
            self._preload_thread.start()

    def _preload_audio_worker(
        self, sample_rate: int, cache_dir: Path | None, asset_dir: Path | None
    ) -> None:
        """Warm every style/track buffer off the main thread; fail silently."""
        try:
            preload_all_tracks(
                sample_rate=sample_rate,
                cache_dir=cache_dir,
                asset_dir=asset_dir,
                priority=lambda: (
                    self.sound.suite,
                    self.sound.style,
                    self.sound.current_track or "title",
                ),
            )
        except Exception:  # noqa: BLE001 - worker must swallow all errors and exit silently
            return

    def _sync_audio_track(self) -> None:
        """Keep the looping soundtrack in step with the current game mode."""
        if self.mode == "TITLE":
            track = "title"
        elif self.mode == "RITUAL":
            track = "ritual"
        elif self.mode == "PAUSE":
            track = "ritual" if self._pause_return_mode == "RITUAL" else "dungeon"
        elif self.mode == "OPTIONS":
            if self._track_preview_override is not None:
                track = self._track_preview_override
            elif self._options_return_mode == "TITLE":
                track = "title"
            else:
                track = "ritual" if self._pause_return_mode == "RITUAL" else "dungeon"
        elif self.mode == "SCOREBOARD":
            track = "title" if self._scoreboard_return_mode == "TITLE" else "dungeon"
        elif self.mode == "GRIMOIRE":
            if self._grimoire_return_mode == "TITLE":
                track = "title"
            else:
                track = "ritual" if self._pause_return_mode == "RITUAL" else "dungeon"
        elif self.mode == "ABOUT":
            track = "title"
        else:
            track = "dungeon"
        self.sound.play_track(track)

    def _has_valid_save(self) -> bool:
        """Validate the save slot without mutating any run state."""
        try:
            load_game_from_file(self.save_path, self.spells_db, self.level_configs)
        except SaveGameError:
            return False
        return True

    def _title_items(self) -> list[tuple[str, str]]:
        return self.menu.title_items(
            can_continue=self._continue_available, is_practice=True, grimoire=True
        )

    def _pause_items(self) -> list[tuple[str, str]]:
        return self.menu.pause_items(is_practice=self.is_practice, grimoire=True)

    def request_exit(self) -> None:
        """Shut the shell down cleanly; never calls ``sys.exit``."""
        self.running = False
        self.sound.stop_track()
        if pygame.mixer.get_init() is not None:
            try:
                pygame.mixer.stop()
            except pygame.error:
                pass

    def _open_pause(self) -> None:
        if self.mode not in ("EXPLORE", "RITUAL"):
            return
        self._pause_return_mode = self.mode
        self.pause_sel = 0
        self.mode = "PAUSE"
        self._sync_audio_track()

    def _close_pause(self) -> None:
        self.mode = self._pause_return_mode
        self._sync_audio_track()

    def _enter_title(self) -> None:
        self._reset_transient_state()
        self.difficulty = self.settings.difficulty
        self.mode = "TITLE"
        self.title_sel = 0
        self._continue_available = self._has_valid_save()
        self._sync_audio_track()

    def _start_new_game(self) -> None:
        chosen_seed = int(self.seed_input) if self.seed_input.isdigit() else 1987
        self._init_new_run(chosen_seed)
        self.sound.play_sfx("glyph_activate")
        self.mode = "EXPLORE"
        self._sync_audio_track()

    def _start_practice(self) -> None:
        chosen_seed = int(self.seed_input) if self.seed_input.isdigit() else 1987
        self._init_new_run(chosen_seed)
        self.is_practice = True
        self.current_level_idx = 0
        self.player.runes = practice_runes()
        setup_practice_room(self.current_level, self.current_level.spawn_coord)
        for room in self.current_level.rooms.values():
            for gen in room.generators:
                gen.spawn_timer = PRACTICE_SPAWN_INTERVAL_MIN
        self.practice_spell_idx = 0
        self.sound.play_sfx("glyph_activate")
        self.mode = "EXPLORE"
        self._sync_audio_track()

    def _start_daily_challenge(self) -> None:
        self.difficulty = DAILY_DIFFICULTY
        now = datetime.now(UTC)
        label = daily_label(now)
        run_date = daily_utc_date(now)
        seed = daily_seed(now)
        self._init_new_run(seed)
        self.is_daily = True
        self.daily_label = label
        self._run_date = run_date
        self.sound.play_sfx("glyph_activate")
        self.mode = "EXPLORE"
        self._sync_audio_track()

    def _save_run(self) -> None:
        save_game_to_file(
            self.save_path,
            self.master_seed,
            self.current_level_idx,
            self.levels,
            self.player,
            self.loadout,
            self.ritual_mode,
            self.difficulty,
            is_practice=self.is_practice,
        )
        self.sound.play_sfx("pickup_item")
        self._set_banner("QUEST SAVED TO GRIMOIRE")
        self._continue_available = True

    def _activate_title_action(self, action: str) -> None:
        if action == "new_game":
            self._start_new_game()
        elif action == "continue":
            if not self._has_valid_save():
                self._continue_available = False
                self._set_banner("NO SAVED QUEST TO CONTINUE")
                return
            self._load_saved_run()
        elif action == "practice":
            self._start_practice()
        elif action == "daily":
            self._start_daily_challenge()
        elif action == "options":
            self._open_options("TITLE")
        elif action == "scoreboard":
            self._open_scoreboard("TITLE")
        elif action == "grimoire":
            self._open_grimoire("TITLE")
        elif action == "about":
            self._enter_about()
        elif action == "exit":
            self.request_exit()

    def _activate_pause_action(self, action: str) -> None:
        if action == "resume":
            self._close_pause()
        elif action == "options":
            self._open_options("PAUSE")
        elif action == "save_run":
            if self.is_practice:
                return
            self._save_run()
        elif action == "title_screen":
            self._enter_title()
        elif action == "grimoire":
            self._open_grimoire("PAUSE")
        elif action == "exit":
            self.request_exit()

    def _open_options(self, return_mode: str) -> None:
        self._options_return_mode = return_mode
        self.option_sel = 0
        self.word_editor = None
        self.reset_scores_confirm = False
        self._track_preview_override = None
        self.mode = "OPTIONS"
        self._sync_audio_track()

    def _close_options(self) -> None:
        self.word_editor = None
        self.reset_scores_confirm = False
        self._track_preview_override = None
        self.mode = self._options_return_mode
        self._sync_audio_track()

    def _open_scoreboard(self, return_mode: str) -> None:
        self._scoreboard_return_mode = return_mode
        self.reset_scores_confirm = False
        self.mode = "SCOREBOARD"
        self._sync_audio_track()

    def _close_scoreboard(self) -> None:
        self.reset_scores_confirm = False
        self.mode = self._scoreboard_return_mode
        self._sync_audio_track()

    def _open_grimoire(self, return_mode: str) -> None:
        self._grimoire_return_mode = return_mode
        self.grimoire_section_idx = 0
        self.grimoire_entry_sel = 0
        self.mode = "GRIMOIRE"
        self._sync_audio_track()

    def _close_grimoire(self) -> None:
        self.mode = self._grimoire_return_mode
        self._sync_audio_track()

    def _enter_about(self) -> None:
        self.mode = "ABOUT"
        self._sync_audio_track()

    def _close_about(self) -> None:
        self.mode = "TITLE"
        self._sync_audio_track()

    def _handle_about_key(self, event: pygame.event.Event) -> None:
        if event.key in (pygame.K_ESCAPE, pygame.K_RETURN, pygame.K_KP_ENTER):
            self._close_about()

    def _draw_about(self) -> dict[str, pygame.Rect]:
        return self.menu.draw_about(
            self.screen,
            version=package_version(),
            tick=self.ui_tick,
        )

    def _cycle_grimoire_section(self, delta: int) -> None:
        self.grimoire_section_idx = (
            self.grimoire_section_idx + delta
        ) % len(GRIMOIRE_SECTIONS)
        self.grimoire_entry_sel = 0

    def _move_grimoire_entry(self, delta: int) -> None:
        entries = GRIMOIRE_SECTIONS[self.grimoire_section_idx].entries
        self.grimoire_entry_sel = (self.grimoire_entry_sel + delta) % len(entries)

    def _handle_grimoire_key(self, event: pygame.event.Event) -> None:
        key = event.key
        if key in (pygame.K_ESCAPE, pygame.K_BACKSPACE):
            self._close_grimoire()
        elif key == pygame.K_UP:
            self._move_grimoire_entry(-1)
        elif key == pygame.K_DOWN:
            self._move_grimoire_entry(1)
        elif key == pygame.K_LEFT:
            self._cycle_grimoire_section(-1)
        elif key == pygame.K_RIGHT:
            self._cycle_grimoire_section(1)
        elif key == pygame.K_TAB:
            delta = -1 if getattr(event, "mod", 0) & pygame.KMOD_SHIFT else 1
            self._cycle_grimoire_section(delta)

    def _draw_grimoire(self) -> dict[str, pygame.Rect]:
        return self.menu.draw_grimoire(
            self.screen,
            GRIMOIRE_SECTIONS,
            self.grimoire_section_idx,
            self.grimoire_entry_sel,
            tick=self.ui_tick,
        )

    def _options_rows(self):
        return self.menu.options_items(
            self.settings, reset_confirm=self.reset_scores_confirm
        )

    def _persist_settings(self) -> None:
        save_settings(self.settings_path, self.settings)

    def _apply_display_mode(self) -> None:
        """Apply the display size; never touch a real window when headless."""
        if self.headless:
            return
        mode = self.settings.display_mode
        if mode == "2X":
            size = (LOGICAL_W * 2, LOGICAL_H * 2)
            flags = pygame.SCALED | pygame.RESIZABLE
        elif mode == "FULLSCREEN":
            size = (LOGICAL_W, LOGICAL_H)
            flags = pygame.FULLSCREEN | pygame.SCALED
        else:
            size = (LOGICAL_W, LOGICAL_H)
            flags = pygame.SCALED | pygame.RESIZABLE
        self.screen = pygame.display.set_mode(size, flags)

    def _cycle_display_mode(self, delta: int = 1) -> None:
        try:
            idx = DISPLAY_MODES.index(self.settings.display_mode)
        except ValueError:
            idx = 0
        self.settings.display_mode = DISPLAY_MODES[(idx + delta) % len(DISPLAY_MODES)]
        self._apply_display_mode()
        self._persist_settings()

    def _preview_track(self, name: str) -> None:
        self._track_preview_override = name
        self.sound.play_track(name)

    def _cycle_track_preview(self, delta: int) -> None:
        try:
            idx = TRACK_PREVIEWS.index(self.settings.track_preview)
        except ValueError:
            idx = 0
        self.settings.track_preview = TRACK_PREVIEWS[(idx + delta) % len(TRACK_PREVIEWS)]
        self._preview_track(self.settings.track_preview.lower())
        self._persist_settings()

    def _confirm_reset_scores(self) -> None:
        reset_high_scores(self.scores_path)
        self.reset_scores_confirm = False
        self.last_score_index = None
        self.last_score_entry = None
        self.sound.play_sfx("glyph_activate")
        self._set_banner("HIGH SCORES CLEARED")

    @staticmethod
    def _step_volume(value: float, delta: int) -> float:
        return max(0.0, min(1.0, round((float(value) + 0.1 * delta) * 10) / 10))

    def _effective_power_regen(self) -> bool:
        tier = tier_for(self.difficulty)
        return bool(self.settings.power_regen and tier.allow_power_regen)

    def _sync_power_regen(self) -> None:
        if hasattr(self, "loadout"):
            self.loadout.allow_power_regen = self._effective_power_regen()

    def _allowed_travel_levels(self) -> list[int]:
        total = len(self.levels)
        at_spawn_stair = self.player.room_coord == self.current_level.spawn_coord
        allowed: list[int] = []
        for lvl in range(total):
            if lvl == self.current_level_idx or at_spawn_stair and lvl == self.current_level_idx - 1 or not at_spawn_stair and lvl == self.current_level_idx + 1:
                allowed.append(lvl)
        return allowed

    def _cycle_difficulty(self, delta: int) -> None:
        keys = [tier.key for tier in DIFFICULTIES]
        try:
            idx = keys.index(self.settings.difficulty)
        except ValueError:
            idx = 0
        self.settings.difficulty = keys[(idx + delta) % len(keys)]
        self.difficulty = self.settings.difficulty
        self._sync_power_regen()
        self._persist_settings()

    def _cycle_ritual_word(self, delta: int) -> None:
        current = self.settings.ritual_word
        try:
            idx = RITUAL_WORD_PRESETS.index(current)
        except ValueError:
            idx = 0
        word = RITUAL_WORD_PRESETS[(idx + delta) % len(RITUAL_WORD_PRESETS)]
        self.settings.ritual_word = word
        self.ritual_word = word
        self._persist_settings()

    def _adjust_option(self, action: str, delta: int) -> None:
        if action == "music_volume":
            self.settings.music_volume = self._step_volume(self.settings.music_volume, delta)
            self.sound.set_music_volume(self.settings.music_volume)
        elif action == "sfx_volume":
            self.settings.sfx_volume = self._step_volume(self.settings.sfx_volume, delta)
            self.sound.set_sfx_volume(self.settings.sfx_volume)
            self.sound.play_sfx("pickup_item")
        elif action == "music_style":
            styles = ["chiptune", "metal"]
            try:
                idx = styles.index(self.settings.music_style)
            except ValueError:
                idx = 0
            self.settings.music_style = styles[(idx + delta) % len(styles)]
            self.sound.set_style(self.settings.music_style)
        elif action == "music_suite":
            try:
                idx = SUITES.index(self.settings.music_suite)
            except ValueError:
                idx = 0
            self.settings.music_suite = SUITES[(idx + delta) % len(SUITES)]
            self.sound.set_suite(self.settings.music_suite)
        elif action == "muted":
            self.settings.muted = not self.settings.muted
            self.sound.set_muted(self.settings.muted)
        elif action == "difficulty":
            self._cycle_difficulty(delta)
        elif action == "ritual_word":
            self._cycle_ritual_word(delta)
        elif action == "power_regen":
            if not tier_for(self.settings.difficulty).allow_power_regen:
                self.sound.play_sfx("player_hurt")
                return
            self.settings.power_regen = not self.settings.power_regen
            self._sync_power_regen()
        elif action == "screen_flash":
            self.settings.screen_flash = not self.settings.screen_flash
            self.screen_flash = self.settings.screen_flash
        elif action == "track_preview":
            self._cycle_track_preview(delta)
            return
        elif action == "display_mode":
            self._cycle_display_mode(delta)
            return
        elif action == "reset_scores":
            self.reset_scores_confirm = True
            return
        elif action == "back":
            self._close_options()
            return
        else:
            return
        self._persist_settings()

    def _start_word_edit(self) -> None:
        self.word_editor = RitualWordEditor(list(self.settings.ritual_word))

    def _handle_word_edit_key(self, event: pygame.event.Event) -> None:
        editor = self.word_editor
        if editor is None:
            return
        key = event.key
        if key == pygame.K_ESCAPE:
            editor.cancel()
            self.word_editor = None
        elif key == pygame.K_RETURN:
            word = editor.commit()
            if word is None:
                self._set_banner("WORD MUST BE 8 LETTERS A-Z")
                return
            self.settings.ritual_word = word
            self.ritual_word = word
            self._persist_settings()
            self.sound.play_sfx("glyph_activate")
            self.word_editor = None
        elif key == pygame.K_BACKSPACE:
            editor.backspace()
        elif key == pygame.K_LEFT:
            editor.move(-1)
        elif key == pygame.K_RIGHT:
            editor.move(1)
        else:
            ch = event.unicode.upper() if event.unicode else ""
            if ch:
                editor.type_char(ch)

    def _handle_options_key(self, event: pygame.event.Event) -> None:
        if self.word_editor is not None:
            self._handle_word_edit_key(event)
            return
        key = event.key
        if self.reset_scores_confirm:
            if key in (pygame.K_RETURN, pygame.K_KP_ENTER, pygame.K_y):
                self._confirm_reset_scores()
            elif key in (pygame.K_ESCAPE, pygame.K_n):
                self.reset_scores_confirm = False
            return
        rows = self._options_rows()
        if key == pygame.K_ESCAPE:
            self._close_options()
        elif key == pygame.K_UP:
            self.option_sel = (self.option_sel - 1) % len(rows)
        elif key == pygame.K_DOWN:
            self.option_sel = (self.option_sel + 1) % len(rows)
        elif key == pygame.K_LEFT:
            self._adjust_option(rows[self.option_sel].action, -1)
        elif key == pygame.K_RIGHT:
            self._adjust_option(rows[self.option_sel].action, 1)
        elif key in (pygame.K_RETURN, pygame.K_SPACE):
            action = rows[self.option_sel].action
            if action == "ritual_word":
                self._start_word_edit()
            elif action == "back":
                self._close_options()
            else:
                self._adjust_option(action, 1)

    def _handle_scoreboard_key(self, event: pygame.event.Event) -> None:
        key = event.key
        if self.reset_scores_confirm:
            if key in (pygame.K_RETURN, pygame.K_KP_ENTER, pygame.K_y):
                self._confirm_reset_scores()
            elif key in (pygame.K_ESCAPE, pygame.K_n):
                self.reset_scores_confirm = False
            return
        if key == pygame.K_r:
            self.reset_scores_confirm = True
        elif key in (pygame.K_ESCAPE, pygame.K_RETURN, pygame.K_BACKSPACE):
            self._close_scoreboard()

    def _seed_rngs(self, master_seed: int) -> None:
        self.rng = random.Random(master_seed)
        self.fx_rng = random.Random((master_seed * 7919 + 13) & 0x7FFFFFFF)

    def _reset_transient_state(self) -> None:
        """Clear per-run gameplay/FX state; preserve ritual_mode/style/mute."""
        self.projectiles: list[Projectile] = []
        self.ritual: RitualSession | None = None
        self.particles: list[_Particle] = []
        self.popups: list[_Popup] = []
        self._minion_hp: dict[int, float] = {}
        self._gen_hp: dict[int, float] = {}
        self._minion_hit_until: dict[int, int] = {}
        self._gen_hit_until: dict[int, int] = {}
        self.muzzle_flash_until = 0
        self._effect_bolts: list[tuple[float, float, float, float, tuple[int, int, int], float]] = []
        self._effect_rings: list[tuple[float, float, float, float, tuple[int, int, int], float]] = []
        self._screen_flash_color: tuple[int, int, int] = (255, 255, 255)
        self._screen_flash_timer: float = 0.0
        self._screen_flash_duration: float = 0.25
        self.player_moving = False
        self.facing = "S"
        self.status_banner = ""
        self.status_timer = 0.0
        self.sorcery_cat_idx = 0
        self.sorcery_tier_idx = 0
        self.travel_sel_idx = 0
        self.combo = ComboState()
        self.aura: AuraState = determine_aura(self.loadout)
        self.player.speed_multiplier = self.aura.speed_multiplier
        self.loadout.drain_multiplier = self.aura.drain_multiplier
        self.minimap: MinimapView = build_minimap(
            self.current_level, self.player.room_coord
        )
        self._minimap_coord: tuple[int, int] = self.player.room_coord

    def _refresh_minimap(self) -> None:
        self.minimap = build_minimap(self.current_level, self.player.room_coord)
        self._minimap_coord = self.player.room_coord

    def _open_minimap(self) -> None:
        self._refresh_minimap()
        self.mode = "MINIMAP"
        self._sync_audio_track()

    def _init_new_run(self, master_seed: int) -> None:
        self.master_seed = master_seed
        self._seed_rngs(master_seed)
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
        self.loadout = EnergyLoadoutState(
            spells_db=self.spells_db,
            health_multiplier=tier_for(self.difficulty).health_multiplier,
            allow_power_regen=self._effective_power_regen(),
        )
        self.player = PlayerSimState(room_coord=self.current_level.spawn_coord)
        self.run_time = 0.0
        self._run_recorded = False
        self.last_score_index = None
        self.last_score_entry = None
        self.is_practice = False
        self.is_daily = False
        self.is_cheat = False
        self.cheat_god_mode = False
        self.show_cheat_help = False
        self._cheat_buffer = ""
        self.daily_label = None
        self._run_date = date.today()
        self.practice_spell_idx = 0
        self._reset_transient_state()

    @property
    def current_level(self) -> DungeonLevel:
        return self.levels[self.current_level_idx]

    @property
    def total_remaining_warlocks(self) -> int:
        return sum(lvl.remaining_warlocks for lvl in self.levels.values())

    def _set_banner(self, msg: str, duration: float = 2.5) -> None:
        self.status_banner = msg
        self.status_timer = duration

    @staticmethod
    def _facing_name(fx: float, fy: float) -> str:
        if abs(fx) < 1e-4 and abs(fy) < 1e-4:
            return "S"
        ah = abs(fx)
        av = abs(fy)
        if ah < av * 0.414:
            return "N" if fy < 0.0 else "S"
        if av < ah * 0.414:
            return "E" if fx > 0.0 else "W"
        if fy < 0.0:
            return "NE" if fx > 0.0 else "NW"
        return "SE" if fx > 0.0 else "SW"

    @staticmethod
    def _tier_color(tier: int) -> tuple[int, int, int]:
        return _TIER_COLORS[(max(1, tier) - 1) % len(_TIER_COLORS)]

    def _spawn_burst(
        self,
        x: float,
        y: float,
        color: tuple[int, int, int],
        count: int = 8,
        speed: float = 70.0,
        life: float = 0.45,
    ) -> None:
        for _ in range(count):
            angle = self.fx_rng.uniform(0.0, math.tau)
            spd = speed * self.fx_rng.uniform(0.35, 1.0)
            self.particles.append(
                _Particle(
                    x=x,
                    y=y,
                    vx=math.cos(angle) * spd,
                    vy=math.sin(angle) * spd,
                    life=life * self.fx_rng.uniform(0.6, 1.0),
                    color=color,
                )
            )
        if len(self.particles) > 240:
            del self.particles[: len(self.particles) - 240]

    def _update_particles(self, dt: float) -> None:
        for p in self.particles:
            p.x += p.vx * dt
            p.y += p.vy * dt
            p.vy += 90.0 * dt
            p.vx *= max(0.0, 1.0 - 2.5 * dt)
            p.life -= dt
        self.particles = [p for p in self.particles if p.life > 0.0]

    def _spawn_popup(
        self,
        x: float,
        y: float,
        text: str,
        color: tuple[int, int, int] = (248, 216, 64),
    ) -> None:
        life = 0.9
        self.popups.append(_Popup(x=x, y=y, text=text, color=color, life=life, max_life=life))
        if len(self.popups) > 32:
            del self.popups[: len(self.popups) - 32]

    def _update_popups(self, dt: float) -> None:
        for popup in self.popups:
            popup.y -= 22.0 * dt
            popup.life -= dt
        self.popups = [p for p in self.popups if p.life > 0.0]

    def _refresh_hit_flash(self, room) -> int:
        """Track per-entity HP drops and start a short white hit-flash timer.

        Returns the number of live entities (minions + generators) whose HP
        dropped this tick, giving callers a non-lethal hit signal. Killed
        entities are already removed from the room, so they are not counted.
        """
        now = self.ticks
        hit_count = 0
        live_minions: dict[int, float] = {}
        for minion in room.minions:
            if not minion.alive:
                continue
            live_minions[minion.minion_id] = minion.hp
            prev = self._minion_hp.get(minion.minion_id)
            if prev is not None and minion.hp < prev - 1e-6:
                self._minion_hit_until[minion.minion_id] = now + 8
                hit_count += 1
        self._minion_hp = live_minions
        self._minion_hit_until = {
            mid: until
            for mid, until in self._minion_hit_until.items()
            if mid in live_minions and until > now
        }

        live_gens: dict[int, float] = {}
        for gen in room.generators:
            if not gen.alive:
                continue
            live_gens[gen.gen_id] = gen.hp
            prev = self._gen_hp.get(gen.gen_id)
            if prev is not None and gen.hp < prev - 1e-6:
                self._gen_hit_until[gen.gen_id] = now + 8
                hit_count += 1
        self._gen_hp = live_gens
        self._gen_hit_until = {
            gid: until
            for gid, until in self._gen_hit_until.items()
            if gid in live_gens and until > now
        }
        return hit_count

    def _handle_title_key(self, event: pygame.event.Event) -> None:
        key = event.key
        items = self._title_items()
        if key == pygame.K_UP:
            self.title_sel = (self.title_sel - 1) % len(items)
        elif key == pygame.K_DOWN:
            self.title_sel = (self.title_sel + 1) % len(items)
        elif key in (pygame.K_RETURN, pygame.K_SPACE):
            self._activate_title_action(items[self.title_sel][1])
        elif key == pygame.K_BACKSPACE:
            self.seed_input = self.seed_input[:-1]
        elif key == pygame.K_r:
            self.seed_input = str(random.randint(1000, 999999))
        elif key == pygame.K_m:
            new_mode = (
                RITUAL_MODE_EASY
                if normalize_ritual_mode(self.ritual_mode) == RITUAL_MODE_NORMAL
                else RITUAL_MODE_NORMAL
            )
            self.ritual_mode = new_mode
            self.sound.play_sfx("glyph_activate")
        elif key == pygame.K_F9:
            self._load_saved_run()
        elif event.unicode.isdigit() and len(self.seed_input) < 9:
            self.seed_input += event.unicode

    def _handle_pause_key(self, event: pygame.event.Event) -> None:
        key = event.key
        items = self._pause_items()
        if key in (pygame.K_ESCAPE, pygame.K_p, pygame.K_PAUSE):
            self._close_pause()
        elif key == pygame.K_UP:
            self.pause_sel = (self.pause_sel - 1) % len(items)
        elif key == pygame.K_DOWN:
            self.pause_sel = (self.pause_sel + 1) % len(items)
        elif key in (pygame.K_RETURN, pygame.K_SPACE):
            self._activate_pause_action(items[self.pause_sel][1])

    def _draw_options(self) -> dict[str, pygame.Rect]:
        editing = self.word_editor is not None
        slots = list(self.word_editor.slots) if self.word_editor is not None else []
        cursor = self.word_editor.cursor if self.word_editor is not None else 0
        return self.menu.draw_options(
            self.screen,
            self._options_rows(),
            self.option_sel,
            editing_word=editing,
            word_slots=slots,
            word_cursor=cursor,
            tick=self.ui_tick,
        )

    def _draw_summary(self) -> dict[str, pygame.Rect]:
        tier = tier_for(self.difficulty)
        outcome = "VICTORY" if self.mode == "VICTORY" else "DEFEAT"
        return self.menu.draw_summary(
            self.screen,
            outcome=outcome,
            score=int(self.player.score),
            multiplier=tier.score_multiplier,
            difficulty_label=tier.label,
            score_index=self.last_score_index,
            daily_label=self.daily_label,
            player_name=self.player_name,
            is_cheat=self.is_cheat,
            tick=self.ui_tick,
        )

    def _handle_cheat_code(self, event: pygame.event.Event) -> bool:
        """Listen for typed retro cheat codes (MERVYN, RUNES, BANISH, MAXOUT) in EXPLORE/RITUAL/MINIMAP."""
        if self.mode not in ("EXPLORE", "RITUAL", "MINIMAP"):
            return False
        ch = getattr(event, "unicode", "")
        if not ch or not ch.isalnum():
            return False
        self._cheat_buffer = (self._cheat_buffer + ch.upper())[-16:]

        if self._cheat_buffer.endswith(("MERVYN", "GODMODE")):
            self._cheat_buffer = ""
            if self.mode == "MINIMAP":
                self.mode = "EXPLORE"
                self._sync_audio_track()
            self.is_cheat = True
            self.cheat_god_mode = not self.cheat_god_mode
            if self.cheat_god_mode:
                self.player.invuln_timer = 9999.0
                self.loadout.current_energy = self.loadout.max_energy
                self._set_banner("CHEAT: MERVYN INVULNERABLE ON")
            else:
                self.player.invuln_timer = 0.0
                self._set_banner("CHEAT: MERVYN INVULNERABLE OFF")
            self.sound.play_sfx("glyph_activate")
            return True

        if self._cheat_buffer.endswith(("RUNES", "ARCANA")):
            was_runes = self._cheat_buffer.endswith("RUNES")
            self._cheat_buffer = ""
            if self.mode == "MINIMAP":
                self.mode = "EXPLORE"
                self._sync_audio_track()
            if was_runes:
                # Undo the trailing 'S' key mute toggle so RUNES leaves audio state intact
                self.sound.toggle_mute()
            self.is_cheat = True
            for r_key in ("RED", "BLUE", "GREEN", "GOLD"):
                self.player.runes[r_key] = self.player.runes.get(r_key, 0) + 10
            self.sound.play_sfx("pickup_item")
            self._set_banner("CHEAT: +10 ALL RUNES")
            return True

        if self._cheat_buffer.endswith("BANISH"):
            self._cheat_buffer = ""
            if self.mode == "MINIMAP":
                self.mode = "EXPLORE"
                self._sync_audio_track()
            self.is_cheat = True
            if self.mode == "RITUAL" and self.ritual is not None:
                self._resolve_ritual_win()
                self._set_banner("CHEAT: RITUAL BANISHED")
            else:
                room = self.current_level.rooms[self.player.room_coord]
                room.minions.clear()
                room.generators.clear()
                room.enemy_projectiles.clear()
                if room.warlock is not None and not room.warlock.defeated:
                    room.warlock.defeated = True
                self.projectiles.clear()
                self.sound.play_sfx("glyph_activate")
                self._set_banner("CHEAT: ROOM BANISHED")
                if self.total_remaining_warlocks == 0:
                    self._record_run_score("VICTORY")
                    self.mode = "VICTORY"
            return True

        if self._cheat_buffer.endswith(("MAXOUT", "GRIMOIRE")):
            self._cheat_buffer = ""
            if self.mode == "MINIMAP":
                self.mode = "EXPLORE"
                self._sync_audio_track()
            self.is_cheat = True
            for spell_id, spell in self.spells_db.items():
                if int(spell.get("tier", 1)) == 8:
                    self.loadout.equip_spell(spell_id)
            self.loadout.current_energy = self.loadout.max_energy
            self.sound.play_sfx("glyph_activate")
            self._set_banner("CHEAT: MAX TIER 8 SPELLS")
            return True

        if self._cheat_buffer.endswith("WARLOCK"):
            self._cheat_buffer = ""
            if self.mode == "MINIMAP":
                self.mode = "EXPLORE"
                self._sync_audio_track()
            self.is_cheat = True
            lvl = self.current_level
            w_rooms = [
                (c, r)
                for c, r in lvl.rooms.items()
                if r.warlock is not None and not r.warlock.defeated
            ]
            if w_rooms:
                dest_coord, dest_room = w_rooms[0]
                dest_room.explored = True
                self.player.room_coord = dest_coord
                self.player.x = PLAYFIELD_W * 0.5
                self.player.y = PLAYFIELD_H - 48.0
                self.projectiles.clear()
                self._refresh_minimap()
                self.sound.play_sfx("glyph_activate")
                self._set_banner(f"CHEAT: WARPED TO {dest_room.warlock.name.upper()}")
            else:
                self._set_banner("CHEAT: NO ACTIVE WARLOCKS ON FLOOR")
            return True

        for lvl_num in range(1, 9):
            code = f"LEVEL{lvl_num}"
            if self._cheat_buffer.endswith(code):
                self._cheat_buffer = ""
                if self.mode == "MINIMAP":
                    self.mode = "EXPLORE"
                    self._sync_audio_track()
                self.is_cheat = True
                target_idx = min(lvl_num - 1, max(self.levels.keys()))
                self.current_level_idx = target_idx
                dest_level = self.current_level
                w_rooms = [
                    (c, r)
                    for c, r in dest_level.rooms.items()
                    if r.warlock is not None and not r.warlock.defeated
                ]
                if w_rooms:
                    dest_coord, dest_room = w_rooms[0]
                    self.player.x = PLAYFIELD_W * 0.5
                    self.player.y = PLAYFIELD_H - 48.0
                else:
                    dest_coord = dest_level.spawn_coord
                    dest_room = dest_level.rooms[dest_coord]
                    self.player.x = PLAYFIELD_W * 0.5
                    self.player.y = PLAYFIELD_H * 0.5
                dest_room.explored = True
                self.player.room_coord = dest_coord
                self.projectiles.clear()
                self._refresh_minimap()
                self.sound.play_sfx("glyph_activate")
                self._set_banner(f"CHEAT: TELEPORTED TO FLOOR {target_idx + 1}")
                return True

        return False

    def _handle_mouse(self, event: pygame.event.Event) -> None:
        if getattr(event, "button", 0) != 1:
            return
        pos = getattr(event, "pos", (0, 0))
        if self.mode == "TITLE":
            items = self._title_items()
            rects = self.menu.draw_title(
                self.screen, items, self.title_sel, self.seed_input, tick=self.ui_tick
            )
            _, roll_rect = self._title_seed_rects()
            if roll_rect.collidepoint(pos):
                self.seed_input = str(random.randint(1000, 999999))
                self.sound.play_sfx("glyph_activate")
                return
            for idx, (_label, action) in enumerate(items):
                if rects[action].collidepoint(pos):
                    self.title_sel = idx
                    self._activate_title_action(action)
                    return
        elif self.mode == "PAUSE":
            items = self._pause_items()
            rects = self.menu.draw_pause(
                self.screen, items, self.pause_sel, tick=self.ui_tick
            )
            for idx, (_label, action) in enumerate(items):
                if rects[action].collidepoint(pos):
                    self.pause_sel = idx
                    self._activate_pause_action(action)
                    return
        elif self.mode == "OPTIONS":
            rects = self._draw_options()
            for idx, row in enumerate(self._options_rows()):
                if rects[row.action].collidepoint(pos):
                    self.option_sel = idx
                    if row.action == "ritual_word":
                        self._start_word_edit()
                    else:
                        self._adjust_option(row.action, 1)
                    return
        elif self.mode == "SCOREBOARD":
            rects = self.menu.draw_scoreboard(
                self.screen,
                load_high_scores(self.scores_path),
                highlight=self.last_score_index,
                tick=self.ui_tick,
            )
            if rects["back"].collidepoint(pos):
                self._close_scoreboard()
            elif (
                self.menu.scoreboard_reset_rect is not None
                and self.menu.scoreboard_reset_rect.collidepoint(pos)
            ):
                self.reset_scores_confirm = True
            return
        elif self.mode == "GRIMOIRE":
            rects = self._draw_grimoire()
            if rects["back"].collidepoint(pos):
                self._close_grimoire()
            return
        elif self.mode == "ABOUT":
            rects = self._draw_about()
            if rects["back"].collidepoint(pos):
                self._close_about()
            return
        elif self.mode in ("GAME_OVER", "VICTORY"):
            rects = self._draw_summary()
            if rects["scoreboard"].collidepoint(pos):
                self._open_scoreboard(self.mode)
            elif rects["title_screen"].collidepoint(pos):
                self._enter_title()
            elif rects["exit"].collidepoint(pos):
                self.request_exit()

    def _init_joysticks(self) -> None:
        try:
            if not pygame.joystick.get_init():
                pygame.joystick.init()
            count = joystick_count()
        except (pygame.error, AttributeError, RuntimeError):
            count = 0
        for index in range(count):
            try:
                stick = pygame.joystick.Joystick(index)
            except (pygame.error, AttributeError, RuntimeError):
                continue
            self._joysticks.append(stick)

    def _emit_key(self, key: int) -> None:
        self.handle_event(
            pygame.event.Event(pygame.KEYDOWN, key=key, mod=0, unicode="")
        )

    def _dispatch_hat(self, value) -> None:
        try:
            x, y = value
        except (TypeError, ValueError):
            return
        if x < 0:
            self._emit_key(pygame.K_LEFT)
        elif x > 0:
            self._emit_key(pygame.K_RIGHT)
        if y > 0:
            self._emit_key(pygame.K_UP)
        elif y < 0:
            self._emit_key(pygame.K_DOWN)

    def _dispatch_axis(self, axis: int, value: float) -> None:
        if axis not in (0, 1):
            return
        if abs(value) < DEADZONE:
            sign = 0
        elif axis == 0:
            sign = 1 if value > 0 else -1
        else:
            sign = -1 if value < 0 else 1
        if sign == self._joy_axis_dir.get(axis, 0):
            return
        self._joy_axis_dir[axis] = sign
        if sign == 0:
            return
        if axis == 0:
            self._emit_key(pygame.K_RIGHT if sign > 0 else pygame.K_LEFT)
        else:
            self._emit_key(pygame.K_DOWN if sign > 0 else pygame.K_UP)

    def _joystick_input(self) -> tuple[float, float, bool]:
        move_x = 0.0
        move_y = 0.0
        fire = False
        for stick in self._joysticks:
            try:
                axes = [stick.get_axis(0), stick.get_axis(1)]
                ax, ay = axis_movement(axes)
                hat_x, hat_y = (0.0, 0.0)
                if stick.get_numhats() > 0:
                    hat_x, hat_y = dpad_movement(stick.get_hat(0))
                if stick.get_numbuttons() > 0 and stick.get_button(0):
                    fire = True
            except pygame.error:
                continue
            move_x += ax + hat_x
            move_y += ay + hat_y
        return (move_x, move_y, fire)

    def handle_event(self, event: pygame.event.Event) -> None:
        if event.type == pygame.QUIT:
            self.request_exit()
            return
        if event.type == pygame.JOYBUTTONDOWN:
            button = getattr(event, "button", -1)
            key = key_for_button(button)
            if button == 1 and self.mode != "EXPLORE":
                key = pygame.K_ESCAPE
            if key is not None:
                self._emit_key(key)
            return
        if event.type == pygame.JOYHATMOTION:
            self._dispatch_hat(getattr(event, "value", (0, 0)))
            return
        if event.type == pygame.JOYAXISMOTION:
            self._dispatch_axis(
                int(getattr(event, "axis", -1)), float(getattr(event, "value", 0.0))
            )
            return
        if event.type == pygame.MOUSEBUTTONDOWN:
            self._handle_mouse(event)
            return
        if event.type != pygame.KEYDOWN:
            return

        key = event.key

        mods = getattr(event, "mod", 0)
        if key == pygame.K_F11:
            self._cycle_display_mode()
            return

        if key in (pygame.K_RETURN, pygame.K_KP_ENTER) and (mods & pygame.KMOD_ALT):
            if self.settings.display_mode == "FULLSCREEN":
                self.settings.display_mode = "2X"
            else:
                self.settings.display_mode = "FULLSCREEN"
            self._apply_display_mode()
            self._persist_settings()
            return
        if (
            self.mode in ("EXPLORE", "RITUAL")
            and key == pygame.K_F4
            and (mods & pygame.KMOD_LCTRL)
            and (mods & pygame.KMOD_SHIFT)
        ):
            self.show_cheat_help = not self.show_cheat_help
            self.sound.play_sfx("glyph_activate")
            return

        if (
            self.show_cheat_help
            and self.mode in ("EXPLORE", "RITUAL")
            and key in (pygame.K_ESCAPE, pygame.K_RETURN, pygame.K_SPACE)
        ):
            self.show_cheat_help = False
            self.sound.play_sfx("glyph_activate")
            return

        if self._handle_cheat_code(event):
            return

        if self.mode == "OPTIONS":
            self._handle_options_key(event)
            return

        if self.mode == "SCOREBOARD":
            self._handle_scoreboard_key(event)
            return

        if self.mode == "GRIMOIRE":
            self._handle_grimoire_key(event)
            return

        if key == pygame.K_t:
            self.sound.cycle_style()
            self._sync_audio_track()
            return
        if key == pygame.K_s and self.mode not in ("SORCERY", "TRAVEL"):
            self.sound.toggle_mute()
            return

        if self.mode == "ABOUT":
            self._handle_about_key(event)
            return

        if self.mode == "TITLE":
            self._handle_title_key(event)
            return

        if self.mode == "PAUSE":
            self._handle_pause_key(event)
            return

        if self.mode == "MINIMAP":
            if key in (pygame.K_m, pygame.K_ESCAPE):
                self.mode = "EXPLORE"
                self._sync_audio_track()
            return

        if self.mode in ("GAME_OVER", "VICTORY"):
            if key == pygame.K_RETURN:
                self._enter_title()
            elif key == pygame.K_ESCAPE:
                self.request_exit()
            elif key == pygame.K_BACKSPACE:
                self.player_name = self.player_name[:-1]
                final_name = sanitize_player_name(self.player_name) or default_player_name()
                if self.last_score_entry is not None:
                    self.last_score_entry.player_name = final_name
                update_high_score_name(self.scores_path, self.last_score_index, final_name)
            else:
                ch = getattr(event, "unicode", "")
                if (
                    ch
                    and (ch.isalnum() or ch in ("_", "-"))
                    and len(self.player_name) < MAX_PLAYER_NAME_LEN
                ):
                    self.player_name += ch.upper()
                    final_name = sanitize_player_name(self.player_name) or default_player_name()
                    if self.last_score_entry is not None:
                        self.last_score_entry.player_name = final_name
                    update_high_score_name(
                        self.scores_path, self.last_score_index, final_name
                    )
            return

        if key in (pygame.K_ESCAPE, pygame.K_p, pygame.K_PAUSE) and self.mode in (
            "EXPLORE",
            "RITUAL",
        ):
            self._open_pause()
            return

        if self.mode == "RITUAL" and self.ritual is not None:
            if key in (pygame.K_LEFT, pygame.K_a):
                self.ritual.move_cursor(-1)
            elif key in (pygame.K_RIGHT, pygame.K_d):
                self.ritual.move_cursor(1)
            elif key in (pygame.K_e, pygame.K_SPACE, pygame.K_RETURN):
                res = self.ritual.press_action()
                if res == "SELECTED":
                    self.sound.play_sfx("ritual_lock")
                elif res in ("SWAPPED", "DESELECTED"):
                    self.sound.play_sfx("ritual_swap")
                elif res == "WON":
                    self._resolve_ritual_win()
                elif res == "LOST":
                    self._resolve_ritual_loss()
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
                    self.ritual_mode,
                    self.difficulty,
                    is_practice=self.is_practice,
                )
                self.sound.play_sfx("pickup_item")
                self._set_banner("QUEST SAVED TO GRIMOIRE")
            elif key == pygame.K_F9:
                self._load_saved_run()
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
                    self.sound.play_sfx("glyph_activate")
                    self._set_banner(f"EQUIPPED {chosen['name'].upper()}")
            return

        if self.mode == "SEEING":
            if key in (pygame.K_ESCAPE, pygame.K_e, pygame.K_RETURN):
                self.mode = "EXPLORE"
            return

        if self.mode == "TRAVEL":
            allowed = self._allowed_travel_levels()
            if key == pygame.K_ESCAPE:
                self.mode = "EXPLORE"
            elif key in (pygame.K_UP, pygame.K_w):
                if self.travel_sel_idx not in allowed and allowed:
                    self.travel_sel_idx = allowed[0]
                pos = allowed.index(self.travel_sel_idx)
                self.travel_sel_idx = allowed[(pos - 1) % len(allowed)]
            elif key in (pygame.K_DOWN, pygame.K_s):
                if self.travel_sel_idx not in allowed and allowed:
                    self.travel_sel_idx = allowed[0]
                pos = allowed.index(self.travel_sel_idx)
                self.travel_sel_idx = allowed[(pos + 1) % len(allowed)]
            elif key in (pygame.K_e, pygame.K_RETURN):
                if self.travel_sel_idx not in allowed:
                    self.sound.play_sfx("player_hurt")
                    self._set_banner("STAIRS ONLY REACH ADJACENT LEVELS")
                    return
                prev_idx = self.current_level_idx
                self.current_level_idx = self.travel_sel_idx
                dest_level = self.current_level
                dest_coord = dest_level.spawn_coord
                if self.travel_sel_idx < prev_idx:
                    descent_rooms = [
                        c
                        for c, r in dest_level.rooms.items()
                        if c != dest_level.spawn_coord
                        and any(g.glyph_type == "TRAVEL" for g in r.glyphs)
                    ]
                    if descent_rooms:
                        dest_coord = descent_rooms[0]
                dest_room = dest_level.rooms[dest_coord]
                dest_room.explored = True
                self.player.room_coord = dest_coord
                stair = next(
                    (g for g in dest_room.glyphs if g.glyph_type == "TRAVEL"),
                    None,
                )
                if stair is not None:
                    self.player.x = stair.x
                    self.player.y = stair.y
                else:
                    self.player.x = PLAYFIELD_W * 0.5
                    self.player.y = PLAYFIELD_H * 0.5
                self.projectiles.clear()
                self.sound.play_sfx("glyph_activate")
                self._refresh_minimap()
                self.mode = "EXPLORE"
            return

        if self.is_practice and key == pygame.K_TAB:
            delta = -1 if getattr(event, "mod", 0) & pygame.KMOD_SHIFT else 1
            self.practice_spell_idx = cycle_practice_spell(
                self.loadout, self.spells_db, self.practice_spell_idx, delta
            )
            wheel = practice_spell_wheel(self.spells_db)
            name = self.spells_db[wheel[self.practice_spell_idx]]["name"]
            self.sound.play_sfx("glyph_activate")
            self._set_banner(f"EQUIPPED {name.upper()}")
            return

        if self.mode == "EXPLORE" and key == pygame.K_m:
            self._open_minimap()
            return

        if key in (pygame.K_e, pygame.K_RETURN):
            room = self.current_level.rooms[self.player.room_coord]
            glyph = find_nearby_glyph(room, self.player.x, self.player.y)
            if glyph is not None:
                res = activate_floor_glyph(glyph, room, self.player)
                if res.handled:
                    self.sound.play_sfx("glyph_activate")
                    self._spawn_burst(glyph.x, glyph.y, (248, 216, 64), count=14, speed=90.0)
                    self._spawn_popup(glyph.x, glyph.y - 16.0, "GLYPH", (248, 216, 64))
                    if res.reset_practice:
                        reset_practice_run(self.player, self.loadout)
                    if res.message:
                        self._set_banner(res.message.upper())
                    if res.open_overlay is not None:
                        self.travel_sel_idx = self.current_level_idx
                        self.mode = res.open_overlay
        elif key in (pygame.K_x, pygame.K_LSHIFT, pygame.K_RSHIFT):
            old_room = self.current_level.rooms[self.player.room_coord]
            old_px, old_py = self.player.x, self.player.y
            target_minions = [(m.x, m.y) for m in old_room.minions if m.alive]
            target_gens = [(g.x, g.y) for g in old_room.generators if g.alive]
            eff_spell = self.loadout.get_spell("effect")
            special = str(eff_spell.get("special", ""))
            msg = cast_active_effect_spell(self.current_level, self.player, self.loadout, self.rng)
            if msg == "INSUFFICIENT_ENERGY":
                self.sound.play_sfx("player_hurt")
            else:
                self._trigger_effect_spell_fx(
                    special, old_px, old_py, target_minions, target_gens
                )
            self._set_banner(msg.upper())

    def _load_saved_run(self) -> bool:
        try:
            (
                self.master_seed,
                self.current_level_idx,
                self.levels,
                self.player,
                self.loadout,
                self.ritual_mode,
                self.difficulty,
            ) = load_game_from_file(self.save_path, self.spells_db, self.level_configs)
        except SaveGameError:
            self._set_banner("SAVED QUEST COULD NOT BE RESTORED")
            return False
        self.is_practice = False
        self.is_daily = False
        self.daily_label = None
        self._run_date = date.today()
        self._reset_transient_state()
        self._seed_rngs(self.master_seed)
        self.run_time = 0.0
        self._run_recorded = False
        self.last_score_index = None
        self.last_score_entry = None
        self.facing = self._facing_name(self.player.facing_x, self.player.facing_y)
        self._sync_power_regen()
        self.mode = "EXPLORE"
        self.sound.play_sfx("glyph_activate")
        self._sync_audio_track()
        self._set_banner("SAVED QUEST RESTORED")
        return True

    @staticmethod
    def _clamp_dt(dt: float) -> float:
        """Clamp to [0.0, MAX_FRAME_DT]."""
        return max(0.0, min(float(dt), GameApp.MAX_FRAME_DT))

    def step(self, dt: float) -> None:
        dt = self._clamp_dt(dt)
        self.last_dt = dt
        self.ui_tick += 1
        self._sync_audio_track()
        if self.mode in self._RUN_TIME_MODES:
            self.run_time += dt
        if self.mode == "PAUSE":
            return
        if self.mode == "MINIMAP":
            return
        self.ticks += 1
        if self.status_timer > 0.0:
            self.status_timer = max(0.0, self.status_timer - dt)
        self._update_particles(dt)
        self._update_popups(dt)
        self._update_effect_fx(dt)

        if self.mode in ("TITLE", "GAME_OVER", "VICTORY", "OPTIONS", "SCOREBOARD", "GRIMOIRE", "ABOUT"):
            return

        if self.mode == "RITUAL" and self.ritual is not None:
            outcome = self.ritual.tick(dt)
            if outcome == "WON":
                self._resolve_ritual_win()
            elif outcome == "LOST":
                self._resolve_ritual_loss()
            return

        if self.mode != "EXPLORE":
            return

        if self.cheat_god_mode:
            self.player.invuln_timer = max(self.player.invuln_timer, 1.0)
            self.loadout.current_energy = self.loadout.max_energy
        self.aura = determine_aura(self.loadout)
        self.player.speed_multiplier = self.aura.speed_multiplier
        self.loadout.drain_multiplier = self.aura.drain_multiplier

        keys = pygame.key.get_pressed()
        mx = float(keys[pygame.K_RIGHT] or keys[pygame.K_d]) - float(
            keys[pygame.K_LEFT] or keys[pygame.K_a]
        )
        my = float(keys[pygame.K_DOWN] or keys[pygame.K_s]) - float(
            keys[pygame.K_UP] or keys[pygame.K_w]
        )
        fire = bool(keys[pygame.K_SPACE] or keys[pygame.K_z])

        joy_mx, joy_my, joy_fire = self._joystick_input()
        if joy_mx or joy_my:
            mx = max(-1.0, min(1.0, mx + joy_mx))
            my = max(-1.0, min(1.0, my + joy_my))
        fire = fire or joy_fire

        weapon_stats = self.loadout.get_spell("offensive")
        p_tier = int(weapon_stats["tier"])
        active_def_tier = int(self.loadout.get_spell("defensive").get("tier", 1))
        prev_proj = [(p.x, p.y) for p in self.projectiles]
        prev_px, prev_py = self.player.x, self.player.y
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
            practice=self.is_practice,
            score_multiplier=self.combo.multiplier,
            defensive_tier=active_def_tier,
        )

        if events.room_changed:
            self.sound.play_sfx("room_jump")
        if (
            self.player.room_coord != self._minimap_coord
            or self.minimap.level_index != self.current_level_idx
        ):
            self._refresh_minimap()

        moved_dist = math.hypot(self.player.x - prev_px, self.player.y - prev_py)
        self.player_moving = (mx * mx + my * my) > 0.0
        if self.player_moving:
            self.facing = self._facing_name(self.player.facing_x, self.player.facing_y)
        step_timer = getattr(self, "_step_timer", 0.0)
        if self.player_moving and moved_dist > 0.05 and not events.room_changed:
            step_timer -= dt
            if step_timer <= 0.0:
                self.sound.play_sfx("footstep")
                step_timer = 0.22
        else:
            step_timer = min(step_timer, 0.05)
        self._step_timer = step_timer

        nonlethal_hits = self._refresh_hit_flash(
            self.current_level.rooms[self.player.room_coord]
        )
        if nonlethal_hits > 0:
            self.sound.play_sfx("hit_enemy")

        if events.fired:
            self.sound.play_sfx("spell_cast")
            self.loadout.spend_energy(events.energy_spent)
            self.muzzle_flash_until = self.ticks + 6
            mx_dir = self.player.facing_x
            my_dir = self.player.facing_y
            self._spawn_burst(
                self.player.x + mx_dir * 14.0,
                self.player.y + my_dir * 14.0,
                self._tier_color(p_tier),
                count=6,
                speed=95.0,
                life=0.3,
            )
        if events.energy_gained > 0.0:
            self.sound.play_sfx("pickup_item")
            heal = events.energy_gained * tier_for(self.difficulty).crystal_heal_multiplier
            self.loadout.restore_energy(heal)
            self._spawn_burst(self.player.x, self.player.y, (72, 232, 232), count=12, speed=80.0)
            self._spawn_popup(
                self.player.x, self.player.y - 18.0,
                f"+{int(heal)} ENERGY", (72, 232, 232),
            )
        if events.runes_collected:
            self.sound.play_sfx("pickup_item")
            self._spawn_burst(self.player.x, self.player.y, (248, 216, 64), count=10, speed=70.0)
            learned_names: list[str] = []
            for sid in getattr(events, "spell_runes_collected", []):
                if sid in self.spells_db and sid not in self.loadout.unlocked:
                    self.loadout.unlocked.add(sid)
                    learned_names.append(self.spells_db[sid]["name"].upper())
            if learned_names:
                label = f"LEARNED {learned_names[0]} RUNE!"
                self._set_banner(label)
            else:
                label = f"+{len(events.runes_collected)} RUNE"
            self._spawn_popup(
                self.player.x, self.player.y - 18.0,
                label, (248, 216, 64),
            )
        if events.minions_killed > 0:
            self.sound.play_sfx("enemy_defeat")
            for _ in range(events.minions_killed):
                self.loadout.on_minion_killed()
            for hx, hy in prev_proj or [(self.player.x, self.player.y)]:
                self._spawn_burst(hx, hy, (255, 96, 96), count=10, speed=110.0, life=0.4)
            self._spawn_popup(
                prev_proj[0][0] if prev_proj else self.player.x,
                (prev_proj[0][1] if prev_proj else self.player.y) - 12.0,
                f"+{25 * events.minions_killed}", (255, 128, 128),
            )
        if events.nests_destroyed > 0:
            self.sound.play_sfx("enemy_defeat")
            for hx, hy in prev_proj or [(self.player.x, self.player.y)]:
                self._spawn_burst(hx, hy, (248, 150, 48), count=16, speed=130.0, life=0.55)
        if events.damage_taken > 0.0:
            self.sound.play_sfx("player_hurt")
            self.loadout.apply_damage(events.damage_taken)
            self._spawn_burst(self.player.x, self.player.y, (240, 64, 64), count=10, speed=85.0)

        room = self.current_level.rooms[self.player.room_coord]
        if events.wall_hits:
            crack_centres = [
                cell_center(col, row) for col, row in cracked_wall_cells(room)
            ]
            for hx, hy in events.wall_hits:
                if any(
                    (hx - cx) ** 2 + (hy - cy) ** 2 <= WALL_DUST_RADIUS**2
                    for cx, cy in crack_centres
                ):
                    self._spawn_burst(
                        hx, hy, WALL_DUST_COLOUR, count=6, speed=38.0, life=0.35
                    )
        def_tier = int(self.loadout.get_spell("defensive").get("tier", 0))
        effect_tier = int(self.loadout.get_spell("effect").get("tier", 0))
        sigil_events = tick_sigils(
            room.sigils,
            self.player,
            dt,
            damage_multiplier=mitigation_multiplier(def_tier, effect_tier),
            invuln=self.player.invuln_timer > 0.0,
        )
        if sigil_events.damage > 0.0:
            self.sound.play_sfx("player_hurt")
            self.loadout.apply_damage(sigil_events.damage)
            self.player.invuln_timer = max(self.player.invuln_timer, 0.65)
            self.combo.register_player_damage()
            self._spawn_burst(
                self.player.x, self.player.y, (192, 80, 224), count=12, speed=95.0
            )

        stepped = False
        for _ in range(events.minions_killed):
            stepped = self.combo.register_minion_defeat() or stepped
        if events.damage_taken > 0.0:
            self.combo.register_player_damage()
        if stepped:
            self.sound.play_combo_step(self.combo.chime_level())
        self.combo.tick(dt)

        self.loadout.tick_passive(dt)
        if self.loadout.game_over:
            self.sound.play_sfx("player_hurt")
            self._record_run_score("DEFEAT")
            self.mode = "GAME_OVER"
            return

        if events.triggered_warlock is not None:
            self.projectiles.clear()
            tier = tier_for(self.difficulty)
            target_word = (
                self.rng.choice(RITUAL_WORD_PRESETS)
                if tier.random_ritual_word
                else self.ritual_word
            )
            self.ritual = RitualSession.start(
                events.triggered_warlock,
                self.rng,
                adjacent_only=adjacent_only_for_mode(self.ritual_mode),
                target_word=target_word,
                duration_multiplier=tier.timer_multiplier,
            )
            self.mode = "RITUAL"

    def _record_run_score(self, outcome: str) -> HighScoreEntry | None:
        if self._run_recorded:
            return self.last_score_entry
        tier = tier_for(self.difficulty)
        entry = HighScoreEntry(
            score=round(self.player.score * tier.score_multiplier),
            difficulty=self.difficulty,
            outcome="VICTORY" if outcome == "VICTORY" else "DEFEAT",
            rooms=sum(
                1
                for level in self.levels.values()
                for room in level.rooms.values()
                if room.explored
            ),
            depth=self.current_level_idx + 1,
            clear_time=round(self.run_time, 2),
            date=self._run_date.isoformat(),
            is_daily=self.is_daily,
            is_cheat=self.is_cheat,
            player_name=sanitize_player_name(self.player_name) or default_player_name(),
        )
        _scores, index = record_high_score(
            self.scores_path, entry, is_practice=self.is_practice
        )
        self._run_recorded = True
        self.last_score_index = index
        self.last_score_entry = entry
        return entry

    def _resolve_ritual_win(self) -> None:
        if self.ritual is None:
            return
        self.sound.play_sfx("ritual_win")
        room = self.current_level.rooms[self.player.room_coord]
        scatter_warlock_runes(
            room,
            self.ritual.warlock.x,
            self.ritual.warlock.y,
            self.rng,
            warlock_tier=self.ritual.warlock.tier,
            spells_db=self.spells_db,
        )
        self.player.score += self.combo.scaled_points(500 * self.ritual.warlock.tier)
        if self.combo.register_banish():
            self.sound.play_combo_step(self.combo.chime_level())
        self.ritual = None
        self.projectiles.clear()

        if self.total_remaining_warlocks == 0:
            self.player.score += 10000
            self._record_run_score("VICTORY")
            self.mode = "VICTORY"
        else:
            self.mode = "EXPLORE"

    def _resolve_ritual_loss(self) -> None:
        if self.ritual is None:
            return
        self.sound.play_sfx("ritual_lose")
        self.loadout.trigger_power_burnout()
        self.player.x = PLAYFIELD_W * 0.5
        self.player.y = PLAYFIELD_H - 48.0
        self.ritual = None
        self.projectiles.clear()
        if self.loadout.game_over:
            self._record_run_score("DEFEAT")
            self.mode = "GAME_OVER"
        else:
            self.mode = "EXPLORE"

    def _is_wall_cell(self, room, col: int, row: int) -> bool:
        if not (0 <= col < GRID_W and 0 <= row < GRID_H):
            return True
        cx, cy = cell_center(col, row)
        return any(rx <= cx < rx + rw and ry <= cy < ry + rh for rx, ry, rw, rh in room.wall_rects)

    @staticmethod
    def _door_rect(direction: str) -> pygame.Rect:
        cells = DOOR_OPEN_CELLS[direction]
        xs = [c * TILE for c, _ in cells]
        ys = [GRID_ORIGIN_Y + r * TILE for _, r in cells]
        min_x, min_y = min(xs), min(ys)
        max_x, max_y = max(xs) + TILE, max(ys) + TILE
        return pygame.Rect(int(min_x), int(min_y), int(max_x - min_x), int(max_y - min_y))

    def _decorated_wall_cells(self, room) -> set[tuple[int, int]]:
        wall_kinds = {
            "sconce",
            "banner",
            "shield",
            "crest",
            "crossed_swords",
            "window_glass",
            "window_slit",
        }
        cells: set[tuple[int, int]] = set()
        for kind, x, y in room.decorations:
            if kind in wall_kinds:
                cells.add((int(x // TILE), int((y - GRID_ORIGIN_Y) // TILE)))
        return cells

    def _wall_shadow_strips(self, room) -> list[pygame.Rect]:
        """Four-pixel drop-shadow strips under wall cells that have floor below."""
        strips: list[pygame.Rect] = []
        for row in range(GRID_H - 1):
            for col in range(GRID_W):
                if not self._is_wall_cell(room, col, row):
                    continue
                if self._is_wall_cell(room, col, row + 1):
                    continue
                sx = int(col * TILE)
                sy = int(GRID_ORIGIN_Y + (row + 1) * TILE)
                if sx + int(TILE) > int(PLAYFIELD_W) or sy + 4 > int(PLAYFIELD_H):
                    continue
                strips.append(pygame.Rect(sx, sy, int(TILE), 4))
        return strips

    def _torch_positions(self, room) -> list[tuple[float, float, int]]:
        door_cells: set[tuple[int, int]] = set()
        for cells in DOOR_OPEN_CELLS.values():
            door_cells.update(cells)
        decorated = self._decorated_wall_cells(room)
        positions: list[tuple[float, float, int]] = []
        idx = 0
        for row in range(GRID_H):
            for col in range(GRID_W):
                if not self._is_wall_cell(room, col, row) or (col, row) in door_cells:
                    continue
                if (col, row) in decorated:
                    continue
                neighbor = None
                for dc, dr in ((0, -1), (0, 1), (-1, 0), (1, 0)):
                    if not self._is_wall_cell(room, col + dc, row + dr):
                        neighbor = (dc, dr)
                        break
                if neighbor is None:
                    continue
                if idx % 4 == 0:
                    cx, cy = cell_center(col, row)
                    dc, dr = neighbor
                    tx = cx + dc * TILE * 0.42
                    ty = cy + dr * TILE * 0.42
                    positions.append((tx, ty, (col * 3 + row * 5) % 3))
                idx += 1
        return positions

    def _fire_positions(self, room) -> list[tuple[float, float]]:
        """Every flame anchor in the room: sconces, brazier bowls and torches."""
        fires: list[tuple[float, float]] = []
        for kind, x, y in sorted(room.decorations):
            if kind == "sconce":
                fires.append((float(x), float(y) - 3))
            elif kind == "brazier":
                fires.append((float(x), float(y + TILE / 2 - 3) - 18))
        for tx, ty, _phase in self._torch_positions(room):
            fires.append((float(tx), float(ty)))
        return fires

    def _shadow_offset(self, x: float, y: float, room) -> tuple[int, int]:
        """Contact-shadow offset pointing away from the nearest flame.

        The length flickers between 3 and 6 px from ``self.ticks`` (no RNG);
        a room without fire returns ``(0, 0)`` so the shadow stays centred.
        """
        fires = self._fire_positions(room)
        if not fires:
            return (0, 0)
        fx, fy = min(fires, key=lambda f: (f[0] - x) ** 2 + (f[1] - y) ** 2)
        dx, dy = x - fx, y - fy
        dist = math.hypot(dx, dy)
        if dist < 1e-6:
            return (0, 0)
        ux, uy = dx / dist, dy / dist
        preferred = 3 + (int(self.ticks) % 4)
        for length in (preferred, 4, 5, 3, 6):
            ox = round(ux * length)
            oy = round(uy * length)
            if 3 <= math.hypot(ox, oy) <= 6:
                return (ox, oy)
        return (0, 0)

    def _draw_door_arch(self, rect: pygame.Rect, is_open: bool) -> None:
        stone = (150, 120, 92)
        stone_hi = (192, 162, 126)
        stone_lo = (96, 76, 58)
        if is_open:
            # Recessed cold-stone opening with a warm torchlight spill.
            pygame.draw.rect(self.screen, (18, 14, 12), rect)
            pygame.draw.rect(self.screen, (36, 28, 22), rect.inflate(-8, -8))
            spill = self.sprites.build_glow_halo(max(9, min(rect.width, rect.height) // 2 + 6))
            self.screen.blit(spill, spill.get_rect(center=rect.center))
            if rect.width >= rect.height:
                # N/S (horizontal) door: side jambs + arced lintel across the top.
                pygame.draw.rect(self.screen, stone, pygame.Rect(rect.x, rect.y, 6, rect.height))
                pygame.draw.rect(
                    self.screen, stone, pygame.Rect(rect.right - 6, rect.y, 6, rect.height)
                )
                pygame.draw.line(
                    self.screen, stone_hi, (rect.x + 1, rect.y), (rect.x + 1, rect.bottom - 1)
                )
                pygame.draw.line(
                    self.screen, stone_lo, (rect.x + 5, rect.y), (rect.x + 5, rect.bottom - 1)
                )
                arc = pygame.Rect(rect.x + 5, rect.y + 2, rect.width - 10, rect.height + 8)
                pygame.draw.arc(self.screen, stone, arc, 0.0, math.pi, 3)
                pygame.draw.line(
                    self.screen, stone_hi, (arc.centerx, arc.y), (arc.centerx, arc.y + 3)
                )
            else:
                # E/W (vertical) door: top/bottom jambs + arced reveal on the side.
                pygame.draw.rect(self.screen, stone, pygame.Rect(rect.x, rect.y, rect.width, 6))
                pygame.draw.rect(
                    self.screen, stone, pygame.Rect(rect.x, rect.bottom - 6, rect.width, 6)
                )
                pygame.draw.line(
                    self.screen, stone_hi, (rect.x, rect.y + 1), (rect.right - 1, rect.y + 1)
                )
                pygame.draw.line(
                    self.screen, stone_lo, (rect.x, rect.y + 5), (rect.right - 1, rect.y + 5)
                )
                arc = pygame.Rect(rect.x - 4, rect.y + 4, rect.width + 8, rect.height - 8)
                pygame.draw.arc(self.screen, stone, arc, -math.pi / 2, math.pi / 2, 3)
            # Raised iron portcullis teeth hanging from the lintel.
            bar = (126, 130, 140)
            horizontal = rect.width >= rect.height
            span = rect.width if horizontal else rect.height
            bars = max(3, span // 10)
            for i in range(bars):
                off = int((i + 1) * span / (bars + 1))
                if horizontal:
                    bx = rect.x + off
                    top = rect.y + 2
                    bottom = rect.y + rect.height // 3 + 5
                    pygame.draw.line(self.screen, bar, (bx, top), (bx, bottom), 2)
                    pygame.draw.polygon(
                        self.screen, bar, [(bx - 2, bottom), (bx + 2, bottom), (bx, bottom + 4)]
                    )
                else:
                    by = rect.y + off
                    left = rect.x + 2
                    right = rect.x + rect.width // 3 + 5
                    pygame.draw.line(self.screen, bar, (left, by), (right, by), 2)
                    pygame.draw.polygon(
                        self.screen, bar, [(right, by - 2), (right, by + 2), (right + 4, by)]
                    )
            # Strong golden threshold spill across the opening.
            pygame.draw.rect(
                self.screen,
                (232, 176, 80),
                pygame.Rect(rect.x + 3, rect.bottom - 7, rect.width - 6, 5),
            )
            pygame.draw.line(
                self.screen,
                (255, 224, 150),
                (rect.x + 4, rect.bottom - 6),
                (rect.right - 5, rect.bottom - 6),
            )
        else:
            # Hidden secret door: carved frame with an iron portcullis and teeth.
            pygame.draw.rect(self.screen, stone_lo, rect)
            pygame.draw.rect(self.screen, stone, rect, 4)
            pygame.draw.rect(self.screen, (22, 20, 24), rect.inflate(-10, -10))
            bar = (128, 132, 140)
            horizontal = rect.width >= rect.height
            span = rect.width if horizontal else rect.height
            bars = max(3, span // 12)
            for i in range(bars):
                off = int((i + 1) * span / (bars + 1))
                if horizontal:
                    bx = rect.x + off
                    top, bottom = rect.y + 6, rect.bottom - 6
                else:
                    bx = rect.y + off
                    top, bottom = rect.x + 6, rect.right - 6
                if horizontal:
                    pygame.draw.line(self.screen, bar, (bx, top), (bx, bottom), 2)
                    pygame.draw.polygon(
                        self.screen, bar, [(bx - 2, bottom), (bx + 2, bottom), (bx, bottom - 4)]
                    )
                else:
                    pygame.draw.line(self.screen, bar, (top, bx), (bottom, bx), 2)
                    pygame.draw.polygon(
                        self.screen, bar, [(bottom, bx - 2), (bottom, bx + 2), (bottom - 4, bx)]
                    )
            if horizontal:
                pygame.draw.line(
                    self.screen, bar, (rect.x + 6, rect.centery), (rect.right - 6, rect.centery), 2
                )
            else:
                pygame.draw.line(
                    self.screen, bar, (rect.centerx, rect.y + 6), (rect.centerx, rect.bottom - 6), 2
                )

    def _draw_secret_door_shimmer(self, rect: pygame.Rect) -> None:
        distance = math.hypot(
            self.player.x - rect.centerx, self.player.y - rect.centery
        )
        alpha = secret_door_shimmer_alpha(distance, self.ticks)
        if alpha <= 0:
            return
        overlay = pygame.Surface(rect.size, pygame.SRCALPHA)
        overlay.fill((176, 214, 255, alpha))
        self.screen.blit(overlay, rect.topleft)

    def _draw_cracked_walls(self, room) -> None:
        """Subtle deterministic crack lines on stonework hiding secret doors."""
        for col, row in sorted(cracked_wall_cells(room)):
            ox = int(col * TILE)
            oy = int(GRID_ORIGIN_Y + row * TILE)
            rng = random.Random((col * 92821) ^ (row * 68917) ^ 0xC0FFEE)
            for _ in range(3):
                x = rng.randint(4, 27)
                y = rng.randint(4, 27)
                points = [(ox + x, oy + y)]
                for _ in range(3):
                    x = max(2, min(29, x + rng.randint(-7, 7)))
                    y = max(2, min(29, y + rng.randint(-7, 7)))
                    points.append((ox + x, oy + y))
                pygame.draw.lines(self.screen, (26, 20, 15), False, points, 1)
                pygame.draw.lines(
                    self.screen,
                    (86, 74, 60),
                    False,
                    [(px + 1, py + 1) for px, py in points],
                    1,
                )

    def _blit_sigil_ring(
        self,
        cx: int,
        cy: int,
        radius: int,
        colour: tuple[int, int, int],
        alpha: float,
        width: int = 1,
    ) -> None:
        if radius <= 0 or alpha <= 0:
            return
        size = radius * 2 + 4
        surf = pygame.Surface((size, size), pygame.SRCALPHA)
        pygame.draw.circle(
            surf, (*colour, min(255, int(alpha))), (size // 2, size // 2), radius, width
        )
        self.screen.blit(surf, surf.get_rect(center=(cx, cy)))

    def _draw_sigils(self, room) -> None:
        """Dormant rune, warning ring and bright active pulse for cursed sigils."""
        for sigil in room.sigils:
            cx, cy = int(sigil.x), int(sigil.y)
            if sigil.phase == DORMANT:
                fade = 0.5 + 0.5 * math.sin(self.ticks * 0.06)
                self._blit_sigil_ring(
                    cx,
                    cy,
                    max(1, int(SIGIL_RADIUS * 0.42)),
                    (96, 72, 132),
                    36 + 22 * fade,
                    1,
                )
            elif sigil.phase == WARNING:
                progress = 1.0 - max(
                    0.0, min(1.0, sigil.timer / SIGIL_WARNING_SECONDS)
                )
                radius = int(SIGIL_RADIUS * (0.35 + 0.65 * progress))
                alpha = 70 + 150 * progress
                self._blit_sigil_ring(cx, cy, radius, (232, 112, 248), alpha, 2)
                self._blit_sigil_ring(
                    cx, cy, max(1, radius - 3), (255, 180, 255), alpha * 0.5, 1
                )
            else:
                pulse = 0.5 + 0.5 * math.sin(self.ticks * 0.45)
                radius = max(1, int(SIGIL_RADIUS * (0.85 + 0.15 * pulse)))
                alpha = 140 + 90 * pulse
                self._blit_sigil_ring(cx, cy, radius, (255, 236, 255), alpha, 2)
                fill = pygame.Surface((radius * 2, radius * 2), pygame.SRCALPHA)
                pygame.draw.circle(
                    fill,
                    (220, 120, 255, min(255, int(alpha) // 3)),
                    (radius, radius),
                    radius,
                )
                self.screen.blit(fill, fill.get_rect(center=(cx, cy)))

    def _render_dungeon(self, room) -> None:
        level = self.current_level_idx
        self.screen.fill((42, 34, 28))
        for row in range(GRID_H):
            for col in range(GRID_W):
                px = int(col * TILE)
                py = int(GRID_ORIGIN_Y + row * TILE)
                if self._is_wall_cell(room, col, row):
                    variant = (col * 7 + row * 13) % 3
                    tile = self.sprites.build_stone_wall_tile(level, variant)
                else:
                    variant = (col * 7 + row * 13) % 4
                    tile = self.sprites.build_flagstone_tile(level, variant)
                self.screen.blit(tile, (px, py))

        # Drop-shadow strips under horizontal wall edges read as raised masonry.
        for strip in self._wall_shadow_strips(room):
            shadow = self.sprites.build_wall_shadow_strip(strip.width, strip.height)
            self.screen.blit(shadow, (strip.x, strip.y))

        # Faint cracks betray the stonework concealing a secret door.
        self._draw_cracked_walls(room)

        # Multi-tile rugs are floor overlays blitted at their top-left anchor.
        rug_kinds = {"carpet_rug_2x2", "carpet_runner_h", "carpet_runner_v"}
        for kind, x, y in room.decorations:
            if kind not in rug_kinds:
                continue
            rug = self.sprites.build_carpet_rug(kind)
            self.screen.blit(rug, (int(x), int(y)))

        # Every floor glyph sits on its own deterministic rug.
        for glyph in room.glyphs:
            gcol = int(glyph.x // TILE)
            grow = int((glyph.y - GRID_ORIGIN_Y) // TILE)
            colour = "crimson" if (gcol + grow) % 2 == 0 else "blue"
            carpet = self.sprites.build_carpet_tile(colour, (gcol * 3 + grow) % 3)
            half = int(TILE) // 2
            self.screen.blit(carpet, (int(glyph.x) - half, int(glyph.y) - half))

        # Crenellated caps on interior pillar cells (wall islands ringed by floor).
        for row in range(1, GRID_H - 1):
            for col in range(1, GRID_W - 1):
                if not self._is_wall_cell(room, col, row):
                    continue
                floor_nb = sum(
                    not self._is_wall_cell(room, col + dc, row + dr)
                    for dc, dr in ((0, -1), (0, 1), (-1, 0), (1, 0))
                )
                if floor_nb >= 3:
                    cap = self.sprites.build_pillar_cap((col + row) % 2)
                    self.screen.blit(cap, (int(col * TILE), int(GRID_ORIGIN_Y + row * TILE)))

        revealed = self.player.secret_doors_revealed
        for direction in ("N", "S", "E", "W"):
            if direction in room.doors or (direction in room.secret_doors and revealed):
                self._draw_door_arch(self._door_rect(direction), True)
            elif direction in room.secret_doors and not revealed:
                self._draw_door_arch(self._door_rect(direction), False)
                self._draw_secret_door_shimmer(self._door_rect(direction))

        wall_kinds = {
            "sconce",
            "banner",
            "shield",
            "crest",
            "crossed_swords",
            "window_glass",
            "window_slit",
        }
        floor_kinds = {
            "brazier",
            "barrel",
            "bookshelf",
            "pedestal",
            "cauldron",
            "weapon_rack",
            "chest",
            "gargoyle",
        }
        heraldry = ("crimson", "blue", "gold", "emerald")
        fire_positions: list[tuple[int, int]] = []

        # Wall-mounted fixtures (drawn on top of masonry, below floor props).
        for kind, x, y in sorted(room.decorations):
            if kind not in wall_kinds:
                continue
            ix, iy = int(x), int(y)
            phase = (ix + iy) % 3
            frame = (self.ticks // 5 + phase) % 3
            if kind == "sconce":
                halo = self.sprites.build_glow_halo(10)
                self.screen.blit(halo, halo.get_rect(center=(ix, iy - 3)))
                prop = self.sprites.build_sconce(frame)
                fire_positions.append((ix, iy - 4))
            elif kind == "banner":
                prop = self.sprites.build_banner(heraldry[(ix + iy) % 3])
            elif kind == "shield":
                prop = self.sprites.build_shield(heraldry[(ix + iy) % 4])
            elif kind == "crest":
                prop = self.sprites.build_crest(heraldry[(ix + iy) % 4])
            elif kind == "crossed_swords":
                prop = self.sprites.build_crossed_weapons()
            elif kind == "window_glass":
                prop = self.sprites.build_window("glass", (self.ticks // 6 + phase) % 4)
            else:
                prop = self.sprites.build_window("slit", (self.ticks // 6 + phase) % 4)
            self.screen.blit(prop, prop.get_rect(center=(ix, iy)))

        # Floor props: bottom-anchored in the cell's lower third with a contact shadow.
        for kind, x, y in sorted(room.decorations):
            if kind not in floor_kinds:
                continue
            ix, iy = int(x), int(y)
            phase = (ix + iy) % 3
            frame = (self.ticks // 5 + phase) % 3
            if kind == "brazier":
                prop = self.sprites.build_brazier(frame)
            elif kind == "barrel":
                prop = self.sprites.build_barrel()
            elif kind == "bookshelf":
                prop = self.sprites.build_bookshelf()
            elif kind == "pedestal":
                prop = self.sprites.build_pedestal()
            elif kind == "cauldron":
                prop = self.sprites.build_cauldron((self.ticks // 5 + phase) % 4)
            elif kind == "weapon_rack":
                prop = self.sprites.build_weapon_rack()
            elif kind == "chest":
                prop = self.sprites.build_chest()
            else:
                prop = self.sprites.build_gargoyle()
            pw, ph = prop.get_size()
            base_y = int(iy + TILE / 2 - 3)
            self._blit_ground_shadow(
                ix, base_y, pw, ph, self._shadow_offset(ix, base_y, room)
            )
            if kind == "brazier":
                halo = self.sprites.build_glow_halo(18)
                self.screen.blit(halo, halo.get_rect(center=(ix, base_y - ph + 6)))
                fire_positions.append((ix, base_y - ph + 5))
            self.screen.blit(prop, prop.get_rect(midbottom=(ix, base_y)))

        for tx, ty, phase in self._torch_positions(room):
            frame = (self.ticks // 5 + phase) % 3
            flame = self.sprites.build_torch_flame(frame)
            self.screen.blit(flame, flame.get_rect(center=(int(tx), int(ty))))

        # Rising ember / dust motes, derived from ticks so no render-time RNG.
        for fx, fy in fire_positions:
            for i in range(2):
                rise = (self.ticks * 0.5 + i * 9 + (fx * 7 + fy * 3) % 11) % 20
                mx = int(fx + math.sin((self.ticks + i * 40) * 0.08) * 3)
                my = int(fy + 2 - rise * 0.6)
                fade = max(0.0, 1.0 - rise / 20.0)
                colour = (
                    int(255 * fade),
                    int(170 * fade),
                    int(70 * fade),
                )
                if fade > 0.05:
                    pygame.draw.circle(self.screen, colour, (mx, my), 1)

        # Cool indigo ambient wash darkens the masonry; entities are drawn on
        # top and later relit by the additive light pools.
        ambient = self.sprites.build_ambient_overlay(int(PLAYFIELD_W), int(PLAYFIELD_H))
        self.screen.blit(ambient, (0, 0))

    def _shadow_geometry(
        self, cx: float, foot_y: float, w: int, offset: tuple[int, int]
    ) -> tuple[pygame.Rect, tuple[int, int] | None, float]:
        """Contact rect straddling the feet plus an optional cast shadow placement.

        The contact rect is centred on ``(cx, foot_y)`` so it overlaps the drawn
        ``midbottom`` line with no gap. When ``offset`` is non-zero the cast
        shadow's centre is displaced along it and the returned angle (degrees)
        aligns the elongated surface with that away-from-torch vector.
        """
        contact_w = max(6, int(w * 0.9))
        contact_h = max(3, contact_w // 2)
        contact_rect = pygame.Rect(0, 0, contact_w, contact_h)
        contact_rect.center = (int(cx), int(foot_y))
        if offset == (0, 0):
            return contact_rect, None, 0.0
        ox, oy = offset
        cast_center = (int(cx) + ox, int(foot_y) + oy)
        angle = math.degrees(math.atan2(-oy, ox))
        return contact_rect, cast_center, angle

    def _blit_ground_shadow(
        self,
        cx: float,
        cy: float,
        w: int,
        h: int,
        offset: tuple[int, int] = (0, 0),
    ) -> None:
        contact_rect, cast_center, angle = self._shadow_geometry(cx, cy, w, offset)
        if cast_center is not None:
            cast = self.sprites.build_cast_shadow(
                max(6, int(w * 0.9)), max(4, int(h * 0.30))
            )
            cast = pygame.transform.rotate(cast, angle)
            self.screen.blit(cast, cast.get_rect(center=cast_center))
        contact = self.sprites.build_contact_shadow(contact_rect.width)
        self.screen.blit(contact, contact.get_rect(center=contact_rect.center))

    def _entity_foot_y(self, feet_y: float) -> int:
        """Anchor a ``midbottom`` entity just below its logical feet position."""
        return int(feet_y + ENTITY_FOOT_OFFSET)

    def _collect_light_sources(
        self, room
    ) -> list[tuple[int, int, int, tuple[int, int, int]]]:
        """Deterministic warm light sources for the additive lighting pass."""
        sources: list[tuple[int, int, int, tuple[int, int, int]]] = []
        player_r = LIGHT_POOL_RADII["player"]
        sources.append(
            (
                int(self.player.x),
                int(self.player.y) - MERVYN_LIGHT_RAISE_PX,
                player_r,
                LIGHT_WARM_PLAYER,
            )
        )
        enemy_r = LIGHT_POOL_RADII["enemy"]
        if room.warlock is not None and not room.warlock.defeated:
            sources.append(
                (int(room.warlock.x), int(room.warlock.y), enemy_r, LIGHT_WARM_ENEMY)
            )
        for minion in room.minions:
            if minion.alive:
                sources.append((int(minion.x), int(minion.y), enemy_r, LIGHT_WARM_ENEMY))
        for kind, x, y in sorted(room.decorations):
            if kind == "sconce":
                sources.append(
                    (int(x), int(y), LIGHT_POOL_RADII["sconce"], LIGHT_WARM)
                )
            elif kind == "brazier":
                flame_y = int(y + TILE / 2 - 3) - 18
                sources.append(
                    (int(x), flame_y, LIGHT_POOL_RADII["brazier"], LIGHT_WARM)
                )
        for tx, ty, _phase in self._torch_positions(room):
            sources.append((int(tx), int(ty), LIGHT_POOL_RADII["sconce"], LIGHT_WARM))
        for glyph in room.glyphs:
            if not glyph.used and glyph.glyph_type != "TRAVEL":
                sources.append(
                    (int(glyph.x), int(glyph.y), LIGHT_POOL_RADII["glyph"], LIGHT_WARM)
                )
        for proj in self.projectiles:
            sources.append(
                (int(proj.x), int(proj.y), LIGHT_POOL_RADII["projectile"], LIGHT_WARM)
            )
        return sources

    def _apply_lighting(
        self,
        surface: pygame.Surface,
        sources: list[tuple[int, int, int, tuple[int, int, int]]],
    ) -> None:
        """Additively blit a warm light pool for each source (no-op when empty)."""
        for cx, cy, radius, color in sources:
            pool = self.sprites.build_light_pool(radius, color)
            surface.blit(
                pool,
                pool.get_rect(center=(cx, cy)),
                special_flags=pygame.BLEND_RGBA_ADD,
            )


    def _trigger_screen_flash(self, color: tuple[int, int, int], duration: float = 0.25) -> None:
        self._screen_flash_color = color
        self._screen_flash_duration = max(0.05, duration)
        self._screen_flash_timer = self._screen_flash_duration

    def _trigger_effect_spell_fx(
        self,
        special: str,
        old_px: float,
        old_py: float,
        target_minions: list[tuple[float, float]],
        target_gens: list[tuple[float, float]],
    ) -> None:
        px, py = self.player.x, self.player.y
        if special == "random_room_teleport":
            self.sound.play_sfx("room_jump")
            self._spawn_burst(old_px, old_py, (180, 120, 255), count=16, speed=110.0, life=0.45)
            self._spawn_burst(px, py, (96, 232, 255), count=18, speed=120.0, life=0.50)
            self._effect_rings.append((px, py, 8.0, 44.0, (140, 210, 255), 0.35))
            return

        self.sound.play_sfx("spell_cast")
        if special == "reveal_secret_doors":
            self._spawn_burst(px, py, (248, 216, 64), count=16, speed=95.0, life=0.45)
            self._effect_rings.append((px, py, 10.0, 56.0, (248, 216, 64), 0.40))
        elif special == "show_warlocks_on_map":
            self._spawn_burst(px, py, (72, 224, 248), count=16, speed=95.0, life=0.45)
            self._effect_rings.append((px, py, 10.0, 56.0, (72, 224, 248), 0.40))
        elif special == "summon_familiar":
            self._spawn_burst(px, py, (255, 112, 48), count=20, speed=115.0, life=0.55)
            self._effect_rings.append((px, py, 8.0, 46.0, (255, 164, 64), 0.40))
            self._spawn_popup(px, py - 20.0, "DEMON", (255, 132, 64))
        elif special == "flee_minions":
            self._trigger_screen_flash((168, 88, 248), 0.22)
            self._effect_rings.append((px, py, 12.0, 130.0, (192, 112, 255), 0.55))
            self._spawn_burst(px, py, (192, 112, 255), count=20, speed=120.0, life=0.50)
            for mx, my in target_minions:
                self._spawn_burst(mx, my, (192, 112, 255), count=8, speed=75.0, life=0.40)
        elif special == "room_aoe_damage_120":
            self.sound.play_sfx("enemy_defeat")
            self._trigger_screen_flash((120, 232, 255), 0.24)
            self._effect_rings.append((px, py, 10.0, 95.0, (120, 236, 255), 0.40))
            if target_minions:
                for mx, my in target_minions:
                    self._effect_bolts.append((px, py - 4.0, mx, my, (140, 242, 255), 0.35))
                    self._spawn_burst(mx, my, (160, 248, 255), count=14, speed=125.0, life=0.45)
            else:
                for i in range(6):
                    ang = i * (math.tau / 6.0)
                    tx = px + math.cos(ang) * 75.0
                    ty = py + math.sin(ang) * 75.0
                    self._effect_bolts.append((px, py - 4.0, tx, ty, (140, 242, 255), 0.32))
        elif special == "room_aoe_damage_250_nests":
            self.sound.play_sfx("enemy_defeat")
            self._trigger_screen_flash((255, 140, 40), 0.30)
            self._effect_rings.append((px, py, 12.0, 160.0, (255, 152, 48), 0.50))
            targets = target_minions + target_gens
            if not targets:
                targets = [
                    (px + math.cos(i * math.tau / 8.0) * 85.0, py + math.sin(i * math.tau / 8.0) * 65.0)
                    for i in range(8)
                ]
            for tx, ty in targets:
                self._spawn_burst(tx, ty, (255, 128, 36), count=18, speed=135.0, life=0.55)
                self._effect_rings.append((tx, ty, 6.0, 34.0, (255, 204, 72), 0.40))
        elif special == "clear_room_and_reveal_level":
            self.sound.play_sfx("enemy_defeat")
            self._trigger_screen_flash((255, 76, 56), 0.40)
            self._effect_rings.append((px, py, 14.0, 240.0, (255, 96, 64), 0.65))
            self._effect_rings.append((px, py, 8.0, 175.0, (255, 216, 96), 0.55))
            burst_pts = target_minions + target_gens + [
                (PLAYFIELD_W * 0.25, PLAYFIELD_H * 0.30),
                (PLAYFIELD_W * 0.75, PLAYFIELD_H * 0.30),
                (PLAYFIELD_W * 0.25, PLAYFIELD_H * 0.70),
                (PLAYFIELD_W * 0.75, PLAYFIELD_H * 0.70),
                (PLAYFIELD_W * 0.50, PLAYFIELD_H * 0.50),
            ]
            for bx, by in burst_pts:
                self._spawn_burst(bx, by, (255, 96, 56), count=20, speed=150.0, life=0.65)
                self._effect_rings.append((bx, by, 6.0, 42.0, (255, 208, 88), 0.45))

    def _update_effect_fx(self, dt: float) -> None:
        if self._screen_flash_timer > 0.0:
            self._screen_flash_timer = max(0.0, self._screen_flash_timer - dt)
        self._effect_bolts = [
            (x1, y1, x2, y2, col, ttl - dt)
            for x1, y1, x2, y2, col, ttl in self._effect_bolts
            if ttl - dt > 0.0
        ]
        self._effect_rings = [
            (cx, cy, r + ((max_r - r) * min(1.0, dt * 6.5)), max_r, col, ttl - dt)
            for cx, cy, r, max_r, col, ttl in self._effect_rings
            if ttl - dt > 0.0
        ]

    def _draw_effect_fx(self) -> None:
        for cx, cy, r, _max_r, col, ttl in self._effect_rings:
            rad = max(2, int(r))
            alpha = max(30, min(220, int(ttl * 360)))
            surf = pygame.Surface((rad * 2 + 4, rad * 2 + 4), pygame.SRCALPHA)
            pygame.draw.circle(surf, (*col, alpha), (rad + 2, rad + 2), rad, 2)
            self.screen.blit(surf, (int(cx) - rad - 2, int(cy) - rad - 2))

        for x1, y1, x2, y2, col, _ttl in self._effect_bolts:
            segments = 6
            pts: list[tuple[int, int]] = [(int(x1), int(y1))]
            for i in range(1, segments):
                t = i / segments
                bx = x1 + (x2 - x1) * t + self.rng.uniform(-7.0, 7.0)
                by = y1 + (y2 - y1) * t + self.rng.uniform(-7.0, 7.0)
                pts.append((int(bx), int(by)))
            pts.append((int(x2), int(y2)))
            pygame.draw.lines(self.screen, col, False, pts, 3)
            pygame.draw.lines(self.screen, (255, 255, 255), False, pts, 1)

        if self._screen_flash_timer > 0.0:
            ratio = self._screen_flash_timer / max(0.05, self._screen_flash_duration)
            alpha = max(0, min(115, int(115 * ratio)))
            flash = pygame.Surface((int(PLAYFIELD_W), int(PLAYFIELD_H)), pygame.SRCALPHA)
            flash.fill((*self._screen_flash_color, alpha))
            self.screen.blit(flash, (0, 0))

    def _draw_aura_rings(self) -> None:
        """Translucent tier-tinted rings pulsing around the player."""
        if not self.aura.active:
            return
        base = self._tier_color(self.aura.tier)
        size = 96
        center = size // 2
        overlay = pygame.Surface((size, size), pygame.SRCALPHA)
        phase = (self.ticks % 40) / 40.0
        pulse = math.sin(phase * math.tau)
        for i in range(3):
            radius = int(14 + i * 6 + pulse * 3)
            alpha = max(20, min(140, int(96 - i * 24 + pulse * 18)))
            pygame.draw.circle(
                overlay, (*base, alpha), (center, center), radius, 2
            )
        self.screen.blit(
            overlay, (int(self.player.x) - center, int(self.player.y) - center)
        )

    def _draw_defensive_shield(self) -> None:
        """Render a visible arcane shield barrier around Mervyn based on equipped Defensive spell."""
        def_spell = self.loadout.get_spell("defensive")
        tier = max(1, min(8, int(def_spell.get("tier", 1))))
        base = self._tier_color(tier)
        size = 72
        center = size // 2
        overlay = pygame.Surface((size, size), pygame.SRCALPHA)
        pulse = math.sin((self.ticks % 48) / 48.0 * math.tau)
        radius = int(16 + min(4, tier // 2) + pulse * 1.5)
        hit_flash = self.player.invuln_timer > 0.0 and not self.cheat_god_mode
        fill_alpha = 52 if hit_flash else (16 + tier * 3)
        ring_alpha = 210 if hit_flash else (95 + tier * 12)
        pygame.draw.circle(overlay, (*base, fill_alpha), (center, center), radius)
        pygame.draw.circle(overlay, (*base, ring_alpha), (center, center), radius, 2)
        if tier >= 3:
            nodes = min(6, 2 + tier // 2)
            spin = self.ticks * 0.06
            for i in range(nodes):
                ang = spin + i * (math.tau / nodes)
                nx = int(center + math.cos(ang) * radius)
                ny = int(center + math.sin(ang) * radius)
                pygame.draw.circle(overlay, (255, 248, 210, 220), (nx, ny), 2)
        self.screen.blit(
            overlay, (int(self.player.x) - center, int(self.player.y) - center - 4)
        )

    def _draw_demon_familiar(self) -> None:
        """Render the bound Demon imp orbiting Mervyn while active."""
        if self.player.demon_timer <= 0.0:
            return
        ang = self.ticks * 0.09
        dx = int(self.player.x + math.cos(ang) * 20.0)
        dy = int(self.player.y - 6.0 + math.sin(ang) * 14.0)
        halo = pygame.Surface((28, 28), pygame.SRCALPHA)
        pygame.draw.circle(halo, (255, 76, 48, 85), (14, 14), 12)
        pygame.draw.circle(halo, (255, 196, 72, 160), (14, 14), 7)
        self.screen.blit(halo, (dx - 14, dy - 14))
        # Imp body, wings, horns, and glowing eyes
        flap = int(math.sin(self.ticks * 0.35) * 2)
        pygame.draw.polygon(
            self.screen, (176, 32, 32), [(dx - 3, dy), (dx - 9, dy - 4 + flap), (dx - 6, dy + 3)]
        )
        pygame.draw.polygon(
            self.screen, (176, 32, 32), [(dx + 3, dy), (dx + 9, dy - 4 + flap), (dx + 6, dy + 3)]
        )
        pygame.draw.circle(self.screen, (224, 48, 40), (dx, dy), 4)
        pygame.draw.line(self.screen, (255, 216, 96), (dx - 2, dy - 4), (dx - 4, dy - 7), 1)
        pygame.draw.line(self.screen, (255, 216, 96), (dx + 2, dy - 4), (dx + 4, dy - 7), 1)
        self.screen.set_at((dx - 1, dy - 1), (255, 248, 140))
        self.screen.set_at((dx + 1, dy - 1), (255, 248, 140))

    def _draw_cheat_help_popup(self) -> None:
        panel = pygame.Rect((LOGICAL_W - 520) // 2, (LOGICAL_H - 214) // 2, 520, 214)
        shadow = panel.move(4, 4)
        pygame.draw.rect(self.screen, (8, 10, 16), shadow)
        pygame.draw.rect(self.screen, (18, 22, 34), panel)
        pygame.draw.rect(self.screen, (236, 192, 64), panel, 2)
        pygame.draw.rect(self.screen, (96, 228, 248), panel.inflate(-6, -6), 1)

        title = self.font_md.render("ARCANE CHEAT CODES", True, (236, 192, 64))
        self.screen.blit(title, title.get_rect(centerx=panel.centerx, y=panel.y + 10))

        entries = (
            ("MERVYN / GODMODE", "Toggle invulnerability & full energy"),
            ("RUNES / ARCANA", "Grant +10 of all four colored runes"),
            ("BANISH", "Clear room or win active Warlock ritual"),
            ("MAXOUT / GRIMOIRE", "Equip all Tier 8 spells across schools"),
            ("LEVEL1 - LEVEL8", "Teleport to floor at an active Warlock"),
            ("WARLOCK", "Jump to an active Warlock on this floor"),
        )
        y = panel.y + 38
        for code, desc in entries:
            code_img = self.font_sm.render(code, True, (96, 228, 248))
            desc_img = self.font_sm.render(f"- {desc}", True, (220, 226, 238))
            self.screen.blit(code_img, (panel.x + 16, y))
            self.screen.blit(desc_img, (panel.x + 168, y))
            y += 22

        hint = self.font_sm.render(
            "TYPE CODE IN GAME ([CHEAT] TAGGED)  |  [ESC / LCTRL+ALT+F4] CLOSE",
            True,
            (168, 178, 198),
        )
        self.screen.blit(hint, hint.get_rect(centerx=panel.centerx, y=panel.bottom - 22))

    def render(self) -> None:
        if self.mode == "TITLE":
            self._render_title_screen()
            pygame.display.flip()
            return

        if self.mode in ("GAME_OVER", "VICTORY"):
            self._draw_summary()
            pygame.display.flip()
            return

        if self.mode == "OPTIONS":
            self._draw_options()
            if self.status_timer > 0.0 and self.status_banner:
                banner = self.font_sm.render(self.status_banner, True, (248, 216, 64))
                self.screen.blit(banner, banner.get_rect(centerx=240, y=20))
            pygame.display.flip()
            return

        if self.mode == "SCOREBOARD":
            self.menu.draw_scoreboard(
                self.screen,
                load_high_scores(self.scores_path),
                highlight=self.last_score_index,
                tick=self.ui_tick,
            )
            if self.reset_scores_confirm:
                prompt = self.font_sm.render(
                    "RESET HIGH SCORES?  ENTER/Y = YES   ESC/N = NO",
                    True,
                    (248, 216, 64),
                )
                self.screen.blit(prompt, prompt.get_rect(centerx=LOGICAL_W // 2, y=300))
            pygame.display.flip()
            return

        if self.mode == "GRIMOIRE":
            self._draw_grimoire()
            pygame.display.flip()
            return

        if self.mode == "ABOUT":
            self._draw_about()
            pygame.display.flip()
            return

        room = self.current_level.rooms[self.player.room_coord]
        self._render_dungeon(room)
        self._draw_sigils(room)

        glyph_frame = (self.ticks // 8) % 4
        for glyph in room.glyphs:
            spr = self.sprites.get_glyph_sprite(
                glyph.glyph_type, used=glyph.used, frame=glyph_frame
            )
            self.screen.blit(spr, spr.get_rect(center=(int(glyph.x), int(glyph.y))))

        for crystal in room.crystals:
            if crystal.collected:
                continue
            if self.is_practice and getattr(crystal, "infinite", False):
                spr = self.sprites.get_heal_pedestal_sprite((self.ticks // 6) % 4)
            else:
                spr = self.sprites.get_crystal_sprite()
            self.screen.blit(spr, spr.get_rect(center=(int(crystal.x), int(crystal.y))))

        for drop in room.active_runes:
            if drop.collected or rune_blink_hidden(drop.ttl, self.ticks):
                continue
            spr = self.sprites.get_spell_rune_sprite(getattr(drop, "spell_id", None), drop.rune_type)
            self.screen.blit(spr, spr.get_rect(center=(int(drop.x), int(drop.y))))

        if self.is_practice:
            for circle_idx, gen in enumerate(room.generators):
                if not gen.alive:
                    continue
                circle = self.sprites.build_summoning_circle(
                    TILE, (self.ticks // 4 + circle_idx) % 12
                )
                self.screen.blit(
                    circle, circle.get_rect(center=(int(gen.x), int(gen.y)))
                )

        for gen_idx, gen in enumerate(room.generators):
            if gen.alive:
                damaged = self._gen_hit_until.get(gen.gen_id, 0) > self.ticks
                spr = self.sprites.get_nest_sprite(damaged=damaged)
                pulse = 1.0 + 0.14 * math.sin(self.ticks * 0.13 + gen_idx * 1.7)
                w, h = spr.get_size()
                pulsing = pygame.transform.scale(spr, (int(w * pulse), int(h * pulse)))
                self.screen.blit(
                    pulsing, pulsing.get_rect(center=(int(gen.x), int(gen.y)))
                )

        for minion in room.minions:
            if not minion.alive:
                continue
            hit = self._minion_hit_until.get(minion.minion_id, 0) > self.ticks
            frames = self.sprites.get_enemy_frames(
                minion.archetype,
                frightened=self.player.foolsbane_timer > 0.0,
                hit=hit,
            )
            if minion.archetype == "blade":
                fi = (self.ticks // 4 + minion.minion_id) % len(frames)
                bob = 0.0
            elif minion.archetype == "blob":
                fi = (self.ticks // 9 + minion.minion_id) % len(frames)
                bob = 0.0
            else:
                fi = (self.ticks // 7 + minion.minion_id) % len(frames)
                bob = math.sin(self.ticks * 0.18 + minion.minion_id) * 2.0
            spr = frames[fi]
            mw, mh = spr.get_size()
            shadow_off = self._shadow_offset(minion.x, minion.y + bob, room)
            self._blit_ground_shadow(
                minion.x, self._entity_foot_y(minion.y + bob), mw, mh, shadow_off
            )
            self.screen.blit(
                spr,
                spr.get_rect(
                    midbottom=(int(minion.x), self._entity_foot_y(minion.y + bob))
                ),
            )

        if room.warlock is not None and not room.warlock.defeated:
            w_frames = self.sprites.get_warlock_frames(room.warlock.tier)
            w_idx = (self.ticks // 10) % len(w_frames)
            w_spr = w_frames[w_idx]
            ww, wh = w_spr.get_size()
            shadow_off = self._shadow_offset(room.warlock.x, room.warlock.y, room)
            self._blit_ground_shadow(
                room.warlock.x,
                self._entity_foot_y(room.warlock.y),
                ww,
                wh,
                shadow_off,
            )
            self.screen.blit(
                w_spr,
                w_spr.get_rect(
                    midbottom=(
                        int(room.warlock.x),
                        self._entity_foot_y(room.warlock.y),
                    )
                ),
            )
            if getattr(room.warlock, "cast_telegraph", 0.0) > 0.0:
                pulse = 8 + int((self.ticks % 6) * 1.5)
                cx = int(room.warlock.x)
                cy = int(self._entity_foot_y(room.warlock.y) - wh * 0.55)
                pygame.draw.circle(self.screen, (232, 72, 168), (cx, cy), pulse, 2)
                pygame.draw.circle(self.screen, (255, 224, 144), (cx, cy), max(2, pulse // 2))

        attacking = self.ticks < self.muzzle_flash_until
        self._draw_aura_rings()
        p_frames = self.sprites.get_mervyn_dungeon_frames(
            facing=self.facing,
            moving=self.player_moving,
            flashing=self.loadout.is_low_energy,
            attacking=attacking,
        )
        if attacking:
            p_idx = (self.ticks // 2) % 4
        elif self.player_moving:
            p_idx = 2 + (self.ticks // 4) % 2
        else:
            p_idx = (self.ticks // 16) % 2
        p_spr = p_frames[p_idx]
        pw, ph = p_spr.get_size()
        shadow_off = self._shadow_offset(self.player.x, self.player.y, room)
        p_bottom = self._entity_foot_y(self.player.y)
        foot_row = lowest_opaque_row(p_spr)
        shadow_foot_y = (
            p_bottom - ph + foot_row if foot_row >= 0 else p_bottom
        )
        self._blit_ground_shadow(
            self.player.x, shadow_foot_y, pw, ph, shadow_off
        )
        self.screen.blit(
            p_spr,
            p_spr.get_rect(
                midbottom=(int(self.player.x), self._entity_foot_y(self.player.y))
            ),
        )
        self._draw_defensive_shield()
        self._draw_demon_familiar()

        p_tier = int(self.loadout.get_spell("offensive")["tier"])
        proj_frame = (self.ticks // 3) % 6
        proj_spr = self.sprites.get_projectile_sprite(p_tier, proj_frame)
        tier_col = self._tier_color(p_tier)
        for proj in self.projectiles:
            for k in (1, 2, 3):
                fade = max(0.12, 0.62 - 0.16 * k)
                dot = tuple(int(c * fade) for c in tier_col)
                tx = int(proj.x - proj.vx * 0.020 * k)
                ty = int(proj.y - proj.vy * 0.020 * k)
                pygame.draw.circle(self.screen, dot, (tx, ty), 2 if k == 1 else 1)
            self.screen.blit(proj_spr, proj_spr.get_rect(center=(int(proj.x), int(proj.y))))

        for arrow in room.enemy_projectiles:
            spd = math.hypot(arrow.vx, arrow.vy) or 1.0
            ux, uy = arrow.vx / spd, arrow.vy / spd
            akind = getattr(arrow, "kind", "arrow")
            if akind.startswith("warlock_"):
                cx, cy = int(arrow.x), int(arrow.y)
                tx, ty = int(arrow.x - ux * 8.0), int(arrow.y - uy * 8.0)
                palette_by_kind = {
                    "warlock_bolt": ((168, 56, 216), (236, 72, 153), (255, 244, 196), 5),
                    "warlock_twin": ((56, 152, 248), (112, 224, 255), (240, 252, 255), 4),
                    "warlock_spread": ((44, 184, 96), (112, 244, 144), (244, 255, 216), 4),
                    "warlock_ricochet": ((232, 128, 32), (252, 208, 64), (255, 252, 224), 5),
                    "warlock_homing": ((216, 40, 72), (255, 96, 144), (255, 236, 184), 5),
                    "warlock_nova": ((144, 72, 248), (208, 136, 255), (255, 248, 255), 4),
                }
                trail_c, outer_c, core_c, rad = palette_by_kind.get(
                    akind, ((168, 56, 216), (236, 72, 153), (255, 244, 196), 5)
                )
                pygame.draw.line(self.screen, trail_c, (tx, ty), (cx, cy), 3)
                pygame.draw.circle(self.screen, outer_c, (cx, cy), rad)
                pygame.draw.circle(self.screen, core_c, (cx, cy), 2)
            else:
                tip_x, tip_y = int(arrow.x + ux * 6.0), int(arrow.y + uy * 6.0)
                tail_x, tail_y = int(arrow.x - ux * 6.0), int(arrow.y - uy * 6.0)
                pygame.draw.line(self.screen, (184, 128, 64), (tail_x, tail_y), (tip_x, tip_y), 2)
                pygame.draw.circle(self.screen, (248, 224, 96), (tail_x, tail_y), 2)
                pygame.draw.circle(self.screen, (232, 240, 248), (tip_x, tip_y), 2)

        if self.ticks < self.muzzle_flash_until:
            flash = self.sprites.get_cast_flash(p_tier)
            fx = self.player.x + self.player.facing_x * 16.0
            fy = self.player.y + self.player.facing_y * 16.0
            self.screen.blit(flash, flash.get_rect(center=(int(fx), int(fy))))

        # Warm additive firelight relights flagstones and entities drawn above.
        self._apply_lighting(self.screen, self._collect_light_sources(room))

        self._draw_effect_fx()
        for p in self.particles:
            radius = 2 if p.life > 0.18 else 1
            pygame.draw.circle(self.screen, p.color, (int(p.x), int(p.y)), radius)

        for popup in self.popups:
            text = self.font_sm.render(popup.text, True, popup.color)
            self.screen.blit(text, text.get_rect(center=(int(popup.x), int(popup.y))))

        vignette = self.sprites.build_vignette(int(PLAYFIELD_W), int(PLAYFIELD_H))
        self.screen.blit(vignette, (0, 0))

        self.hud.draw(
            self.screen,
            self.current_level,
            self.player,
            self.loadout,
            self.ticks,
            difficulty_label=self.difficulty,
            score_multiplier=tier_for(self.difficulty).score_multiplier,
            practice=self.is_practice,
            daily_label=self.daily_label,
            combo_multiplier=self.combo.multiplier,
            aura_tier=self.aura.tier if self.aura.active else 0,
            minimap=self.minimap,
        )

        if self.mode == "RITUAL" and self.ritual is not None:
            self.overlays.draw_ritual(self.screen, self.ritual, self.sprites, self.ticks)
        elif self.mode == "SORCERY":
            self.overlays.draw_sorcery(
                self.screen,
                self.loadout,
                self.player,
                self.sorcery_cat_idx,
                self.sorcery_tier_idx,
                sprites=self.sprites,
            )
            save_hint = self.font_sm.render("[F5] SAVE QUEST   [F9] LOAD QUEST", True, (248, 216, 64))
            self.screen.blit(save_hint, save_hint.get_rect(centerx=240, y=322))
        elif self.mode == "SEEING":
            show_w = self.loadout.get_spell("effect").get("special") == "show_warlocks_on_map"
            self.overlays.draw_seeing(
                self.screen, self.current_level, self.player, show_warlocks=show_w
            )
        elif self.mode == "TRAVEL":
            self.overlays.draw_travel(
                self.screen,
                self.current_level_idx,
                self.travel_sel_idx,
                adjacent_only=True,
                allowed_levels=self._allowed_travel_levels(),
            )
        elif self.mode == "MINIMAP":
            self.overlays.draw_minimap(self.screen, self.minimap)
        elif self.mode == "PAUSE":
            items = self._pause_items()
            self.menu.draw_pause(self.screen, items, self.pause_sel, tick=self.ui_tick)

        if self.status_timer > 0.0 and self.status_banner:
            banner = self.font_sm.render(self.status_banner, True, (248, 216, 64))
            self.screen.blit(banner, banner.get_rect(centerx=240, y=20))

        if self.show_cheat_help and self.mode in ("EXPLORE", "RITUAL"):
            self._draw_cheat_help_popup()
        pygame.display.flip()

    def _ritual_mode_line(self) -> str:
        if normalize_ritual_mode(self.ritual_mode) == RITUAL_MODE_EASY:
            return "[M] RITUAL MODE: EASY (ANY SWAP)"
        return "[M] RITUAL MODE: NORMAL (PAIR SWAP)"

    def _title_seed_rects(self) -> tuple[pygame.Rect, pygame.Rect]:
        panel = pygame.Rect(472, 106, 152, 64)
        roll_btn = pygame.Rect(panel.x + 12, panel.bottom - 24, panel.width - 24, 18)
        return panel, roll_btn

    def _render_title_screen(self) -> None:
        items = self._title_items()
        self.menu.draw_title(
            self.screen, items, self.title_sel, self.seed_input, tick=self.ui_tick
        )

        # Prominent interactive Dungeon Seed panel in the right margin beside the menu
        seed_panel, roll_btn = self._title_seed_rects()
        pygame.draw.rect(self.screen, (20, 24, 38), seed_panel)
        pygame.draw.rect(self.screen, (236, 192, 64), seed_panel, 2)
        title_lbl = self.font_sm.render("DUNGEON SEED", True, (236, 192, 64))
        self.screen.blit(
            title_lbl, title_lbl.get_rect(centerx=seed_panel.centerx, y=seed_panel.y + 6)
        )
        cursor = "_" if ((self.ui_tick // 18) % 2 == 0) else " "
        shown_seed = self.seed_input if self.seed_input else "1987"
        val_lbl = self.font_sm.render(f"{shown_seed}{cursor}", True, (96, 228, 248))
        self.screen.blit(
            val_lbl, val_lbl.get_rect(centerx=seed_panel.centerx, y=seed_panel.y + 22)
        )
        pygame.draw.rect(self.screen, (28, 34, 52), roll_btn)
        pygame.draw.rect(self.screen, (96, 228, 248), roll_btn, 1)
        roll_lbl = self.font_sm.render("[R] RANDOM", True, (236, 192, 64))
        self.screen.blit(roll_lbl, roll_lbl.get_rect(center=roll_btn.center))

        footer = self.menu.title_footer_rect
        if footer is None:
            footer = pygame.Rect(0, LOGICAL_H - 58, LOGICAL_W, 58)

        style_label = "EPIC METAL" if self.sound.style == "metal" else "CHIPTUNE"
        sound_label = "OFF" if self.sound.muted else "ON"
        seed_label = self.seed_input if self.seed_input else "(NONE)"
        line1 = (
            f"MUSIC SUITE {self.sound.suite}  "
            f"MUSIC STYLE {style_label}  SOUND {sound_label}"
        )
        line2 = (
            f"SEED {seed_label}  [UP/DOWN] SELECT [ENTER] START "
            "[R] RANDOM [T] STYLE [S] SOUND"
        )
        for idx, line in enumerate((line1, line2)):
            txt = self.font_sm.render(line, True, (176, 188, 212))
            self.screen.blit(
                txt, txt.get_rect(centerx=LOGICAL_W // 2, y=footer.top + 6 + idx * 28)
            )

    def run(self) -> None:
        while self.running:
            for event in pygame.event.get():
                self.handle_event(event)
            elapsed_ms = self.clock.tick(60)
            self.step(elapsed_ms / 1000.0)
            self.render()
        pygame.quit()


def main() -> None:
    GameApp().run()


if __name__ == "__main__":
    main()
