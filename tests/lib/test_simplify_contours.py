"""``font simplify-contours``: merged segments, extrema, deviation, metrics and hinting."""

import math
from pathlib import Path

import pytest
from fontTools.pens.basePen import BasePen
from fontTools.pens.recordingPen import RecordingPen
from fontTools.ttLib import TTFont

from foundrytools_cli.lib import Font
from foundrytools_cli.lib.operations import OperationError, get_operation

from .outline_samples import missing_extrema, slanted_otf, slanted_ttf


class _Sampler(BasePen):
    """Points along the outline: 32 per curve, 16 per line, by contour."""

    def __init__(self, glyph_set: object) -> None:
        super().__init__(glyph_set)
        self.contours: list[list[tuple[float, float]]] = []

    def _moveTo(self, pt: tuple) -> None:
        self.contours.append([pt])

    def _lineTo(self, pt: tuple) -> None:
        p0 = self._getCurrentPoint()
        self.contours[-1] += [
            (p0[0] + (pt[0] - p0[0]) * i / 16, p0[1] + (pt[1] - p0[1]) * i / 16)
            for i in range(1, 17)
        ]

    def _curveToOne(self, p1: tuple, p2: tuple, p3: tuple) -> None:
        p0 = self._getCurrentPoint()
        for i in range(1, 33):
            t = i / 32
            a, b, c, d = (1 - t) ** 3, 3 * (1 - t) ** 2 * t, 3 * (1 - t) * t**2, t**3
            self.contours[-1].append(
                (
                    a * p0[0] + b * p1[0] + c * p2[0] + d * p3[0],
                    a * p0[1] + b * p1[1] + c * p2[1] + d * p3[1],
                )
            )

    def _closePath(self) -> None:
        self.contours[-1].append(self.contours[-1][0])


def _distance_to_polyline(pt: tuple, segments: list[tuple[tuple, tuple]]) -> float:
    best = math.inf
    for a, b in segments:
        dx, dy = b[0] - a[0], b[1] - a[1]
        length = dx * dx + dy * dy
        t = (
            0.0
            if not length
            else max(0.0, min(1.0, ((pt[0] - a[0]) * dx + (pt[1] - a[1]) * dy) / length))
        )
        best = min(best, math.dist(pt, (a[0] + dx * t, a[1] + dy * t)))
    return best


def _deviation(font_a: TTFont, font_b: TTFont, glyph_name: str) -> float:
    """The largest distance from the outline of a glyph in one font to the other (sampled)."""
    samples = []
    for font in (font_a, font_b):
        glyph_set = font.getGlyphSet()
        sampler = _Sampler(glyph_set)
        glyph_set[glyph_name].draw(sampler)
        samples.append(sampler.contours)
    result = 0.0
    for points, other in ((samples[0], samples[1]), (samples[1], samples[0])):
        segments = [(c[i], c[i + 1]) for c in other for i in range(len(c) - 1)]
        for contour in points:
            for pt in contour[::4]:
                result = max(result, _distance_to_polyline(pt, segments))
    return result


def _point_count(font: TTFont) -> int:
    glyph_set = font.getGlyphSet()
    count = 0
    for name in font.getGlyphOrder():
        recording = RecordingPen()
        glyph_set[name].draw(recording)
        count += sum(len(a) for op, a in recording.value if op not in ("closePath", "addComponent"))
    return count


@pytest.mark.parametrize(("flavor", "maker"), [("ttf", slanted_ttf), ("otf", slanted_otf)])
def test_slanted_fonts(fonts_dir: Path, tmp_path: Path, flavor: str, maker: object) -> None:
    source = maker(fonts_dir / f"IBMPlexSans-Regular.{flavor}", tmp_path / f"slanted.{flavor}")
    before = TTFont(source)
    assert missing_extrema(before) > 1000
    with Font(source) as font:
        modified = font.simplify_contours(tolerance=1)
        font.save(tmp_path / f"out.{flavor}")
    after = TTFont(tmp_path / f"out.{flavor}")
    assert missing_extrema(after) == 0
    # TrueType: 1 unit for the merge + 1 for the conversion back to quadratic curves.
    limit = 2.0 if flavor == "ttf" else 1.2
    for name in sorted(modified)[::20]:
        assert _deviation(before, after, name) <= limit, name


@pytest.mark.parametrize("flavor", ["ttf", "otf"])
def test_well_made_fonts_get_fewer_points(fonts_dir: Path, tmp_path: Path, flavor: str) -> None:
    source = fonts_dir / f"IBMPlexSans-Regular.{flavor}"
    with Font(source) as font:
        assert font.simplify_contours(tolerance=1)
        font.save(tmp_path / f"out.{flavor}")
    assert _point_count(TTFont(tmp_path / f"out.{flavor}")) < _point_count(TTFont(source))


def test_ttf_glyphs_do_not_move(fonts_dir: Path, tmp_path: Path) -> None:
    def offsets(font: TTFont) -> dict[str, int]:
        glyf = font["glyf"]
        result = {}
        for name in font.getGlyphOrder():
            glyf[name].recalcBounds(glyf)
            if glyf[name].numberOfContours:
                result[name] = glyf[name].xMin - font["hmtx"][name][1]
        return result

    source = slanted_ttf(fonts_dir / "IBMPlexSans-Regular.ttf", tmp_path / "slanted.ttf")
    with Font(source) as font:
        font.simplify_contours()
        font.save(tmp_path / "out.ttf")
    assert offsets(TTFont(tmp_path / "out.ttf")) == offsets(TTFont(source))


@pytest.mark.parametrize(("keep_hinting", "other_glyph_hinted"), [(False, False), (True, True)])
def test_ttf_hinting(fonts_dir: Path, keep_hinting: bool, other_glyph_hinted: bool) -> None:
    with Font(fonts_dir / "IBMPlexSans-Regular.ttf") as font:
        glyf = font.ttfont["glyf"]
        result = get_operation("font.simplify-contours")(font, keep_hinting=keep_hinting)
        assert result.modified
        assert "O" in result.messages[0].items
        assert not glyf["O"].program.getBytecode()
        assert bool(glyf["H"].program.getBytecode()) is other_glyph_hinted
        assert "hint the font again" in str(result.messages[-1])


def test_tolerance_range() -> None:
    with pytest.raises(OperationError):
        get_operation("font.simplify-contours").bind(tolerance=0)
