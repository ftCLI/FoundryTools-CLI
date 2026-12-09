import shutil
from collections.abc import Callable, Iterator
from io import BytesIO
from pathlib import Path

import pytest
from fontTools.fontBuilder import FontBuilder
from fontTools.pens.ttGlyphPen import TTGlyphPen
from fontTools.ttLib import TTFont
from fontTools.ttLib.tables._g_l_y_f import USE_MY_METRICS, Glyph, GlyphComponent
from fontTools.ttLib.tables.TupleVariation import TupleVariation

FONTS_DIR = Path(__file__).parent / "fixtures" / "fonts"


@pytest.fixture
def log() -> Iterator[list[str]]:
    """
    Capture the loguru messages: the CLI logger writes to the stderr of the process, which the
    CliRunner does not capture.
    """
    from loguru import logger

    messages: list[str] = []
    sink_id = logger.add(lambda message: messages.append(message.record["message"]), level=0)
    yield messages
    logger.remove(sink_id)


@pytest.fixture
def fonts_dir() -> Path:
    return FONTS_DIR


@pytest.fixture
def ttf_path(tmp_path: Path) -> Path:
    path = tmp_path / "test.ttf"
    shutil.copy(FONTS_DIR / "IBMPlexSans-Regular.ttf", path)
    return path


@pytest.fixture
def otf_path(tmp_path: Path) -> Path:
    path = tmp_path / "test.otf"
    shutil.copy(FONTS_DIR / "IBMPlexSans-Regular.otf", path)
    return path


@pytest.fixture
def vf_path(tmp_path: Path) -> Path:
    path = tmp_path / "TestVF.ttf"
    shutil.copy(FONTS_DIR / "TestVF.ttf", path)
    return path


# Font with nested components, for fix nested-components / duplicate-components tests.

GLYPH_ORDER = [".notdef", "A", "acute", "Aacute", "Aacute.alt", "deep", "pointmatch"]
WGHT = {"wght": (0.0, 1.0, 1.0)}
WGHT_MID = {"wght": (0.0, 0.5, 1.0)}


def _square(x0: int, y0: int, x1: int, y1: int) -> Glyph:
    pen = TTGlyphPen(None)
    pen.moveTo((x0, y0))
    pen.lineTo((x0, y1))
    pen.lineTo((x1, y1))
    pen.lineTo((x1, y0))
    pen.closePath()
    return pen.glyph()


def _composite(*components: tuple[str, int, int, list | None, int]) -> Glyph:
    glyph = Glyph()
    glyph.numberOfContours = -1
    glyph.components = []
    for name, x, y, transform, flags in components:
        component = GlyphComponent()
        component.glyphName = name
        component.x, component.y = x, y
        if transform is not None:
            component.transform = transform
        component.flags = flags
        glyph.components.append(component)
    return glyph


def _build_nested_font(variable: bool) -> TTFont:
    """Build a small font with composite glyphs nested one and two levels deep."""
    fb = FontBuilder(1000, isTTF=True)
    fb.setupGlyphOrder(GLYPH_ORDER)
    fb.setupCharacterMap({0x41: "A", 0xB4: "acute", 0xC1: "Aacute"})
    pointmatch = _composite(("A", 0, 0, None, 0), ("acute", 0, 0, None, 0))
    del pointmatch.components[1].x, pointmatch.components[1].y
    pointmatch.components[1].firstPt, pointmatch.components[1].secondPt = 1, 0
    glyphs = {
        ".notdef": _square(50, 0, 450, 700),
        "A": _square(0, 0, 500, 700),
        "acute": _square(0, 0, 100, 150),
        "Aacute": _composite(("A", 0, 0, None, USE_MY_METRICS), ("acute", 200, 750, None, 0)),
        # Nested once, with a transformed composite component.
        "Aacute.alt": _composite(
            ("Aacute", 30, -20, [[0.8, 0.2], [-0.1, 0.9]], 0),
            ("acute", 400, 900, [[0.5, 0], [0, 0.5]], 0),
        ),
        # Nested twice.
        "deep": _composite(("Aacute.alt", 100, 0, None, USE_MY_METRICS), ("A", 600, 0, None, 0)),
        "pointmatch": pointmatch,
    }
    fb.setupGlyf(glyphs)
    fb.setupHorizontalMetrics(dict.fromkeys(GLYPH_ORDER, (1200, 0)))
    fb.setupHorizontalHeader(ascent=900, descent=-200)
    fb.setupNameTable({"familyName": "Nested", "styleName": "Regular"})
    fb.setupOS2()
    fb.setupPost()
    if variable:
        fb.setupFvar([("wght", 400, 400, 700, "Weight")], [])

        def tv(axes: dict, deltas: list[tuple[int, int] | None]) -> TupleVariation:
            return TupleVariation(axes, deltas)

        phantoms = [(0, 0), (40, 0), (0, 0), (0, 0)]
        fb.setupGvar(
            {
                "A": [tv(WGHT, [(-10, 0), (-10, 20), (30, 20), (30, 0), *phantoms])],
                "acute": [tv(WGHT, [(0, 0), (0, 10), (15, 10), (15, 0), *phantoms])],
                "Aacute": [
                    tv(WGHT, [(0, 0), (20, 30), *phantoms]),
                    tv(WGHT_MID, [(0, 0), (-5, 8), *phantoms]),
                ],
                "Aacute.alt": [tv(WGHT, [(12, -6), (7, 3), *phantoms])],
                "deep": [
                    tv(WGHT, [(25, 0), (40, 0), *phantoms]),
                    tv({"wght": (0.0, 0.25, 1.0)}, [(3, 3), None, *phantoms]),
                ],
            }
        )
    buf = BytesIO()
    fb.font.save(buf)
    buf.seek(0)
    return TTFont(buf)


@pytest.fixture
def build_nested_font() -> Callable[[bool], TTFont]:
    return _build_nested_font
