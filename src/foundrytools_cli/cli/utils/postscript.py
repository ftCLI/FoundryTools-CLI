"""Checks shared by the commands that change the PostScript name of a font."""

from foundrytools_cli.cli.utils.logger import logger
from foundrytools_cli.lib import Font


def warn_postscript_name_mismatch(font: Font) -> None:
    """
    Warn when the PostScript name (``name`` ID 6) and the CFF ``FontName`` differ, which
    fontbakery reports as a failure.
    """
    mismatch = font.postscript_name_mismatch()
    if mismatch is None:
        return
    logger.opt(colors=True).warning(
        "The PostScript name (<lc>{}</lc>) and the CFF FontName (<lc>{}</lc>) differ: use "
        "'ftcli name build-postscript-name' or 'ftcli cff set-names --font-name' to align them",
        *mismatch,
    )
