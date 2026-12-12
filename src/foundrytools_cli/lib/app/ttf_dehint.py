from dehinter.font import dehint

from foundrytools_cli.lib import Font
from foundrytools_cli.lib.app.fix_unhinted_gasp import set_unhinted_gasp


class TTFDehintError(Exception):
    """An error occurred while dehinting a TrueType font."""


def run(font: Font) -> bool:
    """
    Dehint a TrueType font.

    :param font: The Font to dehint.
    :type font: Font
    :raises NotImplementedError: If the font is not a TrueType flavored
    :raises TTFDehintError: If an error occurs while dehinting the font.
    """
    if not font.is_tt:
        raise NotImplementedError("Not a TrueType font.")

    try:
        if not _is_hinted(font):
            return False
        dehint(font.ttfont, verbose=False)
        # dehinter sets maxZones to 0, but the OpenType spec allows only 1 or 2 (1 = no twilight
        # zone), and OTS warns about it.
        if font.ttfont["maxp"].tableVersion >= 0x00010000:
            font.ttfont["maxp"].maxZones = 1
        # dehinter writes gasp 0x0A (no grid-fitting); unhinted fonts should use 0x0F.
        set_unhinted_gasp(font.ttfont)
        font.mark_modified()
        return True
    except Exception as e:
        raise TTFDehintError(e) from e


def _is_hinted(font: Font) -> bool:
    """Return True if the font has TrueType instructions or hinting tables."""
    ttfont = font.ttfont
    if any(tag in ttfont for tag in ("fpgm", "prep", "cvt ", "hdmx", "LTSH", "VDMX", "TSI0")):
        return True
    glyf = ttfont["glyf"]
    return any(
        getattr(glyf[name], "program", None) is not None and bool(glyf[name].program.getBytecode())
        for name in ttfont.getGlyphOrder()
    )
