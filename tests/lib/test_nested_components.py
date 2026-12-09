"""Tests for flattening nested components (fontspector/fontbakery ``nested_components``)."""

from collections.abc import Callable
from io import BytesIO
from pathlib import Path

import pytest
from fontTools.pens.recordingPen import DecomposingRecordingPen
from fontTools.ttLib import TTFont
from fontTools.ttLib.tables._g_l_y_f import USE_MY_METRICS, GlyphComponent

from foundrytools_cli.lib import Font
from foundrytools_cli.lib.core.tables.glyf import GlyfTable
from foundrytools_cli.lib.outlines.components import (
    find_nested_components,
    flatten_nested_components,
)


def _reload(font: TTFont) -> TTFont:
    buf = BytesIO()
    font.save(buf)
    buf.seek(0)
    return TTFont(buf)


def _outline(font: TTFont, name: str, location: dict | None) -> list:
    glyph_set = font.getGlyphSet(location=location)
    pen = DecomposingRecordingPen(glyph_set)
    glyph_set[name].draw(pen)
    return pen.value


def _assert_close(a: list, b: list, tolerance: float = 1.0) -> None:
    assert len(a) == len(b)
    for (op_a, pts_a), (op_b, pts_b) in zip(a, b, strict=True):
        assert op_a == op_b
        for pa, pb in zip(pts_a, pts_b, strict=True):
            assert abs(pa[0] - pb[0]) <= tolerance and abs(pa[1] - pb[1]) <= tolerance, (pa, pb)


@pytest.mark.parametrize("variable", [False, True])
def test_flatten_keeps_outlines(build_nested_font: Callable, variable: bool) -> None:
    font = build_nested_font(variable)
    assert find_nested_components(font) == ["Aacute.alt", "deep"]
    locations = (
        [None, {"wght": 450}, {"wght": 550}, {"wght": 625}, {"wght": 700}] if variable else [None]
    )
    names = ("Aacute.alt", "deep")
    before = [(name, loc, _outline(font, name, loc)) for name in names for loc in locations]

    flattened, skipped = flatten_nested_components(font)
    assert flattened == {"Aacute.alt", "deep"}
    assert skipped == {}

    font = _reload(font)
    assert find_nested_components(font) == []
    glyf = font["glyf"]
    assert [c.glyphName for c in glyf["deep"].components] == ["A", "acute", "acute", "A"]
    # USE_MY_METRICS follows the component that carried it in the nested glyph only if the
    # outer component had it too: "deep" took its metrics from Aacute.alt, which had none.
    assert not any(c.flags & USE_MY_METRICS for c in glyf["deep"].components)
    for name, loc, outline in before:
        _assert_close(_outline(font, name, loc), outline)


def test_point_matching_is_skipped(build_nested_font: Callable) -> None:
    font = build_nested_font(variable=False)
    glyf = font["glyf"]
    glyf["deep"].components[1].glyphName = "pointmatch"
    flattened, skipped = flatten_nested_components(font, ["deep"])
    assert "pointmatch" not in flattened
    assert "deep" in skipped
    assert "Aacute.alt" in flattened


def test_font_wrapper(build_nested_font: Callable, tmp_path: Path) -> None:
    path = tmp_path / "nested.ttf"
    build_nested_font(variable=True).save(path)
    font = Font(path)
    assert font.t_glyf.flatten_components() == ({"Aacute.alt", "deep"}, {})
    assert font.t_glyf.is_modified


def test_duplicate_components_keep_gvar_consistent(
    build_nested_font: Callable, tmp_path: Path
) -> None:
    font = build_nested_font(variable=True)
    variations = font["gvar"].variations["Aacute"]  # decompile before changing the glyph
    glyph = font["glyf"]["Aacute"]
    dup = GlyphComponent()
    dup.__dict__.update(glyph.components[1].__dict__)
    glyph.components.append(dup)
    for variation in variations:
        c = variation.coordinates
        variation.coordinates = [*c[:2], c[1], *c[2:]]
    path = tmp_path / "dup.ttf"
    _reload(font).save(path)

    wrapped = Font(path)
    assert wrapped.t_glyf.remove_duplicate_components() == {"Aacute"}
    reloaded = _reload(wrapped.ttfont)
    assert len(reloaded["glyf"]["Aacute"].components) == 2
    for variation in reloaded["gvar"].variations["Aacute"]:
        assert len(variation.coordinates) == 2 + 4
    _outline(reloaded, "Aacute", {"wght": 700})


def test_duplicate_components_with_different_deltas_are_kept(
    build_nested_font: Callable,
) -> None:
    font = build_nested_font(variable=True)
    variations = font["gvar"].variations["Aacute"]  # decompile before changing the glyph
    glyph = font["glyf"]["Aacute"]
    dup = GlyphComponent()
    dup.__dict__.update(glyph.components[1].__dict__)
    glyph.components.append(dup)
    for variation in variations:
        c = variation.coordinates
        variation.coordinates = [*c[:2], (99, 99), *c[2:]]
    font = _reload(font)
    assert GlyfTable(font).remove_duplicate_components() == set()
