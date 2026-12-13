"""
Simplify contours: merge adjacent smooth curve segments within a tolerance, keeping extrema and
corners (the merge of ``ttf2otf --simplify``, for fonts that are already TrueType or CFF).
"""

from typing import Any

import pathops
from fontTools.pens.cu2quPen import Cu2QuPen
from fontTools.pens.recordingPen import RecordingPen
from fontTools.pens.roundingPen import RoundingPen
from fontTools.pens.t2CharStringPen import T2CharStringPen
from fontTools.pens.ttGlyphPen import TTGlyphPen
from fontTools.ttLib import TTFont

from foundrytools_cli.lib.constants import T_CFF, T_GLYF
from foundrytools_cli.lib.outlines.extremes import AddExtremesPen
from foundrytools_cli.lib.outlines.glyf_replace import replace_glyf_glyphs
from foundrytools_cli.lib.outlines.merge_curves import (
    _quadratic_run_to_cubics,
    merge_cubic_segments,
)

__all__ = ["simplify_cff_contours", "simplify_glyf_contours"]

# The maximum error of the conversion of the merged cubic curves back to quadratic curves.
_CU2QU_MAX_ERROR = 1.0


def _contour_recordings(glyph: Any, glyf_table: Any) -> list[list[tuple[str, tuple]]]:
    recording = RecordingPen()
    glyph.draw(recording, glyf_table)
    contours: list[list[tuple[str, tuple]]] = []
    current: list[tuple[str, tuple]] = []
    for op, args in recording.value:
        current.append((op, args))
        if op in ("closePath", "endPath"):
            contours.append(current)
            current = []
    return contours


def _missing_extrema(recording: list[tuple[str, tuple]], min_distance: float) -> int:
    pen = AddExtremesPen(RecordingPen(), tolerance=min_distance)
    for op, args in recording:
        getattr(pen, op)(*args)
    return pen.added_points


def _with_on_curve_start(recording: list[tuple[str, tuple]]) -> list[tuple[str, tuple]]:
    """
    A contour without on-curve points (a ``qCurveTo`` ending with None), drawn from one of its
    implied on-curve points instead: the same outline, which the merge can read.
    """
    if not (len(recording) == 2 and recording[0][0] == "qCurveTo" and recording[0][1][-1] is None):
        return recording
    off_curves = recording[0][1][:-1]
    start = (
        (off_curves[-1][0] + off_curves[0][0]) / 2,
        (off_curves[-1][1] + off_curves[0][1]) / 2,
    )
    return [("moveTo", (start,)), ("qCurveTo", (*off_curves, start)), recording[1]]


def _cubic_path(recording: list[tuple[str, tuple]]) -> pathops.Path:
    """
    A path of lines and cubic curves (pathops would turn on-curve points that are midpoints into
    implied points, and the merge leaves quadratic curves alone).
    """
    path = pathops.Path()
    pen = path.getPen()
    current: tuple[float, float] = (0, 0)
    for op, args in recording:
        if op == "qCurveTo":
            for c1, c2, end in _quadratic_run_to_cubics(current, args):
                pen.curveTo(c1, c2, end)
            current = args[-1]
            continue
        getattr(pen, op)(*args)
        if args:
            current = args[-1]
    return path


def _simplified_tt_contour(
    recording: list[tuple[str, tuple]], tolerance: float, min_extremum_distance: float
) -> Any | None:
    """
    The simplified contour, as a glyph with one contour, or None if it would not have fewer points
    and no extrema are missing.
    """
    path = _cubic_path(_with_on_curve_start(recording))
    merged = merge_cubic_segments(
        path, tolerance=tolerance, min_extremum_distance=min_extremum_distance
    )
    tt_pen = TTGlyphPen(None)
    merged.draw(Cu2QuPen(RoundingPen(tt_pen), _CU2QU_MAX_ERROR, reverse_direction=False))
    new = tt_pen.glyph(dropImpliedOnCurves=True)
    old_points = sum(len(args) for op, args in recording if op not in ("closePath", "endPath"))
    if new.numberOfContours != 1:
        return None
    new_points = len(new.coordinates)
    if new_points < old_points or _missing_extrema(recording, min_extremum_distance):
        return new
    return None


