"""The operations of the ``ftcli os2`` commands."""

from collections.abc import Callable

from fontTools.misc.roundTools import otRound

from foundrytools_cli.lib.core.errors import FontError
from foundrytools_cli.lib.core.font import Font
from foundrytools_cli.lib.core.tables.os_2 import InvalidOS2VersionError
from foundrytools_cli.lib.operations import Operation, OperationResult, Param, register

# The description of each operation is the docstring of the function that runs it.


def _vendor_id_error(value: str) -> str | None:
    if not 1 <= len(value) <= 4 or not all(0x20 <= ord(c) <= 0x7E for c in value):
        return f"'{value}': a vendor ID has 1 to 4 printable ASCII characters."
    return None


_RECALC_X_HEIGHT_PARAMS = (
    Param(
        "glyph_name",
        str,
        flags=("-gn", "--glyph-name"),
        help="""
        Measure the top of the bounding box of this glyph instead of the flat x-height.
        """,
    ),
)

_RECALC_CAP_HEIGHT_PARAMS = (
    Param(
        "glyph_name",
        str,
        flags=("-gn", "--glyph-name"),
        help="""
        Measure the top of the bounding box of this glyph instead of the flat cap height.
        """,
    ),
)

_RECALC_UNICODE_RANGES_PARAMS = (
    Param(
        "percentage",
        float,
        default=33.0,
        min=0.0001,
        max=100,
        flags=("-p", "--percentage"),
        help="""
        Minimum percentage of coverage required for a Unicode range to be enabled.
        """,
    ),
)

_SET_ATTRS_PARAMS = (
    Param(
        "weight_class",
        int,
        min=1,
        max=1000,
        flags=("-wght", "--weight-class"),
        help="""
        The new ``usWeightClass`` value.

        Indicates the visual weight (degree of blackness or thickness of strokes) of the
        characters in the font. Values from 1 to 1000 are valid.
        """,
    ),
    Param(
        "width_class",
        int,
        min=1,
        max=9,
        flags=("-wdth", "--width-class"),
        help="""
        The new ``usWidthClass`` value.

        Indicates a relative change from the normal aspect ratio (width to height ratio) as
        specified by a font designer for the glyphs in a font.
        """,
    ),
    Param(
        "vendor_id",
        str,
        validate=_vendor_id_error,
        flags=("-vid", "--vendor-id"),
        help="""
        The new ``achVendID`` value.

        The four-character identifier for the vendor of the given type face.
        """,
    ),
    Param(
        "typo_ascender",
        int,
        flags=("-tasc", "--typo-ascender"),
        help="""
        The new ``sTypoAscender`` value.

        The typographic ascender of the font. This field should be combined with the
        ``sTypoDescender`` and ``sTypoLineGap`` values to determine default line spacing.
        """,
    ),
    Param(
        "typo_descender",
        int,
        flags=("-tdsc", "--typo-descender"),
        help="""
        The new ``sTypoDescender`` value.

        The typographic descender of the font. This field should be combined with the
        ``sTypoAscender`` and ``sTypoLineGap`` values to determine default line spacing.
        """,
    ),
    Param(
        "typo_line_gap",
        int,
        flags=("-tlg", "--typo-line-gap"),
        help="""
        The new ``sTypoLineGap`` value.

        The typographic line gap of the font. This field should be combined with the
        ``sTypoAscender`` and ``sTypoDescender`` values to determine default line spacing.
        """,
    ),
    Param(
        "win_ascent",
        int,
        flags=("-wasc", "--win-ascent"),
        help="""
        The new ``usWinAscent`` value.

        This field represents the “Windows ascender” metric. This should be used to specify the
        height above the baseline for a clipping region.
        """,
    ),
    Param(
        "win_descent",
        int,
        flags=("-wdsc", "--win-descent"),
        help="""
        The new ``usWinDescent`` value.

        This field represents the “Windows descender” metric. This should be used to specify the
        depth below the baseline for a clipping region.
        """,
    ),
    Param(
        "x_height",
        int,
        flags=("-xhgt", "--x-height"),
        help="""
        The new ``sxHeight`` value.

        This metric specifies the distance between the baseline and the approximate height of
        non-ascending lowercase letters measured in FUnits. This value would normally be
        specified by a type designer but in situations where that is not possible, for example
        when a legacy font is being converted, the value may be set equal to the top of the
        unscaled and unhinted glyph bounding box of the glyph encoded at U+0078 (LATIN SMALL
        LETTER X). If no glyph is encoded in this position the field should be set to 0.

        This metric, if specified, can be used in font substitution: the xHeight value of one
        font can be scaled to approximate the apparent size of another.

        This field was defined in version 2 of the ``OS/2`` table.
        """,
    ),
    Param(
        "cap_height",
        int,
        flags=("-chgt", "--cap-height"),
        help="""
        The new ``sCapHeight`` value.

        This metric specifies the distance between the baseline and the approximate height of
        uppercase letters measured in FUnits. This value would normally be specified by a type
        designer but in situations where that is not possible, for example when a legacy font
        is being converted, the value may be set equal to the top of the unscaled and unhinted
        glyph bounding box of the glyph encoded at U+0048 (LATIN CAPITAL LETTER H). If no glyph
        is encoded in this position the field should be set to 0.

        This metric, if specified, can be used in systems that specify type size by capital
        height measured in millimeters. It can also be used as an alignment metric; the top of a
        drop capital, for instance, can be aligned to the sCapHeight metric of the first line of
        text.

        This field was defined in version 2 of the ``OS/2`` table.
        """,
    ),
)

