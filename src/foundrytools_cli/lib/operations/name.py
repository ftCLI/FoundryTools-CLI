"""The operations of the ``ftcli name`` commands."""

from foundrytools_cli.lib.constants import NameIds
from foundrytools_cli.lib.core.font import Font
from foundrytools_cli.lib.operations import Operation, OperationResult, Param, register
from foundrytools_cli.lib.utils.ps_names import postscript_name_error

# The description of each operation is the docstring of the function that runs it.

_DEL_NAMES_PARAMS = (
    Param(
        "name_ids",
        int,
        min=0,
        required=True,
        multiple=True,
        flags=("-n", "--name-ids"),
        help="""
        Specify the name IDs to be delete.

        Example: ``-n 1 -n 2`` will delete name IDs 1 and 2.
        """,
    ),
    Param(
        "platform_id",
        int,
        min=0,
        max=4,
        flags=("-p", "--platform-id"),
        help="""
        Specify the platform ID of the NameRecords to delete.

        Example: ``-p 1`` will modify only NameRecords with platform ID 1.
        """,
    ),
    Param(
        "language_string",
        str,
        flags=("-l", "--language-string"),
        help="""
        Specify the language of the NameRecords to delete. By default, the NameRecords in all the
        languages are deleted.

        Example: ``-l en`` will delete only NameRecords with language code "en".
        """,
    ),
)

_FIND_REPLACE_PARAMS = (
    Param(
        "old_string",
        str,
        required=True,
        flags=("-os", "--old-string"),
        help="The string to be replaced in the NameRecords.",
    ),
    Param(
        "new_string",
        str,
        required=True,
        flags=("-ns", "--new-string"),
        help="The string to replace the old string with in the NameRecords.",
    ),
    Param(
        "name_ids",
        int,
        min=0,
        multiple=True,
        flags=("-n", "--name-ids"),
        help="""
        Specify the name IDs to be modified.

        Example: ``-n 1 -n 2`` will modify name IDs 1 and 2.
        """,
    ),
    Param(
        "skip_name_ids",
        int,
        min=0,
        multiple=True,
        flags=("-x", "--skip-name-ids"),
        help="""
        Specify the name IDs to skip.

        Example: ``-x 1 -x 2`` will skip name IDs 1 and 2.
        """,
    ),
    Param(
        "platform_id",
        int,
        min=0,
        max=4,
        flags=("-p", "--platform-id"),
        help="""
        Specify the platform ID of the NameRecords to modify.

        Example: ``-p 1`` will modify only NameRecords with platform ID 1.
        """,
    ),
)

_SET_NAME_PARAMS = (
    Param(
        "name_string",
        str,
        required=True,
        flags=("-s", "--string"),
        help="The string to set in the NameRecord",
    ),
    Param(
        "name_id",
        int,
        min=0,
        required=True,
        flags=("-n", "--name-id"),
        help="The name ID of the NameRecord to set",
    ),
    Param(
        "platform_id",
        int,
        choices=(1, 3),
        flags=("-p", "--platform-id"),
        help="""
        Specify the platform ID of the NameRecords to add. By default, the
        Windows NameRecord is written, and the Macintosh one only if the font already has Macintosh
        NameRecords.

        
        1: Macintosh
        3: Windows

        Example: ``-p 1`` will only add NameRecords with platform ID 1.
        """,
    ),
    Param(
        "language_string",
        str,
        default="en",
        flags=("-l", "--language-string"),
        help="""
        The language of the NameRecord, as a BCP 47 language code (``en``, ``de``, ``it``...).
        """,
    ),
)

_BUILD_UNIQUE_ID_PARAMS = (
    Param(
        "alternate",
        bool,
        default=False,
        flags=("-alt", "--alternate"),
        help="Build the unique ID using the font's family name and subfamily name.",
    ),
    Param(
        "platform_id",
        int,
        choices=(1, 3),
        flags=("-p", "--platform-id"),
        help="""
        Specify the platform ID to build the unique ID for. By default, the
        Windows NameRecord is written, and the Macintosh one only if the font already has Macintosh
        NameRecords.
        """,
    ),
)

