"""
Font conversions: TrueType to PostScript outlines (``qu2cu`` or AFDKO ``tx``), PostScript to
TrueType outlines, SFNT to web fonts, variable fonts to static instances and font collections to
single fonts.

The functions do not print or log: they report their steps through an optional ``on_log``
callable, which receives a level (``"INFO"``, ``"SUCCESS"`` or ``"WARNING"``) and a message. The
``ftcli converter`` commands log them; a GUI can show them in its own log.
"""

import tempfile
from collections.abc import Callable, Iterable, Mapping, Sequence
from io import BytesIO
from pathlib import Path

from fontTools.misc.cliTools import makeOutputFileName
from fontTools.ttLib import TTCollection, TTFont
from fontTools.ttLib.sfnt import SFNTReader, SFNTWriter
from fontTools.ttLib.tables._f_v_a_r import NamedInstance
from pathvalidate import sanitize_filename

from foundrytools_cli.lib.app.otf_check_outlines import run as otf_check_outlines
from foundrytools_cli.lib.app.otf_recalc_hinting_data import run as otf_recalc_hinting_data
from foundrytools_cli.lib.app.ttf_autohint import run as ttf_autohint
from foundrytools_cli.lib.app.var2static import (
    BadInstanceError,
    UpdateNameTableError,
    Var2StaticError,
    check_update_name_table,
)
from foundrytools_cli.lib.app.var2static import run as var2static
from foundrytools_cli.lib.constants import T_CFF, T_DSIG, WOFF2_FLAVOR, WOFF_FLAVOR
from foundrytools_cli.lib.core.font import Font
from foundrytools_cli.lib.outlines.otf_builder import build_otf
from foundrytools_cli.lib.outlines.qu2cu import quadratics_to_cubics_2
from foundrytools_cli.lib.utils.afdko_tools import run_afdko_tool
from foundrytools_cli.lib.utils.css_builder import (
    WIDTH_CLASS_STRETCH,
    VariableAxis,
    VariableInstance,
    WebFontEntry,
)

__all__ = [
    "ORGANIZATION_CRITERIA",
    "LogCallback",
    "converted_file_path",
    "export_instances",
    "extract_collection",
    "instance_at",
    "organization_level_name",
    "organized_output_dir",
    "otf_to_ttf",
    "sfnt_to_web",
    "ttf_to_otf",
    "ttf_to_otf_tx",
]

#: Receives a level (``"INFO"``, ``"SUCCESS"`` or ``"WARNING"``) and a message.
LogCallback = Callable[[str, str], None]

#: Receives an exception that stopped one item (an instance, a collection member) of a conversion.
ErrorCallback = Callable[[BaseException], None]


def _log(on_log: LogCallback | None, level: str, message: str) -> None:
    if on_log is not None:
        on_log(level, message)


def converted_file_path(
    font: Font, extension: str, output_dir: Path | None = None, overwrite: bool = True
) -> Path:
    """
    Return the output file of a font converted to other outlines.

    An SFNT font takes the new extension (``font.ttf`` -> ``font.otf``). A web font keeps its
    extension and gets the new one as a suffix, so that it does not overwrite the input
    (``font.woff`` -> ``font.otf.woff``).

    :param font: The font to convert, before the conversion.
    :param extension: The extension of the converted outlines (``".otf"`` or ``".ttf"``).
    :param output_dir: The output folder; ``None`` uses the folder of the input file.
    :param overwrite: Overwrite an existing file; if ``False``, a number is added to the name.
    :return: The output file.
    """
    flavor = font.ttfont.flavor
    return font.get_file_path(
        output_dir=output_dir,
        overwrite=overwrite,
        extension=font.get_file_ext() if flavor is not None else extension,
        suffix=extension if flavor is not None else "",
    )


def _finish_otf(
    font: Font,
    check_outlines: bool,
    recalc_hinting_data: bool,
    subroutinize: bool,
    on_log: LogCallback | None,
) -> None:
    if check_outlines:
        _log(on_log, "INFO", "Checking outlines...")
        otf_check_outlines(font)

    if recalc_hinting_data:
        _log(on_log, "INFO", "Recalculating zones and stems...")
        try:
            values = otf_recalc_hinting_data(font)
        except ValueError as e:
            # The font is still converted, without hinting data.
            _log(on_log, "WARNING", f"Zones and stems not recalculated: {e}")
        else:
            for key, value in values.items():
                _log(on_log, "INFO", f"{key}: {value}")

    if subroutinize:
        _log(on_log, "INFO", "Subroutinizing...")
        font.subroutinize()