_FSSELECTION_PARAMS = (
    Param(
        "italic",
        bool,
        flags=("-it/-no-it", "--italic/--no-italic"),
        help="""
        Sets or clears the ``OS/2.fsSelection`` bit 0 (ITALIC).

        The bit 1 of the ``macStyle`` field in the ``head`` table will be set to the same value
        as bit 0 in the fsSelection field of the ``OS/2`` table.
        """,
    ),
    Param(
        "underscore",
        bool,
        flags=("-us/-no-us", "--underscore/--no-underscore"),
        help="""
        Sets or clears the ``OS/2.fsSelection`` bit 1 (UNDERSCORE).

        Set to indicate that the font glyphs are underscored. The bit 2 (UNDERLINE) of the
        ``macStyle`` field in the ``head`` table will be set to the same value.
        """,
    ),
    Param(
        "negative",
        bool,
        flags=("-ng/-no-ng", "--negative/--no-negative"),
        help="""
        Sets or clears the ``OS/2.fsSelection`` bit 2 (NEGATIVE).

        Set this bit when the font glyphs have their foreground and background reversed.
        """,
    ),
    Param(
        "outline",
        bool,
        flags=("-ol/-no-ol", "--outline/--no-outline"),
        help="""
        Sets or clears the ``OS/2.fsSelection`` bit 3 (OUTLINE).

        Set this bit when the font has outline glyphs. The bit 3 (OUTLINE) of the ``macStyle``
        field in the ``head`` table will be set to the same value.
        """,
    ),
    Param(
        "strikeout",
        bool,
        flags=("-so/-no-so", "--strikeout/--no-strikeout"),
        help="""
        Sets or clears the ``OS/2.fsSelection`` bit 4 (STRIKEOUT).

        Set this bit when the font has glyphs that are overstruck.
        """,
    ),
    Param(
        "bold",
        bool,
        flags=("-bd/-no-bd", "--bold/--no-bold"),
        help="""
        Sets or clears the ``OS/2.fsSelection`` bit 5 (BOLD).

        The bit 0 of the ``macStyle`` field in the ``head`` table will be set to the same value
        as ``fsSelection`` bit 5.
        """,
    ),
    Param(
        "regular",
        bool,
        flags=("-rg", "--regular"),
        help="""
        Sets the ``OS/2.fsSelection`` bit 6 (REGULAR).

        If bit 6 is set, then ``OS/2.fsSelection`` bits 0 and 5 will be cleared, as well as the
        ``macStyle`` bits 0 and 1 in the ``head`` table.
        """,
    ),
    Param(
        "use_typo_metrics",
        bool,
        flags=("-utm/-no-utm", "--use-typo-metrics/--no-use-typo-metrics"),
        help="""
        Sets or clears the ``OS/2.fsSelection`` bit 7 (USE_TYPO_METRICS).

        If set, it is strongly recommended that applications use ``OS/2.sTypoAscender -
        OS/2.sTypoDescender + OS/2.sTypoLineGap`` as the default line spacing for this font.

        Bit 7 was defined in version 4 of the ``OS/2`` table.
        """,
    ),
    Param(
        "wws_consistent",
        bool,
        flags=("-wws/-no-wws", "--wws-consistent/--no-wws-consistent"),
        help="""
        Sets or clears the ``OS/2.fsSelection`` bit 8 (WWS_CONSISTENT).

        If bit 8 is set, then ``name`` table strings for family and subfamily are provided that
        are consistent with a weight/width/slope family model without requiring the use of name
        IDs 21 or 22.

        Bit 8 was defined in version 4 of the ``OS/2`` table.
        """,
    ),
    Param(
        "oblique",
        bool,
        flags=("-obl/-no-obl", "--oblique/--no-oblique"),
        help="""
        Sets or clears the ``OS/2.fsSelection`` bit 9 (OBLIQUE).

        If bit 9 is set, then this font is to be considered an “oblique” style by processes
        which make a distinction between oblique and italic styles, such as Cascading Style
        Sheets font matching. For example, a font created by algorithmically slanting an upright
        face will set this bit.

        This bit, unlike the ITALIC bit (bit 0), is not related to style-linking in applications
        that assume a four-member font-family model comprised of regular, italic, bold and bold
        italic. It may be set or unset independently of the ITALIC bit. In most cases, if
        OBLIQUE is set, then ITALIC will also be set, though this is not required.

        Bit 9 was defined in version 4 of the ``OS/2`` table.
        """,
    ),
)

