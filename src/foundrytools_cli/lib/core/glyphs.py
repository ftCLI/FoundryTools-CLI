"""Glyph operations on a :class:`~foundrytools_cli.lib.core.font.Font`."""

import fnmatch
import logging
import math
import re
from collections import Counter
from collections.abc import Iterable
from io import BytesIO
from typing import TYPE_CHECKING, Any, Literal, TypedDict

from fontTools.misc.roundTools import otRound
from fontTools.pens.boundsPen import BoundsPen
from fontTools.pens.recordingPen import DecomposingRecordingPen
from fontTools.pens.statisticsPen import StatisticsPen
from fontTools.subset import Options, Subsetter
from fontTools.ttLib import TTFont

from foundrytools_cli.lib.constants import T_CMAP
from foundrytools_cli.lib.core.errors import FontError
from foundrytools_cli.lib.utils.misc import restore_flavor
from foundrytools_cli.lib.utils.unicode import (
    codepoint_from_glyph_name,
    production_name_from_codepoint,
)

if TYPE_CHECKING:
    from foundrytools_cli.lib.core.font import Font

__all__ = [
    "SUBSETTER_DEFAULTS",
    "GlyphBounds",
    "add_extremes",
    "simplify_contours",
    "calc_cap_height",
    "calc_italic_angle",
    "calc_x_height",
    "find_unreachable_glyphs",
    "match_glyph_names",
    "measure_flat_edge",
    "correct_contours",
    "desubroutinize",
    "get_glyph_bounds",
    "get_glyph_bounds_many",
    "has_stored_glyph_names",
    "store_glyph_names",
    "remove_glyphs",
    "remove_unused_glyphs",
    "rename_glyph",
    "rename_glyphs",
    "set_production_names",
    "sort_glyphs",
    "subroutinize",
]

logger = logging.getLogger(__name__)

# Characters allowed in PostScript glyph names, as in ufo2ft; at most 63 characters.
_VALID_GLYPH_NAME = re.compile(r"^[A-Za-z_][A-Za-z0-9_.]{0,62}$")

SUBSETTER_DEFAULTS = {
    "drop_tables": [],
    "passthrough_tables": True,
    "hinting_tables": ["*"],
    "layout_features": ["*"],
    "legacy_kern": True,
    "layout_closure": True,
    "layout_scripts": ["*"],
    "ignore_missing_unicodes": True,
    "hinting": True,
    "glyph_names": True,
    "legacy_cmap": True,
    "symbol_cmap": True,
    "name_IDs": ["*"],
    "name_legacy": True,
    "name_languages": ["*"],
    "retain_gids": False,
    "notdef_glyph": True,
    "notdef_outline": True,
    "recalc_bounds": True,
    "recalc_timestamp": False,
    "prune_unicode_ranges": True,
    "prune_codepage_ranges": True,
    "recalc_average_width": True,
    "recalc_max_context": True,
    "canonical_order": False,
}


class GlyphBounds(TypedDict):
    """
    A type representing the bounds of a glyph.
    """

    x_min: float
    y_min: float
    x_max: float
    y_max: float


def calc_italic_angle(font: "Font", min_slant: float = 2.0) -> float:
    """
    Calculates the italic angle of a font by measuring the slant of the glyph of 'H' (U+0048).

    :param min_slant: The minimum slant value to consider the font italic. Defaults to 2.0.
    :type min_slant: float
    :return: The italic angle of the font.
    :rtype: float
    :raises FontError: If the font has no glyph for U+0048 (or named 'H' or 'uni0048').
    """

    glyph_set = font.ttfont.getGlyphSet()
    pen = StatisticsPen(glyphset=glyph_set)
    # The glyph of U+0048 first, whatever its name, then the usual names.
    candidates = [(font.ttfont.getBestCmap() or {}).get(0x48), "H", "uni0048"]
    for g in candidates:
        if g is None or g not in glyph_set:
            continue
        glyph_set[g].draw(pen)
        italic_angle = -1 * math.degrees(math.atan(pen.slant))
        if abs(italic_angle) >= abs(min_slant):
            return italic_angle
        return 0.0
    raise FontError("The font has no glyph for 'H' (U+0048): cannot calculate the italic angle.")


