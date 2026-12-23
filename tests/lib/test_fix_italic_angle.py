"""``fix italic-angle``: angles that already match the measured slant are left untouched."""

from pathlib import Path

import pytest

from foundrytools_cli.lib import Font
from foundrytools_cli.lib.app import fix_italic_angle

#: The slant measured on a real font (Clarenville Medium Italic). Its caret 259/1000 is -14.52°: the
#: two angles rounded to integers are -14 and -15, which made every run "fix" the font again.
MEASURED = -14.494949340820312


def _set_angles(font: Font, post: float, run: int, rise: int, cff: float | None = None) -> None:
    font.flags.is_italic = True
    font.ttfont["post"].italicAngle = post
    font.ttfont["hhea"].caretSlopeRun = run
    font.ttfont["hhea"].caretSlopeRise = rise
    if cff is not None:
        font.ttfont["CFF "].cff.topDictIndex[0].ItalicAngle = cff


def _fake_slant(monkeypatch: pytest.MonkeyPatch, slant: float) -> None:
    monkeypatch.setattr(Font, "calc_italic_angle", lambda self, min_slant=2.0: slant)


@pytest.mark.parametrize("font_fixture", ["ttf_path", "otf_path"])
def test_angles_across_a_rounding_boundary_pass(
    font_fixture: str, monkeypatch: pytest.MonkeyPatch, request: pytest.FixtureRequest
) -> None:
    _fake_slant(monkeypatch, MEASURED)
    path: Path = request.getfixturevalue(font_fixture)
    with Font(path) as font:
        cff = -14 if font.is_cff else None
        _set_angles(font, post=MEASURED, run=259, rise=1000, cff=cff)
        result = fix_italic_angle.run(font, italic=True)
        assert all(check["pass"] for check in result.values()), result
        assert font.ttfont["hhea"].caretSlopeRun == 259
        if font.is_cff:
            assert font.ttfont["CFF "].cff.topDictIndex[0].ItalicAngle == -14


@pytest.mark.parametrize("font_fixture", ["ttf_path", "otf_path"])
def test_a_second_run_changes_nothing(
    font_fixture: str, monkeypatch: pytest.MonkeyPatch, request: pytest.FixtureRequest
) -> None:
    _fake_slant(monkeypatch, MEASURED)
    path: Path = request.getfixturevalue(font_fixture)
    with Font(path) as font:
        first = fix_italic_angle.run(font, italic=True)
        assert not first["italic_angle"]["pass"]
        assert not first["run_rise"]["pass"]
        second = fix_italic_angle.run(font, italic=True)
        assert all(check["pass"] for check in second.values()), second


@pytest.mark.parametrize(
    ("post", "run", "cff", "failing"),
    [
        (-13.9, 259, -14, "italic_angle"),  # 0.59° off
        (MEASURED, 242, -14, "run_rise"),  # 242/1000 is -13.61°, 0.88° off
        (MEASURED, 259, -15, "cff_italic_angle"),  # 0.51° off
    ],
)
def test_angles_more_than_half_a_degree_off_are_fixed(
    otf_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    post: float,
    run: int,
    cff: float,
    failing: str,
) -> None:
    _fake_slant(monkeypatch, MEASURED)
    with Font(otf_path) as font:
        _set_angles(font, post=post, run=run, rise=1000, cff=cff)
        result = fix_italic_angle.run(font, italic=True)
        # The caret offset follows the slope, and only the slope.
        fixed = [failing, "caret_offset"] if failing == "run_rise" else [failing]
        assert [name for name, check in result.items() if not check["pass"]] == fixed


FIXTURES = Path(__file__).parent.parent / "fixtures" / "fonts"


def test_caret_offset_follows_a_slope_that_changes() -> None:
    # The font has -11 degrees, 194/1000 and an offset of -47: lost, they all come back.
    with Font(FIXTURES / "SourceSans3-It.otf") as font:
        offset = font.t_hhea.caret_offset
        _set_angles(font, post=0, run=0, rise=1)
        font.t_hhea.caret_offset = 0
        result = fix_italic_angle.run(font, italic=True)
        assert not result["caret_offset"]["pass"]
        assert font.t_hhea.caret_offset == font.t_hhea.calc_caret_offset()
        assert abs(font.t_hhea.caret_offset - offset) <= 2


def test_caret_offset_of_an_upright_font_is_zero() -> None:
    with Font(FIXTURES / "SourceSans3-Regular.otf") as font:
        _set_angles(font, post=-11, run=194, rise=1000)
        font.t_hhea.caret_offset = -47
        fix_italic_angle.run(font, italic=True)
        assert (font.t_hhea.caret_slope_run, font.t_hhea.caret_offset) == (0, 0)


def test_caret_offset_is_kept_when_the_slope_is_right() -> None:
    with Font(FIXTURES / "SourceSans3-It.otf") as font:
        font.t_hhea.caret_offset = -30
        result = fix_italic_angle.run(font, italic=True)
        assert result["caret_offset"]["pass"]
        assert font.t_hhea.caret_offset == -30
