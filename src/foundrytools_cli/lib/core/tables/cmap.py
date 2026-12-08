from fontTools.ttLib import TTFont
from fontTools.ttLib.tables._c_m_a_p import CmapSubtable, table__c_m_a_p

from foundrytools_cli.lib.constants import T_CMAP
from foundrytools_cli.lib.core.tables.default import DefaultTbl
from foundrytools_cli.lib.utils.unicode import (
    cmap_from_glyph_names,
    setup_character_map,
    update_character_map,
)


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
        Returns all the unmapped glyphs in the ``cmap`` table.

        :return: A set of glyph names
        :rtype: set[str]
        """
        glyph_order = self.ttfont.getGlyphOrder()
        reversed_cmap = self.table.buildReversed()
        unmapped_glyphs = []

        for glyf_name in glyph_order:
            if reversed_cmap.get(glyf_name) is None:
                unmapped_glyphs.append(glyf_name)

        return unmapped_glyphs

    def rebuild_character_map(
        self, remap_all: bool = False
    ) -> tuple[list[tuple[int, str]], list[tuple[int, str, str]]]:
        """
        Rebuild the character map of the font.

        :param remap_all: Whether to remap all glyphs. If ``False``, only the unmapped glyphs will
            be remapped.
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

        glyph_order = self.ttfont.getGlyphOrder()
        unmapped = self.get_unmapped_glyphs()

        if not remap_all:
            target_cmap = self.table.getBestCmap() or {}
            source_cmap = cmap_from_glyph_names(glyphs_list=unmapped)
        else:
            target_cmap = {}
            source_cmap = cmap_from_glyph_names(glyphs_list=glyph_order)

        updated_cmap, remapped, duplicates = update_character_map(
            source_cmap=source_cmap, target_cmap=target_cmap
        )
        setup_character_map(ttfont=self.ttfont, mapping=updated_cmap)

        return remapped, duplicates

    def add_missing_nbsp(self) -> None:
        """Fixes the missing non-breaking space glyph by double mapping the space glyph."""
        # Get the space glyph
        best_cmap = self.table.getBestCmap()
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