#: Lowercase letters whose top is often flat at the x-height (no dots, no ascenders).
X_HEIGHT_CHARS = "xzvwyunmrpqa"
#: Capital letters whose top is often flat at the cap height.
CAP_HEIGHT_CHARS = "HIEFTZKLNMUVWXY"


def _horizontal_segments(glyph_set: Any, glyph_name: str, min_length: float) -> list[float]:
    """The heights of the straight horizontal segments of a glyph, components included."""
    pen = DecomposingRecordingPen(glyph_set)
    glyph_set[glyph_name].draw(pen)
    heights: list[float] = []
    start = current = (0.0, 0.0)

    def add_line(p0: tuple[float, float], p1: tuple[float, float]) -> None:
        if p0[1] == p1[1] and abs(p1[0] - p0[0]) >= min_length:
            heights.append(p0[1])

    for operator, args in pen.value:
        if operator == "moveTo":
            start = current = args[0]
        elif operator == "lineTo":
            add_line(current, args[0])
            current = args[0]
        elif operator in ("curveTo", "qCurveTo") and args and args[-1] is not None:
            current = args[-1]
        elif operator in ("closePath", "endPath"):
            if operator == "closePath":
                add_line(current, start)
            current = start
    return heights


def measure_flat_edge(
    font: "Font",
    chars: str,
    position: Literal["top", "bottom"] = "top",
    tolerance: int | None = None,
) -> int | None:
    """
    Measures the flat edge of some characters: the height of the straight horizontal segments at
    their top (or bottom), such as the top of the stem of 'u' or of the arms of 'x'.

    Unlike the bounding box, the flat edge leaves out overshoots: round arches, bowls and ball
    terminals end above the flat edge (below it, at the bottom) with a horizontal tangent but no
    straight segment. For each glyph, the outermost segment within ``tolerance`` of the edge of its
    bounding box is taken; the result is the most common one (ties go to the innermost).

    :param chars: The characters to measure. Characters that are not in the cmap and glyphs with
        no straight segment near their edge are ignored.
    :type chars: str
    :param position: ``"top"`` or ``"bottom"``.
    :type position: Literal["top", "bottom"]
    :param tolerance: How far from the edge of the bounding box a segment can be, in font units.
        Defaults to 3% of the units per em, more than any overshoot.
    :type tolerance: int | None
    :return: The flat edge, or ``None`` if no glyph has a straight segment near its edge.
    :rtype: int | None
    """
    upm = font.t_head.units_per_em
    if tolerance is None:
        tolerance = math.ceil(upm * 0.03)
    min_length = max(1.0, upm * 0.005)
    cmap = font.ttfont.getBestCmap() or {}
    glyph_set = font.ttfont.getGlyphSet()
    edges: list[int] = []
    for char in chars:
        glyph_name = cmap.get(ord(char))
        if glyph_name is None or glyph_name not in glyph_set:
            continue
        bounds_pen = BoundsPen(glyph_set)
        glyph_set[glyph_name].draw(bounds_pen)
        if bounds_pen.bounds is None:
            continue
        segments = _horizontal_segments(glyph_set, glyph_name, min_length)
        if position == "top":
            top = bounds_pen.bounds[3]
            near = [y for y in segments if top - tolerance <= y <= top]
            if near:
                edges.append(otRound(max(near)))
        else:
            bottom = bounds_pen.bounds[1]
            near = [y for y in segments if bottom <= y <= bottom + tolerance]
            if near:
                edges.append(otRound(min(near)))
    if not edges:
        return None
    counter = Counter(edges)
    best = max(counter.values())
    candidates = [edge for edge, count in counter.items() if count == best]
    return min(candidates) if position == "top" else max(candidates)


def _calc_height(font: "Font", chars: str, char: str) -> int:
    height = measure_flat_edge(font, chars, "top")
    if height is not None:
        return height
    glyph_name = (font.ttfont.getBestCmap() or {}).get(ord(char))
    if glyph_name is None or glyph_name not in font.ttfont.getGlyphOrder():
        raise FontError(f"The font has no glyph for '{char}' (U+{ord(char):04X})")
    return otRound(get_glyph_bounds(font, glyph_name)["y_max"])


