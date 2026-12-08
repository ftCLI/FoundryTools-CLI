from foundrytools_cli.lib import Font
from foundrytools_cli.lib.constants import T_CMAP, T_GDEF, T_HMTX
from foundrytools_cli.lib.core.tables import GdefTable

# Code points of the legacy (spacing) accents.
LEGACY_ACCENTS = frozenset(
    {
        0x00A8,  # DIAERESIS
        0x02D9,  # DOT ABOVE
        0x0060,  # GRAVE ACCENT
        0x00B4,  # ACUTE ACCENT
        0x02DD,  # DOUBLE ACUTE ACCENT
        0x02C6,  # MODIFIER LETTER CIRCUMFLEX ACCENT
        0x02C7,  # CARON
        0x02D8,  # BREVE
        0x02DA,  # RING ABOVE
        0x02DC,  # SMALL TILDE
        0x00AF,  # MACRON
        0x00B8,  # CEDILLA
        0x02DB,  # OGONEK
    }
)


def _legacy_accent_glyphs(font: Font) -> list[str]:
    reverse_cmap = font.ttfont[T_CMAP].buildReversed()
    return [name for name, codes in reverse_cmap.items() if codes & LEGACY_ACCENTS]


def zero_width_legacy_accents(font: Font) -> list[str]:
    """
    Return the legacy accent glyphs whose advance width is zero (they should be positive).

    :param font: The font to check.
    :type font: Font
    :return: The names of the zero-width legacy accent glyphs.
    :rtype: list[str]
    """
    hmtx = font.ttfont[T_HMTX]
    return [name for name in _legacy_accent_glyphs(font) if hmtx[name][0] == 0]


def run(font: Font) -> set[str]:
    """
    Remove legacy accents from the mark class (3) of the GDEF ``GlyphClassDef``.

    Not being marks in GDEF also typically means that they don't have anchors, as font compilers
    would have otherwise classified them as marks in GDEF.

    :param font: The font to fix.
    :type font: Font
    :return: The names of the glyphs removed from the mark class.
    :rtype: set[str]
    """
    if T_GDEF not in font.ttfont or not font.ttfont[T_GDEF].table.GlyphClassDef:
        return set()

    gdef = GdefTable(ttfont=font.ttfont)
    class_defs = gdef.table.table.GlyphClassDef.classDefs
    deleted = set()
    for name in _legacy_accent_glyphs(font):
        if class_defs.get(name) == 3:
            del class_defs[name]
            deleted.add(name)
    return deleted
