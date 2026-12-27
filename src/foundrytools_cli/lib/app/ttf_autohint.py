from io import BytesIO

from fontTools.ttLib import TTFont

from foundrytools_cli.lib import Font
from foundrytools_cli.lib.constants import T_HEAD


class TTFAutohintError(Exception):
    """An error that occurred during TrueType auto-hinting."""


def _is_symbol(font: Font) -> bool:
    """True for a font whose characters are only in a (3, 0) cmap subtable, without Unicode."""
    cmap = font.ttfont["cmap"]
    return cmap.getBestCmap() is None and cmap.getcmap(3, 0) is not None


def run(font: Font, ignore_restrictions: bool = False) -> bool:
    """
    Autohint a TrueType font, and set ``head.flags`` bit 3 (round ppem to integers), which hinted
    fonts need.

    :param font: The Font object to autohint.
    :type font: Font
    :param ignore_restrictions: Autohint also a font whose ``OS/2.fsType`` is Restricted License
        embedding, which must not be modified without the permission of its owner.
    :type ignore_restrictions: bool
    :raises NotImplementedError: If the font is not a TrueType font, or if it is variable:
        ``ttfautohint`` hints the default instance only and makes no ``cvar`` table.
    :raises TTFAutohintError: If an error occurred during autohinting.
    """
    if not font.is_tt:
        raise NotImplementedError("Not a TrueType font.")
    if font.is_variable:
        raise NotImplementedError("Variable fonts can't be autohinted.")
    # ttfautohint is imported here, not at module level: it is needed only when hinting.
    import ttfautohint

    flavor = font.ttfont.flavor
    try:
        with BytesIO() as buffer:
            font.ttfont.flavor = None
            font.save(buffer, reorder_tables=None)
            data = ttfautohint.ttfautohint(
                in_buffer=buffer.getvalue(),
                no_info=True,
                symbol=_is_symbol(font),
                ignore_restrictions=ignore_restrictions,
            )
        hinted_font = TTFont(BytesIO(data), recalcTimestamp=False)
        hinted_font[T_HEAD].modified = font.t_head.modified_timestamp
        # Hinted fonts must round the ppem to integers (head.flags bit 3), as fontbakery checks.
        hinted_font[T_HEAD].flags |= 1 << 3
    except Exception as e:
        # Leave the font as it was, WOFF/WOFF2 flavor included.
        font.ttfont.flavor = flavor
        if "fsType" in str(e):
            raise TTFAutohintError(
                "The embedding of the font is Restricted License (OS/2.fsType): it must not be "
                "modified without the permission of its owner. With the permission, use "
                "--ignore-restrictions (ignore_restrictions=True)"
            ) from e
        raise TTFAutohintError(e) from e
    hinted_font.flavor = flavor
    font.ttfont = hinted_font
    return True
