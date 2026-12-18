"""The operations of the ``ftcli fix`` commands."""

from foundrytools_cli.lib.app.fix_unhinted_gasp import run as fix_unhinted_gasp
from foundrytools_cli.lib.constants import UNWANTED_TABLES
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


#: The bits of ``head.macStyle`` copied from ``OS/2.fsSelection``: (macStyle bit, fsSelection bit).
_MAC_STYLE_FROM_FS_SELECTION = ((0, 5), (1, 0), (2, 1), (3, 3))


def _fs_selection(font: Font) -> OperationResult:
    """
    Fixes the style flags (Regular, Italic, Bold, Underline, Outline) in the ``OS/2.fsSelection``
    field and in the ``head.macStyle`` field.

    fontbakery check id: com.google.fonts/check/fsselection

    The ``OS/2.fsSelection`` field is a bit field used to specify the stylistic qualities of the
    font - in particular, it specifies to some operating systems whether the font is italic (bit 0),
    bold (bit 5) or regular (bit 6).

    Fixing procedure:

    * Set the bold and italic bits of ``head.macStyle`` as in ``fsSelection``, which is the
      reference (the OpenType Sanitizer, used by browsers, does the same), and the underline and
      outline bits as the underscore and outlined bits of ``fsSelection``.
    * If the font is not bold or italic, set the regular bit; if it is bold or italic, clear it.
    * Clear the ``fsSelection`` bits 8 and 9 (WWS, OBLIQUE) when the ``OS/2`` table is older than
      version 4, which defines them, and the reserved bits 10-15.
    * Clear the reserved bits 7-15 of ``head.macStyle``.
    """
    result = OperationResult()
    os2 = font.t_os_2.table
    head = font.t_head.table
    old_fs_selection, old_mac_style = os2.fsSelection, head.macStyle

    # macStyle bit (fsSelection bit): 0 bold (5), 1 italic (0), 2 underline (1), 3 outline (3).
    mac_style = head.macStyle & ~0b1111
    for mac_bit, fs_bit in _MAC_STYLE_FROM_FS_SELECTION:
        if os2.fsSelection & (1 << fs_bit):
            mac_style |= 1 << mac_bit
    head.macStyle = mac_style & 0x7F

    flags = font.flags
    if not (flags.is_bold or flags.is_italic or flags.is_regular):
        flags.set_regular()
    elif (flags.is_bold or flags.is_italic) and flags.is_regular:
        font.t_os_2.fs_selection.regular = False

    mask = 0x3FF if os2.version >= 4 else 0xFF
    os2.fsSelection &= mask

    if os2.fsSelection != old_fs_selection:
        result.info(
            "OS/2.fsSelection", old=f"{old_fs_selection:016b}", new=f"{os2.fsSelection:016b}"
        )
    if head.macStyle != old_mac_style:
        result.info("head.macStyle", old=f"{old_mac_style:016b}", new=f"{head.macStyle:016b}")
    result.modified = bool(result.messages)
    return result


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
    from foundrytools_cli.lib.core.errors import FontError

    result = OperationResult()
    try:
        font.calc_italic_angle(min_slant=min_slant)
    except FontError as e:
        # A font without 'H' (a symbol font) has no angle to measure: it is left as it is, and a
        # recipe goes on with the next step.
        result.warning(f"{e} The font was not changed.")
        return result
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