def calc_x_height(font: "Font") -> int:
    """
    Calculates the x-height: the flat top of the lowercase letters without ascenders (see
    :func:`measure_flat_edge`), or the top of the bounding box of 'x' (U+0078) if none of them has
    a flat top.

    :return: The x-height.
    :rtype: int
    :raises FontError: If no letter has a flat top and the font has no glyph for 'x'.
    """
    return _calc_height(font, X_HEIGHT_CHARS, "x")


def calc_cap_height(font: "Font") -> int:
    """
    Calculates the cap height: the flat top of the capital letters (see :func:`measure_flat_edge`),
    or the top of the bounding box of 'H' (U+0048) if none of them has a flat top.

    :return: The cap height.
    :rtype: int
    :raises FontError: If no letter has a flat top and the font has no glyph for 'H'.
    """
    return _calc_height(font, CAP_HEIGHT_CHARS, "H")


def get_glyph_bounds(font: "Font", glyph_name: str) -> GlyphBounds:
    """
    Get the bounding box of a glyph.

    :param glyph_name: The glyph name.
    :type glyph_name: str
    :return: The bounding box of the glyph.
    :rtype: dict[str, float]
    """
    glyph_set = font.ttfont.getGlyphSet()

    if glyph_name not in glyph_set:
        raise ValueError(f"Glyph '{glyph_name}' does not exist in the font.")

    bounds_pen = BoundsPen(glyphSet=glyph_set)

    glyph_set[glyph_name].draw(bounds_pen)
    bounds = GlyphBounds(
        x_min=bounds_pen.bounds[0],
        y_min=bounds_pen.bounds[1],
        x_max=bounds_pen.bounds[2],
        y_max=bounds_pen.bounds[3],
    )

    return bounds


def get_glyph_bounds_many(font: "Font", glyph_names: set[str]) -> dict[str, GlyphBounds]:
    """
    Get the bounding box of multiple glyphs.

    :param glyph_names: A set of glyph names.
    :type glyph_names: set[str]
    :return: A dictionary of glyph names and their bounding boxes.
    :rtype: dict[str, GlyphBounds]
    """
    bounds_dict = {}

    for glyph_name in glyph_names:
        bounds_dict[glyph_name] = get_glyph_bounds(font, glyph_name)
    return bounds_dict


def correct_contours(
    font: "Font",
    remove_hinting: bool = True,
    ignore_errors: bool = True,
    remove_unused_subroutines: bool = True,
    min_area: int = 25,
) -> set[str]:
    """
    Correct the contours of a font by removing overlaps and tiny paths and correcting the
    direction of contours.

    This tool is an implementation of the ``removeOverlaps`` function in the ``fontTools``
    library to add support for correcting contours winding and removing tiny paths.

    If one or more contours are modified, the glyf or CFF table will be rebuilt.
    If no contours are modified, the font will remain unchanged and the method will return an
    empty list.

    The minimum area default value, 25, is the same as ``afdko.checkoutlinesufo``. All subpaths
    with a bounding box less than this area will be deleted. To prevent the deletion of small
    subpaths, set this value to 0.

    :param remove_hinting: If ``True``, remove hinting instructions from the font if one or more
        contours are modified. Defaults to ``True``.
    :type remove_hinting: bool
    :param ignore_errors: If ``True``, ignore skia pathops errors during the correction process.
        Defaults to ``True``.
    :type ignore_errors: bool
    :param remove_unused_subroutines: If ``True``, remove unused subroutines from the font.
        Defaults to ``True``.
    :type remove_unused_subroutines: bool
    :param min_area: The minimum area expressed in square units. Subpaths with a bounding box
        less than this area will be deleted. Defaults to 25.
    :type min_area: int
    :return: A set of glyph names that have been modified.
    :rtype: set[str]
    """
    if font.is_variable:
        raise NotImplementedError("Contour correction is not supported for variable fonts.")

    if font.is_ps:
        return font.t_cff_.correct_contours(
            remove_hinting=remove_hinting,
            ignore_errors=ignore_errors,
            remove_unused_subroutines=remove_unused_subroutines,
            min_area=min_area,
        )
    if font.is_tt:
        return font.t_glyf.correct_contours(
            remove_hinting=remove_hinting,
            ignore_errors=ignore_errors,
            min_area=min_area,
        )

    raise FontError("Unknown font type.")


