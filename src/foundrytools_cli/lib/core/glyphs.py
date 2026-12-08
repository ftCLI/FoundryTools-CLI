"""Glyph operations on a :class:`~foundrytools_cli.lib.core.font.Font`."""

import contextlib
import math
from typing import TYPE_CHECKING, Literal, TypedDict

import defcon
from cffsubr import desubroutinize as _desubroutinize
from cffsubr import subroutinize as _subroutinize
from extractor import extractUFO
from fontTools.pens.boundsPen import BoundsPen
from fontTools.pens.statisticsPen import StatisticsPen
from fontTools.subset import Options, Subsetter
from ufo2ft.postProcessor import PostProcessor

from foundrytools_cli.lib.core.errors import FontError
from foundrytools_cli.lib.utils.misc import restore_flavor
from foundrytools_cli.lib.utils.unicode import prod_name_from_glyph_name

if TYPE_CHECKING:
    from foundrytools_cli.lib.core.font import Font

__all__ = [
    "SUBSETTER_DEFAULTS",
    "GlyphBounds",
    "add_extremes",
    "calc_italic_angle",
    "correct_contours",
    "desubroutinize",
    "get_glyph_bounds",
    "get_glyph_bounds_many",
    "remove_glyphs",
    "remove_unused_glyphs",
    "rename_glyph",
    "rename_glyphs",
    "set_production_names",
    "sort_glyphs",
    "subroutinize",
]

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
    Calculates the italic angle of a font by measuring the slant of the glyph 'H' or 'uni0048'.

    :param min_slant: The minimum slant value to consider the font italic. Defaults to 2.0.
    :type min_slant: float
    :return: The italic angle of the font.
    :rtype: float
    :raises FontError: If the font does not contain the glyph 'H' or 'uni0048' or if an error
        occurs while calculating the italic angle.
    """

    glyph_set = font.ttfont.getGlyphSet()
    pen = StatisticsPen(glyphset=glyph_set)
    for g in ("H", "uni0048"):
        with contextlib.suppress(KeyError):
            glyph_set[g].draw(pen)
            italic_angle = -1 * math.degrees(math.atan(pen.slant))
            if abs(italic_angle) >= abs(min_slant):
                return italic_angle
            return 0.0
    raise FontError("The font does not contain the glyph 'H' or 'uni0048'.")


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

    :param remove_hinting: If ``True``, remove hinting from the modified glyphs (TrueType) or
        from the font (PostScript). Defaults to ``True``.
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


def remove_glyphs(
    font: "Font",
    glyph_names_to_remove: set[str] | None = None,
    glyph_ids_to_remove: set[int] | None = None,
) -> set[str]:
    """
    Removes glyphs from the font using the fontTools subsetter.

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

    subsetter = Subsetter(options=options)
    subsetter.populate(glyphs=remaining_glyphs)
    subsetter.subset(font.ttfont)

    new_glyph_order = font.ttfont.getGlyphOrder()
    return set(old_glyph_order).difference(new_glyph_order)


def remove_unused_glyphs(font: "Font") -> set[str]:
    """
    Remove glyphs that are not reachable by Unicode values or by substitution rules in the font.

    :return: A set of glyph names that were removed.
    :rtype: set[str]
    """
    options = Options(**SUBSETTER_DEFAULTS)
    options.recalc_timestamp = font.ttfont.recalcTimestamp
    old_glyph_order = font.ttfont.getGlyphOrder()
    unicodes = font.t_cmap.get_all_codepoints()
    subsetter = Subsetter(options=options)
    subsetter.populate(unicodes=unicodes)
    subsetter.subset(font.ttfont)
    new_glyph_order = font.ttfont.getGlyphOrder()

    return set(old_glyph_order) - set(new_glyph_order)


def rename_glyph(font: "Font", old_name: str, new_name: str) -> bool:
    """
    Rename a single glyph in the font.

    :param old_name: The old glyph name.
    :type old_name: str
    :param new_name: The new glyph name.
    :type new_name: str
    :return: ``True`` if the glyph was renamed, ``False`` otherwise.
    :rtype: bool
    """
    old_glyph_order = font.ttfont.getGlyphOrder()
    new_glyph_order = []

    if old_name not in old_glyph_order:
        raise ValueError(f"Glyph '{old_name}' not found in the font.")

    if new_name in old_glyph_order:
        raise ValueError(f"Glyph '{new_name}' already exists in the font.")

    for glyph_name in old_glyph_order:
        if glyph_name == old_name:
            new_glyph_order.append(new_name)
        else:
            new_glyph_order.append(glyph_name)

    rename_map = dict(zip(old_glyph_order, new_glyph_order, strict=False))
    PostProcessor.rename_glyphs(otf=font.ttfont, rename_map=rename_map)
    font.t_cmap.rebuild_character_map(remap_all=True)

    return new_glyph_order != old_glyph_order


def rename_glyphs(font: "Font", new_glyph_order: list[str]) -> bool:
    """
    Rename the glyphs in the font based on the new glyph order.

    :param new_glyph_order: The new glyph order.
    :type new_glyph_order: List[str]
    :return: ``True`` if the glyphs were renamed, ``False`` otherwise.
    :rtype: bool
    """
    old_glyph_order = font.ttfont.getGlyphOrder()
    if new_glyph_order == old_glyph_order:
        return False
    rename_map = dict(zip(old_glyph_order, new_glyph_order, strict=False))
    PostProcessor.rename_glyphs(otf=font.ttfont, rename_map=rename_map)
    font.t_cmap.rebuild_character_map(remap_all=True)

    return True


def set_production_names(font: "Font") -> list[tuple[str, str]]:
    """
    Set the production names for the glyphs in the font.

    The method iterates through each glyph in the old glyph order and determines its production
    name based on its assigned or calculated Unicode value. If the production name is already
    assigned, the glyph is skipped. If the production name is different from the original glyph
    name and is not yet assigned, the glyph is renamed and added to the new glyph order list.
    Finally, the font is updated with the new glyph order, the cmap table is rebuilt, and the
    list of renamed glyphs is returned.

    :return: A list of tuples containing the old and new glyph names.
    :rtype: List[Tuple[str, str]]
    :raises SetProdNamesError: If an error occurs during the process.
    """

    old_glyph_order: list[str] = font.ttfont.getGlyphOrder()
    new_glyph_order: list[str] = []
    renamed_glyphs: list[tuple[str, str]] = []

    for glyph_name in old_glyph_order:
        # In case the production name could not be found, the glyph is already named with
        # the production name, or the production name is already assigned, we skip the
        # renaming process.
        production_name = prod_name_from_glyph_name(glyph_name)
        if (
            not production_name
            or production_name == glyph_name
            or production_name in old_glyph_order
        ):
            new_glyph_order.append(glyph_name)
            continue

        new_glyph_order.append(production_name)
        renamed_glyphs.append((glyph_name, production_name))

    if not renamed_glyphs:
        return []

    rename_map = dict(zip(old_glyph_order, new_glyph_order, strict=False))
    PostProcessor.rename_glyphs(otf=font.ttfont, rename_map=rename_map)
    font.t_cmap.rebuild_character_map(remap_all=True)

    return renamed_glyphs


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
    ufo = defcon.Font()
    extractUFO(font.file, destination=ufo, doFeatures=False, doInfo=False, doKerning=False)
    old_glyph_order = font.ttfont.getGlyphOrder()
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
    """
    if not font.is_ps:
        raise NotImplementedError("Not a PostScript font.")

    with restore_flavor(font.ttfont):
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
        _desubroutinize(font.ttfont)
        return True
