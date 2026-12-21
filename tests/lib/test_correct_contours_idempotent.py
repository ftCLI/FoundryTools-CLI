"""``correct_contours`` changes only what it corrects, and a second run finds nothing to do."""

from io import BytesIO
from pathlib import Path

import pytest
from fontTools.pens.recordingPen import RecordingPen
from fontTools.ttLib import TTFont

from foundrytools_cli.lib import Font
from foundrytools_cli.lib.outlines.pathops import _outline_key


def _drawing(font: TTFont, name: str) -> list:
    pen = RecordingPen()
    font.getGlyphSet()[name].draw(pen)
    return pen.value


def _saved(font: Font) -> Font:
    buf = BytesIO()
    font.save(buf)
    return Font(BytesIO(buf.getvalue()))


@pytest.mark.parametrize(
    "file_name",
    [
        "IBMPlexSans-Regular.otf",
        "SourceSans3-Regular.otf",
        "IBMPlexSans-Regular.ttf",
        "IBMPlexMono-Regular.ttf",
    ],
)
def test_a_second_run_changes_nothing(fonts_dir: Path, file_name: str) -> None:
    font = Font(fonts_dir / file_name)
    assert font.correct_contours()
    assert _saved(font).correct_contours() == set()


@pytest.mark.parametrize("file_name", ["IBMPlexSans-Regular.otf", "IBMPlexSans-Regular.ttf"])
def test_only_the_glyphs_that_change_are_reported(fonts_dir: Path, file_name: str) -> None:
    original = TTFont(fonts_dir / file_name)
    font = Font(fonts_dir / file_name)
    modified = font.correct_contours()
    saved = _saved(font).ttfont
    for name in modified:
        before, after = _drawing(original, name), _drawing(saved, name)
        assert _outline_key(before) != _outline_key(after), name


def test_the_key_ignores_the_start_point_and_the_order_of_the_contours() -> None:
    square = [
        ("moveTo", ((0, 0),)),
        ("lineTo", ((0, 10),)),
        ("lineTo", ((10, 10),)),
        ("lineTo", ((10, 0),)),
        ("closePath", ()),
    ]
    rotated = [
        ("moveTo", ((10, 10),)),
        ("lineTo", ((10, 0),)),
        ("lineTo", ((0, 0),)),
        ("lineTo", ((0, 10),)),
        ("lineTo", ((10, 10),)),
        ("closePath", ()),
    ]
    other = [
        ("moveTo", ((20, 0),)),
        ("lineTo", ((20, 5),)),
        ("lineTo", ((25, 0),)),
        ("closePath", ()),
    ]
    assert _outline_key(square + other) == _outline_key(other + rotated)
    # The direction counts.
    reversed_square = [
        ("moveTo", ((0, 0),)),
        ("lineTo", ((10, 0),)),
        ("lineTo", ((10, 10),)),
        ("lineTo", ((0, 10),)),
        ("closePath", ()),
    ]
    assert _outline_key(square) != _outline_key(reversed_square)


def test_the_key_draws_the_implied_on_curve_points() -> None:
    implied = [("moveTo", ((0, 0),)), ("qCurveTo", ((0, 10), (10, 10), (10, 0))), ("closePath", ())]
    drawn = [
        ("moveTo", ((0, 0),)),
        ("qCurveTo", ((0, 10), (5, 10))),
        ("qCurveTo", ((10, 10), (10, 0))),
        ("closePath", ()),
    ]
    assert _outline_key(implied) == _outline_key(drawn)
    # A contour of off-curve points only starts between the last and the first.
    only_off = [("qCurveTo", ((0, 10), (10, 10), (10, 0), (0, 0), None)), ("closePath", ())]
    assert _outline_key(only_off)
    assert _outline_key([("addComponent", ("a", (1, 0, 0, 1, 0, 0)))]) is None
