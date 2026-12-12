"""``CmapTable`` rebuild, ``cmap_check`` and Macintosh subtables."""

from pathlib import Path

import pytest

from foundrytools_cli.lib import Font
from foundrytools_cli.lib.app import cmap_check

from .test_glyph_names import all_mappings, build_font


def test_rebuild_adds_to_existing_subtables() -> None:
    font = build_font(
        ["space", "a.alt", "uni0042", "eacute"],
        {0x20: "space", 0xA0: "space", 0x61: "a.alt"},
        uvs=[(0x61, 0xFE00, "a.alt")],
    )
    before = all_mappings(font)
    remapped, duplicates = font.t_cmap.rebuild_character_map()
    assert remapped == [(0x42, "uni0042"), (0xE9, "eacute")]
    assert duplicates == []
    after = all_mappings(font)
    assert before < after
    assert after - before == {
        (p, e, cp, g)
        for p, e in ((0, 3), (3, 1))
        for cp, g in ((0x42, "uni0042"), (0xE9, "eacute"))
    }
    assert font.ttfont["cmap"].getcmap(0, 5) is not None


def test_rebuild_keeps_mac_subtable(ttf_path: Path) -> None:
    with Font(ttf_path) as font:
        for table in font.ttfont["cmap"].tables:
            table.cmap.pop(0xE9, None)
        font.t_cmap.rebuild_character_map()
        keys = [(t.platformID, t.platEncID) for t in font.ttfont["cmap"].tables]
        assert (1, 0) in keys
        assert font.ttfont.getBestCmap()[0xE9] == "eacute"


def test_rebuild_reports_duplicates() -> None:
    font = build_font(["C", "uni0043"], {0x43: "C"})
    assert font.t_cmap.rebuild_character_map() == ([], [(0x43, "uni0043", "C")])
    assert not font.t_cmap.is_modified


def test_add_supplementary_creates_format_12() -> None:
    font = build_font(["A", "u1F600"], {0x41: "A"})
    font.t_cmap.rebuild_character_map()
    format_12 = font.ttfont["cmap"].getcmap(3, 10)
    assert format_12 is not None
    assert format_12.cmap == {0x41: "A", 0x1F600: "u1F600"}
    assert 0x1F600 not in font.ttfont["cmap"].getcmap(3, 1).cmap


def test_rebuild_from_glyph_names_diff() -> None:
    font = build_font(
        ["space", "a.alt", "uni0042", "Delta"],
        {0x20: "space", 0xA0: "space", 0x2206: "Delta", 0x61: "a.alt"},
    )
    diff = font.t_cmap.diff_from_glyph_names()
    # Mappings that no glyph name claims are kept (second codepoints, names without codepoint).
    assert diff.removed == []
    assert diff.added == [(0x42, "uni0042"), (0x394, "Delta")]
    assert not font.t_cmap.is_modified
    font.t_cmap.rebuild_from_glyph_names()
    assert font.ttfont.getBestCmap() == {
        0x20: "space",
        0x42: "uni0042",
        0x61: "a.alt",
        0xA0: "space",
        0x394: "Delta",
        0x2206: "Delta",
    }
    # A codepoint claimed by a glyph name moves to that glyph.
    font = build_font(["a", "a.alt"], {0x61: "a.alt"})
    diff = font.t_cmap.diff_from_glyph_names()
    assert diff.changed == [(0x61, "a.alt", "a")]
    # Deprecated spelling, same result.
    font = build_font(["space", "uni0042"], {0x20: "space", 0xA0: "space"})
    assert font.t_cmap.rebuild_character_map(remap_all=True) == ([(0x42, "uni0042")], [])
    assert font.ttfont.getBestCmap()[0xA0] == "space"


def test_remove_mac_subtables(ttf_path: Path) -> None:
    with Font(ttf_path) as font:
        assert font.t_cmap.remove_mac_subtables() == 1
        assert all(t.platformID != 1 for t in font.ttfont["cmap"].tables)
        assert font.t_cmap.remove_mac_subtables() == 0
        assert font.is_modified


def test_cmap_check_plex(ttf_path: Path) -> None:
    with Font(ttf_path) as font:
        report = cmap_check.run(font)
        assert not font.is_modified
    assert report.has_mac_roman
    assert not report.missing_windows_unicode
    assert report.inconsistent_subtables == []
    assert report.mappable == []
    assert [g for g, _, _ in report.name_mismatches] == ["dieresisacute", "dieresisgrave"]


def test_cmap_check_synthetic() -> None:
    font = build_font(
        ["eacute", "uni0042", "space", "C", "uni0043"],
        {0xE8: "eacute", 0x20: "space", 0xA0: "space", 0x43: "C"},
    )
    # FontBuilder shares one dict between the subtables.
    subtable = font.ttfont["cmap"].getcmap(0, 3)
    subtable.cmap = {cp: g for cp, g in subtable.cmap.items() if cp != 0x43}
    report = cmap_check.run(font)
    assert report.mappable == [(0x42, "uni0042")]
    assert report.duplicates == [(0x43, "uni0043", "C")]
    assert report.name_mismatches == [("eacute", [0xE8], 0xE9)]
    assert report.multi_mapped == [("space", [0x20, 0xA0])]
    assert report.inconsistent_subtables == [(0, 3)]
    assert report.has_issues


def test_cmap_check_symbol() -> None:
    font = build_font(["A"], {0x41: "A"}, symbol=True)
    report = cmap_check.run(font)
    assert report.symbol_only
    assert not report.has_issues
    with pytest.raises(ValueError, match="symbol"):
        font.t_cmap.add_mappings({0x42: "A"})


def test_rebuild_maps_fontlab_character_suffixes() -> None:
    # FontLab names superscripts, subscripts and enclosed characters with a suffix.
    font = build_font(["a", "a.subs", "one.circled", "a.sc"], {0x61: "a"})
    remapped, duplicates = font.t_cmap.rebuild_character_map()
    assert remapped == [(0x2090, "a.subs"), (0x2460, "one.circled")]
    assert duplicates == []
    font.set_production_names()
    assert {"uni2090", "uni2460", "a.sc"} <= set(font.ttfont.getGlyphOrder())
