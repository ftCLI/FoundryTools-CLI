"""Writes the data of an ``ftcli assistant`` row to a font."""

from fontTools.misc.timeTools import timestampToString

from foundrytools_cli.lib import Font
from foundrytools_cli.lib.assistant.fonts_data import FontRow
from foundrytools_cli.lib.assistant.naming import (
    FontInfo,
    NameSet,
    NamingOptions,
    build_names,
    built_postscript_name_error,
)
from foundrytools_cli.lib.utils.ps_names import cff_string_error

WINDOWS_ENGLISH = (3, 1, 0x409)
CFF_NAME_ATTRS = ("FullName", "FamilyName", "Weight", "version")


def get_font_info(font: Font) -> FontInfo:
    """Reads from a font the values the names depend on."""
    version = font.t_name.table.getName(5, *WINDOWS_ENGLISH)
    suffix = ""
    if version is not None:
        text = version.toUnicode()
        if ";" in text:
            suffix = text[text.index(";") :]
    manufacturer = font.t_name.table.getDebugName(8) or font.t_name.table.getDebugName(9) or ""
    return FontInfo(
        font_revision=font.t_head.font_revision,
        vendor_id=font.t_os_2.vendor_id.replace(" ", "").strip("\x00"),
        manufacturer=manufacturer,
        year_created=timestampToString(font.t_head.created_timestamp).split(" ")[-1],
        version_suffix=suffix,
        postscript_name=font.t_name.get_debug_name(6),
        full_name=str(font.t_name.table.getBestFullName()),
    )


def _set_name(font: Font, name_id: int, string: str) -> None:
    """Writes a Windows NameRecord; the Macintosh one is updated only if it already exists."""
    font.t_name.set_name(name_id=name_id, name_string=string, platform_id=3)
    if any(n.nameID == name_id and n.platformID == 1 for n in font.t_name.table.names):
        font.t_name.set_name(name_id=name_id, name_string=string, platform_id=1)


def _set_flags(font: Font, name_set: NameSet) -> None:
    fs_selection = font.t_os_2.fs_selection
    mac_style = font.t_head.mac_style
    fs_selection.bold = mac_style.bold = name_set.is_bold
    fs_selection.italic = mac_style.italic = name_set.is_italic
    fs_selection.regular = not (name_set.is_bold or name_set.is_italic)
    # Bits 7-9 of fsSelection are defined only in OS/2 version 4 and later.
    if font.t_os_2.version >= 4:
        fs_selection.oblique = name_set.is_oblique
        fs_selection.wws_consistent = name_set.wws_consistent
    elif name_set.is_oblique:
        name_set.warnings.append(
            f"OS/2 version {font.t_os_2.version}: the oblique bit (fsSelection bit 9) needs "
            "version 4 or later and was not set"
        )


def _cff_names(font: Font) -> tuple:
    top_dict = font.t_cff_.top_dict
    return (
        tuple(font.t_cff_.table.cff.fontNames),
        *(getattr(top_dict, attr, None) for attr in CFF_NAME_ATTRS),
    )


def _cff_names_error(name_set: NameSet) -> str | None:
    """Says why the CFF names can't be written: they are ASCII, or the font can't be saved."""
    for attr, value in (
        ("FullName", name_set.cff_full_name),
        ("FamilyName", name_set.cff_family_name),
        ("Weight", name_set.cff_weight),
    ):
        error = cff_string_error(value) if value else None
        if error:
            return f"CFF {attr}: {error}"
    return None


def _set_cff_names(font: Font, name_set: NameSet) -> bool:
    before = _cff_names(font)
    font.t_cff_.table.cff.fontNames = [name_set.cff_font_name]
    top_dict = font.t_cff_.top_dict
    top_dict.FullName = name_set.cff_full_name
    top_dict.FamilyName = name_set.cff_family_name
    top_dict.Weight = name_set.cff_weight
    top_dict.version = name_set.cff_version
    changed = _cff_names(font) != before
    if changed:
        font.t_cff_.mark_modified()
    return changed


def run(font: Font, row: FontRow, options: NamingOptions) -> tuple[bool, NameSet]:
    """
    Writes style flags, ``usWeightClass``, ``usWidthClass``, names and, optionally, CFF names.

    nameID 16 and 17 are removed when they are equal to nameID 1 and 2. The WWS bit of
    ``fsSelection`` is set when nameID 17 holds only weight, width and slope words (OS/2 version 4
    and later); otherwise it's cleared and nameID 21/22 are written.

    :param font: The font to modify.
    :param row: The row of the fonts data.
    :param options: The naming options.
    :return: Whether the font was modified, and the values that were built.
    :raises ValueError: If the PostScript name, or a name for the CFF table, is not valid. The font
        is not changed.
    """
    name_set = build_names(row, get_font_info(font), options)
    error = built_postscript_name_error(name_set.names)
    if error is None and options.cff and font.is_cff:
        error = _cff_names_error(name_set)
    if error:
        raise ValueError(error)

    _set_flags(font, name_set)
    font.t_os_2.weight_class = name_set.weight_class
    font.t_os_2.width_class = name_set.width_class

    for name_id in sorted(name_set.names):
        string = name_set.names[name_id]
        if name_id in (16, 17):
            base = font.t_name.table.getName(name_id - 15, *WINDOWS_ENGLISH)
            if base is not None and base.toUnicode() == string:
                font.t_name.remove_names(name_ids=(name_id,))
                continue
        _set_name(font, name_id, string)

    # nameID 21/22 are needed only when the font is not WWS-consistent.
    if name_set.wws_consistent:
        font.t_name.remove_names(
            name_ids=tuple(i for i in (21, 22) if i not in options.exclude_name_ids)
        )

    cff_modified = False
    if options.cff and font.is_cff:
        cff_modified = _set_cff_names(font, name_set)

    modified = (
        font.t_name.is_modified
        or font.t_os_2.is_modified
        or font.t_head.is_modified
        or cff_modified
    )
    return modified, name_set
