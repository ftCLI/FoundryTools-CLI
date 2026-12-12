import math
from array import array
from dataclasses import dataclass
from typing import Any

from fontTools.misc.arrayTools import calcIntBounds
from fontTools.misc.bezierTools import solveQuadratic, splitCubicAtT, splitQuadraticAtT
from fontTools.misc.roundTools import otRound
from fontTools.pens.basePen import BasePen
from fontTools.pens.recordingPen import RecordingPen
from fontTools.pens.t2CharStringPen import T2CharStringPen
from fontTools.ttLib import TTFont
from fontTools.ttLib.tables._g_l_y_f import GlyphCoordinates, flagOnCurve, flagOverlapSimple

from foundrytools_cli.lib.constants import T_CFF, T_GLYF, T_HMTX

__all__ = ["AddExtremesPen", "add_extremes_to_cff", "add_extremes_to_glyf"]

_EPSILON = 1e-3


def _inner_roots(roots: list[float]) -> list[float]:
    return [t for t in roots if _EPSILON < t < 1 - _EPSILON]


def _lerp(a: tuple, b: tuple, t: float) -> tuple:
    return a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t


def _point_at(points: tuple, t: float) -> tuple:
    while len(points) > 1:
        points = tuple(_lerp(points[i], points[i + 1], t) for i in range(len(points) - 1))
    return points[0]


def _filter_ts(candidates: list[tuple[float, int]], points: tuple, tolerance: float) -> list[float]:
    """
    Keeps only the extrema that are not already present within the given tolerance: those whose
    value on the extremum axis is within tolerance of an endpoint, those closer than tolerance to
    an endpoint, and those closer than tolerance to an already accepted extremum are discarded.
    """
    start, end = points[0], points[-1]
    accepted: list[tuple[float, tuple]] = []
    for t, axis in sorted(candidates):
        pt = _point_at(points, t)
        if tolerance > 0:
            if min(abs(pt[axis] - start[axis]), abs(pt[axis] - end[axis])) <= tolerance:
                continue
            if any(
                math.dist(pt, other) <= tolerance
                for other in (start, end, *(a[1] for a in accepted))
            ):
                continue
        accepted.append((t, pt))
    return [t for t, _ in accepted]


def _cubic_extrema_ts(
    p0: tuple, p1: tuple, p2: tuple, p3: tuple, tolerance: float = 0
) -> list[float]:
    candidates: list[tuple[float, int]] = []
    for axis in (0, 1):
        a = p3[axis] - 3 * p2[axis] + 3 * p1[axis] - p0[axis]
        b = 2 * (p2[axis] - 2 * p1[axis] + p0[axis])
        c = p1[axis] - p0[axis]
        candidates.extend((t, axis) for t in _inner_roots(list(solveQuadratic(a, b, c))))
    return _filter_ts(candidates, (p0, p1, p2, p3), tolerance)


def _quadratic_extrema_ts(p0: tuple, p1: tuple, p2: tuple, tolerance: float = 0) -> list[float]:
    candidates: list[tuple[float, int]] = []
    for axis in (0, 1):
        denominator = p0[axis] - 2 * p1[axis] + p2[axis]
        if denominator:
            candidates.extend(
                (t, axis) for t in _inner_roots([(p0[axis] - p1[axis]) / denominator])
            )
    return _filter_ts(candidates, (p0, p1, p2), tolerance)


class AddExtremesPen(BasePen):
    """
    A segment pen that splits curves at their horizontal and vertical extrema and draws the result
    to another pen. Quadratic curves are emitted as explicit single off-curve segments and cubic
    curves as ``curveTo`` segments, so it works for both TrueType and PostScript outlines.

    Extrema that already exist within ``tolerance`` font units (an endpoint on the extremum axis
    or a nearby point) are not added. A tolerance of 0 adds every extremum.

    Coordinates are rounded to integers, because both ``glyf`` and CFF store integer coordinates.
    """

    def __init__(self, out_pen: Any, tolerance: float = 1, round_coordinates: bool = True) -> None:
        super().__init__(None)
        self.out_pen = out_pen
        self.tolerance = tolerance
        self.round_coordinates = round_coordinates
        self.added_points = 0

    def _r(self, pt: tuple) -> tuple:
        if self.round_coordinates:
            return otRound(pt[0]), otRound(pt[1])
        return pt

    def _moveTo(self, pt: tuple) -> None:
        self.out_pen.moveTo(self._r(pt))

    def _lineTo(self, pt: tuple) -> None:
        self.out_pen.lineTo(self._r(pt))

    def _curveToOne(self, pt1: tuple, pt2: tuple, pt3: tuple) -> None:
        ts = _cubic_extrema_ts(self._getCurrentPoint(), pt1, pt2, pt3, self.tolerance)
        if not ts:
            self.out_pen.curveTo(self._r(pt1), self._r(pt2), self._r(pt3))
            return
        segments = splitCubicAtT(self._getCurrentPoint(), pt1, pt2, pt3, *ts)
        for segment in segments:
            self.out_pen.curveTo(*(self._r(p) for p in segment[1:]))
        self.added_points += len(ts)

    def _qCurveToOne(self, pt1: tuple, pt2: tuple) -> None:
        ts = _quadratic_extrema_ts(self._getCurrentPoint(), pt1, pt2, self.tolerance)
        if not ts:
            self.out_pen.qCurveTo(self._r(pt1), self._r(pt2))
            return
        segments = splitQuadraticAtT(self._getCurrentPoint(), pt1, pt2, *ts)
        for segment in segments:
            self.out_pen.qCurveTo(*(self._r(p) for p in segment[1:]))
        self.added_points += len(ts)

    def _closePath(self) -> None:
        self.out_pen.closePath()

    def _endPath(self) -> None:
        self.out_pen.endPath()


