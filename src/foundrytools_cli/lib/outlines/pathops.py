import itertools
import logging
from collections.abc import Callable, Mapping

import pathops
from fontTools.cffLib import CFFFontSet
from fontTools.misc.psCharStrings import T2CharString
from fontTools.misc.roundTools import noRound, otRound
from fontTools.pens.basePen import BasePen, decomposeQuadraticSegment
from fontTools.pens.recordingPen import RecordingPen
from fontTools.pens.t2CharStringPen import T2CharStringPen
from fontTools.pens.ttGlyphPen import TTGlyphPen
from fontTools.ttLib import TTFont
from fontTools.ttLib.tables import _g_l_y_f, _h_m_t_x
from fontTools.ttLib.ttGlyphSet import _TTGlyph

from foundrytools_cli.lib.constants import T_CFF, T_GLYF, T_HMTX

_TTGlyphMapping = Mapping[str, _TTGlyph]

__all__ = ["correct_cff_contours", "correct_glyf_contours", "simplify_path"]

logger = logging.getLogger(__name__)


class CorrectContoursError(Exception):
    """Raised when an error occurs while correcting the contours of a TrueType font."""


def _skia_path_from_glyph(glyph_name: str, glyph_set: _TTGlyphMapping) -> pathops.Path:
    path = pathops.Path()
    pen = path.getPen(glyphSet=glyph_set)
    glyph_set[glyph_name].draw(pen)
    return path


def _skia_path_from_glyph_component(
    component: _g_l_y_f.GlyphComponent, glyph_set: _TTGlyphMapping
) -> pathops.Path:
    base_glyph_name, transformation = component.getComponentInfo()
    path = _skia_path_from_glyph(glyph_name=base_glyph_name, glyph_set=glyph_set)
    return path.transform(*transformation)


def _ttf_components_overlap(glyph: _g_l_y_f.Glyph, glyph_set: _TTGlyphMapping) -> bool:
    if not glyph.isComposite():
        raise ValueError("This method only works with TrueType composite glyphs")
    if len(glyph.components) < 2:
        return False

    component_paths = {}

    def _get_nth_component_path(index: int) -> pathops.Path:
        if index not in component_paths:
            component_paths[index] = _skia_path_from_glyph_component(
                glyph.components[index], glyph_set
            )
        return component_paths[index]

    return any(
        pathops.op(
            _get_nth_component_path(i),
            _get_nth_component_path(j),
            pathops.PathOp.INTERSECTION,
            clockwise=True,  # type: ignore
            fix_winding=True,  # type: ignore
        )
        for i, j in itertools.combinations(range(len(glyph.components)), 2)
    )


def _tt_glyph_from_skia_path(path: pathops.Path) -> _g_l_y_f.Glyph:
    tt_pen = TTGlyphPen(glyphSet=None)
    path.draw(tt_pen)
    glyph = tt_pen.glyph()
    glyph.recalcBounds(glyfTable=None)
    return glyph


def _t2_width(charstring: T2CharString) -> float | None:
    # https://github.com/fonttools/fonttools/commit/40b525c1e3cc20b4b64004b8e3224a67adc2adf1
    # The width argument of `T2CharStringPen()` is inserted directly into the CharString
    # program, so it must be relative to Private.nominalWidthX.
    if charstring.width == charstring.private.defaultWidthX:
        return None
    return charstring.width - charstring.private.nominalWidthX


def _round_path(path: pathops.Path, rounder: Callable[[float], float] = otRound) -> pathops.Path:
    rounded_path = pathops.Path()
    for verb, points in path:
        rounded_path.add(verb, *((rounder(p[0]), rounder(p[1])) for p in points))
    return rounded_path


def _same_path(path_1: pathops.Path, path_2: pathops.Path) -> bool:
    """
    Checks if two pathops paths are the same.

    Args:
        path_1 (pathops.Path): The first path
        path_2 (pathops.Path): The second path

    Returns:
        bool: ``True`` if the paths are the same, ``False`` if the paths are different
    """

    return {tuple(c) for c in path_1.contours} == {tuple(c) for c in path_2.contours}


def _remove_tiny_paths(path: pathops.Path, min_area: float) -> pathops.Path:
    """
    Removes tiny paths from a ``pathops.Path`` object. A path is considered tiny if its area is less
    than the given minimum area (default is 25).

    :param path: The path to clean.
    :type path: pathops.Path
    :param min_area: The minimum area of a contour to be considered. Defaults to 25.
    :type min_area: int
    :return: The cleaned path.
    :rtype: pathops.Path
    """

    cleaned_path = pathops.Path()
    for contour in path.contours:
        if contour.area >= min_area:
            cleaned_path.addPath(contour)
    return cleaned_path


