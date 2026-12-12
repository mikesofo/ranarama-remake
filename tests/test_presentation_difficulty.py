from __future__ import annotations

import random

import pygame

from src.core.dungeon_gen import DungeonLevel, RoomState, Warlock
from src.core.energy_system import EnergyLoadoutState
from src.render import sound_fx
from src.render.hud_renderer import HudRenderer
from src.render.overlay_renderer import OverlayRenderer
from src.render.sprite_factory import SpriteFactory
from src.systems.combat_sim import PlayerSimState
from src.systems.ritual_combat import RitualSession


class _FakeSound:
    def __init__(self) -> None:
        self.volume: float | None = None
        self.played = 0

    def set_volume(self, volume: float) -> None:
        self.volume = volume

    def play(self, *args, **kwargs) -> None:
        self.played += 1


class _FakeChannel:
    def __init__(self) -> None:
        self.volume = 1.0
        self.played = 0

    def set_volume(self, volume: float) -> None:
        self.volume = volume

    def play(self, *args, **kwargs) -> None:
        self.played += 1

    def stop(self) -> None:
        pass

    def get_busy(self) -> bool:
        return False


def _level() -> DungeonLevel:
    return DungeonLevel(
        level_index=0,
        grid_w=1,
        grid_h=1,
        spawn_coord=(0, 0),
        rooms={(0, 0): RoomState(coord=(0, 0), doors={"N"})},
    )


def _warlock() -> Warlock:
    return Warlock(
        warlock_id=1,
        name="Warlock Tier 2",
        tier=2,
        x=200.0,
        y=160.0,
        scramble_swaps=4,
        ritual_duration=16.0,
    )


def test_volume_defaults_and_clamping() -> None:
    manager = sound_fx.SoundFX()
    assert manager.music_volume == 1.0
    assert manager.sfx_volume == 1.0

    manager.set_music_volume(-3.0)
    manager.set_sfx_volume(9.5)
    assert manager.music_volume == 0.0
    assert manager.sfx_volume == 1.0

    manager.set_music_volume(0.5)
    manager.set_sfx_volume(0.25)
    assert manager.music_volume == 0.5
    assert manager.sfx_volume == 0.25


def test_volume_setters_safe_when_mixer_disabled(monkeypatch) -> None:
    pygame.mixer.quit()

    def boom(*args, **kwargs):
        raise pygame.error("no audio device")

    monkeypatch.setattr(pygame.mixer, "init", boom)
    manager = sound_fx.SoundFX()
    manager.init()
    assert manager.enabled is False

    manager.set_music_volume(0.3)
    manager.set_sfx_volume(0.7)
    assert manager.music_volume == 0.3
    assert manager.sfx_volume == 0.7
    pygame.mixer.quit()


def test_play_sfx_applies_sfx_volume() -> None:
    pygame.mixer.quit()
    manager = sound_fx.SoundFX()
    manager.init()
    try:
        assert manager.enabled is True
        fake = _FakeSound()
        manager._sfx_sounds["spell_cast"] = fake
        manager.set_sfx_volume(0.4)
        manager.play_sfx("spell_cast")
        assert fake.volume == 0.4
        assert fake.played == 1
    finally:
        pygame.mixer.quit()


def test_music_volume_applies_to_channel_live_and_on_start() -> None:
    pygame.mixer.quit()
    manager = sound_fx.SoundFX()
    manager.init()
    try:
        assert manager.enabled is True
        channel = _FakeChannel()
        manager._music_channel = channel
        manager.set_music_volume(0.35)
        assert channel.volume == 0.35

        sound = _FakeSound()
        manager._current_track = "title"
        manager._track_sound = lambda name: sound
        manager._start_current()
        assert channel.volume == 0.35
        assert channel.played == 1
    finally:
        pygame.mixer.quit()


def test_hud_difficulty_line_only_when_supplied(spells_db) -> None:
    pygame.init()
    hud = HudRenderer(SpriteFactory(scale=1))
    surface = pygame.Surface((640, 360))
    level = _level()
    player = PlayerSimState(room_coord=(0, 0))
    loadout = EnergyLoadoutState(spells_db)

    messages: list[str] = []

    def record(_surface, msg, *args) -> None:
        messages.append(msg)

    hud._text = record

    hud.draw(surface, level, player, loadout, 0)
    assert "WARLOCK  x1.0" not in messages

    messages.clear()
    hud.draw(surface, level, player, loadout, 0, difficulty_label="WARLOCK", score_multiplier=1.0)
    assert "WARLOCK  x1.0" in messages
    pygame.quit()


def test_ritual_overlay_locks_against_non_default_target_word(monkeypatch) -> None:
    pygame.init()
    overlay = OverlayRenderer()
    sprites = SpriteFactory(scale=2)
    surface = pygame.Surface((640, 360), flags=pygame.SRCALPHA)

    target = "GRIMOIRE"
    session = RitualSession.start(_warlock(), random.Random(3), target_word=target)
    session.slots = list(target)

    seen: list[tuple[str, bool]] = []
    original = SpriteFactory.build_runestone

    def spy(self, ch, locked, selected, cursor, frame=0):
        seen.append((ch, locked))
        return original(self, ch, locked, selected, cursor, frame)

    monkeypatch.setattr(SpriteFactory, "build_runestone", spy)
    overlay.draw_ritual(surface, session, sprites, 10)

    assert overlay._last_matched == len(target)
    assert seen, "runestones should be drawn"
    assert all(locked for _, locked in seen), "every matching slot must lock for the custom word"
    pygame.quit()