_Point = tuple[float, float]


@dataclass
class _QuadPiece:
    """A quadratic piece of a TrueType contour: one off-curve point between two on-curve points."""

    start: _Point
    control: _Point
    end: _Point
    # The parameters of the extrema to add, with their axis (0 = x, 1 = y).
    ts: list[tuple[float, int]]
    # The start/end point stands for an extremum of the piece (so it must be an explicit point):
    # the axis of the extremum and its coordinate on that axis.
    start_extremum: tuple[int, float] | None
    end_extremum: tuple[int, float] | None


def _quad_piece(start: _Point, control: _Point, end: _Point, tolerance: float) -> _QuadPiece:
    """
    The extrema of a quadratic piece: those to add as new points, and those that fall on (or within
    ``tolerance`` of) its start or end point.
    """
    piece = _QuadPiece(start, control, end, [], None, None)
    accepted: list[_Point] = []
    for axis in (0, 1):
        denominator = start[axis] - 2 * control[axis] + end[axis]
        if not denominator:
            continue
        t = (start[axis] - control[axis]) / denominator
        if not -_EPSILON <= t <= 1 + _EPSILON:
            continue
        if t <= _EPSILON:
            piece.start_extremum = (axis, start[axis])
            continue
        if t >= 1 - _EPSILON:
            piece.end_extremum = (axis, end[axis])
            continue
        pt = _point_at((start, control, end), t)
        near_start = abs(pt[axis] - start[axis]) <= tolerance or math.dist(pt, start) <= tolerance
        near_end = abs(pt[axis] - end[axis]) <= tolerance or math.dist(pt, end) <= tolerance
        if near_start or near_end:
            if near_start and (not near_end or math.dist(pt, start) <= math.dist(pt, end)):
                piece.start_extremum = (axis, pt[axis])
            else:
                piece.end_extremum = (axis, pt[axis])
            continue
        if any(math.dist(pt, other) <= tolerance for other in accepted):
            continue
        accepted.append(pt)
        piece.ts.append((t, axis))
    piece.ts.sort()
    return piece


def _midpoint(a: _Point, b: _Point) -> _Point:
    return (a[0] + b[0]) / 2, (a[1] + b[1]) / 2


def _round_point(pt: _Point) -> tuple[int, int]:
    return otRound(pt[0]), otRound(pt[1])


def _round_join(pt: _Point, extremum: tuple[int, float] | None) -> tuple[int, int]:
    """
    Round an implied on-curve point (a midpoint, so its coordinates are integers or halves) that
    becomes explicit. On the axis of an extremum it stands for, a half is rounded toward the
    extremum.
    """
    rounded = list(_round_point(pt))
    if extremum is not None:
        axis, value = extremum
        if pt[axis] % 1 == 0.5:
            rounded[axis] = math.floor(pt[axis]) if value < pt[axis] else math.ceil(pt[axis])
    return rounded[0], rounded[1]


def _explicit_joins(pieces: dict[int, _QuadPiece], count: int) -> set[int]:
    """
    The implied on-curve points to write explicitly, as the index of the off-curve point after
    them: those that are extrema, and those next to a piece that is split.
    """
    joins = set()
    for i, piece in pieces.items():
        previous = pieces.get((i - 1) % count)
        if previous is None:
            continue
        if piece.ts or previous.ts or piece.start_extremum or previous.end_extremum:
            joins.add(i)
    return joins


