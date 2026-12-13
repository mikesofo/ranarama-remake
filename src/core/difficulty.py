from __future__ import annotations

from dataclasses import dataclass

MUSIC_STYLES: tuple[str, str] = ("chiptune", "metal")
MUSIC_SUITES: tuple[str, str, str] = ("GOLDBERG", "BACH_TOCCATA", "MOUNTAIN_KING")
DEFAULT_MUSIC_SUITE = MUSIC_SUITES[0]

RITUAL_WORD_PRESETS: tuple[str, ...] = (
    "RANARAMA",
    "GRIMOIRE",
    "WARLOCKS",
    "PENTACLE",
    "TALISMAN",
    "PHANTOMS",
    "SORCERER",
    "BASILISK",
    "CONJURER",
)

DEFAULT_RITUAL_WORD = "RANARAMA"

_DIFFICULTY_KEYS: tuple[str, ...] = (
    "TADPOLE",
    "ACOLYTE",
    "WARLOCK",
    "ARCHMAGE",
    "GRAND SORCERER",
)

DIFFICULTY_DEFAULT = "WARLOCK"


@dataclass(frozen=True, slots=True)
class DifficultyTier:
    key: str
    label: str
    health_multiplier: float
    crystal_heal_multiplier: float
    timer_multiplier: float
    score_multiplier: float
    random_ritual_word: bool = False
    allow_power_regen: bool = True
    adjacent_level_travel: bool = False


DIFFICULTIES: tuple[DifficultyTier, ...] = (
    DifficultyTier("TADPOLE", "Tadpole", 3.0, 3.0, 2.0, 0.5, False, True, False),
    DifficultyTier("ACOLYTE", "Acolyte", 2.0, 2.0, 2.0, 0.75, False, True, False),
    DifficultyTier("WARLOCK", "Warlock", 1.0, 1.0, 1.0, 1.0, False, True, True),
    DifficultyTier("ARCHMAGE", "Archmage", 1.0, 1.0, 0.75, 1.5, False, True, True),
    DifficultyTier("GRAND SORCERER", "Grand Sorcerer", 1.0, 1.0, 0.75, 2.0, True, False, True),
)

_TIERS_BY_KEY: dict[str, DifficultyTier] = {tier.key: tier for tier in DIFFICULTIES}


def normalize_difficulty(value: str | None) -> str:
    if isinstance(value, str):
        key = value.strip().upper()
        if key in _TIERS_BY_KEY:
            return key
    return DIFFICULTY_DEFAULT


def tier_for(value: str | None) -> DifficultyTier:
    return _TIERS_BY_KEY[normalize_difficulty(value)]


def is_valid_ritual_word(word: str) -> bool:
    if not isinstance(word, str) or len(word) != 8:
        return False
    return all("A" <= ch <= "Z" for ch in word)


class RitualWordEditor:
    """Strict eight-slot ritual word entry."""

    SLOT_COUNT = 8

    def __init__(self, slots: list[str] | None = None) -> None:
        self._initial: list[str] = self._normalize_slots(slots)
        self.slots: list[str] = list(self._initial)
        self.cursor: int = 0

    def _normalize_slots(self, slots: list[str] | None) -> list[str]:
        if slots is None:
            source = DEFAULT_RITUAL_WORD
        else:
            source = "".join(s for s in slots if isinstance(s, str))
        cleaned = [ch if "A" <= ch <= "Z" else "" for ch in source[: self.SLOT_COUNT]]
        cleaned.extend("" for _ in range(self.SLOT_COUNT - len(cleaned)))
        return cleaned

    def move(self, delta: int) -> None:
        self.cursor = max(0, min(self.SLOT_COUNT - 1, self.cursor + int(delta)))

    def type_char(self, ch: str) -> bool:
        if not isinstance(ch, str) or len(ch) != 1 or not ("A" <= ch <= "Z"):
            return False
        self.slots[self.cursor] = ch
        if self.cursor < self.SLOT_COUNT - 1:
            self.cursor += 1
        return True

    def backspace(self) -> None:
        if self.slots[self.cursor]:
            self.slots[self.cursor] = ""
        elif self.cursor > 0:
            self.cursor -= 1
            self.slots[self.cursor] = ""

    def value(self) -> str:
        return "".join(self.slots)

    def commit(self) -> str | None:
        word = self.value()
        return word if is_valid_ritual_word(word) else None

    def cancel(self) -> None:
        self.slots = list(self._initial)
        self.cursor = 0
