"""The operations of the ``ftcli cmap`` commands that change the fonts."""

from foundrytools_cli.lib.core.font import Font
from foundrytools_cli.lib.operations import Operation, OperationResult, Param, register

# The description of each operation is the docstring of the function that runs it.

_REBUILD_PARAMS = (
    Param(
        "from_glyph_names",
        bool,
        default=False,
        flags=("--from-glyph-names",),
        help="""
        Rebuild the cmap from the glyph names: each codepoint a glyph name stands for is mapped to
        that glyph, replacing the glyph it was mapped to (the changed mappings are listed). The
        other mappings, such as a second codepoint of ``space`` or the codepoints of ``a.alt`` or
        ``glyph7``, are kept. Macintosh subtables are dropped.
        """,
    ),
)


def _cp(codepoint: int) -> str:
    """A codepoint as ``U+XXXX``."""
    return f"U+{codepoint:04X}"


def _rebuild(font: Font, from_glyph_names: bool) -> OperationResult:
    """
    Map the unmapped glyphs whose name stands for a codepoint (``eacute``, ``uni00E9``,
    ``u1F600``).

    Existing mappings and subtables are kept: the new mappings are added to the Unicode
    subtables, and format 12 subtables are created only if a codepoint above U+FFFF is added.
    Unmapped glyphs whose codepoint is already mapped to another glyph are listed.
    """
    result = OperationResult()
    if font.t_cmap.is_symbol_only():
        result.warning("Symbol fonts (cmap subtable 3, 0 only) are not supported")
        return result

    if from_glyph_names:
        diff = font.t_cmap.diff_from_glyph_names()
        if diff.removed:
            result.warning("Mappings removed", items=[f"{_cp(cp)} {g}" for cp, g in diff.removed])
        if diff.changed:
            result.warning(
                "Mappings changed",
                items=[f"{_cp(cp)} {old} -> {new}" for cp, old, new in diff.changed],
            )
        if diff.added:
            result.info("Mappings added", items=[f"{_cp(cp)} -> {g}" for cp, g in diff.added])
        font.t_cmap.rebuild_from_glyph_names()
        result.modified = font.t_cmap.is_modified
        return result

    to_add, duplicates = font.t_cmap.find_mappings_from_glyph_names()
    if to_add:
        result.info(
            "Remapped glyphs", items=[f"{g} -> {_cp(cp)}" for cp, g in sorted(to_add.items())]
        )
    if duplicates:
        result.warning(
            "Not mapped, codepoint already used",
            items=[f"{g}: {_cp(cp)} is mapped to {mapped}" for cp, g, mapped in duplicates],
        )
    if to_add:
        font.t_cmap.add_mappings(to_add)
        result.modified = True
    return result


def _drop_mac(font: Font) -> OperationResult:
    """
    Remove the legacy Macintosh (platform 1) cmap subtables. Modern systems use the Unicode
    subtables.
    """
    result = OperationResult()
    removed = font.t_cmap.remove_mac_subtables()
    if removed:
        result.info(f"Removed {removed} Macintosh subtable(s)")
        result.modified = True
    return result


register(Operation(id="cmap.rebuild", run=_rebuild, params=_REBUILD_PARAMS))
register(Operation(id="cmap.drop-mac", run=_drop_mac))
