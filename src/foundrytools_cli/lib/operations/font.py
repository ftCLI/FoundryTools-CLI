"""The operations of some ``ftcli font`` commands."""

from functools import lru_cache
from pathlib import Path

from foundrytools_cli.lib.app.fix_unhinted_gasp import has_instructions
from foundrytools_cli.lib.core.font import Font
from foundrytools_cli.lib.core.glyphs import match_glyph_names
from foundrytools_cli.lib.operations import Operation, OperationResult, Param, register

# The description of each operation is the docstring of the function that runs it.

_ADD_EXTREMES_PARAMS = (
    Param(
        "keep_hinting",
        bool,
        default=False,
        flags=("--keep-hinting",),
        help="""
        Keep the hinting of the glyphs that are not modified. The modified glyphs always lose their
        hinting.
        """,
    ),
    Param(
        "tolerance",
        float,
        default=1.0,
        min=0,
        flags=("--tolerance",),
        help="Do not add extrema points within this distance (font units) of existing points.",
    ),
)

_SIMPLIFY_CONTOURS_PARAMS = (
    Param(
        "tolerance",
        float,
        default=1.0,
        min=0.1,
        max=10,
        flags=("-t", "--tolerance"),
        help="""
        The maximum deviation of a merge from the outline, in font units. TrueType curves can
        deviate by 1 more unit, from the conversion back to quadratic curves.
        """,
    ),
    Param(
        "keep_hinting",
        bool,
        default=False,
        flags=("--keep-hinting",),
        help="""
        Keep the hinting of the glyphs that are not modified. The modified glyphs always lose their
        hinting.
        """,
    ),
)

_REMOVE_GLYPHS_PARAMS = (
    Param(
        "glyph_names",
        str,
        multiple=True,
        flags=("-gn", "--glyph-name"),
        help="""
        The names of the glyphs to remove, or glob patterns: ``*`` matches any characters, ``?``
        one character, ``[...]`` one of the characters. For example, ``-gn "*.varAlt*"`` removes
        every glyph with a ``.varAlt`` suffix. Quote the patterns, so that the shell does not
        expand them.
        """,
    ),
    Param(
        "glyph_ids",
        int,
        multiple=True,
        flags=("-gid", "--glyph-id"),
        help="The glyph IDs to remove.",
    ),
    Param(
        "unreachable_only",
        bool,
        flags=("-u", "--unreachable"),
        help="""
        Remove only the glyphs that are not reachable from the cmap or from the OpenType features.
        With ``-gn``/``-gid``, the selected glyphs that are reachable are kept; alone, every
        unreachable glyph is removed.
        """,
    ),
)

_RENAME_GLYPH_PARAMS = (
    Param(
        "old_name",
        str,
        required=True,
        flags=("-old", "--old-name"),
        help="The old name of the glyph.",
    ),
    Param(
        "new_name",
        str,
        required=True,
        flags=("-new", "--new-name"),
        help="The new name of the glyph.",
    ),
)


@lru_cache(maxsize=8)
def _glyph_order(source_file: Path, mtime: float) -> tuple[str, ...]:  # noqa: ARG001
    """The glyph order of a font file (``mtime`` reads the file again when it changes)."""
    with Font(source_file) as source_font:
        return tuple(source_font.ttfont.getGlyphOrder())


def _source_glyph_order(source_file: Path) -> tuple[str, ...]:
    return _glyph_order(source_file.resolve(), source_file.stat().st_mtime)


def _source_file_error(source_file: Path) -> str | None:
    try:
        _source_glyph_order(source_file)
    except Exception as e:  # noqa: BLE001
        return f"cannot read {source_file}: {e}"
    return None


_RENAME_GLYPHS_PARAMS = (
    Param(
        "source_file",
        Path,
        required=True,
        flags=("-s", "--source-file"),
        validate=_source_file_error,
        help="The source font file to get the glyph order from.",
    ),
)


def _is_hinted(font: Font) -> bool:
    if font.is_ps:
        return font.t_cff_.has_hints()
    return has_instructions(font.ttfont)


def _rehint_message(font: Font, keep_hinting: bool) -> str:
    command = "otf" if font.is_ps else "ttf"
    return (
        f"The hinting was removed{' from the modified glyphs' if keep_hinting else ''}: "
        f"hint the font again, for example with 'ftcli {command} autohint'"
    )


def _add_extremes(font: Font, keep_hinting: bool, tolerance: float) -> OperationResult:
    """
    Add points at the horizontal and vertical extrema of glyph curves.

    Composite glyphs in TrueType fonts and variable fonts are not modified. In TrueType fonts,
    implied on-curve points that are extrema become explicit, so that hinting can move them.

    The modified glyphs lose their hinting, which no longer matches their points; by default, the
    other glyphs lose it too (the alignment zones and stem widths of PostScript fonts are kept).
    Hint the font again afterwards.
    """
    result = OperationResult()
    hinted = _is_hinted(font)
    modified_glyphs = font.add_extremes(remove_hinting=not keep_hinting, tolerance=tolerance)
    if not modified_glyphs:
        result.info("No glyphs were modified")
        return result
    result.info(f"{len(modified_glyphs)} glyphs were modified", items=sorted(modified_glyphs))
    if hinted:
        result.warning(_rehint_message(font, keep_hinting))
    result.modified = True
    return result