#: How many times a corrected glyph, once rounded to the integer coordinates the font stores, is
#: simplified again: rounding can make a new tiny overlap, which the next run would correct.
_ROUNDING_PASSES = 3

_Segment = tuple[str, tuple[tuple[float, float], ...]]


def _canonical_contour(
    start: tuple[float, float], segments: list[_Segment]
) -> tuple[_Segment, ...] | None:
    """A closed contour, from whichever of its points it starts: its smallest rotation."""
    last = segments[-1][1][-1] if segments else start
    if segments and segments[-1][0] == "lineTo" and last == start:
        # The line back to the start, drawn or implied, is the same line.
        segments = segments[:-1]
        last = segments[-1][1][-1] if segments else start
    if last != start:
        segments = [*segments, ("lineTo", (start,))]
    if not segments:
        return None
    return min(tuple(segments[i:] + segments[:i]) for i in range(len(segments)))


def _quadratic_segments(points: list[tuple[float, float]]) -> list[_Segment]:
    """The on-curve points between two off-curve points may be implied or drawn: drawn."""
    return [
        ("qCurveTo", (tuple(control), tuple(on_curve)))
        for control, on_curve in decomposeQuadraticSegment(points)
    ]


def _outline_key(value: list[tuple[str, tuple]]) -> list[tuple[_Segment, ...]] | None:
    """
    The contours of a drawing (the ``value`` of a ``RecordingPen``) in a form that doesn't depend
    on the point each contour starts at, nor on the order of the contours: two drawings with the
    same key are the same outline. The direction of the contours counts. ``None`` for a drawing
    with components.
    """
    contours: list[tuple[_Segment, ...]] = []
    start: tuple[float, float] | None = None
    segments: list[_Segment] = []
    for op, args in [*value, ("closePath", ())]:
        if op == "addComponent":
            return None
        if op in ("moveTo", "closePath", "endPath") or (op == "qCurveTo" and args[-1] is None):
            contour = _canonical_contour(start, segments) if start is not None else None
            if contour is not None:
                contours.append(contour)
            start, segments = (tuple(args[0]) if op == "moveTo" else None), []
        if op == "qCurveTo" and args[-1] is None:
            # A contour of off-curve points only: it starts between the last and the first.
            off = [tuple(pt) for pt in args[:-1]]
            start = ((off[-1][0] + off[0][0]) / 2, (off[-1][1] + off[0][1]) / 2)
            segments = _quadratic_segments([*off, start])
        elif op == "qCurveTo" and len(args) > 2:
            segments.extend(_quadratic_segments(list(args)))
        elif op not in ("moveTo", "closePath", "endPath"):
            segments.append((op, tuple(tuple(pt) for pt in args)))
    return sorted(contours)


def _recording(draw: Callable[[RecordingPen], None]) -> list[tuple[str, tuple]]:
    pen = RecordingPen()
    draw(pen)
    return pen.value


def _corrected_outline(
    path: pathops.Path,
    before: list[tuple[str, tuple]],
    glyph_name: str,
    clockwise: bool,
    min_area: float,
    build: Callable[[pathops.Path], list[tuple[str, tuple]]],
) -> list[tuple[str, tuple]] | None:
    """
    The outline a glyph gets: its path without overlaps and tiny contours, as the font stores it
    (``build``: integer coordinates, the curves of the table), or ``None`` if that is the outline
    it has (``before``), drawn from another point maybe. Rounding can make a new tiny overlap:
    the stored outline is corrected again, a few times at most, until a new run would leave it
    as it is.
    """
    simplified = simplify_path(path, glyph_name, clockwise=clockwise)
    if min_area > 0:
        simplified = _remove_tiny_paths(simplified, min_area=min_area)
    stored = build(simplified)
    if _outline_key(stored) == _outline_key(before):
        return None
    for _ in range(_ROUNDING_PASSES):
        again = pathops.Path()
        pen = again.getPen()
        for op, args in stored:
            getattr(pen, op)(*args)
        try:
            again = simplify_path(again, glyph_name, clockwise=clockwise)
        except CorrectContoursError:
            break
        if min_area > 0:
            again = _remove_tiny_paths(again, min_area=min_area)
        restored = build(again)
        if _outline_key(restored) == _outline_key(stored):
            break
        stored = restored
    return stored if _outline_key(stored) != _outline_key(before) else None