_BUILD_FULL_NAME_PARAMS = (
    Param(
        "platform_id",
        int,
        choices=(1, 3),
        flags=("-p", "--platform-id"),
        help="""
        Specify the platform ID to build the Full Name for. By default, the
        Windows NameRecord is written, and the Macintosh one only if the font already has Macintosh
        NameRecords.
        """,
    ),
)

_BUILD_VERSION_STRING_PARAMS = (
    Param(
        "platform_id",
        int,
        choices=(1, 3),
        flags=("-p", "--platform-id"),
        help="""
        Specify the platform ID to build the Version String for. By default, the
        Windows NameRecord is written, and the Macintosh one only if the font already has Macintosh
        NameRecords.
        """,
    ),
)

_BUILD_POSTSCRIPT_NAME_PARAMS = (
    Param(
        "platform_id",
        int,
        choices=(1, 3),
        flags=("-p", "--platform-id"),
        help="""
        Specify the platform ID to build the PostScript Name for. By default, the
        Windows NameRecord is written, and the Macintosh one only if the font already has Macintosh
        NameRecords.
        """,
    ),
)


def _changed(font: Font) -> OperationResult:
    return OperationResult(modified=font.t_name.is_modified)


def _del_names(
    font: Font, name_ids: tuple[int, ...], platform_id: int | None, language_string: str | None
) -> OperationResult:
    """
    Delete the specified NameRecords from the ``name`` table.
    """
    font.t_name.remove_names(
        name_ids=name_ids, platform_id=platform_id, language_string=language_string
    )
    return _changed(font)


def _del_empty_names(font: Font) -> OperationResult:
    """
    Deletes empty NameRecords from the ``name`` table.
    """
    font.t_name.remove_empty_names()
    return _changed(font)


def _del_mac_names(font: Font) -> OperationResult:
    """
    Delete all the Macintosh NameRecords (platform ID 1) from the ``name`` table. Use ``name
    build-mac-names`` to build them again.
    """
    font.t_name.remove_mac_names()
    return _changed(font)


def _del_unused_names(font: Font) -> OperationResult:
    """
    Delete unused NameRecords from the ``name`` table.
    """
    font.t_name.table.removeUnusedNames(font.ttfont)
    return _changed(font)


def _invalid_postscript_names(font: Font) -> set[str]:
    names = {
        str(r.toUnicode()) for r in font.t_name.table.names if r.nameID == NameIds.POSTSCRIPT_NAME
    }
    return {name for name in names if postscript_name_error(name)}


def _find_replace(  # noqa: PLR0913
    font: Font,
    old_string: str,
    new_string: str,
    name_ids: tuple[int, ...] | None,
    skip_name_ids: tuple[int, ...] | None,
    platform_id: int | None,
) -> OperationResult:
    """
    Find and replace text in the specified NameRecords.
    """
    invalid_before = _invalid_postscript_names(font)
    font.t_name.find_replace(
        old_string=old_string,
        new_string=new_string,
        name_ids_to_process=name_ids,
        name_ids_to_skip=skip_name_ids,
        platform_id=platform_id,
    )
    result = _changed(font)
    if result.modified:
        for name in _invalid_postscript_names(font) - invalid_before:
            result.warning(
                f"{postscript_name_error(name)}. Use '-x 6' to leave name ID 6 out, then set it "
                "with 'ftcli name set-name -n 6'"
            )
    mismatch = font.postscript_name_mismatch() if result.modified else None
    if mismatch is not None:
        result.warning(
            f"The PostScript name ({mismatch[0]}) and the CFF FontName ({mismatch[1]}) differ: use "
            "'ftcli name build-postscript-name' or 'ftcli cff set-names --font-name' to align them"
        )
    return result


