from fontTools.misc.psCharStrings import SimpleT2Decompiler

from foundrytools_cli.lib import Font


def has_hints(font: Font) -> bool:
    """
    Return ``True`` if any charstring of the ``CFF`` table contains hints (stems, hint masks or
    counter masks), subroutines included.

    :param font: The font to check.
    :type font: Font
    :rtype: bool
    """
    cff = font.t_cff_.table.cff
    for charstring in cff.topDictIndex[0].CharStrings.values():
        private = charstring.private
        decompiler = SimpleT2Decompiler(getattr(private, "Subrs", []), cff.GlobalSubrs, private)
        decompiler.execute(charstring)
        if decompiler.hintCount:
            return True
    return False


class OTFDehintError(Exception):
    """Raised when an error occurs while dehinting a font."""


def run(font: Font, drop_hinting_data: bool = False) -> bool:
    """
    Dehint a PostScript font.

    :param font: The font to dehint.
    :type font: Font
    :param drop_hinting_data: If ``True``, drop hinting data from the CFF table. Defaults to
        ``False``.
    :type drop_hinting_data: bool
    :return: ``True`` if the font had hints, ``False`` otherwise (the font is then left untouched).
    :rtype: bool
    """
    if not font.is_ps:
        raise NotImplementedError("Not a PostScript font.")

    try:
        if not has_hints(font) and not drop_hinting_data:
            return False
        font.t_cff_.remove_hinting(drop_hinting_data=drop_hinting_data)
        return True
    except Exception as e:
        raise OTFDehintError(e) from e
