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


def _empty_notdef(font: Font) -> OperationResult:
    """
    Fixes the empty .notdef glyph by drawing a simple rectangle.

    Glyph 0 must be assigned to a .notdef glyph. The .notdef glyph is very important for providing
    the user feedback that a glyph is not found in the font. This glyph should not be left without
    an outline as the user will only see what looks like a space if a glyph is missing and not be
    aware of the active font’s limitation.
    """
    from fontTools.pens.recordingPen import RecordingPen

    from foundrytools_cli.lib.app import fix_empty_notdef

    result = OperationResult()
    glyph_set = font.ttfont.getGlyphSet()
    if fix_empty_notdef.NOTDEF not in glyph_set:
        result.warning("Font does not contain a '.notdef' glyph")
        return result
    pen = RecordingPen()
    glyph_set[fix_empty_notdef.NOTDEF].draw(pen)
    if pen.value:
        result.info("The '.notdef' glyph is not empty")
        return result
    result.modified = fix_empty_notdef.run(font)
    return result


register(Operation(id="fix.empty-notdef", run=_empty_notdef))


def _fs_selection(font: Font) -> OperationResult:
    """
    Fixes the style flags (Regular, Italic, Bold) in the ``OS/2.fsSelection`` field and in the
    ``head.macStyle`` field.

    fontbakery check id: com.google.fonts/check/fsselection

    The ``OS/2.fsSelection`` field is a bit field used to specify the stylistic qualities of the
    font - in particular, it specifies to some operating systems whether the font is italic (bit 0),
    bold (bit 5) or regular (bit 6).

    This fix verifies that the ``fsSelection`` field is set correctly for the font style. If the
    font is not bold or italic, the regular bit is set. If the font is bold or italic, the regular
    bit is cleared.
    """
    flags = font.flags
    # If the font is not bold or italic, set it to regular
    if not (flags.is_bold or flags.is_italic or flags.is_regular):
        flags.set_regular()
        return OperationResult(modified=True)
    # If the font is bold or italic, set it to not regular
    if (flags.is_bold or flags.is_italic) and flags.is_regular:
        font.t_os_2.fs_selection.regular = False
        return OperationResult(modified=True)
    return OperationResult()


register(Operation(id="fix.fs-selection", run=_fs_selection))


def _kern_table(font: Font) -> OperationResult:
    """
    Fix the ``kern`` table by removing pairs that contain unmapped glyphs.

    fontbakery check id: com.google.fonts/check/kern_table

    Rationale:

    Even though all fonts should have their kerning implemented in the ``GPOS`` table, there may
    be kerning info at the ``kern`` table as well.

    Some applications such as MS PowerPoint require kerning info on the kern table. More
    specifically, they require a format 0 kern subtable from a kern table version 0 with only
    glyphs defined in the ``cmap`` table, which is the only one that Windows understands (and
    which is also the simplest and more limited of all the kern subtables).

    Google Fonts ingests fonts made for download and use on desktops, and does all web font
    optimizations in the serving pipeline (using libre libraries that anyone can replicate.)

    Ideally, TTFs intended for desktop users (and thus the ones intended for Google Fonts) should
    have both ``kern`` and ``GPOS`` tables.

    Given all of the above, we currently treat kerning on a v0 ``kern`` table as a good-to-have (
    but optional) feature.

    \b
    * Original proposal: legacy:check/066
    * See also: https://github.com/fonttools/fontbakery/issues/1675
    * See also: https://github.com/fonttools/fontbakery/issues/3148

    Fixing procedure:

    * Remove glyphs that are not defined in the ``cmap`` table from the ``kern`` table.

    """
    result = OperationResult()
    if "kern" not in font.ttfont:
        result.info("No kerning table found.")
        return result
    result.modified = font.t_kern.remove_unmapped_glyphs()
    return result


register(Operation(id="fix.kern-table", run=_kern_table))


