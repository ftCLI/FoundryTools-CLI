"""The operations of the ``ftcli fix`` commands."""

from foundrytools_cli.lib.core.font import Font
from foundrytools_cli.lib.operations import Operation, OperationResult, Param, register

# The description of each operation is the docstring of the function that runs it.


def _duplicate_components(font: Font) -> OperationResult:
    """
    Remove duplicate components.

    fontbakery check id: com.google.fonts/check/glyf_non_transformed_duplicate_components

    Rationale:

    There have been cases in which fonts had faulty double quote marks, with each of them
    containing two single quote marks as components with the same x, y coordinates which makes
    them visually look like single quote marks.

    This check ensures that glyphs do not contain duplicate components which have the same x,
    y coordinates.

    Fixing procedure:

    * Remove duplicate components which have the same x,y coordinates.
    """
    result = OperationResult()
    fixed_glyphs = font.t_glyf.remove_duplicate_components()
    if fixed_glyphs:
        result.info("Removed duplicate components from", sorted(fixed_glyphs))
        result.modified = True
    return result


register(
    Operation(
        id="fix.duplicate-components",
        run=_duplicate_components,
        truetype_only=True,
    )
)


def _overlaps_bit(font: Font, mode: str) -> OperationResult:
    """
    Set the overlap flag on the glyphs with overlapping contours, and clear it on the others.

    fontbakery/fontspector check id: overlaps_bit (no-overlaps-bit, overlaps-bit-set)

    Rationale:

    Fonts whose glyphs contain overlapping paths should have the overlaps bit set correctly to
    avoid rendering errors (see https://github.com/google/fonts/issues/11120). This should
    normally be done by the font compiler, but some compilers do not correctly set the bit, or
    set it on every glyph.

    Fixing procedure:

    * Draw every glyph (components included) and compare its non-zero and even-odd fills: they
      differ when two contours wound in the same direction overlap. Variable fonts are checked at
      the default location and at the peak of every gvar region.
    * Set OVERLAP_SIMPLE (first point of simple glyphs) or OVERLAP_COMPOUND (first component of
      composite glyphs) on the glyphs with overlaps, and clear it on the others.
    """
    result = OperationResult()
    flag_set, flag_cleared = font.t_glyf.fix_overlap_flags(
        set_missing=mode in ("both", "set"), clear_unneeded=mode in ("both", "clear")
    )
    if flag_set:
        result.info(f"Overlap flag set on {len(flag_set)} glyphs", sorted(flag_set))
    if flag_cleared:
        result.info(f"Overlap flag cleared on {len(flag_cleared)} glyphs", sorted(flag_cleared))
    result.modified = bool(flag_set or flag_cleared)
    return result


register(
    Operation(
        id="fix.overlaps-bit",
        run=_overlaps_bit,
        params=(
            Param(
                "mode",
                str,
                default="both",
                choices=("both", "set", "clear"),
                flags=("-m", "--mode"),
                help="""
                ``set``: only set the flag on glyphs with overlaps. ``clear``: only clear it on
                glyphs without overlaps. ``both``: do both.
                """,
            ),
        ),
        truetype_only=True,
    )
)
