import logging
from pathlib import Path
from typing import Any

import pytest
from fontTools.ttLib import TTFont

from foundrytools_cli.lib.app import otf_recalc_stems as m

from .conftest import BAR, STEM


def _group(width: int, count: int, *glyphs: str) -> m.StemGroup:
    return m.StemGroup(width, count, frozenset(glyphs or ("a", "b")))


def test_group_widths_with_neighbors_uses_weighted_mean() -> None:
    report = [(10, 80, ["a"]), (4, 81, ["b"]), (3, 120, ["c"])]
    groups = m._group_widths_with_neighbors(report, max_distance=1)
    # 80 and 81 form a group of 14 stems with mean (80 * 10 + 81 * 4) / 14 = 80.3.
    assert groups[0] == m.StemGroup(80, 14, frozenset({"a", "b"}))
    assert m.StemGroup(120, 3, frozenset({"c"})) in groups


def test_group_widths_with_neighbors_keeps_one_group_per_width() -> None:
    report = [(10, 62, ["a"]), (1, 61, ["b"]), (1, 63, ["c"])]
    groups = m._group_widths_with_neighbors(report, max_distance=1)
    assert [g.width for g in groups].count(62) == 1


def test_get_first_n_stems_keeps_values_five_units_apart() -> None:
    groups = [_group(80, 10), _group(83, 8), _group(120, 5)]
    assert m._get_first_n_stems(groups, 3) == [80, 120]


def test_get_first_n_stems_discards_rare_groups() -> None:
    groups = [_group(80, 100), _group(214, 2)]
    assert m._get_first_n_stems(groups, 2, min_count_ratio=0.05) == [80]
    assert m._get_first_n_stems(groups, 2) == [80, 214]


def test_get_first_n_stems_discards_values_wider_than_max_width() -> None:
    groups = [_group(48, 100), _group(245, 40), _group(60, 30)]
    assert m._get_first_n_stems(groups, 2, max_width=96) == [48, 60]
    assert m._get_first_n_stems(groups, 2) == [48, 245]


def test_get_first_n_stems_discards_values_from_a_single_glyph() -> None:
    # Source Serif 4 Subhead Regular: 222 came from a single stem of "k".
    groups = [_group(79, 6, "d", "m", "n"), _group(222, 1, "k")]
    assert m._get_first_n_stems(groups, 2, min_glyphs=2) == [79]


def test_get_first_n_stems_always_includes_the_std_value() -> None:
    # Source Sans 3 Regular: StdHW 70 with StemSnapH [67].
    groups = [_group(67, 20), _group(80, 10)]
    assert m._get_first_n_stems(groups, 2, include=70) == [70, 80]
    assert m._get_first_n_stems(groups, 1, include=70) == [70]


def test_default_samples_are_resolved_through_the_cmap(full_font: Path) -> None:
    names = m._resolve_glyph_names(full_font, m.STD_H_CODEPOINTS)
    assert names == set(m.STD_H_CHARS)


def test_run_returns_expected_values_with_samples(full_font: Path) -> None:
    result = m.run(full_font)
    assert (result.std_hw, result.std_vw) == (BAR, STEM)
    assert BAR in result.stem_snap_h
    assert STEM in result.stem_snap_v
    assert result.italic_angle == 0


def test_run_result_unpacks_as_a_tuple(full_font: Path) -> None:
    std_h, std_v, snap_h, snap_v = m.run(full_font)
    assert (std_h, std_v) == (BAR, STEM)
    assert snap_h == [BAR]
    assert snap_v == [STEM]


def test_run_without_samples_matches_samples_on_clean_font(full_font: Path) -> None:
    assert tuple(m.run(full_font, use_samples=False)) == tuple(m.run(full_font))


def test_run_with_one_stem_returns_the_std_value(full_font: Path) -> None:
    _, _, snap_h, snap_v = m.run(full_font, max_h_stems=1, max_v_stems=1)
    assert snap_h == [BAR]
    assert snap_v == [STEM]


def test_run_falls_back_to_whole_font_for_small_samples(
    small_font: Path, caplog: pytest.LogCaptureFixture
) -> None:
    with caplog.at_level(logging.WARNING, logger=m.logger.name):
        result = m.run(small_font)
    assert (result.std_hw, result.std_vw) == (BAR, STEM)
    assert "using the whole font" in caplog.text


def test_run_accepts_custom_codepoints(full_font: Path) -> None:
    codepoints = {ord(c) for c in "HELT"}
    result = m.run(
        full_font,
        std_h_codepoints=codepoints,
        std_v_codepoints=codepoints,
        snap_h_codepoints=codepoints,
        snap_v_codepoints=codepoints,
    )
    assert (result.std_hw, result.std_vw) == (BAR, STEM)


def test_run_deslants_italic_fonts(italic_font: Path, caplog: pytest.LogCaptureFixture) -> None:
    with caplog.at_level(logging.WARNING, logger=m.logger.name):
        result = m.run(italic_font)
    assert result.italic_angle == -12.0
    # The slanted stems are measured horizontally, as in the upright font.
    assert abs(result.std_vw - STEM) <= 1
    assert result.std_hw == BAR
    # StemSnapV of italic fonts contains only StdVW, and the samples were enough.
    assert result.stem_snap_v == [result.std_vw]
    assert "using the whole font" not in caplog.text


def test_run_without_deslanting_misses_italic_stems(italic_font: Path) -> None:
    with pytest.raises(ValueError, match="No vertical stems"):
        m.run(italic_font, italic_angle=0)


def test_deslant_leaves_the_original_file_untouched(italic_font: Path) -> None:
    before = italic_font.read_bytes()
    temp = m._deslant(italic_font, -12.0)
    try:
        with TTFont(temp) as font:
            assert font.getGlyphOrder() == TTFont(italic_font).getGlyphOrder()
    finally:
        temp.unlink()
    assert italic_font.read_bytes() == before


@pytest.mark.parametrize(
    "kwargs",
    [{"max_distance": -1}, {"max_h_stems": 0}, {"max_v_stems": -2}, {"max_h_stems": 13}],
)
def test_run_rejects_invalid_parameters(full_font: Path, kwargs: dict[str, Any]) -> None:
    with pytest.raises(ValueError):
        m.run(full_font, **kwargs)


def test_get_stem_snap_fills_a_larger_maximum_with_single_glyph_widths() -> None:
    # Source Sans 3 Bold, StemSnapH sample: only 115 and 124 are found in two or more glyphs.
    groups = [
        _group(124, 9, "E", "F", "H", "L", "T"),
        _group(115, 6, "e", "f", "t", "z"),
        _group(117, 4, "e", "z"),
        _group(102, 1, "B"),
        _group(109, 1, "D"),
        _group(111, 1, "P"),
        _group(129, 1, "R"),
    ]
    assert m._get_stem_snap(groups, 2, 124, "StemSnapH") == [115, 124]
    assert m._get_stem_snap(groups, 3, 124, "StemSnapH") == [102, 115, 124]
    assert m._get_stem_snap(groups, 12, 124, "StemSnapH") == [102, 109, 115, 124, 129]
