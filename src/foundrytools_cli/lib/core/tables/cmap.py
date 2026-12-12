from dataclasses import dataclass, field

from fontTools.ttLib import TTFont
from fontTools.ttLib.tables._c_m_a_p import CmapSubtable, table__c_m_a_p

from foundrytools_cli.lib.constants import T_CMAP
from foundrytools_cli.lib.core.tables.default import DefaultTbl, limit_changes
from foundrytools_cli.lib.utils.unicode import (
    cmap_from_glyph_names,
    create_cmap_tables,
    setup_character_map,
)


@dataclass
class CmapDiff:
    """Differences between the Unicode mappings of a font and the ones its glyph names stand for."""

    #: Mappings that are only in the new map, as ``(codepoint, glyph)``.
    added: list[tuple[int, str]] = field(default_factory=list)
    #: Mappings that are only in the current map, as ``(codepoint, glyph)``.
    removed: list[tuple[int, str]] = field(default_factory=list)
    #: Codepoints mapped to another glyph, as ``(codepoint, current glyph, new glyph)``.
    changed: list[tuple[int, str, str]] = field(default_factory=list)
    #: The new map.
    mapping: dict[int, str] = field(default_factory=dict)


def _is_symbol(table: CmapSubtable) -> bool:
    """Return ``True`` for a Windows symbol (3, 0) subtable."""
    return table.platformID == 3 and table.platEncID == 0