def add_extremes(font: "Font", remove_hinting: bool = True, tolerance: float = 1) -> set[str]:
    """
    Add points at the horizontal and vertical extrema of the curves. Composite glyphs in
    TrueType fonts are not modified.

    The modified glyphs always lose their hinting. With ``remove_hinting``, the other glyphs lose
    it too (the glyph instructions in TrueType fonts, the hints and the hinting values of the
    Private dictionary in PostScript fonts).

    :param remove_hinting: Remove the hinting of the glyphs that are not modified too, if one or
        more glyphs are modified. Defaults to ``True``.
    :type remove_hinting: bool
    :return: A set of glyph names that have been modified.
    :rtype: set[str]
    """
    if font.is_variable:
        raise NotImplementedError("Adding extremes is not supported for variable fonts.")

    if font.is_ps:
        return font.t_cff_.add_extremes(remove_hinting=remove_hinting, tolerance=tolerance)
    if font.is_tt:
        return font.t_glyf.add_extremes(remove_hinting=remove_hinting, tolerance=tolerance)

    raise FontError("Unknown font type.")


def simplify_contours(font: "Font", tolerance: float = 1, remove_hinting: bool = True) -> set[str]:
    """
    Simplify the contours: merge adjacent smooth curve segments when the result deviates from the
    outline by no more than ``tolerance`` font units. Extrema and corners are kept, and missing
    extrema are added. A contour (TrueType) or glyph (PostScript) is replaced only if it gets fewer
    points or lacked extrema. Composite glyphs in TrueType fonts are not modified.

    TrueType curves are converted to cubic curves for the merge and back to quadratic curves
    (maximum error: 1 font unit), so the deviation can reach ``tolerance`` + 1.

    The modified glyphs always lose their hinting. With ``remove_hinting``, the other glyphs lose
    it too.

    :param tolerance: The maximum deviation of a merge, in font units. Defaults to 1.
    :type tolerance: float
    :param remove_hinting: Remove the hinting of the glyphs that are not modified too, if one or
        more glyphs are modified. Defaults to ``True``.
    :type remove_hinting: bool
    :return: The names of the modified glyphs.
    :rtype: set[str]
    """
    if font.is_variable:
        raise NotImplementedError("Simplifying contours is not supported for variable fonts.")
    if font.is_ps:
        return font.t_cff_.simplify_contours(tolerance=tolerance, remove_hinting=remove_hinting)
    if font.is_tt:
        return font.t_glyf.simplify_contours(tolerance=tolerance, remove_hinting=remove_hinting)
    raise FontError("Unknown font type.")


def remove_glyphs(
    font: "Font",
    glyph_names_to_remove: set[str] | None = None,
    glyph_ids_to_remove: set[int] | None = None,
) -> set[str]:
    """
    Removes glyphs from the font using the fontTools subsetter. GSUB rules that use them are
    removed too. Glyphs used as components of the remaining glyphs are kept.

    :param glyph_names_to_remove: A set of glyph names to remove.
    :type glyph_names_to_remove: Optional[set[str]]
    :param glyph_ids_to_remove: A set of glyph IDs to remove.
    :type glyph_ids_to_remove: Optional[set[int]]
    :return: A set of glyph names that were removed.
    :rtype: set[str]
    """
    old_glyph_order = font.ttfont.getGlyphOrder()
    if not glyph_names_to_remove and not glyph_ids_to_remove:
        raise ValueError("No glyph names or glyph IDs provided to remove.")

    glyph_names_to_remove = glyph_names_to_remove or set()

    # Convert glyph IDs to glyph names to populate the subsetter with only one parameter.
    if glyph_ids_to_remove:
        for glyph_id in glyph_ids_to_remove:
            if glyph_id < 0 or glyph_id >= len(old_glyph_order):
                continue
            glyph_names_to_remove.add(old_glyph_order[glyph_id])

    if not glyph_names_to_remove:
        return set()

    remaining_glyphs = {gn for gn in old_glyph_order if gn not in glyph_names_to_remove}
    options = Options(**SUBSETTER_DEFAULTS)
    options.recalc_timestamp = font.ttfont.recalcTimestamp
    # Without this, the subsetter keeps every glyph that a GSUB rule can reach from the remaining
    # ones, and most requested glyphs (for example 'a', reached from 'a.sc') would not be removed.
    # Glyphs used as components are still kept.
    options.layout_closure = False

    subsetter = Subsetter(options=options)
    subsetter.populate(glyphs=remaining_glyphs)
    subsetter.subset(font.ttfont)

    new_glyph_order = font.ttfont.getGlyphOrder()
    return set(old_glyph_order).difference(new_glyph_order)


