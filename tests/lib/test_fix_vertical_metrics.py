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


def test_measure_sources(ttf_path: Path) -> None:
    measure = _measure(ttf_path)
    assert measure.ascender_source == vm.Source("uni1EAE", ttf_path)
    assert measure.descender_source == vm.Source("g", ttf_path)
    assert measure.y_max_source == vm.Source("Aringacute", ttf_path)
    assert measure.y_min_source == vm.Source("kcommaaccent", ttf_path)
    assert vm.sources(measure) == (
        "ascender uni1EAE in test.ttf, descender g in test.ttf, "
        "top Aringacute in test.ttf, bottom kcommaaccent in test.ttf"
    )


def test_merge_keeps_the_source_of_each_extreme(ttf_path: Path, vf_path: Path) -> None:
    plex, test_vf = _measure(ttf_path), _measure(vf_path)
    family = test_vf.merge(plex)
    assert family.y_max_source == plex.y_max_source
    assert family.ascender_source == plex.ascender_source  # TestVF has no reference glyph
    assert plex.merge(plex).y_max_source == plex.y_max_source


def test_source_of_a_variable_instance() -> None:
    source = vm.Source("Aring", Path("Font-VF.ttf"), (("wght", 900.0),), "Black")
    assert source.describe() == "Aring in Font-VF.ttf (Black)"
    corner = vm.Source("Aring", Path("Font-VF.ttf"), (("wght", 900.0), ("wdth", 75.0)))
    assert corner.describe() == "Aring in Font-VF.ttf (wght 900, wdth 75)"


def test_preview_does_not_change_the_font(vf_path: Path) -> None:
    with Font(vf_path) as font:
        result = vm.preview(font, vm.measure(font))
        assert result.modified
        assert result.current == vm.VerticalMetrics(800, -200, 0, 800, -200, 0, 800, 200)
        assert result.metrics == vm.VerticalMetrics(950, -250, 0, 950, -250, 0, 950, 250)
        assert result.os2_upgraded_from == 3
        assert not result.use_typo_metrics
        assert font.t_os_2.version == 3
        assert not font.t_os_2.is_modified and not font.t_hhea.is_modified
        assert vm.run(font, vm.measure(font)).metrics == result.metrics


def test_preview_of_a_font_already_fixed(ttf_path: Path) -> None:
    with Font(ttf_path) as font:
        vm.run(font, vm.measure(font))
        result = vm.preview(font, vm.measure(font))
        assert not result.modified
        assert result.current == result.metrics


def test_describe_shows_old_values_that_differ() -> None:
    new = vm.VerticalMetrics(950, -250, 0, 950, -250, 0, 950, 250)
    old = vm.VerticalMetrics(800, -200, 0, 950, -250, 0, 950, 250)
    assert new.describe() == "typo 950/-250/0, hhea 950/-250/0, win 950/250"
    assert new.describe(old) == "typo 950/-250/0 (was 800/-200/0), hhea 950/-250/0, win 950/250"


def test_notes(vf_path: Path) -> None:
    with Font(vf_path) as font:
        result = vm.preview(font, vm.measure(font), min_line_height=None)
    assert vm.notes(result) == [
        vm.Note("info", "OS/2 table upgraded from version 3 to 4"),
        vm.Note(
            "warning", "no reference glyph for the ascender, the bounding box is used", family=True
        ),
        vm.Note("warning", "line height is 70% of the em, 120%-130% is recommended", family=True),
    ]
