"""``font add-extremes``: TrueType and PostScript outlines, metrics and hinting."""

from pathlib import Path

import pytest
from fontTools.ttLib import TTFont

from foundrytools_cli.lib import Font
from foundrytools_cli.lib.operations import get_operation
from foundrytools_cli.lib.outlines.extremes import _round_join

from .outline_samples import missing_extrema, slanted_otf, slanted_ttf


def _outline_offsets(font: TTFont) -> dict[str, int]:
    """xMin - lsb of each glyph with contours: where the rasterizer places the outline."""
    glyf = font["glyf"]
    offsets = {}
    for name in font.getGlyphOrder():
        glyph = glyf[name]
        glyph.recalcBounds(glyf)
        if glyph.numberOfContours:
            offsets[name] = glyph.xMin - font["hmtx"][name][1]
    return offsets


def _implied_points(font: TTFont, names: set[str]) -> int:
    glyf = font["glyf"]
    implied = 0
    for name in names:
        _, ends, flags = glyf[name].getCoordinates(glyf)
        start = 0
        for end in ends:
            contour = [flags[i] & 1 for i in range(start, end + 1)]
            implied += sum(1 for i in range(len(contour)) if not contour[i] and not contour[i - 1])
            start = end + 1
    return implied


def test_ttf_extrema_metrics_and_implied_points(fonts_dir: Path, tmp_path: Path) -> None:
    slanted = slanted_ttf(fonts_dir / "IBMPlexSans-Regular.ttf", tmp_path / "slanted.ttf")
    before = TTFont(slanted)
    assert missing_extrema(before) > 1000
    with Font(slanted) as font:
        modified = font.add_extremes()
        font.save(tmp_path / "out.ttf")
    after = TTFont(tmp_path / "out.ttf")
    assert missing_extrema(after) == 0
    # No glyph moves: the lsb follows the new xMin, composite glyphs included.
    assert _outline_offsets(after) == _outline_offsets(before)
    # Curves without missing extrema keep their implied on-curve points.
    assert _implied_points(after, modified) > 0.5 * _implied_points(before, modified)


def test_ttf_implied_extremum_becomes_explicit(fonts_dir: Path) -> None:
    with Font(fonts_dir / "IBMPlexSans-Regular.ttf") as font:
        glyf = font.ttfont["glyf"]
        points = len(glyf["uni04A9"].getCoordinates(glyf)[0])
        assert font.add_extremes() == {"uni04A9", "uni20B5"}
        assert len(glyf["uni04A9"].getCoordinates(glyf)[0]) == points + 1


@pytest.mark.parametrize(("keep_hinting", "other_glyph_hinted"), [(False, False), (True, True)])
def test_ttf_hinting(fonts_dir: Path, keep_hinting: bool, other_glyph_hinted: bool) -> None:
    with Font(fonts_dir / "IBMPlexSans-Regular.ttf") as font:
        glyf = font.ttfont["glyf"]
        assert glyf["H"].program.getBytecode()
        result = get_operation("font.add-extremes")(font, keep_hinting=keep_hinting)
        assert result.modified
        assert not glyf["uni04A9"].program.getBytecode()
        assert bool(glyf["H"].program.getBytecode()) is other_glyph_hinted
        assert "hint the font again" in str(result.messages[-1])


def test_otf_extrema(fonts_dir: Path, tmp_path: Path) -> None:
    slanted = slanted_otf(fonts_dir / "IBMPlexSans-Regular.otf", tmp_path / "slanted.otf")
    assert missing_extrema(TTFont(slanted)) > 1000
    with Font(slanted) as font:
        result = get_operation("font.add-extremes")(font, keep_hinting=False)
        assert result.modified
        assert missing_extrema(font.ttfont) == 0


def test_well_formed_fonts_unchanged(fonts_dir: Path) -> None:
    for name in ("IBMPlexSans-Regular.otf", "IBMPlexMono-Regular.ttf", "TestSymbol.ttf"):
        with Font(fonts_dir / name) as font:
            result = get_operation("font.add-extremes")(font, keep_hinting=False)
            assert not result.modified
            assert str(result.messages[0]) == "No glyphs were modified"


def test_round_join() -> None:
    # A half is rounded toward the extremum on its axis, normally elsewhere.
    assert _round_join((119.5, 202.5), (0, 118.9)) == (119, 203)
    assert _round_join((119.5, 202.5), (0, 120.2)) == (120, 203)
    assert _round_join((119.5, 202.5), None) == (120, 203)