def ttf_to_otf(
    font: Font,
    tolerance: float = 1.0,
    simplify: int = 0,
    target_upm: int | None = None,
    correct_contours: bool = True,
    check_outlines: bool = False,
    recalc_hinting_data: bool = False,
    subroutinize: bool = True,
    on_log: LogCallback | None = None,
) -> None:
    """
    Convert a TrueType flavored font to PostScript outlines in memory, with ``qu2cu``. The flavor
    of a web font is kept.

    :param font: The font to convert.
    :param tolerance: The conversion tolerance, in thousandths of the em (0.0-3.0). Low tolerance
        adds more points but keeps shapes; high tolerance adds few points but may change shapes.
    :param simplify: Merge adjacent smooth cubic segments; the maximum deviation of a merge, as a
        multiple of ``tolerance`` (0-3). 0 disables it.
    :param target_upm: Scale the TrueType font to this UPM before the conversion.
    :param correct_contours: Remove overlaps and tiny contours and correct the direction with
        pathops.
    :param check_outlines: Check the outlines with ``checkoutlinesufo`` after the conversion.
    :param recalc_hinting_data: Recalculate the hinting zones and stems after the conversion.
    :param subroutinize: Subroutinize the font with ``cffsubr``.
    :param on_log: Receives the steps of the conversion.
    """
    flavor = font.ttfont.flavor
    font.ttfont.flavor = None

    if target_upm:
        _log(on_log, "INFO", f"Scaling UPM to {target_upm}...")
        font.scale_upm(target_upm=target_upm)

    # The tolerance is relative to the UPM after scaling.
    tolerance = tolerance / 1000 * font.t_head.units_per_em

    _log(on_log, "INFO", "Converting to OTF...")
    font.to_otf(tolerance=tolerance, correct_contours=correct_contours, simplify=simplify)

    _finish_otf(font, check_outlines, recalc_hinting_data, subroutinize, on_log)
    font.ttfont.flavor = flavor


def _replace_cff(otf: BytesIO, cff_data: bytes) -> BytesIO:
    """
    Return a copy of the SFNT font in ``otf`` with the raw data of its ``CFF`` table replaced, as
    ``sfntedit -a`` does: the table is copied as it is, not recompiled.
    """
    otf.seek(0)
    reader = SFNTReader(otf)
    out = BytesIO()
    writer = SFNTWriter(out, len(reader.tables), reader.sfntVersion)
    for tag in list(reader.tables):
        writer[tag] = cff_data if tag == T_CFF else reader[tag]
    writer.close()
    out.seek(0)
    return out


def ttf_to_otf_tx(
    font: Font,
    target_upm: int | None = None,
    correct_contours: bool = True,
    check_outlines: bool = False,
    recalc_hinting_data: bool = False,
    subroutinize: bool = True,
    on_log: LogCallback | None = None,
) -> None:
    """
    Convert a TrueType flavored font to PostScript outlines with the AFDKO ``tx`` tool, which
    writes the ``CFF`` table. The flavor of a web font is kept. The font is converted in memory; the
    files that ``tx`` needs are written to a temporary folder.

    :param font: The font to convert.
    :param target_upm: Scale the TrueType font to this UPM before the conversion.
    :param correct_contours: Remove overlaps and tiny contours and correct the direction with
        pathops, after the conversion.
    :param check_outlines: Check the outlines with ``checkoutlinesufo`` after the conversion.
    :param recalc_hinting_data: Recalculate the hinting zones and stems after the conversion.
    :param subroutinize: Subroutinize the font with ``cffsubr``.
    :param on_log: Receives the steps of the conversion.
    :raises RuntimeError: If ``tx`` fails.
    """
    flavor = font.ttfont.flavor
    font.ttfont.flavor = None

    if target_upm:
        _log(on_log, "INFO", f"Scaling UPM to {target_upm}...")
        font.scale_upm(target_upm=target_upm)

    with tempfile.TemporaryDirectory(prefix="foundrytools-tx-") as tmp:
        source = Path(tmp, "source.ttf")
        cff_file = Path(tmp, "source.cff")
        font.save(source, reorder_tables=None)

        _log(on_log, "INFO", "Dumping the CFF table...")
        if not run_afdko_tool(["tx", "-cff", "-S", "+V", "+b", str(source), str(cff_file)]):
            raise RuntimeError(f"tx failed on {font.file or 'the font'}")
        cff_data = cff_file.read_bytes()

        # The other tables of the OTF are built from the TrueType font: its CFF table is then
        # replaced with the one written by tx.
        _log(on_log, "INFO", "Building OTF...")
        with TTFont(source, recalcBBoxes=False, recalcTimestamp=False) as otf:
            build_otf(font=otf, charstrings_dict=quadratics_to_cubics_2(font=otf))
            buffer = BytesIO()
            otf.save(buffer, reorderTables=None)

    font.ttfont = TTFont(_replace_cff(buffer, cff_data))

    if correct_contours:
        _log(on_log, "INFO", "Correcting contours...")
        font.correct_contours()

    font.t_os_2.recalc_avg_char_width()
    _finish_otf(font, check_outlines, recalc_hinting_data, subroutinize, on_log)
    font.ttfont.flavor = flavor


