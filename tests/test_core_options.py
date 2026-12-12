from __future__ import annotations

import json
from pathlib import Path

import pytest

from src.core.difficulty import (
    DEFAULT_MUSIC_SUITE,
    DIFFICULTIES,
    DIFFICULTY_DEFAULT,
    MUSIC_STYLES,
    MUSIC_SUITES,
    RITUAL_WORD_PRESETS,
    RitualWordEditor,
    is_valid_ritual_word,
    normalize_difficulty,
    tier_for,
)
from src.core.scoreboard import (
    HighScoreEntry,
    load_high_scores,
    record_high_score,
    save_high_scores,
)
from src.core.settings import GameSettings, load_settings, save_settings


def test_difficulty_tiers_in_order_and_multipliers() -> None:
    keys = [tier.key for tier in DIFFICULTIES]
    assert keys == ["TADPOLE", "ACOLYTE", "WARLOCK", "ARCHMAGE", "GRAND SORCERER"]

    expected = {
        "TADPOLE": (3.0, 3.0, 2.0, 0.5, False),
        "ACOLYTE": (2.0, 2.0, 2.0, 0.75, False),
        "WARLOCK": (1.0, 1.0, 1.0, 1.0, False),
        "ARCHMAGE": (1.0, 1.0, 0.75, 1.5, False),
        "GRAND SORCERER": (1.0, 1.0, 0.75, 2.0, True),
    }
    for tier in DIFFICULTIES:
        assert (
            tier.health_multiplier,
            tier.crystal_heal_multiplier,
            tier.timer_multiplier,
            tier.score_multiplier,
            tier.random_ritual_word,
        ) == expected[tier.key]


@pytest.mark.parametrize("value", [None, "", "nonsense", "warLOCKx", 42])
def test_normalize_and_tier_for_unknown_falls_back_to_warlock(value) -> None:
    assert normalize_difficulty(value) == DIFFICULTY_DEFAULT
    assert tier_for(value).key == DIFFICULTY_DEFAULT


def test_normalize_difficulty_is_case_insensitive() -> None:
    assert normalize_difficulty("grand sorcerer") == "GRAND SORCERER"
    assert tier_for(" acolyte ").key == "ACOLYTE"


def test_music_styles() -> None:
    assert MUSIC_STYLES == ("chiptune", "metal")


def test_music_suites_constant() -> None:
    assert MUSIC_SUITES == ("GOLDBERG", "BACH_TOCCATA", "MOUNTAIN_KING")
    assert DEFAULT_MUSIC_SUITE == "GOLDBERG"
    assert GameSettings().music_suite == DEFAULT_MUSIC_SUITE


@pytest.mark.parametrize("suite", MUSIC_SUITES)
def test_music_suite_round_trips(tmp_path: Path, suite: str) -> None:
    path = tmp_path / "settings.json"
    save_settings(path, GameSettings(music_suite=suite))
    payload = json.loads(path.read_text(encoding="utf-8"))
    assert payload["music_suite"] == suite
    assert load_settings(path).music_suite == suite


@pytest.mark.parametrize("value", [None, "NONSENSE", 5, ["GOLDBERG"], True])
def test_music_suite_invalid_falls_back(tmp_path: Path, value) -> None:
    path = tmp_path / "settings.json"
    path.write_text(json.dumps({"music_suite": value}), encoding="utf-8")
    assert load_settings(path).music_suite == DEFAULT_MUSIC_SUITE


def test_music_suite_save_repairs_invalid_value(tmp_path: Path) -> None:
    path = tmp_path / "settings.json"
    save_settings(path, GameSettings(music_suite="bogus"))
    payload = json.loads(path.read_text(encoding="utf-8"))
    assert payload["music_suite"] == DEFAULT_MUSIC_SUITE


def test_ritual_word_presets_valid_and_distinct() -> None:
    assert len(RITUAL_WORD_PRESETS) >= 6
    assert len(set(RITUAL_WORD_PRESETS)) == len(RITUAL_WORD_PRESETS)
    assert RITUAL_WORD_PRESETS[0] == "RANARAMA"
    for word in RITUAL_WORD_PRESETS:
        assert is_valid_ritual_word(word), word


@pytest.mark.parametrize(
    "word",
    ["", "RANARAM", "RANARAMAS", "ranarama", "RANAR4MA", "RANAR MA", "RANARAM_", None, 123],
)
def test_invalid_ritual_words_rejected(word) -> None:
    assert is_valid_ritual_word(word) is False


def test_ritual_word_editor_typing_and_cap() -> None:
    editor = RitualWordEditor([])
    assert all(slot == "" for slot in editor.slots)
    for ch in "GRIMOIRE":
        assert editor.type_char(ch) is True
    assert editor.value() == "GRIMOIRE"
    assert editor.cursor == 7
    assert editor.type_char("Z") is True
    assert editor.value() == "GRIMOIRZ"
    assert editor.cursor == 7


def test_ritual_word_editor_rejects_invalid_chars() -> None:
    editor = RitualWordEditor([])
    for bad in ("a", "1", " ", "AB", "", "!"):
        assert editor.type_char(bad) is False
    assert editor.value() == ""


def test_ritual_word_editor_move_and_backspace() -> None:
    editor = RitualWordEditor(["RANARAMA"])
    editor.move(-5)
    assert editor.cursor == 0
    editor.move(3)
    assert editor.cursor == 3
    editor.move(100)
    assert editor.cursor == 7

    editor.move(-7)
    editor.backspace()
    assert editor.slots[0] == ""
    editor.backspace()
    assert editor.cursor == 0