class _CharStringOutline(BasePen):  # type: ignore[misc]
    """
    A path as a CFF charstring stores it, without compiling one: the coordinates rounded and the
    quadratic curves made cubic, as ``T2CharStringPen`` does.
    """

    def __init__(self) -> None:
        super().__init__(glyphSet=None)
        self.value: list[tuple[str, tuple]] = []

    def _moveTo(self, pt: tuple[float, float]) -> None:
        self.value.append(("moveTo", (_rounded(pt),)))

    def _lineTo(self, pt: tuple[float, float]) -> None:
        self.value.append(("lineTo", (_rounded(pt),)))

    def _curveToOne(
        self, pt1: tuple[float, float], pt2: tuple[float, float], pt3: tuple[float, float]
    ) -> None:
        self.value.append(("curveTo", (_rounded(pt1), _rounded(pt2), _rounded(pt3))))

    def _closePath(self) -> None:
        self.value.append(("closePath", ()))

    def _endPath(self) -> None:
        self.value.append(("endPath", ()))


def _rounded(pt: tuple[float, float]) -> tuple[int, int]:
    return otRound(pt[0]), otRound(pt[1])


def _draw_recording(value: list[tuple[str, tuple]], pen: object) -> None:
    for op, args in value:
        getattr(pen, op)(*args)


def _correct_tt_glyph_contours(
    glyph_name: str,
    glyph_set: _TTGlyphMapping,
    glyf_table: _g_l_y_f.table__g_l_y_f,
    hmtx_table: _h_m_t_x.table__h_m_t_x,
    remove_hinting: bool = True,
    min_area: int = 25,
) -> bool:
    try:
        glyph: _g_l_y_f.Glyph = glyf_table[glyph_name]
        # decompose composite glyphs only if components overlap each other
        if glyph.numberOfContours > 0 or (
            glyph.isComposite() and _ttf_components_overlap(glyph=glyph, glyph_set=glyph_set)
        ):
            path = _skia_path_from_glyph(glyph_name, glyph_set)

            def build(simplified: pathops.Path) -> list[tuple[str, tuple]]:
                new_glyph = _tt_glyph_from_skia_path(simplified)
                return _recording(lambda pen: new_glyph.draw(pen, glyf_table))

            before = _recording(glyph_set[glyph_name].draw)
            stored = _corrected_outline(path, before, glyph_name, True, min_area, build)
            if stored is not None:
                tt_pen = TTGlyphPen(glyphSet=None)
                _draw_recording(stored, tt_pen)
                glyph = tt_pen.glyph()
                glyph.recalcBounds(glyfTable=None)
                glyf_table[glyph_name] = glyph
                width, lsb = hmtx_table[glyph_name]
                if lsb != glyph.xMin:
                    hmtx_table[glyph_name] = (width, glyph.xMin)
                return True

        if remove_hinting:
            glyph.removeHinting()
        return False
    except CorrectContoursError:
        raise
    except Exception as e:
        raise CorrectContoursError(f"Failed to correct contours of glyph {glyph_name!r}") from e


def _correct_charstring_contours(
    glyph_name: str,
    glyph_set: _TTGlyphMapping,
    cff_font_set: CFFFontSet,
    min_area: float = 25,
) -> bool:
    try:
        charstrings = cff_font_set[0].CharStrings
        charstring = charstrings[glyph_name]
        before = _recording(glyph_set[glyph_name].draw)
        path = pathops.Path()
        _draw_recording(before, path.getPen())

        def build(simplified: pathops.Path) -> list[tuple[str, tuple]]:
            pen = _CharStringOutline()
            simplified.draw(pen)
            return pen.value

        stored = _corrected_outline(path, before, glyph_name, False, min_area, build)
        if stored is not None:
            t2_pen = T2CharStringPen(width=_t2_width(charstring), glyphSet=None)
            _draw_recording(stored, t2_pen)
            charstrings[glyph_name] = t2_pen.getCharString(
                charstring.private, charstring.globalSubrs
            )
            return True

        return False
    except Exception as e:
        raise CorrectContoursError(f"Failed to correct contours of glyph {glyph_name!r}") from e


