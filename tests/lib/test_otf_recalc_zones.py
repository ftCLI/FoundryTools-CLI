import logging
from pathlib import Path

import pytest
from fontTools.cffLib import FDArrayIndex, FDSelect, FontDict
from fontTools.fontBuilder import FontBuilder
from fontTools.pens.t2CharStringPen import T2CharStringPen
from fontTools.ttLib import TTFont

from foundrytools_cli.lib import Font
from foundrytools_cli.lib.app import otf_recalc_zones as m

# Bottom and top of the glyph of each character: flat glyphs sit on the zones, round glyphs
# overshoot them by 12 units (10 for the ascender).
BOUNDS: dict[str, tuple[int, int]] = {
    **dict.fromkeys("HIEFTZL", (0, 700)),
    **dict.fromkeys("OCGQS", (-12, 712)),
    **dict.fromkeys("xzvwmnr", (0, 500)),
    **dict.fromkeys("oecs", (-12, 512)),
    **dict.fromkeys("bdhkl", (0, 750)),
    "f": (0, 760),
    "pq": (-200, 500),
    "g": (-212, 512),
    "y": (-212, 500),
    **dict.fromkeys("157", (0, 650)),
    **dict.fromkeys("023689", (-12, 662)),
}
BOUNDS = {c: b for key, b in BOUNDS.items() for c in key}

EXPECTED_BLUE_VALUES = [-12, 0, 500, 512, 650, 662, 700, 712, 750, 760]
EXPECTED_OTHER_BLUES = [-212, -200]


def build_font(path: Path, chars: str, private: dict | None = None, cid: bool = False) -> Path:
    # CID-keyed fonts name their glyphs after the CID; the samples are found through the cmap.
    names = {c: f"cid{i:05d}" if cid else c for i, c in enumerate(chars, start=1)}
    glyph_order = [".notdef", *names.values()]
    charstrings = {".notdef": T2CharStringPen(600, None).getCharString()}
    for char in chars:
        bottom, top = BOUNDS[char]
        pen = T2CharStringPen(600, None)
        pen.moveTo((100, bottom))
        pen.lineTo((400, bottom))
        pen.lineTo((400, top))
        pen.lineTo((100, top))
        pen.closePath()
        charstrings[names[char]] = pen.getCharString()

    fb = FontBuilder(1000, isTTF=False)
    fb.setupGlyphOrder(glyph_order)
    fb.setupCharacterMap({ord(c): names[c] for c in chars})
    fb.setupCFF("SyntheticZones-Regular", {}, charstrings, private or {})
    fb.setupHorizontalMetrics(dict.fromkeys(glyph_order, (600, 100)))
    fb.setupHorizontalHeader(ascent=800, descent=-200)
    fb.setupNameTable({"familyName": "Synthetic Zones", "styleName": "Regular"})
    fb.setupOS2()
    fb.setupPost()
    if cid:
        _make_cid(fb.font)
    fb.save(path)
    return path


def _make_cid(ttfont: TTFont) -> None:
    """Converts a name-keyed font to a CID-keyed font with two Font DICTs; the letters use FD 1."""
    top_dict = ttfont["CFF "].cff.topDictIndex[0]
    glyph_order = ttfont.getGlyphOrder()
    top_dict.ROS = ("Adobe", "Identity", 0)
    top_dict.CIDCount = len(glyph_order)
    fd_array = FDArrayIndex()
    for name in ("Other", "Latin"):
        fd = FontDict()
        fd.FontName = f"SyntheticZones-{name}"
        fd.Private = top_dict.Private if name == "Latin" else _copy_private(top_dict.Private)
        fd_array.append(fd)
    top_dict.FDArray = fd_array
    top_dict.FDSelect = FDSelect()
    top_dict.FDSelect.format = 3
    top_dict.FDSelect.gidArray = [0] + [1] * (len(glyph_order) - 1)
    del top_dict.Private
    top_dict.rawDict.pop("Private", None)


def _copy_private(private):  # type: ignore[no-untyped-def]
    from copy import copy

    new = copy(private)
    new.rawDict = dict(private.rawDict)
    new.BlueValues = [-250, -250, 1100, 1100]
    return new


ALL_CHARS = "".join(sorted(BOUNDS))


@pytest.fixture
def font_path(tmp_path: Path) -> Path:
    return build_font(tmp_path / "zones.otf", ALL_CHARS)


def test_run_measures_flat_edges_and_overshoots(font_path: Path) -> None:
    result = m.run(Font(font_path))
    assert result.blue_values == EXPECTED_BLUE_VALUES
    assert result.other_blues == EXPECTED_OTHER_BLUES
    assert result.fd_index == 0
    zones = {z.name: z for z in result.zones}
    assert (zones["x-height"].flat, zones["x-height"].overshoot) == (500, 512)
    assert (zones["descender"].flat, zones["descender"].overshoot) == (-200, -212)


def test_run_does_not_modify_the_font(font_path: Path) -> None:
    font = Font(font_path)
    m.run(font)
    assert font.t_cff_.get_hinting_data().get("BlueValues") is None


def test_run_is_deterministic(font_path: Path) -> None:
    results = {tuple(m.run(Font(font_path)).blue_values) for _ in range(3)}
    assert len(results) == 1


def test_zone_height_is_limited_by_blue_scale(tmp_path: Path) -> None:
    # BlueScale 0.1: zones at most 9 units tall (BlueScale * height < 1).
    path = build_font(tmp_path / "f.otf", ALL_CHARS, {"BlueScale": 0.1})
    result = m.run(Font(path))
    assert result.blue_values[:4] == [-9, 0, 500, 509]
    assert result.other_blues == [-209, -200]