#: Characters that make a glyph name a glob pattern.
_GLOB_CHARS = frozenset("*?[")


def match_glyph_names(
    glyph_order: list[str], patterns: Iterable[str]
) -> tuple[set[str], list[str]]:
    """
    Finds the glyphs whose names match some names or glob patterns.

    A pattern with ``*`` (any characters), ``?`` (one character) or ``[...]`` (one of the
    characters) matches every glyph name it fits, case-sensitively: ``*.varAlt*`` matches
    ``a.varAlt01`` and ``dollar.varAlt02``. Any other pattern is a glyph name, matched as is.

    :Example:
        >>> match_glyph_names(["a", "a.varAlt01", "b.varAlt01", "c"], ["*.varAlt01", "d"])
        ({'a.varAlt01', 'b.varAlt01'}, ['d'])

    :param glyph_order: The glyph names of the font.
    :type glyph_order: list[str]
    :param patterns: The glyph names and glob patterns.
    :type patterns: Iterable[str]
    :return: The matching glyph names, and the patterns that match no glyph.
    :rtype: tuple[set[str], list[str]]
    """
    names = set(glyph_order)
    matched: set[str] = set()
    unmatched: list[str] = []
    for pattern in patterns:
        if pattern in names:
            found = {pattern}
        elif _GLOB_CHARS.intersection(pattern):
            found = {name for name in glyph_order if fnmatch.fnmatchcase(name, pattern)}
        else:
            found = set()
        if not found:
            unmatched.append(pattern)
        matched |= found
    return matched, unmatched


def find_unreachable_glyphs(font: "Font") -> set[str]:
    """
    Finds the glyphs that are not reachable from the cmap or from the OpenType features, without
    changing the font (the glyphs that :func:`remove_unused_glyphs` would remove).

    :return: The unreachable glyph names.
    :rtype: set[str]
    """
    options = Options(**SUBSETTER_DEFAULTS)
    subsetter = Subsetter(options=options)
    subsetter.populate(unicodes=font.t_cmap.get_all_codepoints())
    buffer = BytesIO()
    font.ttfont.save(buffer, reorderTables=False)
    buffer.seek(0)
    copy = TTFont(buffer)
    old_glyph_order = copy.getGlyphOrder()
    subsetter.subset(copy)
    return set(old_glyph_order).difference(copy.getGlyphOrder())


def remove_unused_glyphs(font: "Font") -> set[str]:
    """
    Remove glyphs that are not reachable by Unicode values or by substitution rules in the font.

    Only the glyphs found by :func:`find_unreachable_glyphs` are removed (with
    :func:`remove_glyphs`): the rest of the font, such as the Macintosh ``cmap`` subtable, is
    kept as it is.

    :return: A set of glyph names that were removed.
    :rtype: set[str]
    """
    unreachable = find_unreachable_glyphs(font)
    if not unreachable:
        return set()
    return remove_glyphs(font, glyph_names_to_remove=unreachable)


def _apply_rename_map(font: "Font", rename_map: dict[str, str]) -> bool:
    """
    Rename glyphs in the font.

    The font is reloaded first, so that no table holds the old glyph names in memory (``hmtx``,
    ``glyf``, ``GSUB``, ``GPOS``... are decompiled again on access, with the new names). The
    ``cmap`` table is renamed in place: mappings are never added or removed.

    :param rename_map: A dictionary mapping old glyph names to new glyph names.
    :return: ``True`` if any glyph was renamed.
    :raises ValueError: If the new glyph names are not unique.
    """
    rename_map = {old: new for old, new in rename_map.items() if old != new}
    if not rename_map:
        return False

    new_glyph_order = [rename_map.get(n, n) for n in font.ttfont.getGlyphOrder()]
    duplicates = sorted({n for n in new_glyph_order if new_glyph_order.count(n) > 1})
    if duplicates:
        raise ValueError(f"Renaming would create duplicate glyph names: {', '.join(duplicates)}")

    font.reload()
    # Decompile the cmap with the old names before changing the glyph order: its subtables are
    # decompiled lazily, by glyph ID.
    has_cmap = T_CMAP in font.ttfont
    if has_cmap:
        cmap_table = font.t_cmap
    from ufo2ft.postProcessor import PostProcessor

    PostProcessor.rename_glyphs(otf=font.ttfont, rename_map=rename_map)
    if has_cmap:
        cmap_table.rename_glyphs(rename_map)
    return True