def otf_to_ttf(
    font: Font,
    tolerance: float = 1.0,
    target_upm: int | None = None,
    autohint: bool = False,
    on_log: LogCallback | None = None,
) -> None:
    """
    Convert a PostScript flavored font to TrueType outlines in memory. The flavor of a web font is
    kept.

    :param font: The font to convert.
    :param tolerance: The conversion tolerance, in thousandths of the em (0.0-3.0).
    :param target_upm: Scale the font to this UPM after the conversion, so that PostScript outlines
        are never scaled.
    :param autohint: Autohint the converted font with ``ttfautohint``.
    :param on_log: Receives the steps of the conversion.
    """
    tolerance = tolerance / 1000 * font.t_head.units_per_em

    _log(on_log, "INFO", "Converting to TTF...")
    font.to_ttf(max_err=tolerance, reverse_direction=True)

    if target_upm:
        _log(on_log, "INFO", f"Scaling UPM to {target_upm}...")
        font.scale_upm(target_upm=target_upm)

    if autohint:
        _log(on_log, "INFO", "Autohinting...")
        ttf_autohint(font)


def _css_weight_and_stretch(
    font: Font,
) -> tuple[int | tuple[int, int], float | tuple[float, float] | None]:
    """
    Return the CSS ``font-weight`` and ``font-stretch`` of a font.

    Variable fonts get the ranges of their ``wght`` and ``wdth`` axes; static fonts and variable
    fonts without those axes get the ``OS/2`` ``usWeightClass`` and ``usWidthClass`` values.
    """
    os2 = font.ttfont.get("OS/2")
    weight: int | tuple[int, int] = int(os2.usWeightClass) if os2 is not None else 400
    stretch: float | tuple[float, float] | None = (
        WIDTH_CLASS_STRETCH.get(os2.usWidthClass) if os2 is not None else None
    )
    if "fvar" in font.ttfont:
        for axis in font.ttfont["fvar"].axes:
            if axis.axisTag == "wght":
                weight = (round(axis.minValue), round(axis.maxValue))
            elif axis.axisTag == "wdth":
                stretch = (axis.minValue, axis.maxValue)
    return weight, stretch


def _css_axes_and_instances(
    font: Font,
) -> tuple[tuple[VariableAxis, ...], tuple[VariableInstance, ...]]:
    """Return the variation axes and the named instances of a variable font, for the CSS."""
    if "fvar" not in font.ttfont:
        return (), ()
    fvar = font.ttfont["fvar"]
    name_table = font.ttfont.get("name")
    axes = tuple(
        VariableAxis(axis.axisTag, axis.minValue, axis.defaultValue, axis.maxValue)
        for axis in fvar.axes
    )
    instances = []
    for instance in fvar.instances:
        name = name_table.getDebugName(instance.subfamilyNameID) if name_table else None
        coordinates = tuple(sorted(instance.coordinates.items()))
        instances.append(VariableInstance(name or "", coordinates))
    return axes, tuple(instances)


