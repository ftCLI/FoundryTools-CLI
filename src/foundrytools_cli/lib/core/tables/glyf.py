from collections.abc import Iterable

from fontTools.pens.recordingPen import DecomposingRecordingPen
from fontTools.pens.ttGlyphPen import TTGlyphPen
from fontTools.ttLib import TTFont
from fontTools.ttLib.tables._g_l_y_f import table__g_l_y_f

from foundrytools_cli.lib.constants import T_FPGM, T_GLYF
from foundrytools_cli.lib.core.tables.default import DefaultTbl
from foundrytools_cli.lib.outlines.components import flatten_nested_components
from foundrytools_cli.lib.outlines.extremes import add_extremes_to_glyf


class GlyfTable(DefaultTbl):  # pylint: disable=too-few-public-methods
    """This class extends the fontTools ``glyf`` table."""

    track_snapshot = False

    def __init__(self, ttfont: TTFont) -> None:
        """
        Initializes the ``glyf`` table handler.

        :param ttfont: The ``TTFont`` object.
        :type ttfont: TTFont
        """
        super().__init__(ttfont=ttfont, table_tag=T_GLYF)

    @property
    def table(self) -> table__g_l_y_f:
        """
        Thw wrapped ``table__g_l_y_f`` table object.
        """
        return self._table

    @table.setter
    def table(self, value: table__g_l_y_f) -> None:
        """
        Wraps a new ``table__g_l_y_f`` object.
        """
        self._table = value
        self.mark_modified()

    def correct_contours(
        self, remove_hinting: bool = True, ignore_errors: bool = True, min_area: int = 25
    ) -> set[str]:
        """
        Corrects contours of the glyf table by removing overlaps, correcting the direction of the
        contours, and removing tiny paths.

        :param remove_hinting: Whether to remove hinting from the font if one or more glyphs are
            modified.
        :type remove_hinting: bool
        :param ignore_errors: Whether to ignore skia pathops errors while correcting contours.
        :type ignore_errors: bool
        :param min_area: The minimum area of a contour to be considered. Default is 25.
        :type min_area: int
        :return: A set of glyph names that were modified.
        :rtype: set[str]
        """
        from foundrytools_cli.lib.outlines.pathops import correct_glyf_contours

        fixed_glyphs = correct_glyf_contours(
            font=self.ttfont,
            remove_hinting=remove_hinting,
            ignore_errors=ignore_errors,
            min_area=min_area,
        )
        if fixed_glyphs:
            self.mark_modified()
        return fixed_glyphs

    def add_extremes(self, remove_hinting: bool = True, tolerance: float = 1) -> set[str]:
        """
        Adds points at the horizontal and vertical extrema of the curves of simple glyphs. See
        :func:`foundrytools_cli.lib.outlines.extremes.add_extremes_to_glyf`.

        :param remove_hinting: Whether to remove the instructions of the other glyphs too (the
            modified glyphs always lose theirs).
        :type remove_hinting: bool
        :param tolerance: Extrema closer than this value (in font units) to an existing point are
            not added. Defaults to 1.
        :type tolerance: float
        :return: A set of glyph names that were modified.
        :rtype: set[str]
        """
        modified_glyphs = add_extremes_to_glyf(
            font=self.ttfont, remove_hinting=remove_hinting, tolerance=tolerance
        )
        if modified_glyphs:
            self.mark_modified()
        return modified_glyphs

    def simplify_contours(self, tolerance: float = 1, remove_hinting: bool = True) -> set[str]:
        """
        Simplify the contours of simple glyphs. See
        :func:`foundrytools_cli.lib.outlines.simplify_contours.simplify_glyf_contours`.

        :param tolerance: The maximum deviation of a merge, in font units.
        :type tolerance: float
        :param remove_hinting: Whether to remove the instructions of the other glyphs too (the
            modified glyphs always lose theirs).
        :type remove_hinting: bool
        :return: A set of glyph names that were modified.
        :rtype: set[str]
        """
        from foundrytools_cli.lib.outlines.simplify_contours import simplify_glyf_contours

        modified_glyphs = simplify_glyf_contours(
            self.ttfont, tolerance=tolerance, remove_hinting=remove_hinting
        )
        if modified_glyphs:
            self.mark_modified()
        return modified_glyphs

    def flatten_components(
        self, glyph_names: Iterable[str] | None = None
    ) -> tuple[set[str], dict[str, str]]:
        """
        Flatten nested components: every composite glyph ends up referencing simple glyphs only.

        Glyphs stay composite (nothing is decomposed) and, in variable fonts, the ``gvar``
        deltas are rebuilt so the outlines are unchanged at every location.

        :param glyph_names: The glyphs to flatten. Defaults to all glyphs with nested components.
        :type glyph_names: Iterable[str] | None
        :return: The flattened glyphs, and the glyphs that could not be flattened with the
            reason.
        :rtype: tuple[set[str], dict[str, str]]
        """
        flattened, skipped = flatten_nested_components(self.ttfont, glyph_names)
        if flattened:
            self.mark_modified()
        return flattened, skipped

    def fix_overlap_flags(
        self, set_missing: bool = True, clear_unneeded: bool = True
    ) -> tuple[set[str], set[str]]:
        """
        Set the overlap flag (``OVERLAP_SIMPLE``/``OVERLAP_COMPOUND``) on the glyphs whose
        contours overlap and clear it on the others. Variable fonts are checked at the default
        location and at every master.

        :param set_missing: Set the flag on glyphs with overlaps that lack it.
        :type set_missing: bool
        :param clear_unneeded: Clear the flag on glyphs without overlaps that have it.
        :type clear_unneeded: bool
        :return: The glyphs where the flag was set, and the glyphs where it was cleared.
        :rtype: tuple[set[str], set[str]]
        """
        from foundrytools_cli.lib.outlines.overlaps import set_overlap_flags

        flag_set, flag_cleared = set_overlap_flags(
            self.ttfont, set_missing=set_missing, clear_unneeded=clear_unneeded
        )
        if flag_set or flag_cleared:
            self.mark_modified()
        return flag_set, flag_cleared

    def decompose_glyph(self, glyph_name: str) -> None:
        """
        Decompose the components of a given glyph name.

        :param glyph_name: The name of the glyph to decompose.
        :type glyph_name: str
        """
        glyph_set = self.ttfont.getGlyphSet()
        dc_pen = DecomposingRecordingPen(glyph_set)
        glyph_set[glyph_name].draw(dc_pen)

        tt_pen = TTGlyphPen(None)
        dc_pen.replay(tt_pen)
        self.table[glyph_name] = tt_pen.glyph()
        self.mark_modified()

    def decompose_all(self) -> set[str]:
        """
        Decompose all composite glyphs.

        :return: A set of glyph names that were decomposed
        :rtype: set[str]
        """
        decomposed_glyphs = set()
        for glyph_name in self.ttfont.getGlyphOrder():
            glyph = self.table[glyph_name]
            if not glyph.isComposite():
                continue
            self.decompose_glyph(glyph_name)
            decomposed_glyphs.add(glyph_name)

        return decomposed_glyphs

    def decompose_transformed(self) -> set[str]:
        """Decompose composite glyphs that have transformed components."""
        decomposed_glyphs = set()
        for glyph_name in self.ttfont.getGlyphOrder():
            decompose = False
            glyph = self.table[glyph_name]
            if not glyph.isComposite():
                continue
            for component in glyph.components:
                _, transform = component.getComponentInfo()

                # Font is hinted, decompose glyphs with *any* transformations
                if T_FPGM in self.ttfont:
                    if transform[0:4] != (1, 0, 0, 1):
                        decompose = True
                # Font is unhinted, decompose only glyphs with transformations where only one
                # dimension is flipped while the other isn't. Otherwise, the outline direction
                # is intact and since the font is unhinted, no rendering problems are to be
                # expected
                else:
                    if transform[0] * transform[3] < 0:
                        decompose = True

            if decompose:
                self.decompose_glyph(glyph_name)
                decomposed_glyphs.add(glyph_name)

        return decomposed_glyphs

    def remove_duplicate_components(self) -> set[str]:
        """
        Remove duplicate components from composite glyphs.

        A component is a duplicate when an earlier component of the same glyph references the
        same glyph with the same offset, transformation and flags. In variable fonts it must
        also move the same way in every ``gvar`` region; the ``gvar`` deltas of the removed
        components are dropped so the point count stays consistent.

        :return: A set of glyph names that were fixed.
        :rtype: set[str]
        """
        variations = self.ttfont["gvar"].variations if "gvar" in self.ttfont else {}
        fixed_glyphs = set()
        for glyph_name in self.ttfont.getGlyphOrder():
            glyph = self.table[glyph_name]
            if not glyph.isComposite():
                continue

            tuples = variations.get(glyph_name, [])
            deltas = [[(0, 0) if c is None else tuple(c) for c in t.coordinates] for t in tuples]

            def signature(index: int, _deltas: list = deltas) -> tuple:
                return tuple(d[index] for d in _deltas)

            keep: list[int] = []
            for index, component in enumerate(glyph.components):
                if any(
                    glyph.components[k] == component and signature(k) == signature(index)
                    for k in keep
                ):
                    continue
                keep.append(index)

            if len(keep) == len(glyph.components):
                continue
            count = len(glyph.components)
            glyph.components = [glyph.components[k] for k in keep]
            for variation in tuples:
                coordinates = variation.coordinates
                variation.coordinates = [coordinates[k] for k in keep] + coordinates[count:]
            fixed_glyphs.add(glyph_name)

        if fixed_glyphs:
            self.mark_modified()
        return fixed_glyphs
