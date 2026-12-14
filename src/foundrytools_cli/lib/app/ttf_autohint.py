from io import BytesIO

from fontTools.ttLib import TTFont

from foundrytools_cli.lib import Font
from foundrytools_cli.lib.constants import T_HEAD


class TTFAutohintError(Exception):
    """An error that occurred during TrueType auto-hinting."""


def run(font: Font) -> bool:
    """
    Autohint a TrueType font, and set ``head.flags`` bit 3 (round ppem to integers), which hinted
    fonts need.

    :param font: The Font object to autohint.
    :type font: Font
    :raises NotImplementedError: If the font is not a TrueType font.
    :raises TTFAutohintError: If an error occurred during autohinting.
    """
    if not font.is_tt:
        raise NotImplementedError("Not a TrueType font.")
    # ttfautohint is imported here, not at module level: it is needed only when hinting.
    import ttfautohint

    flavor = font.ttfont.flavor
    try:
        with BytesIO() as buffer:
            font.ttfont.flavor = None
            font.save(buffer, reorder_tables=None)
            data = ttfautohint.ttfautohint(in_buffer=buffer.getvalue(), no_info=True)
        hinted_font = TTFont(BytesIO(data), recalcTimestamp=False)
        hinted_font[T_HEAD].modified = font.t_head.modified_timestamp
        # Hinted fonts must round the ppem to integers (head.flags bit 3), as fontbakery checks.
        hinted_font[T_HEAD].flags |= 1 << 3
    except Exception as e:
        # Leave the font as it was, WOFF/WOFF2 flavor included.
        font.ttfont.flavor = flavor
        raise TTFAutohintError(e) from e
    hinted_font.flavor = flavor
    font.ttfont = hinted_font
    return True
