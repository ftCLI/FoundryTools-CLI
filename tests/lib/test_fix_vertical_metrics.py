"""Family-wide vertical metrics."""

from fractions import Fraction
from pathlib import Path

from fontTools.ttLib import TTFont
from fontTools.ttLib.scaleUpem import scale_upem

from foundrytools_cli.lib import Font
from foundrytools_cli.lib.app import fix_vertical_metrics as vm


def _measure(path: Path) -> vm.FamilyMeasure:
    with Font(path) as font:
        return vm.measure(font)


def test_measure_uses_glyphs_not_head(ttf_path: Path) -> None:
    with TTFont(ttf_path) as font:
        font["head"].yMin, font["head"].yMax = -1, 1  # stale bounding box
        font.save(ttf_path)
    measure = _measure(ttf_path)
    assert measure.y_min == Fraction(-245, 1000)
    assert measure.y_max == Fraction(1119, 1000)
    assert measure.ascender == Fraction(1061, 1000)  # Abreveacute
    assert measure.descender == Fraction(-212, 1000)


def test_gf_method(ttf_path: Path) -> None:
    with Font(ttf_path) as font:
        result = vm.run(font, vm.measure(font))
        assert result.metrics == vm.VerticalMetrics(1061, -212, 0, 1061, -212, 0, 1119, 245)
        assert result.fallbacks == []
        assert font.t_os_2.fs_selection.use_typo_metrics
        assert result.modified


def test_bbox_method(otf_path: Path) -> None:
    with Font(otf_path) as font:
        result = vm.run(font, vm.measure(font), method=vm.Method.BBOX)
        assert result.metrics == vm.VerticalMetrics(1119, -245, 0, 1119, -245, 0, 1119, 245)


def test_keep_line_height_without_use_typo_metrics(ttf_path: Path) -> None:
    # IBM Plex Sans: win 1025/275, USE_TYPO_METRICS off.
    with Font(ttf_path) as font:
        result = vm.run(font, vm.measure(font), method=vm.Method.KEEP_LINE_HEIGHT)
        assert result.metrics == vm.VerticalMetrics(1025, -275, 0, 1025, -275, 0, 1119, 275)


def test_keep_line_height_with_use_typo_metrics(ttf_path: Path) -> None:
    with Font(ttf_path) as font:
        font.t_os_2.fs_selection.use_typo_metrics = True  # typo 780/-220/300
        result = vm.run(font, vm.measure(font), method=vm.Method.KEEP_LINE_HEIGHT)
        assert result.metrics.typo_ascender == 930
        assert result.metrics.typo_descender == -370
        assert result.metrics.typo_line_gap == 0


def test_manual_values(ttf_path: Path) -> None:
    with Font(ttf_path) as font:
        result = vm.run(font, vm.measure(font), ascender=900, descender=-300, line_gap=10)
        assert result.metrics == vm.VerticalMetrics(900, -300, 10, 900, -300, 10, 1119, 300)


def test_family_with_different_upm(ttf_path: Path, tmp_path: Path) -> None:
    big = tmp_path / "big.ttf"
    with TTFont(ttf_path) as font:
        scale_upem(font, 2000)
        font.save(big)
    family = _measure(ttf_path).merge(_measure(big))
    with Font(big) as font:
        metrics, _ = vm.compute(font, family)
    assert (metrics.typo_ascender, metrics.win_ascent, metrics.win_descent) == (2122, 2238, 490)


def test_no_descenders_and_old_os2(vf_path: Path) -> None:
    # TestVF: OS/2 version 3, no glyph below the baseline, no Abreveacute or Agrave.
    with Font(vf_path) as font:
        result = vm.run(font, vm.measure(font), min_line_height=None)
        assert result.os2_upgraded_from == 3
        assert font.t_os_2.version == 4
        assert font.t_os_2.fs_selection.use_typo_metrics
        assert result.fallbacks == ["ascender"]
        assert result.metrics.typo_descender == 0
        assert result.metrics.win_descent == 0


def test_family_key(ttf_path: Path) -> None:
    with Font(ttf_path) as font:
        assert vm.family_key(font) == "IBM Plex Sans"


def test_gf_enlarges_short_line_height(vf_path: Path) -> None:
    # TestVF measures 700/0: 500 units are missing to reach 120%, split between both sides.
    with Font(vf_path) as font:
        result = vm.run(font, vm.measure(font))
        assert result.metrics == vm.VerticalMetrics(950, -250, 0, 950, -250, 0, 950, 250)
        assert result.line_height == Fraction(6, 5)


def test_gf_min_line_height_rounds_up_ascender_side(ttf_path: Path) -> None:
    # IBM Plex Sans measures 1061/-212 (1273 units); 127 are missing to reach 140%.
    with Font(ttf_path) as font:
        result = vm.run(font, vm.measure(font), min_line_height=Fraction(7, 5))
        assert result.metrics == vm.VerticalMetrics(1125, -275, 0, 1125, -275, 0, 1125, 275)


def test_min_line_height_ignored_by_other_methods(vf_path: Path) -> None:
    with Font(vf_path) as font:
        result = vm.run(font, vm.measure(font), method=vm.Method.BBOX)
        assert (result.metrics.typo_ascender, result.metrics.typo_descender) == (700, 0)