def _unwanted_tables(font: Font) -> OperationResult:
    """
    Remove the tables that should not be in a released font.

    fontbakery/fontspector check id: unwanted_tables, unwanted_aat_tables, dsig

    Rationale:

    Some font editors store source data in their own SFNT tables (FontForge timestamps, VTT and
    VOLT sources, ttfautohint options), and these can sneak into release files. The DSIG table
    is deprecated and its signature is invalid after any edit. Apple AAT tables are not used by
    modern layout engines: new fonts should use OpenType Layout instead.

    Fixing procedure:

    * Remove DSIG, FFTM, TTFA, Debg, the VTT and VOLT source tables (TSI0-TSI3, TSI5, TSIC,
      TSIV, TSIP, TSIS, TSID, TSIJ, TSIB) and the AAT tables (acnt, ankr, bdat, bhed, bloc,
      bmap, bsln, EBSC, fdsc, feat, fond, gcid, just, kerx, lcar, ltag, mort, morx, opbd, prop,
      trak, xref, Zaph).
    """
    result = OperationResult()
    removed = [tag for tag in UNWANTED_TABLES if font.del_table(tag)]
    if removed:
        result.info(
            f"Removed {len(removed)} table{'s' if len(removed) > 1 else ''}",
            [f"{tag} ({UNWANTED_TABLES[tag]})" for tag in removed],
        )
        result.modified = True
    return result


register(Operation(id="fix.unwanted-tables", run=_unwanted_tables))

#: U+0001-U+001F, without U+000D (carriage return), which some systems need mapped.
CONTROL_CHARACTERS = frozenset(range(0x01, 0x20)) - {0x0D}


def _control_chars(font: Font) -> OperationResult:
    """
    Remove the control characters U+0001-U+001F (except U+000D) from the character map.

    fontbakery/fontspector check id: control_chars

    Rationale:

    Use of some unacceptable control characters in the U+0000 - U+001F range can lead to
    rendering issues on some platforms. Acceptable control characters are defined as .null
    (U+0000) and CR (U+000D).

    Fixing procedure:

    * Remove the mappings of U+0001-U+000C and U+000E-U+001F from every cmap subtable. The
      glyphs stay in the font: ``ftcli font remove-glyphs -u`` removes them if nothing else
      uses them.
    """
    result = OperationResult()
    removed = font.t_cmap.remove_codepoints(set(CONTROL_CHARACTERS))
    if removed:
        plural = "s" if len(removed) > 1 else ""
        result.info(
            f"Removed {len(removed)} control character{plural} from the cmap",
            [f"U+{codepoint:04X} ({glyph})" for codepoint, glyph in sorted(removed.items())],
        )
        result.modified = True
    return result


register(Operation(id="fix.control-chars", run=_control_chars))


def _weight_class(font: Font) -> OperationResult:
    """
    Set the usWeightClass of a variable font to the default value of its weight axis.

    fontbakery/fontspector check id: opentype/weight_class_fvar

    Rationale:

    The usWeightClass of a variable font must match the default instance, that is the default
    value of the ``wght`` axis.

    Fixing procedure:

    * Read the default value of the ``wght`` axis in ``fvar``, round it and limit it to 1-1000.
    * Set ``OS/2.usWeightClass`` to that value. Fonts without a ``wght`` axis are left as they
      are.
    """
    result = OperationResult()
    axes = [axis for axis in font.t_fvar.table.axes if axis.axisTag == "wght"]
    if not axes:
        return result
    weight = min(max(round(axes[0].defaultValue), 1), 1000)
    old = font.t_os_2.weight_class
    if old != weight:
        font.t_os_2.weight_class = weight
        result.info("usWeightClass", old=str(old), new=str(weight))
        result.modified = True
    return result


register(Operation(id="fix.weight-class", run=_weight_class, variable_only=True))


