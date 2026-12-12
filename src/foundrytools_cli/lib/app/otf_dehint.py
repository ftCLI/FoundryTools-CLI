from foundrytools_cli.lib import Font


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
    if not font.is_cff:
        raise NotImplementedError("Not a CFF font (CFF2 fonts are not supported).")

    try:
        if not font.t_cff_.has_hints() and not drop_hinting_data:
            return False
        font.t_cff_.remove_hinting(drop_hinting_data=drop_hinting_data)
        return True
    except Exception as e:
        raise OTFDehintError(e) from e