def rename_glyph(font: "Font", old_name: str, new_name: str) -> bool:
    """
    Rename a single glyph in the font. The ``cmap`` mappings of the glyph are kept.

    :param old_name: The old glyph name.
    :type old_name: str
    :param new_name: The new glyph name.
    :type new_name: str
    :return: ``True`` if the glyph was renamed, ``False`` otherwise.
    :rtype: bool
    """
    old_glyph_order = font.ttfont.getGlyphOrder()

    if old_name not in old_glyph_order:
        raise ValueError(f"Glyph '{old_name}' not found in the font.")

    if new_name in old_glyph_order:
        raise ValueError(f"Glyph '{new_name}' already exists in the font.")

    return _apply_rename_map(font, {old_name: new_name})


def rename_glyphs(font: "Font", new_glyph_order: list[str]) -> bool:
    """
    Rename the glyphs in the font based on the new glyph order: the glyph with index ``i`` is
    renamed to ``new_glyph_order[i]``. The ``cmap`` mappings of the glyphs are kept.

    :param new_glyph_order: The new glyph order.
    :type new_glyph_order: List[str]
    :return: ``True`` if the glyphs were renamed, ``False`` otherwise.
    :rtype: bool
    :raises ValueError: If the new names are not unique.
    """
    old_glyph_order = font.ttfont.getGlyphOrder()
    if new_glyph_order == old_glyph_order:
        return False
    rename_map = dict(zip(old_glyph_order, new_glyph_order, strict=False))
    return _apply_rename_map(font, rename_map)


def has_stored_glyph_names(font: "Font") -> bool:
    """
    Return ``True`` if the font stores glyph names: in the ``CFF`` charset, or in a ``post`` table
    that is not format 3. In a font with a format 3 ``post`` table and no ``CFF`` table, glyph
    names are not saved.

    :rtype: bool
    """
    if "CFF " in font.ttfont:
        return True
    return "post" in font.ttfont and font.ttfont["post"].formatType != 3.0


def store_glyph_names(font: "Font") -> bool:
    """
    Make a font store its glyph names: set the ``post`` table of a TrueType or CFF2 font to
    format 2. The names are the ones fontTools gives the glyphs when the font has none (derived
    from the cmap, or ``glyphXXXXX``).

    :return: ``True`` if the ``post`` table was changed, ``False`` if the font already stores its
        glyph names.
    :rtype: bool
    :raises KeyError: If the font has no ``post`` table.
    """
    if has_stored_glyph_names(font):
        return False
    if "post" not in font.ttfont:
        raise KeyError("The font has no post table")
    font.ttfont.getGlyphOrder()  # names derived while the table is still format 3
    from ufo2ft.postProcessor import PostProcessor

    PostProcessor.set_post_table_format(font.ttfont, 2.0)
    font.mark_modified()
    return True


def _from_glyph_name(name: str) -> str | None:
    """Return the production name for the codepoint a glyph name stands for, if any."""
    codepoint = codepoint_from_glyph_name(name)
    return production_name_from_codepoint(codepoint) if codepoint is not None else None


