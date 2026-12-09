from __future__ import annotations

from src.core.dungeon_gen import generate_dungeon_level, verify_level_connectivity


def test_dungeon_generation_is_deterministic_and_connected() -> None:
    lvl_a = generate_dungeon_level(level_index=0, master_seed=1987)
    lvl_b = generate_dungeon_level(level_index=0, master_seed=1987)

    assert verify_level_connectivity(lvl_a) is True
    assert set(lvl_a.rooms.keys()) == set(lvl_b.rooms.keys())
    for coord in lvl_a.rooms:
        assert lvl_a.rooms[coord].doors == lvl_b.rooms[coord].doors


def test_all_eight_levels_have_warlocks_and_glyphs() -> None:
    for idx in range(8):
        lvl = generate_dungeon_level(level_index=idx, master_seed=42)
        assert verify_level_connectivity(lvl) is True
        assert lvl.remaining_warlocks >= 2
        all_glyphs = [g.glyph_type for r in lvl.rooms.values() for g in r.glyphs]
        assert "SORCERY" in all_glyphs
        assert "TRAVEL" in all_glyphs
        assert "SEEING" in all_glyphs