def _unhinted_gasp(font: Font, dropout_control: bool) -> OperationResult:
    """
    Set the gasp table of unhinted TrueType fonts for smooth rendering at all sizes.

    fontbakery/fontspector check id: googlefonts/gasp

    Rationale:

    Traditionally version 0 'gasp' tables were set so that font sizes below 8 ppem had no grid
    fitting but did have antialiasing. From 9-16 ppem, just grid fitting. And fonts above 17ppem
    had both antialiasing and grid fitting toggled on. The use of accelerated graphics cards and
    higher resolution screens make this approach obsolete. In this scenario it makes sense to
    simply toggle all 4 flags ON for all font sizes.

    Fixing procedure:

    * Skip fonts with hinting (``fpgm`` or ``cvt`` table, or glyph instructions).
    * Write a ``gasp`` table with one range for all sizes (0xFFFF) set to 0x0F: grid-fitting,
      grayscale, symmetric grid-fitting and symmetric smoothing.
    * With ``--dropout-control``, add a ``prep`` table that turns on smart dropout control
      (``PUSHW[] 511 SCANCTRL[] PUSHB[] 4 SCANTYPE[]``), unless the font already has a ``prep``
      program.
    """
    result = OperationResult()
    gasp_changed, prep_changed = fix_unhinted_gasp(font, dropout_control=dropout_control)
    if gasp_changed:
        result.info("gasp set to one 0xFFFF range with value 0x0F")
    if prep_changed:
        result.info("prep table with smart dropout control added")
    result.modified = gasp_changed or prep_changed
    return result


register(
    Operation(
        id="fix.unhinted-gasp",
        run=_unhinted_gasp,
        params=(
            Param(
                "dropout_control",
                bool,
                default=False,
                help="""
                Also add a ``prep`` table that turns on smart dropout control, as gftools and
                Fontspector do, unless the font already has a ``prep`` program.
                """,
            ),
        ),
        truetype_only=True,
    )
)


# fsType bits 1-3 (Restricted, Preview & Print, Editable), from the most to the least permissive.
_FS_TYPE_PERMISSIONS = (0x8, 0x4, 0x2)
_FS_TYPE_VALID_BITS = 0x030E


def _invalid_values(font: Font) -> OperationResult:
    """
    Correct the values that are out of the range allowed by the OpenType specification.

    The OpenType Sanitizer, used by browsers, silently changes these values when it loads the font;
    this fix makes the font itself valid, so that every application reads the same values.

    Fixing procedure:

    * ``OS/2.usWeightClass``: limit it to 1-1000.
    * ``OS/2.usWidthClass``: limit it to 1-9.
    * ``OS/2.fsType``: at most one of bits 1-3 can be set. When more are set, keep the least
      restrictive one, which is the one that applies according to the specification (the
      OpenType Sanitizer keeps the most restrictive one instead). Clear the reserved bits (0, 4-7,
      10-15).
    * ``OS/2.sTypoLineGap``, ``hhea.lineGap``, ``vhea.lineGap``, ``OS/2.sxHeight`` and
      ``OS/2.sCapHeight``: set the negative values to 0.
    """
    result = OperationResult()

    def update(label: str, obj: object, attr: str, value: int) -> None:
        old = getattr(obj, attr)
        if old != value:
            setattr(obj, attr, value)
            result.info(label, old=str(old), new=str(value))

    if "OS/2" in font.ttfont:
        os2 = font.ttfont["OS/2"]
        update("OS/2.usWeightClass", os2, "usWeightClass", min(max(os2.usWeightClass, 1), 1000))
        update("OS/2.usWidthClass", os2, "usWidthClass", min(max(os2.usWidthClass, 1), 9))
        fs_type = os2.fsType
        permissions = [bit for bit in _FS_TYPE_PERMISSIONS if fs_type & bit]
        if len(permissions) > 1:
            fs_type &= ~0xE
            fs_type |= permissions[0]
        update("OS/2.fsType", os2, "fsType", fs_type & _FS_TYPE_VALID_BITS)
        update("OS/2.sTypoLineGap", os2, "sTypoLineGap", max(os2.sTypoLineGap, 0))
        for attr in ("sxHeight", "sCapHeight"):
            if hasattr(os2, attr):
                update(f"OS/2.{attr}", os2, attr, max(getattr(os2, attr), 0))
    for tag in ("hhea", "vhea"):
        if tag in font.ttfont:
            table = font.ttfont[tag]
            update(f"{tag}.lineGap", table, "lineGap", max(table.lineGap, 0))

    result.modified = bool(result.messages)
    return result


register(Operation(id="fix.invalid-values", run=_invalid_values))
