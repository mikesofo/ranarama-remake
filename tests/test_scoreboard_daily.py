from __future__ import annotations

import json
from pathlib import Path

import pygame

from src.core.scoreboard import (
    HighScoreEntry,
    load_high_scores,
    record_high_score,
    save_high_scores,
)
from src.render.menu_renderer import SCREEN_H, SCREEN_W, MenuRenderer


def _entry(
    score: int = 1000,
    date: str = "2026-12-12",
    *,
    outcome: str = "VICTORY",
    is_daily: bool = False,
) -> HighScoreEntry:
    return HighScoreEntry(
        score=score,
        difficulty="WARLOCK",
        outcome=outcome,
        rooms=5,
        depth=2,
        clear_time=120.0,
        date=date,
        is_daily=is_daily,
    )


def _payload(**overrides: object) -> dict[str, object]:
    data: dict[str, object] = {
        "score": 1000,
        "difficulty": "WARLOCK",
        "outcome": "VICTORY",
        "rooms": 5,
        "depth": 2,
        "clear_time": 120.0,
        "date": "2026-12-12",
    }
    data.update(overrides)
    return data


def test_daily_entry_round_trips(tmp_path: Path) -> None:
    path = tmp_path / "scores.json"
    save_high_scores(path, [_entry(is_daily=True)])

    loaded = load_high_scores(path)
    assert len(loaded) == 1
    assert loaded[0].is_daily is True


def test_legacy_json_without_key_loads_not_daily(tmp_path: Path) -> None:
    path = tmp_path / "scores.json"
    path.write_text(json.dumps([_payload()]), encoding="utf-8")

    loaded = load_high_scores(path)
    assert len(loaded) == 1
    assert loaded[0].is_daily is False


def test_non_bool_is_daily_falls_back_to_false(tmp_path: Path) -> None:
    for bad in ("yes", 1, 0, None, [], {"x": 1}, 1.5):
        path = tmp_path / "scores.json"
        path.write_text(json.dumps([_payload(is_daily=bad)]), encoding="utf-8")
        loaded = load_high_scores(path)
        assert len(loaded) == 1, bad
        assert loaded[0].is_daily is False, bad


def test_invalid_payloads_still_rejected(tmp_path: Path) -> None:
    path = tmp_path / "scores.json"
    path.write_text(
        json.dumps(
            [
                _payload(),
                {"score": "oops"},
                _payload(outcome="CHEATED"),
                123,
            ]
        ),
        encoding="utf-8",
    )
    loaded = load_high_scores(path)
    assert len(loaded) == 1
    assert loaded[0].is_daily is False


def test_saved_json_contains_daily_flag_and_tag(tmp_path: Path) -> None:
    path = tmp_path / "scores.json"
    save_high_scores(path, [_entry(is_daily=True), _entry(score=10, is_daily=False)])

    payload = json.loads(path.read_text(encoding="utf-8"))
    assert payload[0]["is_daily"] is True
    assert payload[0]["tag"] == "[DAILY]"
    assert payload[1]["is_daily"] is False
    assert payload[1]["tag"] == ""


def test_practice_recording_returns_empty_and_writes_nothing(tmp_path: Path) -> None:
    path = tmp_path / "scores.json"
    scores, index = record_high_score(path, _entry(is_daily=True), is_practice=True)
    assert scores == []
    assert index is None
    assert not path.exists()


def test_daily_recording_persists_daily_entry(tmp_path: Path) -> None:
    path = tmp_path / "scores.json"
    scores, index = record_high_score(path, _entry(is_daily=True))
    assert index == 0
    assert scores[0].is_daily is True
    assert load_high_scores(path)[0].is_daily is True


class _RecordingFont:
    """Wrap a real pygame font and record rendered text for assertions."""

    def __init__(self, real: pygame.font.Font) -> None:
        self._real = real
        self.texts: list[str] = []

    def render(self, text, antialias, color, **kwargs):
        self.texts.append(text)
        return self._real.render(text, antialias, color, **kwargs)

    def __getattr__(self, name: str):
        return getattr(self._real, name)


def test_draw_scoreboard_marks_daily_rows_and_keeps_dates_aligned() -> None:
    renderer = MenuRenderer()
    recorder = _RecordingFont(renderer.font_sm)
    renderer.font_sm = recorder  # type: ignore[assignment]

    entries = [
        _entry(score=9000, date="2026-12-12", is_daily=True),
        _entry(score=4000, date="2026-12-11", is_daily=False),
    ]
    surface = pygame.Surface((SCREEN_W, SCREEN_H))
    rects = renderer.draw_scoreboard(surface, entries, highlight=0)

    assert set(rects) == {"back"}
    assert len(renderer.scoreboard_row_rects) == len(entries)

    row_texts = [text for text in recorder.texts if "2026-12-1" in text]
    assert len(row_texts) == 2

    daily_text = next(text for text in row_texts if "2026-12-12" in text)
    normal_text = next(text for text in row_texts if "2026-12-11" in text)
    assert "[DAILY]" in daily_text
    assert "[DAILY]" not in normal_text

    assert daily_text.index("2026-12-12") == normal_text.index("2026-12-11")


def test_draw_scoreboard_mixed_rows_headless_does_not_raise() -> None:
    renderer = MenuRenderer()
    entries = [
        _entry(score=9000, is_daily=True),
        _entry(score=4000, is_daily=False),
    ]
    rects = renderer.draw_scoreboard(
        pygame.Surface((SCREEN_W, SCREEN_H)), entries, tick=3
    )
    assert set(rects) == {"back"}
    assert len(renderer.scoreboard_row_rects) == 2