def _split_piece(piece: _QuadPiece) -> list[tuple[_Point, bool]]:
    """The points that replace the off-curve point of a piece split at its extrema."""
    segments = splitQuadraticAtT(piece.start, piece.control, piece.end, *(t for t, _ in piece.ts))
    ends = [_round_point(end) for _, _, end in segments[:-1]]
    result: list[tuple[_Point, bool]] = []
    for k, (_, control, _) in enumerate(segments):
        # The off-curve points next to a new extremum stay level with it after rounding.
        new_control = list(_round_point(control))
        if k > 0:
            axis = piece.ts[k - 1][1]
            new_control[axis] = ends[k - 1][axis]
        if k < len(ends):
            axis = piece.ts[k][1]
            new_control[axis] = ends[k][axis]
        result.append(((new_control[0], new_control[1]), False))
        if k < len(ends):
            result.append((ends[k], True))
    return result


def _add_extremes_to_contour(
    points: list[tuple[_Point, bool]], tolerance: float
) -> list[tuple[_Point, bool]] | None:
    """
    Add the missing extrema of a TrueType contour (a list of ``(point, on_curve)``), or return None
    if nothing changes.

    Curves without missing extrema keep their points, implied on-curve points included. An implied
    on-curve point becomes explicit when it is an extremum (instructions can only move explicit
    points) or when a neighbouring curve is split (the implied point would move otherwise).
    """
    count = len(points)
    pieces: dict[int, _QuadPiece] = {}
    for i, (pt, on_curve) in enumerate(points):
        if on_curve:
            continue
        prev_pt, prev_on = points[i - 1]
        next_pt, next_on = points[(i + 1) % count]
        start = prev_pt if prev_on else _midpoint(prev_pt, pt)
        end = next_pt if next_on else _midpoint(pt, next_pt)
        pieces[i] = _quad_piece(start, pt, end, tolerance)

    # Implied on-curve points (between off-curve points i - 1 and i) to write explicitly.
    explicit_joins = _explicit_joins(pieces, count)
    if not explicit_joins and not any(piece.ts for piece in pieces.values()):
        return None

    result: list[tuple[_Point, bool]] = []
    for i, (pt, on_curve) in enumerate(points):
        if on_curve:
            result.append((pt, True))
            continue
        piece = pieces[i]
        if i in explicit_joins:
            extremum = piece.start_extremum or pieces[(i - 1) % count].end_extremum
            result.append((_round_join(piece.start, extremum), True))
        if piece.ts:
            result.extend(_split_piece(piece))
        else:
            result.append((pt, False))
    return result


def _glyph_contours(glyph: Any, glyf_table: Any) -> list[list[tuple[_Point, bool]]]:
    coordinates, end_points, flags = glyph.getCoordinates(glyf_table)
    contours = []
    start = 0
    for end in end_points:
        contours.append(
            [(tuple(coordinates[i]), bool(flags[i] & flagOnCurve)) for i in range(start, end + 1)]
        )
        start = end + 1
    return contours


def _set_glyph_contours(glyph: Any, contours: list[list[tuple[_Point, bool]]]) -> None:
    overlap = bool(glyph.flags and glyph.flags[0] & flagOverlapSimple)
    points = [point for contour in contours for point in contour]
    glyph.coordinates = GlyphCoordinates([pt for pt, _ in points])
    glyph.flags = array("B", [flagOnCurve if on else 0 for _, on in points])
    if overlap and glyph.flags:
        glyph.flags[0] |= flagOverlapSimple
    ends, total = [], 0
    for contour in contours:
        total += len(contour)
        ends.append(total - 1)
    glyph.endPtsOfContours = ends
    glyph.numberOfContours = len(contours)


def _x_min(glyph: Any, glyf_table: Any) -> int | None:
    coordinates = glyph.getCoordinates(glyf_table)[0]
    return calcIntBounds(coordinates)[0] if len(coordinates) else None


def _component_closure(glyph_name: str, glyf_table: Any, cache: dict[str, set[str]]) -> set[str]:
    """All the glyphs a glyph uses as components, at any depth."""
    if glyph_name not in cache:
        cache[glyph_name] = set()
        glyph = glyf_table[glyph_name]
        if glyph.isComposite():
            for name in glyph.getComponentNames(glyf_table):
                cache[glyph_name] |= {name} | _component_closure(name, glyf_table, cache)
    return cache[glyph_name]


def _new_glyf_contours(
    glyf_table: Any, glyph_order: list[str], tolerance: float
) -> dict[str, list[list[tuple[_Point, bool]]]]:
    """The new contours of the simple glyphs that change."""
    new_contours: dict[str, list[list[tuple[_Point, bool]]]] = {}
    for glyph_name in glyph_order:
        glyph = glyf_table[glyph_name]
        if glyph.isComposite() or glyph.numberOfContours <= 0:
            continue
        contours = _glyph_contours(glyph, glyf_table)
        changed = [_add_extremes_to_contour(contour, tolerance) for contour in contours]
        if any(contour is not None for contour in changed):
            new_contours[glyph_name] = [
                new if new is not None else old for old, new in zip(contours, changed, strict=True)
            ]
    return new_contours