_FSTYPE_PARAMS = (
    Param(
        "embed_level",
        int,
        choices=(0, 2, 4, 8),
        flags=("-el", "--embed-level"),
        help="""
        Usage permissions. Valid fonts must set at most one of bits 1, 2 or 3; bit 0 is
        permanently reserved and must be zero. Valid values for this sub-field are 0, 2, 4 or 8.
        The meaning of these values is as follows:

        0: Installable embedding: the font may be embedded, and may be permanently installed for
        use on a remote systems, or for use by other users. The user of the remote system
        acquires the identical rights, obligations and licenses for that font as the original
        purchaser of the font, and is subject to the same end-user license agreement, copyright,
        design patent, and/or trademark as was the original purchaser.

        2: Restricted License embedding: the font must not be modified, embedded or exchanged in
        any manner without first obtaining explicit permission of the legal owner.

        4: Preview & Print embedding: the font may be embedded, and may be temporarily loaded on
        other systems for purposes of viewing or printing the document. Documents containing
        Preview & Print fonts must be opened “read-only”; no edits can be applied to the
        document.

        8: Editable embedding: the font may be embedded, and may be temporarily loaded on other
        systems. As with Preview & Print embedding, documents containing Editable fonts may be
        opened for reading. In addition, editing is permitted, including ability to format new
        text using the embedded font, and changes may be saved.
        """,
    ),
    Param(
        "no_subsetting",
        bool,
        flags=("-ns/-no-ns", "--no-subsetting/--subsetting"),
        help="""
        Sets or clears the ``OS/2.fsType`` bit 8 (NO_SUBSETTING).

        When this bit is set, the font may not be subsetted prior to embedding. Other embedding
        restrictions specified in bits 0 to 3 and bit 9 also apply.
        """,
    ),
    Param(
        "bitmap_embed_only",
        bool,
        flags=("-beo/-no-beo", "--bitmap-embed-only/--no-bitmap-embed-only"),
        help="""
        Sets or clears the ``OS/2.fsType`` bit 9 (BITMAP_EMBED_ONLY).

        When this bit is set, only bitmaps contained in the font may be embedded. No outline
        data may be embedded. If there are no bitmaps available in the font, then the font is
        considered unembeddable and the embedding services will fail. Other embedding
        restrictions specified in bits 0-3 and 8 also apply.
        """,
    ),
)

_PANOSE_PARAMS = (
    Param(
        "bFamilyType",
        int,
        min=0,
        max=5,
        flags=("-ft", "--family-type"),
        help="Sets the 'bFamilyType' value.",
    ),
    Param(
        "bSerifStyle",
        int,
        min=0,
        max=15,
        flags=("-ss", "--serif-style"),
        help="Sets the 'bSerifStyle' value.",
    ),
    Param(
        "bWeight",
        int,
        min=0,
        max=11,
        flags=("-wt", "--weight"),
        help="Sets the 'bWeight' value.",
    ),
    Param(
        "bProportion",
        int,
        min=0,
        max=9,
        flags=("-pr", "--proportion"),
        help="Sets the 'bProportion' value.",
    ),
    Param(
        "bContrast",
        int,
        min=0,
        max=9,
        flags=("-ct", "--contrast"),
        help="Sets the 'bContrast' value.",
    ),
    Param(
        "bStrokeVariation",
        int,
        min=0,
        max=9,
        flags=("-sv", "--stroke-variation"),
        help="Sets the 'bStrokeVariation' value.",
    ),
    Param(
        "bArmStyle",
        int,
        min=0,
        max=11,
        flags=("-as", "--arm-style"),
        help="Sets the 'bArmStyle' value.",
    ),
    Param(
        "bLetterForm",
        int,
        min=0,
        max=15,
        flags=("-lf", "--letter-form"),
        help="Sets the 'bLetterForm' value.",
    ),
    Param(
        "bMidline",
        int,
        min=0,
        max=13,
        flags=("-ml", "--midline"),
        help="Sets the 'bMidline' value.",
    ),
    Param(
        "bXHeight",
        int,
        min=0,
        max=7,
        flags=("-xh", "--x-height"),
        help="Sets the 'bXHeight' value.",
    ),
)