def sfnt_to_web(
    font: Font,
    formats: Sequence[str] = (WOFF_FLAVOR, WOFF2_FLAVOR),
    output_dir: Path | None = None,
    overwrite: bool = True,
    reorder_tables: bool | None = False,
    remove_unused_glyphs: bool = False,
    obfuscate_names: bool = False,
    remove_non_windows_names: bool = False,
    remove_dsig: bool = False,
    on_log: LogCallback | None = None,
) -> list[WebFontEntry]:
    """
    Save an SFNT font as WOFF and/or WOFF2 fonts.

    :param font: The font to convert.
    :param formats: The web formats to write (``"woff"``, ``"woff2"``).
    :param output_dir: The output folder, created if missing; ``None`` uses the folder of the input
        file.
    :param overwrite: Overwrite existing files; if ``False``, a number is added to the names.
    :param reorder_tables: How to order the tables (see :meth:`Font.save`).
    :param remove_unused_glyphs: Remove the glyphs not reachable from the cmap or the OpenType
        features.
    :param obfuscate_names: Remove the names that identify the font (see
        :meth:`Font.obfuscate_names`); the files are named after a hash of the PostScript name.
    :param remove_non_windows_names: Remove the name records whose platform is not Windows.
    :param remove_dsig: Remove the ``DSIG`` table.
    :param on_log: Receives the steps of the conversion.
    :return: One entry per file written, with the data that a CSS ``@font-face`` rule needs.
    """
    suffix = font.get_file_ext()
    source_file = font.file

    if remove_unused_glyphs:
        _log(on_log, "INFO", "Removing unused glyphs...")
        removed = font.remove_unused_glyphs()
        _log(on_log, "INFO", f"Removed {len(removed)} unused glyphs")

    family = ""
    if obfuscate_names:
        _log(on_log, "INFO", "Obfuscating names...")
        family, ps_name = font.obfuscate_names()
        if source_file is not None:
            source_file = source_file.with_name(ps_name + source_file.suffix)

    # Read before the non-Windows names are removed.
    family = family or font.t_name.get_best_family_name()
    weight, stretch = _css_weight_and_stretch(font)
    axes, instances = _css_axes_and_instances(font)
    italic = font.flags.is_italic
    features = font.get_features()

    if remove_non_windows_names:
        removed_names = font.t_name.keep_platforms([3])
        _log(on_log, "INFO", f"Removed {removed_names} non-Windows name records")

    if remove_dsig and font.del_table(T_DSIG):
        _log(on_log, "INFO", "Removed the DSIG table")

    entries = []
    for flavor in formats:
        _log(on_log, "INFO", f"Converting to {flavor.upper()}")
        if flavor == WOFF_FLAVOR:
            font.to_woff()
        else:
            font.to_woff2()
        out_file = font.get_file_path(
            file=source_file, output_dir=output_dir, overwrite=overwrite, suffix=suffix
        )
        out_file.parent.mkdir(parents=True, exist_ok=True)
        font.save(out_file, reorder_tables=reorder_tables)
        _log(on_log, "SUCCESS", f"File saved to {out_file}")
        entries.append(
            WebFontEntry(
                file=out_file,
                format=flavor,
                family=family,
                weight=weight,
                italic=italic,
                features=features,
                stretch=stretch,
                axes=axes,
                instances=instances,
            )
        )
    return entries


def instance_at(var_font: Font, coordinates: Mapping[str, float]) -> NamedInstance:
    """
    Return an instance of a variable font at the given axis values; the axes not given take their
    default value. Pass it to :func:`export_instances` to export a location that is not a named
    instance.

    :param var_font: The variable font.
    :param coordinates: The axis values, by axis tag.
    :return: The instance.
    :raises ValueError: If an axis is not in the font.
    """
    axes = var_font.t_fvar.table.axes
    unknown = set(coordinates) - {axis.axisTag for axis in axes}
    if unknown:
        raise ValueError(f"Axes not in the font: {', '.join(sorted(unknown))}")
    instance = NamedInstance()
    instance.coordinates = {
        axis.axisTag: float(coordinates.get(axis.axisTag, axis.defaultValue)) for axis in axes
    }
    return instance


