import shutil
import tempfile

from fontTools.pens.recordingPen import RecordingPen

from foundrytools_cli.lib import Font
from foundrytools_cli.lib.utils.afdko_tools import ensure_afdko_on_path
from foundrytools_cli.lib.utils.path_tools import get_temp_file_path


class CheckOutlinesError(Exception):
    """Raised when an error occurs while checking the CFF table."""


def _outlines(font: Font) -> dict[str, list]:
    """Return the drawing commands of every glyph, to tell whether the outlines changed."""
    glyph_set = font.ttfont.getGlyphSet()
    outlines = {}
    for glyph_name in font.ttfont.getGlyphOrder():
        pen = RecordingPen()
        glyph_set[glyph_name].draw(pen)
        outlines[glyph_name] = pen.value
    return outlines


def run(font: Font, drop_hinting_data: bool = False) -> bool:
    """
    Runs the checkoutlinesufo tool on the font.

    :param font: The font to check the outlines of.
    :type font: Font
    :param drop_hinting_data: Whether to drop the hinting data when checking the outlines.
    :type drop_hinting_data: bool
    :return: ``True`` if the outlines were changed, ``False`` otherwise. When they did not change,
        the font is left untouched.
    :rtype: bool
    :raises CheckOutlinesError: If an error occurred while checking the outlines.
    """

    if not font.is_ps:
        raise CheckOutlinesError("Not a PostScript font.")
    # afdko is imported here, not at module level: it is needed only when checking.
    from afdko import checkoutlinesufo

    ensure_afdko_on_path()

    # The checked font replaces font.ttfont: its flavor is set back at the end.
    flavor = font.ttfont.flavor
    modified = font.t_head.modified_timestamp
    # checkoutlinesufo converts the font to a UFO in a temporary folder that it does not remove:
    # all the temporary files go in a folder of ours, removed at the end.
    work_dir = tempfile.mkdtemp()
    old_tempdir = tempfile.tempdir
    tempfile.tempdir = work_dir
    temp_file = get_temp_file_path(work_dir)
    try:
        # Make a copy of the hinting data before checking the outlines, in case we need to
        # restore it later.
        hinting_data = font.t_cff_.get_hinting_data() if not drop_hinting_data else None
        old_outlines = _outlines(font)

        font.ttfont.flavor = None
        font.save(temp_file)
        font.ttfont.flavor = flavor
        checkoutlinesufo.run(args=[temp_file.as_posix(), "--error-correction-mode"])
        with Font(temp_file) as temp_font:
            if _outlines(temp_font) == old_outlines:
                return False
            # Load the checked font in memory, so that the temporary file can be removed.
            font.ttfont = Font(temp_font.ttfont).ttfont

        if hinting_data and not drop_hinting_data:
            font.reload()  # DO NOT REMOVE
            font.t_cff_.set_hinting_data(**hinting_data)
        font.ttfont.flavor = flavor
        # checkoutlinesufo writes a new font: the timestamp is set on save, only if asked.
        font.t_head.modified_timestamp = modified
        return True

    except Exception as e:
        raise CheckOutlinesError(f"{type(e).__name__}: {e}") from e
    finally:
        tempfile.tempdir = old_tempdir
        shutil.rmtree(work_dir, ignore_errors=True)