_UPGRADE_PARAMS = (
    Param(
        "target_version",
        int,
        min=1,
        max=5,
        required=True,
        flags=("-t", "--target-version"),
        help="The version of the OS/2 table to set.",
    ),
)


def _check_os2_version(font: Font, attr: str, result: OperationResult) -> bool:
    if font.t_os_2.version < 2:
        result.error(
            f"OS/2 version {font.t_os_2.version} has no {attr}: upgrade it with 'ftcli os2 upgrade'"
        )
        return False
    return True


def _set_height(font: Font, attr: str, calc: Callable[[], int]) -> OperationResult:
    """Set ``sxHeight`` or ``sCapHeight`` to a calculated height."""
    result = OperationResult()
    if not _check_os2_version(font, attr, result):
        return result
    try:
        value = calc()
    except FontError as e:
        result.error(str(e))
        return result
    old_value = getattr(font.t_os_2, attr)
    setattr(font.t_os_2, attr, value)
    result.info(attr, old=str(old_value), new=str(value))
    result.modified = font.t_os_2.is_modified
    return result


def _height_from_glyph(font: Font, attr: str, glyph_name: str) -> OperationResult:
    """Set ``sxHeight`` or ``sCapHeight`` to the top of the bounding box of a glyph."""
    result = OperationResult()
    if not _check_os2_version(font, attr, result):
        return result
    if glyph_name not in font.ttfont.getGlyphOrder():
        result.error(f"The font has no glyph '{glyph_name}'")
        return result
    old_value = getattr(font.t_os_2, attr)
    setattr(font.t_os_2, attr, otRound(font.get_glyph_bounds(glyph_name)["y_max"]))
    result.info(attr, old=str(old_value), new=str(getattr(font.t_os_2, attr)))
    result.modified = font.t_os_2.is_modified
    return result


def _recalc_avg_width(font: Font) -> OperationResult:
    """
    Recalculates the xAvgCharWidth value of the OS/2 table.
    """
    font.t_os_2.table.recalcAvgCharWidth(font.ttfont)
    return OperationResult(modified=font.t_os_2.is_modified)


def _recalc_x_height(font: Font, glyph_name: str | None) -> OperationResult:
    """
    Recalculates the sxHeight value of the OS/2 table.

    By default, sxHeight is set to the flat x-height: the height of the straight horizontal
    segments at the top of the lowercase letters (x, z, v, w, y, u, n, m, r, p, q, a), without the
    overshoots of round arches and terminals. If no letter has a flat top, the top of the bounding
    box of 'x' (U+0078) is used.
    """
    if glyph_name is None:
        return _set_height(font, "x_height", font.calc_x_height)
    return _height_from_glyph(font, "x_height", glyph_name)


def _recalc_cap_height(font: Font, glyph_name: str | None) -> OperationResult:
    """
    Recalculates the sCapHeight value of the OS/2 table.

    By default, sCapHeight is set to the flat cap height: the height of the straight horizontal
    segments at the top of the capital letters, without overshoots. If no letter has a flat top,
    the top of the bounding box of 'H' (U+0048) is used.
    """
    if glyph_name is None:
        return _set_height(font, "cap_height", font.calc_cap_height)
    return _height_from_glyph(font, "cap_height", glyph_name)


def _recalc_max_context(font: Font) -> OperationResult:
    """
    Recalculates the usMaxContext value of the OS/2 table.
    """
    font.t_os_2.recalc_max_context()
    return OperationResult(modified=font.t_os_2.is_modified)


def _recalc_codepage_ranges(font: Font) -> OperationResult:
    """
    Recalculates the ulCodePageRange values of the OS/2 table.
    """
    font.t_os_2.recalc_code_page_ranges()
    return OperationResult(modified=font.t_os_2.is_modified)


def _recalc_unicode_ranges(font: Font, percentage: float) -> OperationResult:
    """
    Recalculates the ulUnicodeRange values of the OS/2 table based on a minimum percentage of
    coverage.
    """
    result = OperationResult()
    changed = font.t_os_2.recalc_unicode_ranges(percentage=percentage)
    for bit, name, state in sorted(changed):
        result.info(f"({bit}) {name}: {state}")
    result.modified = bool(changed)
    return result