class _ProductionNamer:
    """
    Compute production names. The name of a glyph is taken, in this order, from:

    * the lowest Unicode codepoint the glyph is mapped to in the ``cmap``;
    * for names with a suffix (``a.sc``), the production name of the base glyph plus the suffix;
    * the codepoint the glyph name stands for (``eacute``, ``uni00E9``, ``u1F600``);
    * for ligatures (``f_f_i``), the production names of the components joined by ``_``.

    Glyphs whose name starts with a period (``.notdef``, ``.null``) and glyphs without Unicode
    information get no production name.
    """

    def __init__(self, glyph_order: list[str], codepoints: dict[str, list[int]]) -> None:
        self.glyph_set = set(glyph_order)
        self.codepoints = codepoints
        self.cache: dict[str, str | None] = {}

    def _part(self, name: str) -> str | None:
        """Production name of a base glyph or ligature component, in the font or not."""
        return self.name(name) if name in self.glyph_set else _from_glyph_name(name)

    def name(self, glyph_name: str) -> str | None:
        """Return the production name of ``glyph_name``, or ``None``."""
        if glyph_name not in self.cache:
            self.cache[glyph_name] = self._compute(glyph_name)
        return self.cache[glyph_name]

    def _compute(self, glyph_name: str) -> str | None:
        if glyph_name.startswith("."):
            return None
        if glyph_name in self.codepoints:
            return production_name_from_codepoint(self.codepoints[glyph_name][0])
        if "." in glyph_name:
            base, suffix = glyph_name.split(".", 1)
            base_name = self._part(base)
            return f"{base_name}.{suffix}" if base_name else _from_glyph_name(glyph_name)
        result = _from_glyph_name(glyph_name)
        if result is None and "_" in glyph_name:
            parts = [self._part(part) for part in glyph_name.split("_")]
            if all(parts):
                result = "_".join(p for p in parts if p)
        return result


def _build_production_names(font: "Font") -> dict[str, str]:
    """
    Compute the production name of each glyph that has one (see :class:`_ProductionNamer`).
    Names that are not valid PostScript glyph names are left out.

    :return: A dictionary mapping glyph names to production names.
    """
    glyph_order = font.ttfont.getGlyphOrder()
    codepoints = font.t_cmap.get_glyph_codepoints() if T_CMAP in font.ttfont else {}
    namer = _ProductionNamer(glyph_order, codepoints)
    production_names: dict[str, str] = {}
    for glyph_name in glyph_order:
        production_name = namer.name(glyph_name)
        if production_name and _VALID_GLYPH_NAME.match(production_name):
            production_names[glyph_name] = production_name
    return production_names


def _drop_conflicting_renames(
    glyph_order: list[str], candidates: dict[str, str], mapped: set[str]
) -> dict[str, str]:
    """
    Drop the renames that would create duplicate names, until all the names are unique. When
    several glyphs get the same name and only one of them is mapped in the cmap, that one is
    renamed.

    :param glyph_order: The current glyph order.
    :param candidates: The proposed renames (old name -> new name).
    :param mapped: The names of the glyphs mapped in the cmap.
    :return: The renames that can be applied.
    """
    rename_map = dict(candidates)
    while True:
        final_names: dict[str, list[str]] = {}
        for name in glyph_order:
            final_names.setdefault(rename_map.get(name, name), []).append(name)
        to_drop: list[str] = []
        for names in final_names.values():
            if len(names) < 2:
                continue
            renamed = [n for n in names if n in rename_map]
            renamed_mapped = [n for n in renamed if n in mapped]
            if len(renamed) == len(names) and len(renamed_mapped) == 1:
                to_drop.extend(n for n in renamed if n not in renamed_mapped)
            else:
                to_drop.extend(renamed)
        if not to_drop:
            return rename_map
        for name in to_drop:
            del rename_map[name]


def set_production_names(font: "Font", store_names: bool = False) -> list[tuple[str, str]]:
    """
    Set the production names for the glyphs in the font.

    Production names are computed by :class:`_ProductionNamer`: from the ``cmap`` first,
    then from suffixes, glyph names and ligature components. A glyph is not renamed if its
    production name is already used by another glyph that keeps its name, or is assigned to more
    than one glyph (if only one of them is mapped in the ``cmap``, that one is renamed); a warning
    is logged for each glyph that is not renamed. The ``cmap`` mappings are kept.

    Nothing is done if the font does not store glyph names (TrueType fonts with a format 3
    ``post`` table, see :func:`has_stored_glyph_names`), unless ``store_names`` is ``True``: then
    the ``post`` table is set to format 2 first (see :func:`store_glyph_names`).

    :param store_names: Set the ``post`` table of fonts that do not store glyph names to format 2.

    :return: A list of tuples containing the old and new glyph names.
    :rtype: List[Tuple[str, str]]
    """
    if store_names:
        store_glyph_names(font)
    if not has_stored_glyph_names(font):
        logger.warning("The font does not store glyph names (post table format 3): skipping")
        return []

    old_glyph_order: list[str] = font.ttfont.getGlyphOrder()
    candidates = {
        name: prod for name, prod in _build_production_names(font).items() if prod != name
    }

    mapped = set(font.t_cmap.get_glyph_codepoints()) if T_CMAP in font.ttfont else set()
    rename_map = _drop_conflicting_renames(old_glyph_order, candidates, mapped)

    for name, prod in candidates.items():
        if name not in rename_map:
            logger.warning(
                "Glyph '%s' not renamed: the production name '%s' is used by another glyph",
                name,
                prod,
            )

    if not _apply_rename_map(font, rename_map):
        return []

    return [(name, rename_map[name]) for name in old_glyph_order if name in rename_map]