def _italic_angle(font: Font, min_slant: float, mode: int) -> OperationResult:
    """
    Fixes the italic angle and related attributes in the font.

    The italic angle is recalculated as first step.

    The italic and oblique bits are then set based on the calculated italic angle and the provided
    mode.
    """
    from foundrytools_cli.lib.app.fix_italic_angle import run as run_fix_italic_angle

    result = OperationResult()
    checks = run_fix_italic_angle(
        font, min_slant=min_slant, italic=mode in {1, 3}, oblique=mode in {2, 3}
    )
    for name, check in checks.items():
        if check["pass"]:
            result.info(name, old=str(check["old"]))
        else:
            # If any of the checks failed, the font is modified.
            result.modified = True
            result.info(name, old=str(check["old"]), new=str(check["new"]))
    return result


register(
    Operation(
        id="fix.italic-angle",
        run=_italic_angle,
        params=(
            Param(
                "min_slant",
                float,
                default=2.0,
                help="The minimum slant to consider a font italic.",
            ),
            Param(
                "mode",
                int,
                default=1,
                min=1,
                max=3,
                help="""Which attributes to set when the calculated italic angle is not 0.

\b
1: Only set the italic bits.
2: Only set the oblique bit.
3: Set the italic and oblique bits.
\n
""",
            ),
        ),
    )
)


def _legacy_accents(font: Font) -> OperationResult:
    """
    Check that legacy accents aren't used in composite glyphs.

    fontbakery check id: com.google.fonts/check/legacy_accents

    Rationale:

    Legacy accents should not have anchors and should have positive width. They are often used
    independently of a letter, either as a placeholder for an expected combined mark+letter
    combination in macOS, or separately. For instance, U+00B4 (ACUTE ACCENT) is often mistakenly
    used as an apostrophe, U+0060 (GRAVE ACCENT) is used in Markdown to notify code blocks, and ^ is
    used as an exponential operator in maths.

    More info: https://github.com/googlefonts/fontbakery/issues/4310
    """
    from foundrytools_cli.lib.app import fix_legacy_accents as legacy_accents

    result = OperationResult()
    for name in legacy_accents.zero_width_legacy_accents(font):
        result.warning(f'Width of legacy accent "{name}" is zero; should be positive.')
    deleted = legacy_accents.run(font)
    if deleted:
        result.info(f"Deleted {len(deleted)} legacy accents from GDEF table", sorted(deleted))
        result.modified = True
    return result


register(Operation(id="fix.legacy-accents", run=_legacy_accents))


def _nbsp_missing(font: Font) -> OperationResult:
    """
    Fixes the missing non-breaking space glyph by double mapping the space glyph.

    fontbakery check id: com.google.fonts/check/whitespace_glyphs

    Rationale:

    Font contains glyphs for whitespace characters?

    Fixing procedure:

    * Add a glyph for the missing ``nbspace`` character by double mapping the ``space`` character

    """
    font.t_cmap.add_missing_nbsp()
    return OperationResult(modified=font.t_cmap.is_modified)


register(Operation(id="fix.nbsp-missing", run=_nbsp_missing))


def _nbsp_width(font: Font) -> OperationResult:
    """
    Fixes the width of the non-breaking space glyph to be the same as the space glyph.

    fontbakery check id: com.google.fonts/check/whitespace_widths

    Rationale:

    If the ``space`` and ``nbspace`` glyphs have different widths, then Google Workspace has
    problems with the font.

    The ``nbspace`` is used to replace the space character in multiple situations in documents;
    such as the space before punctuation in languages that do that. It avoids the punctuation to
    be separated from the last word and go to next line.

    This is automatic substitution by the text editors, not by fonts. It's also used by designers
    in text composition practice to create nicely shaped paragraphs. If the ``space`` and the
    ``nbspace`` are not the same width, it breaks the text composition of documents.

    Fixing procedure:

    * Check if ``nbspace`` and space glyphs have the same width. If not, correct ``nbspace``
        width to match the ``space`` width.

    """
    result = OperationResult()
    best_cmap = font.ttfont.getBestCmap() or {}
    if 0x0020 not in best_cmap or 0x00A0 not in best_cmap:
        result.warning(
            "The font has no space or no non-breaking space: use 'ftcli fix nbsp-missing' "
            "to map the non-breaking space to the space glyph"
        )
        return result
    result.modified = font.t_hmtx.fix_non_breaking_space_width()
    return result


