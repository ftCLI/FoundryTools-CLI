"""``hhea recalc-caret-offset``: the Python port of ``calcCaretOffset`` in makeotf."""

from pathlib import Path

import pytest
from fontTools.pens.ttGlyphPen import TTGlyphPen

from foundrytools_cli.lib import Font
from foundrytools_cli.lib.app import recalc_caret_offset

# Values computed by makeotf (afdko 4.0.3) on IBM Plex Sans Regular with the italic angle changed,
# through the old ``tx -t1`` + ``makeotf`` implementation.
MAKEOTF_VALUES = [(-12.0, -74), (-7.5, -46), (10.0, 62)]


@pytest.mark.parametrize(("italic_angle", "expected"), MAKEOTF_VALUES)
@pytest.mark.parametrize("font_fixture", ["otf_path", "ttf_path"])
def test_matches_makeotf(
    font_fixture: str, italic_angle: float, expected: int, request: pytest.FixtureRequest
) -> None:
    # Same result on CFF fonts. On TrueType fonts it can differ by 1 unit: tx merged some
    # quadratic curves into one cubic and dropped implied on-curve points that are measured here.
    tolerance = 0 if font_fixture == "otf_path" else 1
    path: Path = request.getfixturevalue(font_fixture)
    with Font(path) as font:
        font.ttfont["post"].italicAngle = italic_angle
        offset = recalc_caret_offset.run(font)
        assert abs(offset - expected) <= tolerance
        assert font.t_hhea.caret_offset == offset


def test_upright_font_gets_zero(otf_path: Path) -> None:
    with Font(otf_path) as font:
        font.t_hhea.caret_offset = 12
        assert recalc_caret_offset.run(font) == 0
        assert font.t_hhea.caret_offset == 0


def test_no_measured_glyph_gets_zero(ttf_path: Path) -> None:
    with Font(ttf_path) as font:
        font.ttfont["post"].italicAngle = -12.0
        for table in font.ttfont["cmap"].tables:
            for codepoint in recalc_caret_offset.CARET_OFFSET_CODEPOINTS:
                table.cmap.pop(codepoint, None)
        assert recalc_caret_offset.calc_caret_offset(font) == 0


def test_empty_glyph_gets_zero(ttf_path: Path) -> None:
    with Font(ttf_path) as font:
        font.ttfont["post"].italicAngle = -12.0
        glyph_name = font.ttfont.getBestCmap()[0x004F]
        font.ttfont["glyf"][glyph_name] = TTGlyphPen(None).glyph()
        assert recalc_caret_offset.calc_caret_offset(font) == 0


def test_calc_does_not_change_the_font(otf_path: Path) -> None:
    with Font(otf_path) as font:
        font.ttfont["post"].italicAngle = -12.0
        before = font.t_hhea.caret_offset
        assert recalc_caret_offset.calc_caret_offset(font) == -74
        assert font.t_hhea.caret_offset == before


def test_keeps_web_flavor(otf_path: Path) -> None:
    with Font(otf_path) as font:
        font.ttfont["post"].italicAngle = -12.0
        font.to_woff2()
        assert recalc_caret_offset.run(font) == -74
        assert font.is_woff2
