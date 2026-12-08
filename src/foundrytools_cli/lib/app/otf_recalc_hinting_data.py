"""
Recalculates all the hinting data of an OpenType-PS font: the alignment zones (BlueValues,
OtherBlues, and BlueScale and BlueShift if missing) and the stem widths (StdHW, StdVW, StemSnapH and
StemSnapV), with the default options of :mod:`otf_recalc_zones` and :mod:`otf_recalc_stems`.

It is meant for fonts whose Private dict is empty or not reliable, such as fonts converted from
TrueType: the existing zones are replaced, not kept.
"""

import logging
from typing import Any

from foundrytools_cli.lib import Font
from foundrytools_cli.lib.app import otf_recalc_stems, otf_recalc_zones
from foundrytools_cli.lib.utils.path_tools import get_temp_file_path

__all__ = ["run"]

logger = logging.getLogger(__name__)


def run(font: Font) -> dict[str, Any]:
    """
    Recalculates the hinting data of an OpenType-PS font and writes it to the font.

    The stems are measured on a temporary copy of the font, because ``afdko.otfautohint`` reads
    fonts from files.

    :param font: The Font object. It must have a ``CFF`` table.
    :type font: Font
    :return: The values written to the Private dict.
    :rtype: dict[str, Any]
    :raises ValueError: If the zones or the stems cannot be calculated (for example, in a font
        without Latin letters).
    """
    zones = otf_recalc_zones.run(font, keep_existing=False)
    values: dict[str, Any] = {
        "BlueValues": zones.blue_values,
        "OtherBlues": zones.other_blues or None,
    }
    if zones.blue_scale is not None:
        values["BlueScale"] = zones.blue_scale
    if zones.blue_shift is not None:
        values["BlueShift"] = zones.blue_shift

    # The zones are written first: otfautohint uses them when it looks for stems.
    font.t_cff_.set_hinting_data(fd_index=zones.fd_index, **values)

    temp_file = get_temp_file_path()
    flavor = font.ttfont.flavor
    try:
        font.ttfont.flavor = None
        font.ttfont.save(temp_file, reorderTables=None)
        stems = otf_recalc_stems.run(temp_file)
    finally:
        font.ttfont.flavor = flavor
        temp_file.unlink(missing_ok=True)

    stem_values = {
        "StdHW": stems.std_hw,
        "StdVW": stems.std_vw,
        "StemSnapH": stems.stem_snap_h,
        "StemSnapV": stems.stem_snap_v,
    }
    font.t_cff_.set_hinting_data(fd_index=zones.fd_index, **stem_values)
    return {**values, **stem_values}