def sort_glyphs(
    font: "Font", sort_by: Literal["unicode", "alphabetical", "cannedDesign"] = "unicode"
) -> bool:
    """
    Reorder the glyphs based on the Unicode values, alphabetical order, or canned design order.

    :param sort_by: The sorting method. Can be one of the following values: 'unicode',
        'alphabetical', or 'cannedDesign'. Defaults to 'unicode'.
    :type sort_by: Literal['unicode', 'alphabetical', 'cannedDesign']
    :return: ``True`` if the glyphs were reordered, ``False`` otherwise.
    :rtype: bool
    """
    # The sort only needs the glyph names and their codepoints: build them in memory, so that
    # changes not yet saved are taken into account and fonts without a file can be sorted.
    old_glyph_order = font.ttfont.getGlyphOrder()
    codepoints = font.t_cmap.get_glyph_codepoints() if T_CMAP in font.ttfont else {}
    import defcon

    ufo = defcon.Font()
    for glyph_name in old_glyph_order:
        ufo.newGlyph(glyph_name).unicodes = codepoints.get(glyph_name, [])
    new_glyph_order = ufo.unicodeData.sortGlyphNames(
        glyphNames=old_glyph_order,
        sortDescriptors=[{"type": sort_by}],
    )

    # Ensure that the '.notdef' glyph is always the first glyph in the font as required by
    # the OpenType specification. If the '.notdef' glyph is not the first glyph, compiling
    # the CFF table will fail.
    # https://learn.microsoft.com/en-us/typography/opentype/spec/recom#glyph-0-the-notdef-glyph
    if ".notdef" in new_glyph_order:
        new_glyph_order.remove(".notdef")
        new_glyph_order.insert(0, ".notdef")

    if old_glyph_order == new_glyph_order:
        return False

    font.ttfont.reorderGlyphs(new_glyph_order=new_glyph_order)

    return True


def subroutinize(font: "Font") -> bool:
    """
    Subroutinize the CFF table of a font.

    A context manager is used to allow subroutinization of WOFF and WOFF2 fonts. The context
    manager temporarily sets the flavor of the font to 'None' before subroutinizing the font.
    Then restores the original flavor after the subroutinization process.

    :return: True if the subroutinization process was successful.
    :rtype: bool
    :raises NotImplementedError: If the font is not a PostScript font, or if it has a ``CFF2`` table
        (variable fonts): ``cffsubr`` writes glyphs that can't be read when a ``CFF2`` font has
        hints.
    """
    if not font.is_ps:
        raise NotImplementedError("Not a PostScript font.")
    if not font.is_cff:
        raise NotImplementedError("CFF2 (variable) fonts can't be subroutinized.")

    with restore_flavor(font.ttfont):
        from cffsubr import subroutinize as _subroutinize

        _subroutinize(font.ttfont)
        return True


def desubroutinize(font: "Font") -> bool:
    """
    Desubroutinize the CFF table of a font.

    As with the subroutinize method, a context manager is used to allow desubroutinization of
    WOFF and WOFF2 fonts.

    :return: True if the font was desubroutinized successfully.
    :rtype: bool
    """
    if not font.is_ps:
        raise NotImplementedError("Not a PostScript font.")

    with restore_flavor(font.ttfont):
        from cffsubr import desubroutinize as _desubroutinize

        _desubroutinize(font.ttfont)
        return True