def simplify_glyf_contours(
    font: TTFont,
    tolerance: float = 1,
    remove_hinting: bool = True,
    min_extremum_distance: float = 1,
) -> set[str]:
    """
    Simplify the contours of the simple glyphs of a TrueType font: the quadratic curves are
    converted to cubic curves, adjacent smooth segments are merged when the result deviates from
    the outline by no more than ``tolerance`` font units (extrema and corners are kept, missing
    extrema are added), and the curves are converted back to quadratic curves (maximum error: 1
    font unit).

    A contour is replaced only if it has fewer points, or if it lacked extrema. Composite glyphs
    are not modified. The modified glyphs do not move (see
    :func:`foundrytools_cli.lib.outlines.glyf_replace.replace_glyf_glyphs`) and lose their
    instructions.

    :param font: The ``TTFont`` object.
    :param tolerance: The maximum deviation of a merge, in font units.
    :param remove_hinting: Remove the instructions of the other glyphs too, if one or more glyphs
        are modified.
    :param min_extremum_distance: A missing extremum is not added if an existing point is closer
        than this distance, in font units.
    :return: The names of the modified glyphs.
    """
    glyf_table = font[T_GLYF]
    new_glyphs = {}
    for glyph_name in font.getGlyphOrder():
        glyph = glyf_table[glyph_name]
        if glyph.isComposite() or glyph.numberOfContours <= 0:
            continue
        recordings = _contour_recordings(glyph, glyf_table)
        simplified = [
            _simplified_tt_contour(recording, tolerance, min_extremum_distance)
            for recording in recordings
        ]
        if all(contour is None for contour in simplified):
            continue
        tt_pen = TTGlyphPen(None)
        for recording, contour in zip(recordings, simplified, strict=True):
            if contour is None:
                for op, args in recording:
                    getattr(tt_pen, op)(*args)
            else:
                contour.draw(tt_pen, None)
        new_glyph = tt_pen.glyph()
        if glyph.flags and glyph.flags[0] & 0x40:  # Keep the OVERLAP_SIMPLE flag.
            new_glyph.flags[0] |= 0x40
        new_glyphs[glyph_name] = new_glyph
    if new_glyphs:
        replace_glyf_glyphs(font, new_glyphs, remove_hinting=remove_hinting)
    return set(new_glyphs)


def simplify_cff_contours(
    font: TTFont,
    tolerance: float = 1,
    remove_hinting: bool = True,
    remove_unused_subroutines: bool = True,
    min_extremum_distance: float = 1,
) -> set[str]:
    """
    Simplify the contours of the glyphs of a CFF font: adjacent smooth segments are merged when the
    result deviates from the outline by no more than ``tolerance`` font units. Extrema and corners
    are kept, and missing extrema are added. A glyph is replaced only if it has fewer points, or if
    it lacked extrema; the modified glyphs lose their hints.

    :param font: The ``TTFont`` object.
    :param tolerance: The maximum deviation of a merge, in font units.
    :param remove_hinting: Remove the hints of the other glyphs too, if one or more glyphs are
        modified.
    :param remove_unused_subroutines: Remove the subroutines that are no longer used.
    :param min_extremum_distance: A missing extremum is not added if an existing point is closer
        than this distance, in font units.
    :return: The names of the modified glyphs.
    """
    glyph_set = font.getGlyphSet()
    cff_font_set = font[T_CFF].cff
    charstrings = cff_font_set[0].CharStrings
    modified_glyphs = set()
    for glyph_name in font.getGlyphOrder():
        recording = RecordingPen()
        glyph_set[glyph_name].draw(recording)
        if not recording.value:
            continue
        path = pathops.Path()
        glyph_set[glyph_name].draw(path.getPen())
        merged = merge_cubic_segments(
            path, tolerance=tolerance, min_extremum_distance=min_extremum_distance
        )
        merged_recording = RecordingPen()
        merged.draw(RoundingPen(merged_recording))
        old_points = _point_count(recording.value)
        new_points = _point_count(merged_recording.value)
        if new_points >= old_points and not _missing_extrema(
            recording.value, min_extremum_distance
        ):
            continue
        charstring = charstrings[glyph_name]
        advance = font["hmtx"][glyph_name][0]
        private = charstring.private
        width = None if advance == private.defaultWidthX else advance - private.nominalWidthX
        t2_pen = T2CharStringPen(width=width, glyphSet=None)
        merged_recording.replay(t2_pen)
        charstrings[glyph_name] = t2_pen.getCharString(private, charstring.globalSubrs)
        modified_glyphs.add(glyph_name)

    if modified_glyphs:
        if remove_hinting:
            cff_font_set.remove_hints()
        if remove_unused_subroutines:
            cff_font_set.remove_unused_subroutines()
    return modified_glyphs


def _point_count(recording: list[tuple[str, tuple]]) -> int:
    return sum(len(args) for op, args in recording if op not in ("closePath", "endPath"))
