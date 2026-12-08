from foundrytools_cli.lib import Font
from foundrytools_cli.lib.utils.misc import restore_flavor
from foundrytools_cli.lib.utils.path_tools import get_temp_file_path


class RecalcCaretOffsetError(Exception):
    """Raised when the caret offset cannot be recalculated."""


def run(font: Font) -> int:
    """
    Recalculate the ``hhea.caretOffset`` value with the AFDKO tools: the font is converted to
    Type 1 with ``tx`` and rebuilt with ``makeotf``, which computes the offset.

    WOFF and WOFF2 fonts are supported; their flavor is kept.

    :param font: The font to update.
    :type font: Font
    :return: The recalculated caret offset, also set in the font.
    :rtype: int
    :raises RecalcCaretOffsetError: If the AFDKO tools fail.
    """
    # Imported here: afdko is heavy and only needed by this operation.
    from afdko.fdkutils import run_shell_command

    source_file = get_temp_file_path()
    t1_file = get_temp_file_path()
    otf_file = get_temp_file_path()
    try:
        with restore_flavor(font.ttfont):
            font.save(source_file)
        for command in (
            ["tx", "-t1", str(source_file), str(t1_file)],
            ["makeotf", "-f", str(t1_file), "-o", str(otf_file)],
        ):
            if not run_shell_command(command, suppress_output=True):
                raise RecalcCaretOffsetError(f"Command failed: {command[0]}")
        with Font(otf_file) as temp_font:
            calculated_offset = temp_font.t_hhea.caret_offset
    finally:
        for path in (source_file, t1_file, otf_file):
            path.unlink(missing_ok=True)

    font.t_hhea.caret_offset = calculated_offset
    return calculated_offset