def _finish_static(
    static_font: Font,
    target_upm: int | None,
    autohint: bool,
    subroutinize: bool,
    on_log: LogCallback | None,
) -> None:
    if target_upm and target_upm != static_font.t_head.units_per_em:
        _log(on_log, "INFO", f"Scaling UPM to {target_upm}...")
        static_font.scale_upm(target_upm=target_upm)
    if autohint and static_font.is_tt:
        _log(on_log, "INFO", "Autohinting...")
        ttf_autohint(static_font)
    if subroutinize and static_font.is_ps:
        _log(on_log, "INFO", "Subroutinizing...")
        static_font.subroutinize()


def export_instances(
    var_font: Font,
    instances: Iterable[NamedInstance] | None = None,
    output_dir: Path | None = None,
    overwrite: bool = True,
    reorder_tables: bool | None = False,
    overlap: int = 1,
    recalc_bboxes: bool = True,
    recalc_timestamp: bool = False,
    target_upm: int | None = None,
    autohint: bool = False,
    subroutinize: bool = False,
    on_log: LogCallback | None = None,
    on_error: ErrorCallback | None = None,
) -> list[Path]:
    """
    Save instances of a variable font as static fonts, named after the instance.

    :param var_font: The variable font.
    :param instances: The instances to export; ``None`` exports the named instances of ``fvar``.
    :param output_dir: The output folder, created if missing; ``None`` uses the folder of the input
        file.
    :param overwrite: Overwrite existing files; if ``False``, a number is added to the names.
    :param reorder_tables: How to order the tables (see :meth:`Font.save`).
    :param overlap: The overlap mode of ``fontTools.varLib.instancer`` (0-3).
    :param recalc_bboxes: Recalculate the bounding boxes of the static fonts.
    :param recalc_timestamp: Set the modified time of the static fonts to now.
    :param target_upm: Scale the static fonts to this UPM.
    :param autohint: Autohint the static fonts with TrueType outlines with ``ttfautohint``.
    :param subroutinize: Subroutinize the static fonts with PostScript outlines with ``cffsubr``.
    :param on_log: Receives the steps of the conversion.
    :param on_error: Receives the error of an instance that cannot be exported, and the next
        instances are exported; without it, the error is raised.
    :return: The files written.
    :raises ValueError: If there are no instances to export, or no output folder.
    """
    requested = list(var_font.t_fvar.table.instances if instances is None else instances)
    if not requested:
        raise ValueError("No instances found in the variable font.")

    if output_dir is None:
        if var_font.file is None:
            raise ValueError("Cannot determine the output directory.")
        output_dir = var_font.file.parent

    try:
        check_update_name_table(var_font)
        update_font_names = True
    except UpdateNameTableError as e:
        _log(on_log, "WARNING", f"The name table cannot be updated: {e}")
        update_font_names = False

    written = []
    for i, instance in enumerate(requested, start=1):
        _log(on_log, "INFO", f"Exporting instance {i} of {len(requested)}")
        try:
            static_font, file_name = var2static(var_font, instance, update_font_names, overlap)
        except (BadInstanceError, Var2StaticError) as e:
            if on_error is None:
                raise
            on_error(e)
            continue

        try:
            _finish_static(static_font, target_upm, autohint, subroutinize, on_log)
        except Exception as e:  # pylint: disable=broad-except
            static_font.close()
            if on_error is None:
                raise
            on_error(e)
            continue

        out_file = Path(
            makeOutputFileName(sanitize_filename(file_name), output_dir, overWrite=overwrite)
        )
        out_file.parent.mkdir(parents=True, exist_ok=True)
        static_font.ttfont.recalcBBoxes = recalc_bboxes
        static_font.ttfont.recalcTimestamp = recalc_timestamp
        static_font.save(out_file, reorder_tables=reorder_tables)
        static_font.close()
        written.append(out_file)
        _log(on_log, "SUCCESS", f"Static instance saved to {out_file}\n")
    return written