register(Operation(id="fix.nbsp-width", run=_nbsp_width))


def _monospace(font: Font) -> OperationResult:
    """
    Fix metadata in monospaced fonts

    fontbakery check id: com.google.fonts/check/monospace

    Rationale:

    There are various metadata in the OpenType spec to specify if a font is monospaced or not. If
        the font is not truly monospaced, then no monospaced metadata should be set (as sometimes
        they mistakenly are...)

    Requirements for monospace fonts:

    * ``post.isFixedPitch`` - "Set to 0 if the font is proportionally spaced, non-zero if the font
        is not proportionally paced (monospaced)"
        (https://www.microsoft.com/typography/otspec/post.htm)

    * ``hhea.advanceWidthMax`` must be correct, meaning no glyph's width value is greater.
        (https://www.microsoft.com/typography/otspec/hhea.htm)

    * ``OS/2.panose.bProportion`` must be set to 9 (monospace) on latin text fonts.

    * ``OS/2.panose.bSpacing`` must be set to 3 (monospace) on latin handwritten or latin symbol
        fonts.

    * Spec says: "The PANOSE definition contains ten digits each of which currently describes up to
        sixteen variations. Windows uses ``bFamilyType``, ``bSerifStyle`` and ``bProportion`` in the
        font mapper to determine family type. It also uses ``bProportion`` to determine if the font
        is monospaced."
        (https://www.microsoft.com/typography/otspec/os2.htm#pan,
        https://monotypecom-test.monotype.de/services/pan2)

    * ``OS/2.xAvgCharWidth`` must be set accurately. "OS/2.xAvgCharWidth is used when rendering
        monospaced fonts, at least by Windows GDI"
        (https://typedrawers.com/discussion/comment/15397/#Comment_15397)

    * ``CFF.cff.TopDictIndex[0].isFixedPitch`` must be set to ``True`` for CFF fonts.

    Fixing procedure:

    If the font is monospaced, then:

    * Set ``post.isFixedPitch`` to ``True`` (1)

    * Correct the ``hhea.advanceWidthMax`` value

    * Set the ``OS/2.panose.bProportion`` value to 9 or 3, according to the
        ``OS/2.panose.bFamilyType`` value

    * Set ``CFF.cff.TopDictIndex[0].isFixedPitch`` to ``True`` for CFF fonts

    Otherwise:

    * Set ``post.isFixedPitch`` and ``CFF.cff.TopDictIndex[0].isFixedPitch`` to ``False`` (0)

    * Set ``OS/2.panose.bProportion`` to 0 (Any) if it says monospaced (9, or 3 for Latin Hand
        Written and Latin Symbol fonts)
    """
    from foundrytools_cli.lib.app.fix_monospace import run

    return OperationResult(modified=run(font))


register(Operation(id="fix.monospace", run=_monospace))


def _integer_ppem_if_hinted(font: Font) -> OperationResult:
    """
    Sets the ``head.flags`` bit 3 to force integer ppem for hinted fonts.

    fontbakery check id: com.google.fonts/check/integer_ppem_if_hinted

    Rationale:

    Hinted fonts must have head table flag bit 3 set.

    Per https://docs.microsoft.com/en-us/typography/opentype/spec/head, bit 3 of Head::flags decides
    whether PPEM should be rounded. This bit should always be set for hinted fonts.

    Note:
    Bit 3 = Force ppem to integer values for all internal scaler math;

    Fixing procedure:

    * Check if the font is hinted by looking for the presence of the ``fpgm`` table.
    * Set the ``head.flags`` bit 3 to force integer ppem for hinted fonts.
    """
    if font.ttfont.get("fpgm"):
        font.t_head.set_bit("flags", 3, True)
    return OperationResult(modified=font.t_head.is_modified)