def add_extremes_to_glyf(
    font: TTFont, remove_hinting: bool = True, tolerance: float = 1
) -> set[str]:
    """
    Adds points at the horizontal and vertical extrema of the curves of the simple glyphs of a
    TrueType font. Composite glyphs are not modified.

    Curves that already have their extrema keep their points: implied on-curve points stay implied,
    unless they are extrema themselves, and then they become explicit, because hinting
    instructions can only move explicit points.

    The ``hmtx`` left side bearings of the modified glyphs, and of the composite glyphs that use
    them, follow the new ``xMin`` (the glyphs do not move). The modified glyphs lose their
    instructions, which refer to the old point numbers.

    :param font: The ``TTFont`` object.
    :type font: TTFont
    :param remove_hinting: Whether to remove the instructions of the other glyphs too, if one or
        more glyphs are modified.
    :type remove_hinting: bool
    :param tolerance: Extrema closer than this value (in font units) to an existing point are
        not added. Defaults to 1.
    :type tolerance: float
    :return: The set of modified glyph names.
    :rtype: set[str]
    """
    glyf_table = font[T_GLYF]
    hmtx_table = font[T_HMTX]
    glyph_order = font.getGlyphOrder()

    new_contours = _new_glyf_contours(glyf_table, glyph_order, tolerance)
    if not new_contours:
        return set()

    cache: dict[str, set[str]] = {}
    composites = [
        name
        for name in glyph_order
        if glyf_table[name].isComposite()
        and not _component_closure(name, glyf_table, cache).isdisjoint(new_contours)
    ]
    old_x_min = {
        name: _x_min(glyf_table[name], glyf_table) for name in [*new_contours, *composites]
    }

    for glyph_name, contours in new_contours.items():
        glyph = glyf_table[glyph_name]
        _set_glyph_contours(glyph, contours)
        glyph.removeHinting()
        glyph.recalcBounds(glyf_table)
    for glyph_name in composites:
        glyf_table[glyph_name].recalcBounds(glyf_table)

    # Keep xMin - lsb (the position of the outline) unchanged.
    for glyph_name, x_min in old_x_min.items():
        new_x_min = _x_min(glyf_table[glyph_name], glyf_table)
        if x_min is None or new_x_min is None or new_x_min == x_min:
            continue
        width, lsb = hmtx_table[glyph_name]
        hmtx_table[glyph_name] = (width, lsb + new_x_min - x_min)

    if remove_hinting:
        for glyph_name in glyph_order:
            glyf_table[glyph_name].removeHinting()

    return set(new_contours)


def add_extremes_to_cff(
    font: TTFont,
    remove_hinting: bool = True,
    remove_unused_subroutines: bool = True,
    tolerance: float = 1,
) -> set[str]:
    """
    Adds points at the horizontal and vertical extrema of the curves of the glyphs of a CFF font.

    :param font: The ``TTFont`` object.
    :type font: TTFont
    :param remove_hinting: Whether to remove hinting data if one or more glyphs are modified.
    :type remove_hinting: bool
    :param remove_unused_subroutines: Whether to remove unused subroutines if one or more glyphs
        are modified.
    :type remove_unused_subroutines: bool
    :param tolerance: Extrema closer than this value (in font units) to an existing point are
        not added. Defaults to 1.
    :type tolerance: float
    :return: The set of modified glyph names.
    :rtype: set[str]
    """
    glyph_set = font.getGlyphSet()
    cff_font_set = font[T_CFF].cff
    charstrings = cff_font_set[0].CharStrings
    modified_glyphs = set()

    for glyph_name in font.getGlyphOrder():
        charstring = charstrings[glyph_name]

        # Probe first, so unmodified glyphs keep their original charstring (hints and subroutines)
        probe_pen = AddExtremesPen(RecordingPen(), tolerance)
        glyph_set[glyph_name].draw(probe_pen)
        if not probe_pen.added_points:
            continue

        if charstring.width == charstring.private.defaultWidthX:
            width = None
        else:
            width = charstring.width - charstring.private.nominalWidthX

        t2_pen = T2CharStringPen(width=width, glyphSet=None)
        probe_pen.out_pen.replay(t2_pen)
        charstrings[glyph_name] = t2_pen.getCharString(charstring.private, charstring.globalSubrs)
        modified_glyphs.add(glyph_name)

    if modified_glyphs:
        if remove_hinting:
            cff_font_set.remove_hints()
        if remove_unused_subroutines:
            cff_font_set.remove_unused_subroutines()

    return modified_glyphs