def extract_collection(
    collection: TTCollection,
    output_dir: Path,
    overwrite: bool = True,
    reorder_tables: bool | None = False,
    recalc_bboxes: bool = True,
    recalc_timestamp: bool = False,
    on_log: LogCallback | None = None,
    on_error: ErrorCallback | None = None,
) -> list[Path]:
    """
    Save the fonts of a collection as single fonts, named after their PostScript name. When two
    fonts of the collection have the same name, the second one gets a ``#1`` suffix.

    :param collection: The collection.
    :param output_dir: The output folder, created if missing.
    :param overwrite: Overwrite existing files; if ``False``, a number is added to the names.
    :param reorder_tables: How to order the tables (see :meth:`Font.save`).
    :param recalc_bboxes: Recalculate the bounding boxes.
    :param recalc_timestamp: Set the modified time to now.
    :param on_log: Receives the files written.
    :param on_error: Receives the error of a font that cannot be saved, and the next fonts are
        saved; without it, the error is raised.
    :return: The files written.
    """
    written: list[Path] = []
    for ttfont in collection.fonts:
        try:
            ttfont.recalcBBoxes = recalc_bboxes
            ttfont.recalcTimestamp = recalc_timestamp
            font = Font(ttfont)
            font.ensure_postscript_name()
            file_stem = sanitize_filename(font.t_name.get_debug_name(6))
            file_ext = font.get_file_ext()
            out_file = Path(
                makeOutputFileName(
                    file_stem, outputDir=output_dir, overWrite=overwrite, extension=file_ext
                )
            )
            if out_file in written:
                # Another font of this collection has the same name: do not overwrite it.
                out_file = Path(
                    makeOutputFileName(
                        file_stem, outputDir=output_dir, overWrite=False, extension=file_ext
                    )
                )
            out_file.parent.mkdir(parents=True, exist_ok=True)
            font.save(out_file, reorder_tables=reorder_tables)
            written.append(out_file)
            _log(on_log, "SUCCESS", f"File saved to {out_file}")
        except Exception as e:  # pylint: disable=broad-except
            if on_error is None:
                raise
            on_error(e)
    return written


#: The criteria of :func:`organized_output_dir`.
ORGANIZATION_CRITERIA = ("family", "format", "outline", "upm", "tolerance", "simplify")


def organization_level_name(criteria: Sequence[str], values: Mapping[str, str]) -> str:
    """
    Return the name of an output subfolder made of one or more criteria, joined with ``_``. The
    ``upm``, ``tolerance`` and ``simplify`` values are prefixed with their name (``upm_1000``).

    :param criteria: The criteria of the level, e.g. ``("family", "format")``.
    :param values: The value of each criterion.
    :return: A name that is safe as a folder name.
    :raises ValueError: If ``criteria`` is empty or a criterion has no value.
    """
    parts = []
    for criterion in criteria:
        if criterion not in values:
            raise ValueError(f"Organization criterion is not available: {criterion}")
        value = values[criterion]
        if criterion in ("upm", "tolerance", "simplify"):
            value = f"{criterion}_{value}"
        parts.append(value)
    if not parts:
        raise ValueError("Organization levels must contain at least one criterion.")
    return sanitize_filename("_".join(parts)).strip() or "Unknown"


def organized_output_dir(
    font: Font,
    base_dir: Path,
    levels: Sequence[Sequence[str]],
    tolerance: float | None = None,
    simplify: int | None = None,
) -> Path:
    """
    Return the output folder of a converted font, organized in subfolders of ``base_dir``: one
    level per item of ``levels``, each made of one or more :data:`ORGANIZATION_CRITERIA`. For
    example ``[("family",), ("format", "outline")]`` gives ``base_dir/IBM Plex Sans/woff2_ps``.

    Call it after the conversion: the format, outlines and UPM are read from the font.

    :param font: The converted font.
    :param base_dir: The output folder.
    :param levels: The subfolder levels.
    :param tolerance: The conversion tolerance, for the ``tolerance`` criterion.
    :param simplify: The simplification, for the ``simplify`` criterion.
    :return: The folder (not created).
    :raises ValueError: If a criterion is unknown or has no value.
    """
    values = {
        "family": font.t_name.get_best_family_name() if "name" in font.ttfont else "",
        "format": {WOFF_FLAVOR: "woff", WOFF2_FLAVOR: "woff2"}.get(
            font.ttfont.flavor or "", "opentype"
        ),
        "outline": "tt" if font.is_tt else "ps",
        "upm": str(font.t_head.units_per_em),
    }
    values["family"] = values["family"] or "Unknown family"
    if tolerance is not None:
        values["tolerance"] = f"{tolerance:g}"
    if simplify is not None:
        values["simplify"] = str(simplify)
    output_dir = base_dir
    for level in levels:
        output_dir /= organization_level_name(level, values)
    return output_dir
