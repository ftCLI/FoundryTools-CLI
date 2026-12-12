"""Checks shared by the commands that change the PostScript name of a font."""

from foundrytools_cli.cli.utils.logger import logger
from foundrytools_cli.lib import Font
from foundrytools_cli.lib.constants import NameIds


def warn_postscript_name_mismatch(font: Font) -> None:
    """
    Warn when the PostScript name (``name`` ID 6) and the CFF ``FontName`` differ, which
    fontbakery reports as a failure.
    """
    if not font.is_cff:
        return
    names = font.t_cff_.table.cff.fontNames
    cff_name = names[0] if names else None
    record = font.t_name.table.getName(NameIds.POSTSCRIPT_NAME, 3, 1, 0x409)
    ps_name = record.toUnicode() if record is not None else None
    if cff_name is None or ps_name is None or cff_name == ps_name:
        return
    logger.opt(colors=True).warning(
        "The PostScript name (<lc>{}</lc>) and the CFF FontName (<lc>{}</lc>) differ: use "
        "'ftcli name build-postscript-name' or 'ftcli cff set-names --font-name' to align them",
        ps_name,
        cff_name,
    )