def test_get_max_zone_height() -> None:
    assert m.get_max_zone_height(0.0625) == 15
    assert m.get_max_zone_height(0.039625) == 25
    with pytest.raises(ValueError):
        m.get_max_zone_height(0)


def test_missing_glyphs_are_skipped(tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    path = build_font(tmp_path / "caps.otf", "HIEFTZOCGQS")
    with caplog.at_level(logging.WARNING, logger=m.logger.name):
        result = m.run(Font(path))
    assert result.blue_values == [-12, 0, 700, 712]
    assert result.other_blues == []
    assert "no sample glyph" in caplog.text


def test_missing_baseline_raises(tmp_path: Path) -> None:
    path = build_font(tmp_path / "f.otf", "157")
    with pytest.raises(ValueError, match="baseline"):
        m.run(Font(path), specs=[s for s in m.DEFAULT_ZONE_SPECS if s.name != "baseline"])


def test_existing_zones_far_from_recalculated_ones_are_kept(tmp_path: Path) -> None:
    # 560-572 is a small caps zone; 490-502 is an old x-height and -230/-218 an old descender.
    private = {"BlueValues": [-12, 0, 490, 502, 560, 572], "OtherBlues": [-230, -218]}
    path = build_font(tmp_path / "f.otf", ALL_CHARS, private)
    result = m.run(Font(path))
    assert result.kept == [(560, 572)]
    assert result.blue_values == [-12, 0, 500, 512, 560, 572, 650, 662, 700, 712, 750, 760]
    assert result.other_blues == EXPECTED_OTHER_BLUES

    replaced = m.run(Font(path), keep_existing=False)
    assert replaced.blue_values == EXPECTED_BLUE_VALUES
    assert replaced.kept == []


def test_overrides_replace_measured_zones(font_path: Path) -> None:
    result = m.run(Font(font_path), overrides={"x-height": (480, 492), "superior": (400, 410)})
    assert result.blue_values == [-12, 0, 400, 410, 480, 492, 650, 662, 700, 712, 750, 760]


def test_overlapping_zones_are_merged() -> None:
    zones = [
        m.Zone("baseline", "bottom", 0, -12),
        m.Zone("figures", "top", 700, 712),
        m.Zone("cap-height", "top", 700, 712),
        m.Zone("other", "top", 705, 715),
    ]
    blue_values, other_blues, _ = m._build_blues(zones, None, None, 1, 25, keep_existing=False)
    assert blue_values == [-12, 0, 700, 715]
    assert other_blues == []


def test_zones_closer_than_blue_fuzz_allows_are_merged_or_dropped() -> None:
    zones = [
        m.Zone("baseline", "bottom", 0, -12),
        m.Zone("a", "top", 500, 512),
        m.Zone("b", "top", 514, 530),  # 2 units from "a", too tall to merge (max 25)
        m.Zone("c", "top", 1, 2),  # overlaps the baseline zone separation
    ]
    blue_values, _, _ = m._build_blues(zones, None, None, 3, 25, keep_existing=False)
    assert blue_values == [-12, 0, 500, 512]


def test_blue_values_have_at_most_seven_pairs() -> None:
    zones = [m.Zone("baseline", "bottom", 0, -12)] + [
        m.Zone(f"z{i}", "top", 100 * i, 100 * i + 10) for i in range(1, 9)
    ]
    blue_values, _, _ = m._build_blues(zones, None, None, 1, 25, keep_existing=False)
    assert len(blue_values) == 14
    assert blue_values[:2] == [-12, 0]


def test_cid_fonts_use_the_private_dict_of_the_letters(tmp_path: Path) -> None:
    path = build_font(tmp_path / "cid.otf", ALL_CHARS, {"BlueScale": 0.1}, cid=True)
    font = Font(path)
    assert font.t_cff_.is_cid
    assert len(font.t_cff_.private_dicts) == 2
    result = m.run(font)
    assert result.fd_index == 1
    assert result.blue_values[:4] == [-9, 0, 500, 509]

    font.t_cff_.set_hinting_data(fd_index=result.fd_index, BlueValues=result.blue_values)
    out = tmp_path / "out.otf"
    font.save(out)
    with TTFont(out) as saved:
        fd_array = saved["CFF "].cff.topDictIndex[0].FDArray
        assert fd_array[1].Private.BlueValues == result.blue_values
        assert fd_array[0].Private.BlueValues == [-250, -250, 1100, 1100]


def test_fonts_without_blue_scale_get_defaults_scaled_to_the_upm(tmp_path: Path) -> None:
    path = build_font(tmp_path / "f.otf", ALL_CHARS)
    result = m.run(Font(path))
    assert (result.blue_scale, result.blue_shift) == (0.039625, 7)

    assert m.get_default_blue_values(2048) == (0.019348, 14)
    # BlueScale 0.019348 allows zones up to 51 units tall.
    assert m.get_max_zone_height(0.019348) == 51


def test_fonts_with_blue_scale_keep_it(tmp_path: Path) -> None:
    path = build_font(tmp_path / "f.otf", ALL_CHARS, {"BlueScale": 0.0625, "BlueShift": 8})
    font = Font(path)
    font.t_cff_.get_hinting_data()  # reading the values must not hide that they are set
    result = m.run(font)
    assert (result.blue_scale, result.blue_shift) == (None, None)