def _simplify_contours(font: Font, tolerance: float, keep_hinting: bool) -> OperationResult:
    """
    Simplify the contours: merge adjacent smooth curve segments, keeping extrema and corners.

    Runs of up to three segments joined by smooth points that are not extrema are merged into one
    curve, when the result deviates from the outline by no more than the tolerance. Missing extrema
    are added. TrueType curves are converted to cubic curves for the merge and back to quadratic
    curves. A contour (TrueType) or glyph (PostScript) is replaced only if it gets fewer points or
    lacked extrema.

    Composite glyphs in TrueType fonts and variable fonts are not modified. The modified glyphs
    lose their hinting; by default, the other glyphs lose it too (the alignment zones and stem
    widths of PostScript fonts are kept). Hint the font again afterwards.
    """
    result = OperationResult()
    hinted = _is_hinted(font)
    modified_glyphs = font.simplify_contours(tolerance=tolerance, remove_hinting=not keep_hinting)
    if not modified_glyphs:
        result.info("No glyphs were modified")
        return result
    result.info(f"{len(modified_glyphs)} glyphs were modified", items=sorted(modified_glyphs))
    if hinted:
        result.warning(_rehint_message(font, keep_hinting))
    result.modified = True
    return result


def _select_glyphs(
    font: Font,
    patterns: tuple[str, ...],
    glyph_ids: set[int],
    unreachable_only: bool,
    result: OperationResult,
) -> set[str]:
    """The glyphs that remove-glyphs selects, with warnings for what matches nothing."""
    glyph_order = font.ttfont.getGlyphOrder()
    selected, unmatched = match_glyph_names(glyph_order, patterns)
    bad_ids = sorted(i for i in glyph_ids if not 0 <= i < len(glyph_order))
    selected.update(glyph_order[i] for i in glyph_ids if i not in bad_ids)
    if unmatched:
        result.warning("Glyphs not found in the font", items=sorted(unmatched))
    if bad_ids:
        result.warning("Glyph IDs out of range", items=[str(i) for i in bad_ids])
    if not unreachable_only:
        return selected
    unreachable = font.find_unreachable_glyphs()
    if not patterns and not glyph_ids:
        return unreachable
    reachable = sorted(selected.difference(unreachable))
    if reachable:
        result.info("Glyphs kept because they are reachable", items=reachable)
    return selected & unreachable


def _remove_glyphs(
    font: Font,
    glyph_names: tuple[str, ...] | None,
    glyph_ids: tuple[int, ...] | None,
    unreachable_only: bool | None,
) -> OperationResult:
    """
    Remove glyphs from a font file.

    Glyphs used as components of the remaining glyphs are kept, and the OpenType features that use
    the removed glyphs are updated.
    """
    result = OperationResult()
    requested = _select_glyphs(
        font, glyph_names or (), set(glyph_ids or ()), bool(unreachable_only), result
    )
    requested.discard(".notdef")
    if not requested:
        return result
    removed_glyphs = font.remove_glyphs(glyph_names_to_remove=set(requested))
    kept = sorted(requested.difference(removed_glyphs))
    if kept:
        result.warning("Glyphs kept because other glyphs use them as components", items=kept)
    if removed_glyphs:
        result.info(f"Removed {len(removed_glyphs)} glyphs", items=sorted(removed_glyphs))
        result.modified = True
    return result


def _rename_glyph(font: Font, old_name: str, new_name: str) -> OperationResult:
    """
    Rename a glyph in a font file.
    """
    result = OperationResult()
    try:
        renamed = font.rename_glyph(old_name=old_name, new_name=new_name)
    except ValueError as e:
        result.error(str(e))
        return result
    if renamed:
        result.info(f"Renamed glyph: {old_name} to {new_name}")
        result.modified = True
    return result


def _rename_glyphs(font: Font, source_file: Path) -> OperationResult:
    """
    Rename glyphs in a font file based on the glyph order of another font file.
    """
    result = OperationResult()
    new_glyph_order = list(_source_glyph_order(source_file))
    old_glyph_order = font.ttfont.getGlyphOrder()
    if len(old_glyph_order) != len(new_glyph_order):
        result.error(
            f"The font has {len(old_glyph_order)} glyphs, the source font "
            f"{len(new_glyph_order)}: the glyph orders must have the same length"
        )
        return result
    if old_glyph_order == new_glyph_order:
        result.warning("The glyph order of the source font is the same as the current font.")
        return result
    result.modified = font.rename_glyphs(new_glyph_order=new_glyph_order)
    return result


register(
    Operation(
        id="font.add-extremes", run=_add_extremes, params=_ADD_EXTREMES_PARAMS, static_only=True
    )
)
register(
    Operation(
        id="font.simplify-contours",
        run=_simplify_contours,
        params=_SIMPLIFY_CONTOURS_PARAMS,
        static_only=True,
    )
)
register(
    Operation(
        id="font.remove-glyphs",
        run=_remove_glyphs,
        params=_REMOVE_GLYPHS_PARAMS,
        requires_any=True,
        requires_any_message=(
            "You must provide at least one glyph name, pattern or ID to remove, or --unreachable."
        ),
    )
)
register(Operation(id="font.rename-glyph", run=_rename_glyph, params=_RENAME_GLYPH_PARAMS))
register(Operation(id="font.rename-glyphs", run=_rename_glyphs, params=_RENAME_GLYPHS_PARAMS))
