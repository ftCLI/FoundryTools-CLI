from pathlib import Path

from foundrytools_cli.cli.utils.logger import logger
from foundrytools_cli.lib import Font
from foundrytools_cli.lib.app.otf_check_outlines import run as otf_check_outlines
from foundrytools_cli.lib.app.otf_recalc_hinting_data import run as otf_recalc_hinting_data
from foundrytools_cli.lib.outlines.otf_builder import build_otf
from foundrytools_cli.lib.outlines.qu2cu import quadratics_to_cubics_2
from foundrytools_cli.lib.utils.afdko_tools import run_afdko_tool


def _build_out_file_name(font: Font, output_dir: Path | None, overwrite: bool = True) -> Path:
    """
    When converting a TrueType flavored web font to PS flavored web font, we need to add a suffix to
    the output file name to avoid overwriting the input file. This function builds the output file
    name.

    A file named "font.ttf" will be converted to "font.otf", while a file named
    "font.woff" will be converted to "font.otf.woff".

    :param font: The font to convert
    :type font: Font
    :param output_dir: The output directory
    :type output_dir: Optional[Path]
    :param overwrite: Whether to overwrite the output file if it already exists
    :type overwrite: bool
    :return: The output file name
    :rtype: Path
    """
    flavor = font.ttfont.flavor
    suffix = ".otf" if flavor is not None else ""
    extension = font.get_file_ext() if flavor is not None else ".otf"
    return font.get_file_path(
        output_dir=output_dir, overwrite=overwrite, extension=extension, suffix=suffix
    )


def _recalc_hinting_data(font: Font) -> None:
    """
    Recalculates the zones and stems of a converted font. A failure is logged as a warning: the
    font is still converted, without hinting data.
    """
    logger.info("Recalculating zones and stems...")
    try:
        values = otf_recalc_hinting_data(font)
    except ValueError as e:
        logger.warning(f"Zones and stems not recalculated: {e}")
        return
    for key, value in values.items():
        logger.info(f"{key}: {value}")


def ttf2otf(
    font: Font,
    tolerance: float = 1.0,
    simplify: int = 0,
    target_upm: int | None = None,
    correct_contours: bool = True,
    check_outlines: bool = False,
    subroutinize: bool = True,
    output_dir: Path | None = None,
    overwrite: bool = True,
    recalc_hinting_data: bool = False,
) -> None:
    """
    Convert TrueType flavored fonts to PostScript flavored fonts.

    :param font: The font to convert
    :type font: Font
    :param tolerance: The conversion tolerance (0.0-3.0, default 1.0). Low tolerance adds more
        points but keeps shapes. High tolerance adds few points but may change shape. This option is
        only used in the ``qu2cu`` mode. Defaults to 1.0.
    :type tolerance: float
    :param simplify: Merge adjacent smooth cubic segments to reduce the number of nodes; the
        maximum deviation of a merge, as a multiple of ``tolerance``. 0 disables it.
    :type simplify: int
    :param target_upm: The target UPM value for the converted font. Scaling is applied to the
        TrueTypefont before conversion, to avoid scaling a PostScript font (which in some cases can
        lead to corrupted outlines). Defaults to ``None``.
    :type target_upm: Optional[int], optional
    :param correct_contours: Whether to correct contours with pathops during conversion (removes
        overlaps and tiny contours, corrects direction). Defaults to ``True``.
    :type correct_contours: bool
    :param check_outlines: Perform a further check with ``afdko.checkoutlinesufo`` after conversion.
        Defaults to ``False``.
    :type check_outlines: bool
    :param subroutinize: Subroutinize the font with ``cffsubr`` after conversion. Defaults to
        ``True``.
    :type subroutinize: bool
    :param output_dir: The output directory. If ``None``, the output file will be saved in the same
        directory as the input file. Defaults to ``None``.
    :type output_dir: Optional[Path], optional
    :param overwrite: Whether to overwrite the output file if it already exists. Defaults to
        ``True``.
    :param recalc_hinting_data: Recalculate the hinting zones and stems after conversion, so that
        the font can be autohinted. Defaults to ``False``.
    :type recalc_hinting_data: bool
    """
    out_file = _build_out_file_name(font=font, output_dir=output_dir, overwrite=overwrite)

    flavor = font.ttfont.flavor
    font.ttfont.flavor = None

    if target_upm:
        logger.info(f"Scaling UPM to {target_upm}...")
        font.scale_upm(target_upm=target_upm)

    # Adjust tolerance to font units per em after scaling, not before
    tolerance = tolerance / 1000 * font.t_head.units_per_em

    logger.info("Converting to OTF...")
    font.to_otf(tolerance=tolerance, correct_contours=correct_contours, simplify=simplify)

    if check_outlines:
        logger.info("Checking outlines...")
        otf_check_outlines(font)

    if recalc_hinting_data:
        _recalc_hinting_data(font)

    if subroutinize:
        logger.info("Subroutinizing...")
        font.subroutinize()

    font.ttfont.flavor = flavor
    font.save(out_file, reorder_tables=True)
    logger.success(f"File saved to {out_file}")


