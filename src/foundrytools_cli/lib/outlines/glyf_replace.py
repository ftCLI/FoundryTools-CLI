"""Replace glyphs of a ``glyf`` table without moving them."""

from typing import Any

from fontTools.misc.arrayTools import calcIntBounds
from fontTools.ttLib import TTFont

from foundrytools_cli.lib.constants import T_GLYF, T_HMTX

__all__ = ["replace_glyf_glyphs"]


def _x_min(glyph: Any, glyf_table: Any) -> int | None:
    coordinates = glyph.getCoordinates(glyf_table)[0]
    return calcIntBounds(coordinates)[0] if len(coordinates) else None


def _component_closure(glyph_name: str, glyf_table: Any, cache: dict[str, set[str]]) -> set[str]:
    """All the glyphs a glyph uses as components, at any depth."""
    if glyph_name not in cache:
        cache[glyph_name] = set()
        glyph = glyf_table[glyph_name]
        if glyph.isComposite():
            for name in glyph.getComponentNames(glyf_table):
                cache[glyph_name] |= {name} | _component_closure(name, glyf_table, cache)
    return cache[glyph_name]


def replace_glyf_glyphs(font: TTFont, glyphs: dict[str, Any], remove_hinting: bool) -> None:
    """
    Replace glyphs of the ``glyf`` table, keeping the outlines where they were.

    The control-point bounding box of a new glyph, and so its ``xMin``, can differ from the old
    one. The ``hmtx`` left side bearings of the new glyphs, and of the composite glyphs that use
    them, change by the same amount, so that ``xMin - lsb`` (where the rasterizer places the
    outline) stays the same. The new glyphs have no instructions, as the old ones refer to the old
    point numbers.

    :param font: The ``TTFont`` object.
    :param glyphs: The new glyphs, by name.
    :param remove_hinting: Remove the instructions of the other glyphs too.
    """
    glyf_table = font[T_GLYF]
    hmtx_table = font[T_HMTX]
    glyph_order = font.getGlyphOrder()

    cache: dict[str, set[str]] = {}
    composites = [
        name
        for name in glyph_order
        if name not in glyphs
        and glyf_table[name].isComposite()
        and not _component_closure(name, glyf_table, cache).isdisjoint(glyphs)
    ]
    old_x_min = {name: _x_min(glyf_table[name], glyf_table) for name in [*glyphs, *composites]}

    for glyph_name, glyph in glyphs.items():
        glyph.removeHinting()
        glyph.recalcBounds(glyf_table)
        glyf_table[glyph_name] = glyph
    for glyph_name in composites:
        glyf_table[glyph_name].recalcBounds(glyf_table)

    for glyph_name, x_min in old_x_min.items():
        new_x_min = _x_min(glyf_table[glyph_name], glyf_table)
        if x_min is None or new_x_min is None or new_x_min == x_min:
            continue
        width, lsb = hmtx_table[glyph_name]
        hmtx_table[glyph_name] = (width, lsb + new_x_min - x_min)

    if remove_hinting:
        for glyph_name in glyph_order:
            glyf_table[glyph_name].removeHinting()
