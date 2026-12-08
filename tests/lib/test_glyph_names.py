"""Glyph renaming, production names and the cmap."""

from io import BytesIO
from pathlib import Path

import pytest
from fontTools.fontBuilder import FontBuilder
from fontTools.pens.ttGlyphPen import TTGlyphPen
from fontTools.ttLib import TTFont
from fontTools.ttLib.tables._c_m_a_p import CmapSubtable

from foundrytools_cli.lib import Font
from foundrytools_cli.lib.utils.unicode import (
    codepoint_from_glyph_name,
    production_name_from_codepoint,
)


def build_font(
    glyphs: list[str],
    cmap: dict[int, str],
    uvs: list[tuple[int, int, str | None]] | None = None,
    symbol: bool = False,
    post_format: float = 2.0,
) -> Font:
    """Build a TrueType font with empty glyphs and the given cmap."""
    glyph_order = [".notdef", *glyphs]
    fb = FontBuilder(1000, isTTF=True)
    fb.setupGlyphOrder(glyph_order)
    fb.setupCharacterMap(cmap, uvs=uvs)
    empty = TTGlyphPen(None).glyph()
    fb.setupGlyf(dict.fromkeys(glyph_order, empty))
    fb.setupHorizontalMetrics({name: (500 + i, 0) for i, name in enumerate(glyph_order)})
    fb.setupHorizontalHeader()
    fb.setupOS2()
    fb.setupPost(keepGlyphNames=post_format != 3.0)
    fb.setupNameTable({"familyName": "Test", "styleName": "Regular"})
    if symbol:
        subtable = CmapSubtable.newSubtable(4)
        subtable.platformID, subtable.platEncID, subtable.language = 3, 0, 0
        subtable.cmap = {0xF000 + cp: name for cp, name in cmap.items()}
        fb.font["cmap"].tables = [subtable]
    buf = BytesIO()
    fb.save(buf)
    buf.seek(0)
    return Font(buf)


def all_mappings(font: Font) -> set[tuple[int, int, int, str]]:
    """Every (platform, encoding, codepoint, glyph) mapping of the cmap."""
    return {
        (t.platformID, t.platEncID, cp, name)
        for t in font.ttfont["cmap"].tables
        if t.format != 14
        for cp, name in t.cmap.items()
    }


def saved(font: Font) -> TTFont:
    buf = BytesIO()
    font.save(buf)
    buf.seek(0)
    return TTFont(buf)


@pytest.mark.parametrize(
    ("name", "codepoint"),
    [
        ("eacute", 0xE9),
        ("uni00E9", 0xE9),
        ("uni00e9", 0xE9),
        ("u1F600", 0x1F600),
        ("u10FFFD", 0x10FFFD),
        ("uniD800", None),
        ("u110000", None),
        ("ubead", None),
        ("eacute.sc", None),
    ],
)
def test_codepoint_from_glyph_name(name: str, codepoint: int | None) -> None:
    assert codepoint_from_glyph_name(name) == codepoint


@pytest.mark.parametrize(
    ("codepoint", "name"),
    [(0x41, "A"), (0xE9, "eacute"), (0x2206, "uni2206"), (0xF6D7, "uniF6D7"), (0x1F600, "u1F600")],
)
def test_production_name_from_codepoint(codepoint: int, name: str) -> None:
    assert production_name_from_codepoint(codepoint) == name


def test_production_names_come_from_the_cmap() -> None:
    font = build_font(
        ["Delta", "glyph7", "a.alt"], {0x2206: "Delta", 0x263A: "glyph7", 0x61: "a.alt"}
    )
    renamed = dict(font.set_production_names())
    assert renamed == {"Delta": "uni2206", "glyph7": "smileface", "a.alt": "a"}
    assert font.ttfont.getBestCmap() == {0x2206: "uni2206", 0x263A: "smileface", 0x61: "a"}
    assert font.is_modified


def test_production_names_suffixes_ligatures_and_names() -> None:
    font = build_font(
        ["eacute", "uni00e9.sc", "uni0066", "uni0069", "uni0066_uni0069", "uni00e8"],
        {0xE9: "eacute", 0x66: "uni0066", 0x69: "uni0069"},
    )
    renamed = dict(font.set_production_names())
    assert renamed == {
        "uni00e9.sc": "eacute.sc",
        "uni0066": "f",
        "uni0069": "i",
        "uni0066_uni0069": "f_i",
        "uni00e8": "egrave",
    }


def test_rename_keeps_all_cmap_mappings() -> None:
    """Renaming used to rebuild the cmap from glyph names, losing the other mappings."""
    font = build_font(
        ["space", "a.alt", "glyph7", "uni0042"],
        {0x20: "space", 0xA0: "space", 0x61: "a.alt", 0x263A: "glyph7", 0x42: "uni0042"},
    )
    before = all_mappings(font)
    rename_map = dict(font.set_production_names())
    after = all_mappings(font)
    assert after == {(p, e, cp, rename_map.get(n, n)) for p, e, cp, n in before}


def test_rename_glyph_keeps_cmap() -> None:
    font = build_font(["foo", "B"], {0x41: "foo", 0x263A: "foo", 0x42: "B"})
    assert font.rename_glyph("foo", "bar")
    assert font.ttfont.getBestCmap() == {0x41: "bar", 0x263A: "bar", 0x42: "B"}


def test_rename_glyphs_rejects_duplicates() -> None:
    font = build_font(["A", "B"], {0x41: "A", 0x42: "B"})
    with pytest.raises(ValueError, match="duplicate"):
        font.rename_glyphs([".notdef", "A", "A"])