register(
    Operation(id="fix.integer-ppem-if-hinted", run=_integer_ppem_if_hinted, truetype_only=True)
)


def _nested_components(font: Font) -> OperationResult:
    """
    Flatten nested components.

    fontbakery/fontspector check id: nested_components (found-nested-components)

    Rationale:

    There have been bugs rendering variable fonts with nested components (components that are
    themselves composite glyphs). Additionally, some static fonts with nested components have
    been reported to have rendering and printing issues.

    When building the font with fontmake, the problem can be fixed by adding this to the command
    line:

    ``--filter FlattenComponentsFilter``

    Fixing procedure:

    * Replace each component that references a composite glyph with that glyph's own
      components, combining offsets and transformations. Glyphs stay composite: nothing is
      decomposed, the outlines and the point numbering do not change.
    * In variable fonts, rebuild the ``gvar`` deltas of the flattened glyphs, so the outlines
      are unchanged at every location in the design space.
    * Glyphs that cannot be flattened exactly (components positioned by point matching, Apple
      scaled offsets with a transformation) are left unchanged and reported.
    """
    result = OperationResult()
    flattened, skipped = font.t_glyf.flatten_components()
    for glyph_name, reason in sorted(skipped.items()):
        result.warning(f"{glyph_name} not flattened: {reason}")
    if flattened:
        result.info("Flattened nested components in", sorted(flattened))
        result.modified = True
    return result


register(Operation(id="fix.nested-components", run=_nested_components, truetype_only=True))


def _transformed_components(font: Font) -> OperationResult:
    """
    Decompose glyphs with transformed components.

    fontbakery check id: com.google.fonts/check/transformed_components

    Rationale:

    Some families have glyphs which have been constructed by using transformed components e.g.
    the 'u' being constructed from a flipped 'n'.

    From a designers point of view, this sounds like a win (less work). However, such approaches
    can lead to rasterization issues, such as having the 'u' not sitting on the baseline at
    certain sizes after running the font through ttfautohint.

    Other issues are outlines that end up reversed when only one dimension is flipped while the
    other isn't.

    As of July 2019, Marc Foley observed that ttfautohint assigns cvt values to transformed
    glyphs as if they are not transformed and the result is they render very badly, and that
    vttLib does not support flipped components.

    When building the font with fontmake, the problem can be fixed by adding this to the command
    line:

    ``--filter DecomposeTransformedComponentsFilter``

    Fixing procedure:

    * Decompose composite glyphs that have transformed components.

    """
    result = OperationResult()
    decomposed_glyphs = font.t_glyf.decompose_transformed()
    if decomposed_glyphs:
        result.info(
            "Decomposed transformed components in the following glyphs", sorted(decomposed_glyphs)
        )
        result.modified = True
    return result


register(
    Operation(
        id="fix.transformed-components",
        run=_transformed_components,
        truetype_only=True,
        static_only=True,
    )
)


def _unreachable_glyphs(font: Font) -> OperationResult:
    """
    Remove unreachable glyphs from the font.

    fontbakery check id: com.google.fonts/check/unreachable_glyphs

    Rationale:

    Glyphs are either accessible directly through Unicode codepoints or through substitution rules.

    In Color Fonts, glyphs are also referenced by the COLR table. And mathematical fonts also
    reference glyphs via the MATH table.

    Any glyphs not accessible by these means are redundant and serve only to increase the font's
    file size.

    More info: https://github.com/fonttools/fontbakery/issues/3160

    Fixing procedure:

    * Remove glyphs that are not reachable by subsetting the font.

    """
    result = OperationResult()
    removed_glyphs = font.remove_unused_glyphs()
    if removed_glyphs:
        result.info("Removed glyphs", sorted(removed_glyphs))
        result.modified = True
    return result


register(Operation(id="fix.unreachable-glyphs", run=_unreachable_glyphs))