class CmapTable(DefaultTbl):  # pylint: disable=too-few-public-methods
    """This class extends the fontTools ``cmap`` table."""

    def __init__(self, ttfont: TTFont) -> None:
        """
        Initializes the ``cmap`` table handler.

        :param ttfont: The ``TTFont`` object.
        :type ttfont: TTFont
        """
        super().__init__(ttfont=ttfont, table_tag=T_CMAP)

    def changes(self) -> list[str]:
        """
        Describe the subtables and mappings added, removed or changed since the wrapper was
        created: ``(3, 1, 4) U+00A0: added "space"``.
        """
        if not self.is_modified:
            return []

        def subtables(table: table__c_m_a_p) -> dict[tuple[int, int, int], dict[int, str]]:
            return {
                (t.platformID, t.platEncID, t.format): dict(getattr(t, "cmap", {}) or {})
                for t in table.tables
            }

        old, new = subtables(self._snapshot), subtables(self.table)
        lines = []
        for key in sorted(old.keys() | new.keys()):
            label = f"({key[0]}, {key[1]}, {key[2]})"
            if key not in new:
                lines.append(f"{label}: subtable removed")
                continue
            if key not in old:
                lines.append(f"{label}: subtable added ({len(new[key])} mappings)")
                continue
            before, after = old[key], new[key]
            for code in sorted(before.keys() | after.keys()):
                if code not in after:
                    lines.append(f"{label} U+{code:04X}: removed")
                elif code not in before:
                    lines.append(f'{label} U+{code:04X}: added "{after[code]}"')
                elif before[code] != after[code]:
                    lines.append(f'{label} U+{code:04X}: "{before[code]}" -> "{after[code]}"')
        return limit_changes(lines) or ["changed"]

    @property
    def table(self) -> table__c_m_a_p:
        """
        The wrapped ``table__c_m_a_p`` table object.
        """
        return self._table

    @table.setter
    def table(self, value: table__c_m_a_p) -> None:
        """
        Wraps a new ``table__c_m_a_p`` object.
        """
        self._table = value
        self.mark_modified()

    def get_all_codepoints(self) -> set[int]:
        """
        Returns all the codepoints in the ``cmap`` table.

        :return: A set of codepoints
        :rtype: set[int]
        """
        codepoints = set()
        for table in self.table.tables:
            if table.isUnicode():
                codepoints.update(table.cmap.keys())
        return codepoints

    def is_symbol_only(self) -> bool:
        """
        Returns ``True`` if the font has a symbol (3, 0) subtable and no other Unicode subtable.

        :rtype: bool
        """
        tables = [t for t in self.table.tables if t.isUnicode() and t.format != 14]
        return bool(tables) and all(_is_symbol(t) for t in tables)

    def get_unicode_map(self) -> dict[int, str]:
        """
        Returns the mapping of all the Unicode subtables, without the symbol (3, 0) subtables
        whose codepoints are not Unicode values.

        :return: A dictionary mapping codepoints to glyph names.
        :rtype: dict[int, str]
        """
        mapping: dict[int, str] = {}
        for table in self.table.tables:
            if not table.isUnicode() or _is_symbol(table) or table.format == 14:
                continue
            for codepoint, glyph_name in table.cmap.items():
                mapping.setdefault(codepoint, glyph_name)
        return mapping

    def get_glyph_codepoints(self) -> dict[str, list[int]]:
        """
        Returns the Unicode codepoints of each mapped glyph, sorted. Symbol (3, 0) subtables are
        ignored.

        :return: A dictionary mapping glyph names to their sorted codepoints.
        :rtype: dict[str, list[int]]
        """
        reversed_map: dict[str, list[int]] = {}
        for codepoint, glyph_name in sorted(self.get_unicode_map().items()):
            reversed_map.setdefault(glyph_name, []).append(codepoint)
        return reversed_map

    def rename_glyphs(self, rename_map: dict[str, str]) -> bool:
        """
        Renames glyphs in all the subtables, including format 14 (Unicode Variation Sequences),
        Macintosh and symbol subtables. Codepoints are not changed.

        :param rename_map: A dictionary mapping old glyph names to new glyph names.
        :type rename_map: dict[str, str]
        :return: ``True`` if any glyph name was changed, ``False`` otherwise.
        :rtype: bool
        """
        changed = False
        for table in self.table.tables:
            if table.format == 14:
                for selector, records in table.uvsDict.items():
                    new_records = [
                        (codepoint, rename_map.get(name, name) if name is not None else None)
                        for codepoint, name in records
                    ]
                    if new_records != records:
                        table.uvsDict[selector] = new_records
                        changed = True
                continue
            new_cmap = {cp: rename_map.get(name, name) for cp, name in table.cmap.items()}
            if new_cmap != table.cmap:
                table.cmap = new_cmap
                changed = True
        if changed:
            self.mark_modified()
        return changed

    def get_unmapped_glyphs(self) -> list[str]:
        """
        Returns the glyphs that are not mapped in any Unicode subtable (symbol and Macintosh
        subtables are ignored), in glyph order.

        :return: A list of glyph names.
        :rtype: list[str]
        """
        mapped = set(self.get_glyph_codepoints())
        return [name for name in self.ttfont.getGlyphOrder() if name not in mapped]

    def find_mappings_from_glyph_names(
        self,
    ) -> tuple[dict[int, str], list[tuple[int, str, str]]]:
        """
        Finds the mappings that can be added for the unmapped glyphs whose name stands for a
        codepoint (``eacute``, ``uni00E9``, ``u1F600``).

        :return: A tuple with the mappings that can be added (codepoint -> glyph name) and the
            duplicates: unmapped glyphs whose codepoint is already mapped to another glyph, as
            ``(codepoint, unmapped glyph, mapped glyph)`` tuples.
        :rtype: tuple[dict[int, str], list[tuple[int, str, str]]]
        """
        current = self.get_unicode_map()
        candidates = cmap_from_glyph_names(glyphs_list=self.get_unmapped_glyphs())
        to_add: dict[int, str] = {}
        duplicates: list[tuple[int, str, str]] = []
        for codepoint, glyph_name in sorted(candidates.items()):
            if codepoint in current:
                duplicates.append((codepoint, glyph_name, current[codepoint]))
            else:
                to_add[codepoint] = glyph_name
        return to_add, duplicates

    def add_mappings(self, mapping: dict[int, str]) -> None:
        """
        Adds mappings to the existing Unicode subtables, keeping all the other subtables and
        mappings. BMP codepoints are added to every format 4 and format 12 Unicode subtable;
        codepoints above ``U+FFFF`` to the format 12 ones, which are created ((3, 10) and (0, 4))
        if the font has none. If the font has no Unicode subtable, (3, 1) and (0, 3) subtables are
        created.

        :param mapping: The mappings to add (codepoint -> glyph name).
        :type mapping: dict[int, str]
        :raises ValueError: If the font has only a symbol (3, 0) subtable.
        """
        if not mapping:
            return
        if self.is_symbol_only():
            raise ValueError("Mappings cannot be added to a symbol font")

        subtables = [
            t
            for t in self.table.tables
            if t.isUnicode() and not _is_symbol(t) and t.format in (4, 12)
        ]
        if not subtables:
            setup_character_map(ttfont=self.ttfont, mapping={**self.get_unicode_map(), **mapping})
            self.mark_modified()
            return

        has_supplementary = any(cp > 0xFFFF for cp in mapping)
        if has_supplementary and not any(t.format == 12 for t in subtables):
            full_map = {**self.get_unicode_map(), **mapping}
            for platform_id, plat_enc_id in ((3, 10), (0, 4)):
                self.table.tables.append(create_cmap_tables(12, platform_id, plat_enc_id, full_map))

        for table in subtables:
            for codepoint, glyph_name in mapping.items():
                if table.format == 4 and codepoint > 0xFFFF:
                    continue
                table.cmap[codepoint] = glyph_name
        self.mark_modified()

    def rebuild_character_map(
        self, remap_all: bool = False
    ) -> tuple[list[tuple[int, str]], list[tuple[int, str, str]]]:
        """
        Adds to the character map the unmapped glyphs whose name stands for a codepoint (see
        :meth:`find_mappings_from_glyph_names` and :meth:`add_mappings`). Existing mappings and
        subtables are kept.

        :param remap_all: Deprecated: use :meth:`rebuild_from_glyph_names`, which discards the
            existing mappings.
        :type remap_all: bool
        :return: A tuple containing the remapped and duplicate glyphs.
        :rtype: tuple[list[tuple[int, str]], list[tuple[int, str, str]]]
        :raises ValueError: If the font has only a symbol (3, 0) subtable.
        """
        if self.is_symbol_only():
            raise ValueError(
                "The font has only a symbol (3, 0) cmap subtable: the cmap cannot be rebuilt "
                "from glyph names"
            )
        if remap_all:
            diff = self.rebuild_from_glyph_names()
            return diff.added, []

        to_add, duplicates = self.find_mappings_from_glyph_names()
        self.add_mappings(to_add)
        return sorted(to_add.items()), duplicates

    def diff_from_glyph_names(self) -> "CmapDiff":
        """
        Compares the Unicode mappings with the ones the glyph names stand for, without changing
        the font (see :meth:`rebuild_from_glyph_names`).

        :return: The differences.
        :rtype: CmapDiff
        """
        current = self.get_unicode_map()
        new = cmap_from_glyph_names(glyphs_list=self.ttfont.getGlyphOrder())
        # Mappings that no glyph name claims are kept: second codepoints such as U+00A0 on
        # 'space' and U+00AD on 'hyphen', and glyphs whose names stand for no codepoint.
        new.update({cp: g for cp, g in current.items() if cp not in new})
        return CmapDiff(
            added=sorted((cp, g) for cp, g in new.items() if cp not in current),
            removed=sorted((cp, g) for cp, g in current.items() if cp not in new),
            changed=sorted(
                (cp, current[cp], g) for cp, g in new.items() if cp in current and current[cp] != g
            ),
            mapping=new,
        )

    def rebuild_from_glyph_names(self) -> "CmapDiff":
        """
        Rebuilds the Unicode mappings from the glyph names: each codepoint a glyph name stands for
        is mapped to that glyph, replacing the glyph it was mapped to. The other mappings are
        kept. Format 14 subtables (Unicode Variation Sequences) are kept; Macintosh and symbol
        subtables are dropped.

        :return: The differences between the old and the new mappings.
        :rtype: CmapDiff
        :raises ValueError: If the font has only a symbol (3, 0) subtable.
        """
        if self.is_symbol_only():
            raise ValueError("A symbol font cannot be rebuilt from glyph names")
        diff = self.diff_from_glyph_names()
        if diff.added or diff.removed or diff.changed or self._has_other_subtables():
            setup_character_map(ttfont=self.ttfont, mapping=diff.mapping)
            self.mark_modified()
        return diff

    def _has_other_subtables(self) -> bool:
        """``True`` if the cmap has subtables that ``setup_character_map`` would drop."""
        kept = {(3, 1, 4), (0, 3, 4), (3, 10, 12), (0, 4, 12)}
        return any(
            (t.platformID, t.platEncID, t.format) not in kept and t.format != 14
            for t in self.table.tables
        )

    def remove_mac_subtables(self) -> int:
        """
        Removes the legacy Macintosh (platform 1) subtables. Modern systems use the Unicode
        subtables.

        :return: The number of subtables removed.
        :rtype: int
        """
        tables = [t for t in self.table.tables if t.platformID != 1]
        removed = len(self.table.tables) - len(tables)
        if removed:
            self.table.tables = tables
            self.mark_modified()
        return removed

    def remove_codepoints(self, codepoints: set[int]) -> dict[int, str]:
        """
        Removes the given codepoints from every subtable. The glyphs stay in the font.

        :param codepoints: The codepoints to remove.
        :type codepoints: set[int]
        :return: The removed mappings, as ``{codepoint: glyph}``.
        :rtype: dict[int, str]
        """
        removed: dict[int, str] = {}
        for subtable in self.table.tables:
            if subtable.format == 14:
                continue
            for codepoint in codepoints & set(subtable.cmap):
                removed.setdefault(codepoint, subtable.cmap.pop(codepoint))
        if removed:
            self.mark_modified()
        return removed

    def add_missing_nbsp(self) -> None:
        """Fixes the missing non-breaking space glyph by double mapping the space glyph."""
        # Get the space glyph
        best_cmap = self.table.getBestCmap() or {}
        space_glyph = best_cmap.get(0x0020)
        if space_glyph is None:
            return

        # Get the non-breaking space glyph
        nbsp_glyph = best_cmap.get(0x00A0)
        if nbsp_glyph is not None:
            return

        # Copy the space glyph to the non-breaking space glyph
        for table in self.table.tables:
            if table.isUnicode():
                table.cmap[0x00A0] = space_glyph