def test_production_names_no_duplicates() -> None:
    """The mapped glyph gets the name, the unmapped one that wants it too is left alone."""
    font = build_font(["micro", "mu1"], {0xB5: "micro"})
    assert font.set_production_names() == [("micro", "uni00B5")]
    assert font.ttfont.getGlyphOrder() == [".notdef", "uni00B5", "mu1"]


def test_production_names_swap() -> None:
    font = build_font(["uni0041", "A"], {0x41: "uni0041", 0xE000: "A"})
    assert dict(font.set_production_names()) == {"uni0041": "A", "A": "uniE000"}
    assert font.ttfont.getBestCmap() == {0x41: "A", 0xE000: "uniE000"}


def test_production_names_keep_uvs_and_symbol_subtables() -> None:
    font = build_font(
        ["A", "A.var", "uni0042"], {0x41: "A", 0x42: "uni0042"}, uvs=[(0x41, 0xFE00, "A.var")]
    )
    font.set_production_names()
    uvs = font.ttfont["cmap"].getcmap(0, 5)
    assert uvs is not None
    assert uvs.uvsDict == {0xFE00: [(0x41, "A.var")]}

    font = build_font(["A", "uni0042"], {0x41: "A", 0x42: "uni0042"}, symbol=True)
    font.set_production_names()
    assert [(t.platformID, t.platEncID) for t in font.ttfont["cmap"].tables] == [(3, 0)]
    assert font.ttfont["cmap"].getcmap(3, 0).cmap == {0xF041: "A", 0xF042: "B"}


@pytest.mark.parametrize("preload", ["hmtx", "glyf", "GSUB", "GPOS", "GDEF"])
def test_rename_with_loaded_tables(ttf_path: Path, preload: str) -> None:
    """Renaming used to fail on save if a table keyed by glyph name was already loaded."""
    original = TTFont(ttf_path)
    with Font(ttf_path) as font:
        _ = font.ttfont[preload]
        assert font.set_production_names()
        result = saved(font)
    for tag in ("cmap", "hmtx", "GSUB", "GPOS", "GDEF"):
        assert result[tag].compile(result) == original[tag].compile(original), tag


def test_production_names_on_real_fonts(ttf_path: Path, otf_path: Path) -> None:
    for path in (ttf_path, otf_path):
        with Font(path) as font:
            before = font.ttfont.getBestCmap()
            renamed = dict(font.set_production_names())
            assert renamed["Delta"] == "uni2206"
            assert renamed["mu"] == "uni00B5"
            assert {cp: renamed.get(n, n) for cp, n in before.items()} == font.ttfont.getBestCmap()
            buf = BytesIO()
            font.save(buf)
            buf.seek(0)
        with Font(buf) as font:
            assert font.set_production_names() == []
            assert not font.is_modified


def test_production_names_skip_fonts_without_glyph_names() -> None:
    font = build_font(["uni0042"], {0x42: "uni0042"}, post_format=3.0)
    assert font.ttfont["post"].formatType == 3.0
    assert font.set_production_names() == []
    assert not font.is_modified


def test_cmap_wrapper_follows_rebuild() -> None:
    """After a rebuild, the cmap wrapper used to keep the old, detached table."""
    font = build_font(["space", "uni0042"], {0x20: "space"})
    font.t_cmap.rebuild_character_map()
    assert font.t_cmap.table is font.ttfont["cmap"]
    font.t_cmap.add_missing_nbsp()
    assert font.ttfont.getBestCmap()[0xA0] == "space"


def test_rebuild_symbol_font_raises() -> None:
    font = build_font(["A", "uni0043"], {0x41: "A"}, symbol=True)
    with pytest.raises(ValueError, match="symbol"):
        font.t_cmap.rebuild_character_map()


def test_rebuild_keeps_uvs() -> None:
    font = build_font(["A", "A.var", "uni0042"], {0x41: "A"}, uvs=[(0x41, 0xFE00, "A.var")])
    remapped, _ = font.t_cmap.rebuild_character_map()
    assert remapped == [(0x42, "uni0042")]
    assert font.ttfont["cmap"].getcmap(0, 5) is not None


@pytest.mark.parametrize(
    ("name", "codepoint"),
    [("nonmarkingreturn", 0x0D), ("division", None), ("dash", None), ("divisionslash", 0x2215)],
)
def test_ambiguous_aliases(name: str, codepoint: int | None) -> None:
    assert codepoint_from_glyph_name(name) == codepoint


def test_production_names_store_names() -> None:
    font = build_font(["uni2206", "uni0042"], {0x2206: "uni2206", 0x42: "uni0042"}, post_format=3.0)
    # Without stored names, fontTools derives them from the cmap with the AGL.
    assert font.ttfont.getGlyphOrder() == [".notdef", "Delta", "B"]
    assert font.set_production_names(store_names=True) == [("Delta", "uni2206")]
    result = saved(font)
    assert result["post"].formatType == 2.0
    assert result.getGlyphOrder() == [".notdef", "uni2206", "B"]


def test_sort_glyphs_in_memory() -> None:
    """Sorting used to read the font file, ignoring unsaved changes and fonts without a file."""
    font = build_font(["C", "B", "A"], {0x43: "C", 0x42: "B", 0x41: "A"})
    font.rename_glyph("A", "zzz")
    assert font.sort_glyphs(sort_by="unicode")
    assert font.ttfont.getGlyphOrder() == [".notdef", "zzz", "B", "C"]
    assert font.sort_glyphs(sort_by="alphabetical")
    assert font.ttfont.getGlyphOrder() == [".notdef", "B", "C", "zzz"]