def ttf2otf_with_tx(
    font: Font,
    target_upm: int | None = None,
    correct_contours: bool = True,
    check_outlines: bool = False,
    subroutinize: bool = True,
    output_dir: Path | None = None,
    recalc_timestamp: bool = False,
    overwrite: bool = True,
    recalc_hinting_data: bool = False,
) -> None:
    """
    Convert TrueType flavored fonts to PostScript flavored fonts using tx.

    :param font: The font to convert
    :type font: Font
    :param target_upm: The target UPM value for the converted font. Scaling is applied to the
        TrueTypefont before conversion, to avoid scaling a PostScript font (which in some cases can
        lead to corrupted outlines). Defaults to ``None``.
    :type target_upm: Optional[int], optional
    :param correct_contours: Whether to correct contours with pathops during conversion (removes
        overlaps and tiny contours, corrects direction). Defaults to ``True``.
    :type correct_contours: bool
    :param check_outlines: Perform a further check with ``afdko.checkoutlinesufo`` after conversion.
        Defaults to ``False``.
    :type check_outlines: bool
    :param subroutinize: Subroutinize the font with ``cffsubr`` after conversion. Defaults to
        ``True``.
    :type subroutinize: bool
    :param output_dir: The output directory. If ``None``, the output file will be saved in the same
        directory as the input file. Defaults to ``None``.
    :type output_dir: Optional[Path], optional
    :param recalc_timestamp: Whether to recalculate the font timestamp. Defaults to ``False``.
    :type recalc_timestamp: bool
    :param overwrite: Whether to overwrite the output file if it already exists. Defaults to
        ``True``
    :type overwrite: bool
    :param recalc_hinting_data: Recalculate the hinting zones and stems after conversion, so that
        the font can be autohinted. Defaults to ``False``.
    :type recalc_hinting_data: bool
    """
    out_file = _build_out_file_name(font=font, output_dir=output_dir, overwrite=overwrite)
    cff_file = font.get_file_path(extension=".cff", output_dir=output_dir, overwrite=overwrite)

    try:
        flavor = font.ttfont.flavor
        if flavor is not None:
            font.ttfont.flavor = None
            font.save(out_file, reorder_tables=None)
            font = Font(out_file, recalc_timestamp=recalc_timestamp)

        if target_upm:
            logger.info(f"Scaling UPM to {target_upm}...")
            font.scale_upm(target_upm=target_upm)
            font.ttfont.save(out_file, reorderTables=None)
            font = Font(out_file, recalc_timestamp=recalc_timestamp)

        logger.info("Dumping the CFF table...")
        tx_command = ["tx", "-cff", "-S", "+V", "+b", str(font.file), str(cff_file)]
        if not run_afdko_tool(tx_command):
            raise RuntimeError(f"tx failed on {font.file}")

        logger.info("Building OTF...")
        charstrings_dict = quadratics_to_cubics_2(font=font.ttfont)
        build_otf(font=font.ttfont, charstrings_dict=charstrings_dict)
        font.save(out_file, reorder_tables=None)

        # Replace the CFF table built in memory with the one dumped by tx, then reload the font: the
        # font in memory still holds the CFF table built above.
        sfntedit_command = ["sfntedit", "-a", "CFF=" + str(cff_file), str(out_file)]
        if not run_afdko_tool(sfntedit_command):
            raise RuntimeError(f"sfntedit failed on {out_file}")
        font = Font(out_file, recalc_timestamp=recalc_timestamp)

        if correct_contours:
            logger.info("Correcting contours...")
            font.correct_contours()

        font.t_os_2.recalc_avg_char_width()

        if check_outlines:
            logger.info("Checking outlines...")
            otf_check_outlines(font)

        if recalc_hinting_data:
            _recalc_hinting_data(font)

        if subroutinize:
            logger.info("Subroutinizing...")
            font.subroutinize()

        font.ttfont.flavor = flavor

        font.save(out_file, reorder_tables=None)
    finally:
        cff_file.unlink(missing_ok=True)
    logger.success(f"File saved to {out_file}")