def simplify_path(path: pathops.Path, glyph_name: str, clockwise: bool) -> pathops.Path:
    """
    Simplifies a ``pathops.Path`` by removing overlaps and correcting the direction of the contours.

    :param path: The ``pathops.Path`` to simplify.
    :type path: pathops.Path
    :param glyph_name: The name of the glyph.
    :type glyph_name: str
    :param clockwise: Whether the contours should be clockwise.
    :type clockwise: bool
    :raises CorrectContoursError: If an error occurs while simplifying the path.
    :return: The simplified path.
    :rtype: pathops.Path
    """

    try:
        return pathops.simplify(path, fix_winding=True, clockwise=clockwise)  # type: ignore
    except pathops.PathOpsError:
        logger.debug("Retrying simplification of glyph %r with unrounded coordinates", glyph_name)

    path = _round_path(path, rounder=noRound)
    try:
        path = pathops.simplify(path, fix_winding=True, clockwise=clockwise)  # type: ignore
        return path
    except pathops.PathOpsError as e:
        raise CorrectContoursError(f"Failed to remove overlaps from glyph {glyph_name!r}") from e


def correct_glyf_contours(
    font: TTFont,
    remove_hinting: bool,
    ignore_errors: bool,
    min_area: int = 25,
) -> set[str]:
    """
    Corrects the contours of the given TrueType font by removing overlaps, correcting the direction
    of the contours, and removing tiny paths. The function returns the list of modified glyphs.

    :param font: The ``TTFont`` object.
    :type font: TTFont
    :param remove_hinting: Whether to remove hinting instructions.
    :type remove_hinting: bool
    :param ignore_errors: Whether to ignore errors.
    :type ignore_errors: bool
    :param min_area: The minimum area of a contour to be considered. Defaults to 25.
    :type min_area: int
    :raises CorrectContoursError: If an error occurs while correcting the contours.
    :return: The list of modified glyphs.
    :rtype: set[str]
    """
    glyph_names = font.getGlyphOrder()
    glyph_set = font.getGlyphSet()
    glyf_table = font[T_GLYF]
    hmtx_table = font[T_HMTX]

    # min_area is an area (square units) given at UPM 1000, so it scales quadratically
    min_area = min_area * (font["head"].unitsPerEm / 1000) ** 2

    # process all simple glyphs first, then composites with increasing component depth,
    # so that by the time we test for component intersections the respective base glyphs
    # have already been simplified
    glyph_names = sorted(
        glyph_names,
        key=lambda name: (
            (
                glyf_table[name].getCompositeMaxpValues(glyf_table).maxComponentDepth
                if glyf_table[name].isComposite()
                else 0
            ),
            name,
        ),
    )
    modified_glyphs = set()
    for glyph_name in glyph_names:
        try:
            if _correct_tt_glyph_contours(
                glyph_name=glyph_name,
                glyph_set=glyph_set,
                glyf_table=glyf_table,
                hmtx_table=hmtx_table,
                remove_hinting=remove_hinting,
                min_area=min_area,
            ):
                modified_glyphs.add(glyph_name)
        except CorrectContoursError as e:
            if not ignore_errors:
                raise e
            logger.warning("%s", e)

    return modified_glyphs


def correct_cff_contours(
    font: TTFont,
    remove_hinting: bool,
    ignore_errors: bool,
    remove_unused_subroutines: bool = True,
    min_area: int = 25,
) -> set[str]:
    """
    Corrects the contours of the given CFF font by removing overlaps, correcting the direction of
    the contours, and removing tiny paths. The function returns the list of modified glyphs.

    :param font: The ``TTFont`` object.
    :type font: TTFont
    :param remove_hinting: Whether to remove hinting instructions.
    :type remove_hinting: bool
    :param ignore_errors: Whether to ignore errors.
    :type ignore_errors: bool
    :param remove_unused_subroutines: Whether to remove unused subroutines. Defaults to True.
    :type remove_unused_subroutines: bool
    :param min_area: The minimum area of a contour to be considered. Defaults to 25.
    :type min_area: int
    :raises CorrectContoursError: If an error occurs while correcting the contours.
    :return: The list of modified glyphs.
    :rtype: set[str]
    """
    glyph_names = font.getGlyphOrder()
    glyph_set = font.getGlyphSet()
    cff_font_set: CFFFontSet = font[T_CFF].cff
    modified_glyphs = set()

    # min_area is an area (square units) given at UPM 1000, so it scales quadratically
    min_area = min_area * (font["head"].unitsPerEm / 1000) ** 2

    for glyph_name in glyph_names:
        try:
            if _correct_charstring_contours(
                glyph_name=glyph_name,
                glyph_set=glyph_set,
                cff_font_set=cff_font_set,
                min_area=min_area,
            ):
                modified_glyphs.add(glyph_name)
        except CorrectContoursError as e:
            if not ignore_errors:
                raise e
            logger.warning("%s", e)

    if not modified_glyphs:
        return set()

    if remove_hinting:
        cff_font_set.remove_hints()

    if remove_unused_subroutines:
        cff_font_set.remove_unused_subroutines()

    return modified_glyphs
