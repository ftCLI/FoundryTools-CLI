"""``ftcli font remove-glyphs``: glob patterns and --unreachable."""

from pathlib import Path

import pytest
from click.testing import CliRunner
from fontTools.feaLib.builder import addOpenTypeFeaturesFromString
from fontTools.fontBuilder import FontBuilder
from fontTools.pens.ttGlyphPen import TTGlyphPen
from fontTools.ttLib import TTFont

from foundrytools_cli.__main__ import cli

GLYPHS = ["a", "b", "a.sc", "a.varAlt01", "b.varAlt01", "dollar.varAlt02", "dollar"]


@pytest.fixture
def font_path(tmp_path: Path) -> Path:
    """
    A font like the static instance of a variable font: the '.varAlt' glyphs were reached by the
    'rvrn' feature, which instancing removed. 'a.sc' is reached by 'smcp'.
    """
    order = [".notdef", *GLYPHS]
    pen = TTGlyphPen(None)
    pen.moveTo((0, 0))
    pen.lineTo((0, 500))
    pen.lineTo((400, 500))
    pen.closePath()
    box = pen.glyph()
    fb = FontBuilder(1000, isTTF=True)
    fb.setupGlyphOrder(order)
    fb.setupCharacterMap({0x61: "a", 0x62: "b", 0x24: "dollar"})
    fb.setupGlyf(dict.fromkeys(order, box))
    fb.setupHorizontalMetrics(dict.fromkeys(order, (500, 0)))
    fb.setupHorizontalHeader()
    fb.setupOS2()
    fb.setupPost()
    fb.setupNameTable({"familyName": "Test", "styleName": "Regular"})
    addOpenTypeFeaturesFromString(fb.font, "feature smcp { sub a by a.sc; } smcp;")
    path = tmp_path / "test.ttf"
    fb.font.save(path)
    return path


def _run(*args: object) -> None:
    result = CliRunner().invoke(cli, ["font", "remove-glyphs", *map(str, args)])
    assert result.exit_code == 0, result.output


def _glyphs(path: Path) -> set[str]:
    with TTFont(path) as font:
        return set(font.getGlyphOrder()) - {".notdef"}


def test_glob_pattern(font_path: Path, log: list[str]) -> None:
    _run(font_path, "-gn", "*.varAlt*", "-gn", "nosuch*")
    assert _glyphs(font_path) == {"a", "b", "a.sc", "dollar"}
    assert any("Removed 3 glyphs" in m for m in log)
    assert any("not found" in m and "nosuch*" in m for m in log)


def test_character_class_and_single_character(font_path: Path) -> None:
    _run(font_path, "-gn", "[ab].varAlt0?")
    assert _glyphs(font_path) == {"a", "b", "a.sc", "dollar", "dollar.varAlt02"}


def test_unreachable_alone_removes_all_unreachable_glyphs(font_path: Path) -> None:
    _run(font_path, "--unreachable")
    assert _glyphs(font_path) == {"a", "b", "a.sc", "dollar"}


def test_unreachable_filters_the_selection(font_path: Path, log: list[str]) -> None:
    _run(font_path, "-gn", "a.*", "-u")
    # a.sc is reachable from 'smcp': kept. a.varAlt01 is not: removed.
    assert _glyphs(font_path) == {"a", "b", "a.sc", "b.varAlt01", "dollar", "dollar.varAlt02"}
    assert any("reachable" in m and "a.sc" in m for m in log)


def test_no_selection_is_a_usage_error(font_path: Path) -> None:
    result = CliRunner().invoke(cli, ["font", "remove-glyphs", str(font_path)])
    assert result.exit_code == 2
