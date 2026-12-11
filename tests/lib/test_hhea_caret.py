"""``HheaTable`` caret calculations; ``calc_caret_offset`` is a port of makeotf's method."""

from pathlib import Path

import pytest
from fontTools.pens.ttGlyphPen import TTGlyphPen

from foundrytools_cli.lib import Font
from foundrytools_cli.lib.core.tables.hhea import CARET_OFFSET_CODEPOINTS

# Values computed by makeotf (afdko 4.0.3) on IBM Plex Sans Regular with the italic angle changed,
# through the old ``tx -t1`` + ``makeotf`` implementation.
MAKEOTF_VALUES = [(-12.0, -74), (-7.5, -46), (10.0, 62)]


@pytest.mark.parametrize(("italic_angle", "expected"), MAKEOTF_VALUES)
@pytest.mark.parametrize("font_fixture", ["otf_path", "ttf_path"])
def test_caret_offset_matches_makeotf(
    font_fixture: str, italic_angle: float, expected: int, request: pytest.FixtureRequest
) -> None:
    # Same result on CFF fonts. On TrueType fonts it can differ by 1 unit: tx merged some
    # quadratic curves into one cubic and dropped implied on-curve points that are measured here.
    tolerance = 0 if font_fixture == "otf_path" else 1
    path: Path = request.getfixturevalue(font_fixture)
    with Font(path) as font:
        font.ttfont["post"].italicAngle = italic_angle
        assert abs(font.t_hhea.calc_caret_offset() - expected) <= tolerance


def test_caret_offset_takes_the_angle_as_argument(otf_path: Path) -> None:
    with Font(otf_path) as font:
        assert font.ttfont["post"].italicAngle == 0
        assert font.t_hhea.calc_caret_offset() == 0
        assert font.t_hhea.calc_caret_offset(-12.0) == -74


def test_caret_offset_without_measured_glyph_is_zero(ttf_path: Path) -> None:
    with Font(ttf_path) as font:
        for table in font.ttfont["cmap"].tables:
            for codepoint in CARET_OFFSET_CODEPOINTS:
                table.cmap.pop(codepoint, None)
        assert font.t_hhea.calc_caret_offset(-12.0) == 0


def test_caret_offset_of_empty_glyph_is_zero(ttf_path: Path) -> None:
    with Font(ttf_path) as font:
        glyph_name = font.ttfont.getBestCmap()[0x004F]
        font.ttfont["glyf"][glyph_name] = TTGlyphPen(None).glyph()
        assert font.t_hhea.calc_caret_offset(-12.0) == 0


def test_caret_offset_calculation_does_not_change_the_font(otf_path: Path) -> None:
    with Font(otf_path) as font:
        before = font.t_hhea.caret_offset
        font.t_hhea.calc_caret_offset(-12.0)
        assert font.t_hhea.caret_offset == before
        assert not font.t_hhea.is_modified


def test_caret_slope_run_uses_the_given_angle(otf_path: Path) -> None:
    with Font(otf_path) as font:
        assert font.ttfont["post"].italicAngle == 0
        upm = font.ttfont["head"].unitsPerEm
        assert font.t_hhea.calc_caret_slope_run(-12.0) == round(0.21255656167002213 * upm)
        assert font.t_hhea.calc_caret_slope_run() == 0
        assert font.t_hhea.calc_caret_slope_rise(-12.0) == upm