def _set_name(
    font: Font,
    name_string: str,
    name_id: int,
    platform_id: int | None,
    language_string: str,
) -> OperationResult:
    """
    Set the string of the specified NameRecord in the ``name`` table.

    The PostScript name (name ID 6) must have 1 to 63 printable ASCII characters, without spaces
    and without ``[](){}<>/%``.
    """
    error = postscript_name_error(name_string) if name_id == NameIds.POSTSCRIPT_NAME else None
    if error:
        raise ValueError(error)
    font.t_name.set_name(
        name_id=name_id,
        name_string=name_string,
        platform_id=platform_id,
        language_string=language_string,
    )
    return _changed(font)


def _strip_names(font: Font) -> OperationResult:
    """
    Remove leading and trailing whitespace from the NameRecords.
    """
    font.t_name.strip_names()
    return _changed(font)


def _build_unique_id(font: Font, alternate: bool, platform_id: int | None) -> OperationResult:
    """
    Builds the NameID 3 (Unique ID).

    If the ``--alternate`` flag is set, the unique ID is built using the following fields:

    ``Manufacturer Name: Family Name - Subfamily Name: Creation Year``

    Otherwise, the unique ID is built using the following fields (Default):

    ``Font Revision;Vendor ID;PostScript Name``
    """
    font.t_name.build_unique_identifier(platform_id=platform_id, alternate=alternate)
    return _changed(font)


def _build_full_name(font: Font, platform_id: int | None) -> OperationResult:
    """
    Builds the NameID 4 (Full Font Name).
    """
    font.t_name.build_full_font_name(platform_id=platform_id)
    return _changed(font)


def _build_version_string(font: Font, platform_id: int | None) -> OperationResult:
    """
    Builds the NameID 5 (Version String).
    """
    font.t_name.build_version_string(platform_id=platform_id)
    return _changed(font)


def _build_postscript_name(font: Font, platform_id: int | None) -> OperationResult:
    """
    Builds the NameID 6 (PostScript Name). In CFF fonts, the CFF ``FontName`` gets the same value.

    Letters with accents are written as plain ones (``é`` as ``e``). The font is not changed when
    the family and style names don't make a valid PostScript name: 1 to 63 printable ASCII
    characters, without ``[](){}<>/%``.
    """
    font.t_name.build_postscript_name(platform_id=platform_id)
    # fontbakery requires the CFF FontName to match the PostScript name.
    if font.is_cff:
        font.t_cff_.set_names(fontNames=font.t_name.get_debug_name(6))
        return OperationResult(modified=font.t_name.is_modified or font.t_cff_.is_modified)
    return _changed(font)


def _build_mac_names(font: Font) -> OperationResult:
    """
    Builds the Macintosh-specific names.

    The following names are built: 1 (Font Family Name), 2 (Font Subfamily Name), 4
    (Full Font Name), 5 (Version String), 6 (PostScript Name).
    """
    font.t_name.build_mac_names()
    return _changed(font)


register(Operation(id="name.del-names", run=_del_names, params=_DEL_NAMES_PARAMS))
register(Operation(id="name.del-empty-names", run=_del_empty_names))
register(Operation(id="name.del-mac-names", run=_del_mac_names))
register(Operation(id="name.del-unused-names", run=_del_unused_names))
register(Operation(id="name.find-replace", run=_find_replace, params=_FIND_REPLACE_PARAMS))
register(Operation(id="name.set-name", run=_set_name, params=_SET_NAME_PARAMS))
register(Operation(id="name.strip-names", run=_strip_names))
register(Operation(id="name.build-unique-id", run=_build_unique_id, params=_BUILD_UNIQUE_ID_PARAMS))
register(Operation(id="name.build-full-name", run=_build_full_name, params=_BUILD_FULL_NAME_PARAMS))
register(
    Operation(
        id="name.build-version-string",
        run=_build_version_string,
        params=_BUILD_VERSION_STRING_PARAMS,
    )
)
register(
    Operation(
        id="name.build-postscript-name",
        run=_build_postscript_name,
        params=_BUILD_POSTSCRIPT_NAME_PARAMS,
    )
)
register(Operation(id="name.build-mac-names", run=_build_mac_names))