def test_ritual_word_editor_commit_and_cancel() -> None:
    editor = RitualWordEditor(["RANARAMA"])
    assert editor.commit() == "RANARAMA"

    editor.move(7)
    editor.backspace()
    assert editor.commit() is None
    editor.cancel()
    assert editor.commit() == "RANARAMA"
    assert editor.cursor == 0

    partial = RitualWordEditor([])
    partial.type_char("A")
    assert partial.commit() is None


def test_load_settings_missing_file_returns_defaults(tmp_path: Path) -> None:
    settings = load_settings(tmp_path / "missing.json")
    assert settings == GameSettings()


@pytest.mark.parametrize("content", ["not json", "[1, 2, 3]", '"string"', ""])
def test_load_settings_corrupt_returns_defaults(tmp_path: Path, content: str) -> None:
    path = tmp_path / "settings.json"
    path.write_text(content, encoding="utf-8")
    assert load_settings(path) == GameSettings()


def test_load_settings_repairs_bad_fields(tmp_path: Path) -> None:
    path = tmp_path / "settings.json"
    path.write_text(
        json.dumps(
            {
                "music_volume": 5.0,
                "sfx_volume": -1,
                "music_style": "jazz",
                "muted": "yes",
                "difficulty": "legendary",
                "ritual_word": "short",
                "screen_flash": 3,
            }
        ),
        encoding="utf-8",
    )
    settings = load_settings(path)
    assert settings.music_volume == 1.0
    assert settings.sfx_volume == 0.0
    assert settings.music_style == "chiptune"
    assert settings.muted is False
    assert settings.difficulty == DIFFICULTY_DEFAULT
    assert settings.ritual_word == "RANARAMA"
    assert settings.screen_flash is True


def test_load_settings_wrong_field_types(tmp_path: Path) -> None:
    path = tmp_path / "settings.json"
    path.write_text(
        json.dumps(
            {
                "music_volume": "loud",
                "sfx_volume": None,
                "music_style": 5,
                "difficulty": 7,
                "ritual_word": 42,
            }
        ),
        encoding="utf-8",
    )
    settings = load_settings(path)
    assert settings == GameSettings()


def test_save_settings_clamps_quantizes_and_round_trips(tmp_path: Path) -> None:
    path = tmp_path / "settings.json"
    settings = GameSettings(
        music_volume=1.7,
        sfx_volume=0.34,
        music_style="metal",
        muted=True,
        difficulty="archmage",
        ritual_word="GRIMOIRE",
        screen_flash=False,
    )
    save_settings(path, settings)

    payload = json.loads(path.read_text(encoding="utf-8"))
    assert payload["music_volume"] == 1.0
    assert payload["sfx_volume"] == 0.3
    assert payload["difficulty"] == "ARCHMAGE"

    loaded = load_settings(path)
    assert loaded.music_volume == 1.0
    assert loaded.sfx_volume == 0.3
    assert loaded.music_style == "metal"
    assert loaded.muted is True
    assert loaded.difficulty == "ARCHMAGE"
    assert loaded.ritual_word == "GRIMOIRE"
    assert loaded.screen_flash is False


def _entry(score: int, date: str = "2026-01-01", outcome: str = "VICTORY") -> HighScoreEntry:
    return HighScoreEntry(
        score=score,
        difficulty="WARLOCK",
        outcome=outcome,
        rooms=5,
        depth=2,
        clear_time=120.0,
        date=date,
    )


def test_load_high_scores_missing_and_corrupt(tmp_path: Path) -> None:
    assert load_high_scores(tmp_path / "missing.json") == []

    bad = tmp_path / "bad.json"
    bad.write_text("not json", encoding="utf-8")
    assert load_high_scores(bad) == []

    non_list = tmp_path / "obj.json"
    non_list.write_text('{"score": 1}', encoding="utf-8")
    assert load_high_scores(non_list) == []


def test_load_high_scores_skips_invalid_entries(tmp_path: Path) -> None:
    path = tmp_path / "scores.json"
    path.write_text(
        json.dumps(
            [
                {"score": 10, "difficulty": "WARLOCK", "outcome": "VICTORY",
                 "rooms": 1, "depth": 1, "clear_time": 1.0, "date": "2026-01-01"},
                {"score": "oops"},
                {"score": 5, "difficulty": "WARLOCK", "outcome": "CHEATED",
                 "rooms": 1, "depth": 1, "clear_time": 1.0, "date": "2026-01-02"},
                123,
            ]
        ),
        encoding="utf-8",
    )
    scores = load_high_scores(path)
    assert len(scores) == 1
    assert scores[0].score == 10


def test_record_high_score_sorts_keeps_ten_and_reports_index(tmp_path: Path) -> None:
    path = tmp_path / "scores.json"
    save_high_scores(path, [_entry(score) for score in range(1, 6)])

    scores, index = record_high_score(path, _entry(99))
    assert index == 0
    assert len(scores) == 6
    assert scores[0].score == 99
    assert load_high_scores(path)[0].score == 99


def test_record_high_score_breaks_ties_by_date_desc(tmp_path: Path) -> None:
    path = tmp_path / "scores.json"
    save_high_scores(path, [_entry(50, "2026-01-01")])
    scores, index = record_high_score(path, _entry(50, "2026-02-01"))
    assert index == 0
    assert scores[0].date == "2026-02-01"
    assert scores[1].date == "2026-01-01"


def test_record_high_score_trims_to_ten_and_returns_none_when_dropped(
    tmp_path: Path,
) -> None:
    path = tmp_path / "scores.json"
    save_high_scores(path, [_entry(score) for score in range(100, 110)])
    scores, index = record_high_score(path, _entry(1))
    assert len(scores) == 10
    assert index is None
    assert all(entry.score >= 100 for entry in scores)