def _set_attrs(font: Font, **values: int | str | None) -> OperationResult:
    """
    Sets miscellaneous attributes of the 'OS/2' table.
    """
    result = OperationResult()
    for attr, value in values.items():
        if value is not None:
            try:
                setattr(font.t_os_2, attr, value)
            except (ValueError, InvalidOS2VersionError) as e:
                result.warning(f"Error setting {attr} to {value}: {e}")
    result.modified = font.t_os_2.is_modified
    return result


# Parameters of ``os2.fsselection`` set through ``Font.flags`` (parameter -> attribute).
_STYLE_FLAGS = {"italic": "is_italic", "bold": "is_bold", "oblique": "is_oblique"}
# Parameters whose ``FsSelection`` attribute has another name.
_FS_SELECTION_BITS = {"outline": "outlined"}
# Parameters with a counterpart in ``head.macStyle``, which must agree with ``fsSelection``
# (parameter -> ``MacStyle`` attribute).
_MAC_STYLE_BITS = {"underscore": "underline", "outline": "outline"}


def _fs_selection(font: Font, **values: bool | None) -> OperationResult:
    """
    Sets flags in the fsSelection field of the OS/2 table.
    """
    for name, value in values.items():
        if value is None:
            continue
        if name == "regular":
            # Clears the bold and italic bits too, in OS/2 and head.
            font.flags.set_regular()
        elif name in _STYLE_FLAGS:
            # Keeps fsSelection, the REGULAR bit and head.macStyle consistent.
            setattr(font.flags, _STYLE_FLAGS[name], value)
        else:
            setattr(font.t_os_2.fs_selection, _FS_SELECTION_BITS.get(name, name), value)
            if name in _MAC_STYLE_BITS:
                setattr(font.t_head.mac_style, _MAC_STYLE_BITS[name], value)
    # The style flags live in both OS/2 and head.
    return OperationResult(modified=font.is_modified)


def _fs_type(font: Font, **values: int | bool | None) -> OperationResult:
    """
    Set font embedding licensing rights for the font, defined in the fsType field of the OS/2 table.
    """
    for attr, value in values.items():
        if hasattr(font.t_os_2, attr) and value is not None:
            setattr(font.t_os_2, attr, value)
    return OperationResult(modified=font.t_os_2.is_modified)


def _panose(font: Font, **values: int | None) -> OperationResult:
    """
    Sets the PANOSE classification in the OS/2 table.
    """
    for attr, value in values.items():
        if hasattr(font.t_os_2.table.panose, attr) and value is not None:
            setattr(font.t_os_2.table.panose, attr, value)
    return OperationResult(modified=font.t_os_2.is_modified)


def _upgrade(font: Font, target_version: int) -> OperationResult:
    """
    Upgrades the OS/2 table version.

    If the target version is less or equal to the current version, the table is not modified.
    """
    result = OperationResult()
    if target_version <= font.t_os_2.version:
        result.info(f"OS/2 table version is {font.t_os_2.version}, not lower than {target_version}")
        return result
    font.t_os_2.upgrade(target_version)
    result.modified = font.t_os_2.is_modified
    return result


register(Operation(id="os2.recalc-avg-width", run=_recalc_avg_width))
register(Operation(id="os2.recalc-x-height", run=_recalc_x_height, params=_RECALC_X_HEIGHT_PARAMS))
register(
    Operation(id="os2.recalc-cap-height", run=_recalc_cap_height, params=_RECALC_CAP_HEIGHT_PARAMS)
)
register(Operation(id="os2.recalc-max-context", run=_recalc_max_context))
register(Operation(id="os2.recalc-codepage-ranges", run=_recalc_codepage_ranges))
register(
    Operation(
        id="os2.recalc-unicode-ranges",
        run=_recalc_unicode_ranges,
        params=_RECALC_UNICODE_RANGES_PARAMS,
    )
)
register(Operation(id="os2.set-attrs", run=_set_attrs, params=_SET_ATTRS_PARAMS, requires_any=True))
register(
    Operation(
        id="os2.fsselection", run=_fs_selection, params=_FSSELECTION_PARAMS, requires_any=True
    )
)
register(Operation(id="os2.fstype", run=_fs_type, params=_FSTYPE_PARAMS, requires_any=True))
register(Operation(id="os2.panose", run=_panose, params=_PANOSE_PARAMS, requires_any=True))
register(Operation(id="os2.upgrade", run=_upgrade, params=_UPGRADE_PARAMS))
