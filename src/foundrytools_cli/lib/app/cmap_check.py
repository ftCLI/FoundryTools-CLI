"""
Check the ``cmap`` table of a font.

The check reports what ``cmap rebuild`` would add (unmapped glyphs whose name stands for a free
codepoint), unmapped glyphs whose codepoint is taken, glyph names that contradict the mapping,
glyphs mapped to several codepoints, and subtable issues: missing Windows subtables, legacy
Macintosh subtables, Unicode subtables that disagree with each other.
"""

from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from fontTools.agl import AGL2UV

from foundrytools_cli.lib.constants import T_CMAP
from foundrytools_cli.lib.utils.unicode import codepoint_from_glyph_name

if TYPE_CHECKING:
    from foundrytools_cli.lib.core.font import Font

__all__ = ["CmapReport", "run"]


@dataclass
class CmapReport:  # pylint: disable=too-many-instance-attributes
    """The result of :func:`run`."""

    #: The subtables, as ``(platformID, platEncID, format, number of mappings)``.
    subtables: list[tuple[int, int, int, int]] = field(default_factory=list)
    #: ``True`` if the font has only a symbol (3, 0) subtable.
    symbol_only: bool = False
    #: ``True`` if the font has no (3, 1) or (3, 10) subtable (and is not a symbol font).
    missing_windows_unicode: bool = False
    #: ``True`` if the font has a legacy Macintosh (1, 0) subtable.
    has_mac_roman: bool = False
    #: Unicode subtables whose mappings differ from the others, as ``(platformID, platEncID)``.
    inconsistent_subtables: list[tuple[int, int]] = field(default_factory=list)
    #: Unmapped glyphs whose name stands for a free codepoint, as ``(codepoint, glyph)``.
    mappable: list[tuple[int, str]] = field(default_factory=list)
    #: Unmapped glyphs whose codepoint is taken, as ``(codepoint, unmapped glyph, mapped glyph)``.
    duplicates: list[tuple[int, str, str]] = field(default_factory=list)
    #: Mapped glyphs whose name stands for another codepoint, as
    #: ``(glyph, mapped codepoints, codepoint of the name)``.
    name_mismatches: list[tuple[str, list[int], int]] = field(default_factory=list)
    #: Glyphs mapped to more than one codepoint, as ``(glyph, codepoints)``.
    multi_mapped: list[tuple[str, list[int]]] = field(default_factory=list)
    #: Number of glyphs not mapped in any Unicode subtable.
    unmapped_count: int = 0

    @property
    def has_issues(self) -> bool:
        """``True`` if the report has something that may need fixing."""
        return bool(
            self.missing_windows_unicode
            or self.has_mac_roman
            or self.inconsistent_subtables
            or self.mappable
            or self.duplicates
            or self.name_mismatches
        )


def _name_codepoints(glyph_name: str) -> set[int]:
    """Codepoints a glyph name stands for, in the data file and in the AGL."""
    codepoints = set()
    codepoint = codepoint_from_glyph_name(glyph_name)
    if codepoint is not None:
        codepoints.add(codepoint)
    if glyph_name in AGL2UV:
        codepoints.add(AGL2UV[glyph_name])
    return codepoints


def _inconsistent_subtables(font: "Font") -> list[tuple[int, int]]:
    """Unicode subtables that miss mappings of the others, or map codepoints differently."""
    unicode_map = font.t_cmap.get_unicode_map()
    result = []
    for table in font.ttfont[T_CMAP].tables:
        is_symbol = table.platformID == 3 and table.platEncID == 0
        if not table.isUnicode() or is_symbol or table.format not in (4, 12):
            continue
        expected = {cp: g for cp, g in unicode_map.items() if table.format == 12 or cp <= 0xFFFF}
        if table.cmap != expected:
            result.append((table.platformID, table.platEncID))
    return result


def run(font: "Font") -> CmapReport:
    """
    Check the ``cmap`` table of a font. The font is not changed.

    :param font: The font to check.
    :return: The report.
    :raises KeyError: If the font has no ``cmap`` table.
    """
    if T_CMAP not in font.ttfont:
        raise KeyError("The font has no cmap table")

    cmap = font.t_cmap
    tables = cmap.table.tables
    report = CmapReport(
        subtables=[
            (
                t.platformID,
                t.platEncID,
                t.format,
                sum(len(v) for v in t.uvsDict.values()) if t.format == 14 else len(t.cmap),
            )
            for t in tables
        ],
        symbol_only=cmap.is_symbol_only(),
        has_mac_roman=any(t.platformID == 1 and t.platEncID == 0 for t in tables),
    )
    if report.symbol_only:
        return report

    keys = {(t.platformID, t.platEncID) for t in tables}
    report.missing_windows_unicode = not keys & {(3, 1), (3, 10)}
    report.inconsistent_subtables = _inconsistent_subtables(font)

    to_add, report.duplicates = cmap.find_mappings_from_glyph_names()
    report.mappable = sorted(to_add.items())
    report.unmapped_count = len(cmap.get_unmapped_glyphs())

    for glyph_name, codepoints in cmap.get_glyph_codepoints().items():
        if len(codepoints) > 1:
            report.multi_mapped.append((glyph_name, codepoints))
        name_codepoints = _name_codepoints(glyph_name)
        if name_codepoints and not name_codepoints & set(codepoints):
            report.name_mismatches.append((glyph_name, codepoints, min(name_codepoints)))

    return report
