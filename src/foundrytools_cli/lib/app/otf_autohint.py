from typing import Any

from foundrytools_cli.lib import Font
from foundrytools_cli.lib.utils.afdko_tools import ensure_afdko_on_path
from foundrytools_cli.lib.utils.path_tools import get_temp_file_path


class OTFAutohintError(Exception):
    """Raised when there is an error autohinting a font."""


def run(font: Font, **kwargs: Any) -> bool:
    """
    Autohint the font using the AFDKO autohinting process.

    :param font: The font to autohint.
    :type font: Font
    :param kwargs: Additional options to pass to the autohinting process.
    :type kwargs: dict[str, Any]
    :raises NotImplementedError: If the font is not a PostScript font, or if it is variable
        (``CFF2``).
    :raises OTFAutohintError: If an error occurred during autohinting.
    """
    if not font.is_ps:
        raise NotImplementedError("Not a PostScript font.")
    if not font.is_cff:
        raise NotImplementedError("CFF2 (variable) fonts can't be autohinted.")
    # afdko is imported here, not at module level: it is needed only when hinting.
    from afdko.otfautohint.__main__ import _validate_path
    from afdko.otfautohint.autohint import (
        ACOptions,
        FontInstance,
        fontWrapper,
        openFont,
    )

    ensure_afdko_on_path()

    # The hinted font replaces font.ttfont: its flavor is set back at the end.
    flavor = font.ttfont.flavor
    modified = font.t_head.modified_timestamp
    temp_file = get_temp_file_path()
    try:
        options = ACOptions()
        for key, value in kwargs.items():
            setattr(options, key, value)
        font.ttfont.flavor = None
        font.save(temp_file)
        font.ttfont.flavor = flavor
        in_file = _validate_path(temp_file)
        fw_font = openFont(in_file, options=options)
        font_instance = FontInstance(font=fw_font, inpath=in_file, outpath=None)
        fw = fontWrapper(options=options, fil=[font_instance])
        fw.hint()
        # Load the hinted font in memory, so that the temporary file can be removed.
        hinted = fw.fontInstances[0].font.ttFont
        font.ttfont = Font(hinted).ttfont
        hinted.close()
        font.ttfont.flavor = flavor
        # Hinting is not a save: the timestamp is set on save, only if asked.
        font.t_head.modified_timestamp = modified
        return True
    except Exception as e:
        raise OTFAutohintError(e) from e
    finally:
        temp_file.unlink(missing_ok=True)
