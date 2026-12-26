from pathlib import Path
from typing import Any

import click

from foundrytools_cli.cli.commands.assistant.ui import (
    AssistantUI,
    create_project_files,
    log_legacy_fonts_data,
)
from foundrytools_cli.cli.utils import BaseCommand
from foundrytools_cli.cli.utils.logger import logger
from foundrytools_cli.cli.utils.task_runner import TaskRunner
from foundrytools_cli.lib import Font
from foundrytools_cli.lib.assistant.fonts_data import FontRow, FontsDataError
from foundrytools_cli.lib.assistant.naming import (
    DEFAULT_LINKED_STYLES,
    NAME_IDS,
    SHORTEN_OPTICAL_IDS,
    SHORTEN_SLOPE_IDS,
    SHORTEN_WEIGHT_IDS,
    SHORTEN_WIDTH_IDS,
    NamingOptions,
)
from foundrytools_cli.lib.assistant.session import (
    AssistantOptionsError,
    AssistantProject,
    commit_row,
)

cli = click.Group(
    help="""
    Set names, ``usWeightClass``, ``usWidthClass`` and style flags of a family from a table.

    The assistant keeps two files in a folder named ``ftCLI_files`` inside the fonts folder:

    * ``styles_mapping.json``: the style words paired with each ``usWeightClass`` and
    ``usWidthClass`` value, with the italic and oblique slopes and with the optical sizes (for
    example, 500: Md, Medium; 3: Cn, Condensed; It, Italic; Obl, Oblique; Capt, Caption).

    * ``fonts_data.json``: one row per font, with file name, family name, bold/italic/oblique flags,
    width class and words, weight class and words, slope words, a ``selected`` column and optical
    size words. Only selected rows are processed by ``commit``. A ``fonts_data.csv`` written by
    earlier versions is still read, and it is saved as ``fonts_data.json`` by ``init`` or ``ui``.

    Create the files with ``ftcli assistant init``, edit them with ``ftcli assistant ui`` (or with
    any editor), then write the data to the fonts with ``ftcli assistant commit``.
    """,
    context_settings={"help_option_names": ["-h", "--help"]},
)

_input_path = click.argument(
    "input_path", type=click.Path(exists=True, resolve_path=True, path_type=Path)
)
_recursive = click.option(
    "-r",
    "--recursive",
    is_flag=True,
    help="Also include fonts in the subfolders of INPUT_PATH.",
)


@cli.command("init")
@_input_path
@_recursive
@click.option(
    "-y",
    "--yes",
    is_flag=True,
    help="Overwrite existing files without asking.",
)
def init(input_path: Path, recursive: bool, yes: bool) -> None:
    """
    Create ``styles_mapping.json`` and ``fonts_data.json`` in the ``ftCLI_files`` folder.

    If INPUT_PATH is a font file, the data contains only that font. If the files already exist,
    you are asked before overwriting them. Variable fonts are skipped.
    """
    create_project_files(input_path, recursive=recursive, overwrite=yes, ask=not yes)


@cli.command("ui")
@_input_path
@_recursive
def ui(input_path: Path, recursive: bool) -> None:
    """
    Open the interactive editor for ``styles_mapping.json`` and ``fonts_data.json``.

    The files are created first if they don't exist.
    """
    create_project_files(input_path, recursive=recursive, overwrite=False, ask=False)
    AssistantUI(input_path, recursive=recursive).run()


def _linked_styles_callback(
    ctx: click.Context, _: click.Parameter, value: tuple[int, int] | None
) -> tuple[int, int] | None:
    if not value or ctx.resilient_parsing:
        return None
    if value[0] == value[1]:
        raise click.BadParameter("Expected two different values, for example: -ls 400 700.")
    low, high = sorted(value)
    return low, high


def _resolve_linked_styles(
    linked_styles: tuple[int, int] | None, no_linked_styles: bool
) -> tuple[int, int] | None:
    """The weights to link: those of ``-ls``, none with ``--no-linked-styles``, or 400 and 700."""
    if linked_styles and no_linked_styles:
        raise click.UsageError("--linked-styles and --no-linked-styles cannot be used together.")
    if no_linked_styles:
        return None
    return linked_styles or DEFAULT_LINKED_STYLES


def _int_choice(values: tuple[int, ...]) -> click.Choice:
    return click.Choice([str(v) for v in values])


def _load_rows(project: AssistantProject, options: NamingOptions) -> dict[Path, FontRow] | None:
    """
    Reads the fonts data and maps each row to the absolute path of its font. Returns None, after
    logging why, if the data can't be read or if two selected rows would get the same names.
    """
    fonts_data_file = project.fonts_data_source
    if project.uses_legacy_fonts_data:
        log_legacy_fonts_data(project)
    try:
        rows = project.load_rows()
    except FontsDataError as e:
        logger.error(f"{e}. Run 'ftcli assistant init' first.")
        return None

    # Two fonts with the same names would replace each other in applications: stop before saving.
    collisions = project.find_collisions(rows, options)
    if collisions:
        for collision in collisions:
            logger.error(collision)
        logger.error(
            f"No font was changed. Edit {fonts_data_file.name} (for example, the optical size or "
            "the family name) or deselect rows, then run commit again."
        )
        return None

    for similar in project.find_similar_names(rows, options):
        logger.warning(f"{similar}. The font menu of Word on Windows can't tell them apart")

    rows_by_file = project.rows_by_file(rows)
    for file, row in rows_by_file.items():
        if not file.exists():
            logger.warning(f"{row.file_name} listed in {fonts_data_file} does not exist")
    return rows_by_file


# Command line parameters of ``commit`` and the NamingOptions fields they set.
_OPTION_FIELDS = {
    "width_elidable": "width_elidable",
    "weight_elidable": "weight_elidable",
    "optical_elidable": "optical_elidable",
    "linked_styles": "linked_styles",
    "exclude_namerecords": "exclude_name_ids",
    "shorten_width": "shorten_width",
    "shorten_weight": "shorten_weight",
    "shorten_slope": "shorten_slope",
    "shorten_optical": "shorten_optical",
    "keep_width_elidable": "keep_width_elidable",
    "keep_weight_elidable": "keep_weight_elidable",
    "keep_optical_elidable": "keep_optical_elidable",
    "super_family": "super_family",
    "alt_uid": "alt_uid",
    "oblique_not_italic": "oblique_not_italic",
    "auto_shorten": "auto_shorten",
    "cff": "cff",
}


def _merge_saved_options(project: AssistantProject, options: NamingOptions) -> bool:
    """
    Fills the options not given on the command line with the saved ones. Returns False, after
    logging why, if the options file can't be read.
    """
    try:
        saved = project.load_options()
    except AssistantOptionsError as e:
        logger.error(f"{e}. Fix or delete the file, or save new options with --save-options.")
        return False
    if saved is None:
        return True
    logger.info(f"Reading the commit options from {project.options_file}")
    ctx = click.get_current_context()
    defaults = (click.core.ParameterSource.DEFAULT, click.core.ParameterSource.DEFAULT_MAP)
    for param, field_name in _OPTION_FIELDS.items():
        given = ctx.get_parameter_source(param) not in defaults
        # --no-linked-styles sets the same option as --linked-styles.
        if param == "linked_styles":
            given = given or ctx.get_parameter_source("no_linked_styles") not in defaults
        if not given:
            setattr(options, field_name, getattr(saved, field_name))
    return True


@cli.command("commit", cls=BaseCommand)
@click.option(
    "--width-elidable",
    default="Normal",
    show_default=True,
    help="The width word to elide when building the names.",
)
@click.option(
    "--weight-elidable",
    default="Regular",
    show_default=True,
    help="The weight word to elide when building the names.",
)
@click.option(
    "--optical-elidable",
    default="",
    show_default="none",
    help="The optical size word to elide when building the names, for example 'Text'.",
)
@click.option(
    "-ls",
    "--linked-styles",
    type=(click.IntRange(1, 1000), click.IntRange(1, 1000)),
    callback=_linked_styles_callback,
    help="""
    Link a regular and a bold weight, for example ``-ls 300 600``. Default: ``400 700``.

    The weight word is removed from nameID 1 of both, and the heavier one gets the bold flag and
    'Bold' (or 'Bold Italic') as nameID 2. The other weights get their weight word in nameID 1.
    """,
)
@click.option(
    "--no-linked-styles",
    is_flag=True,
    help="""
    Link no weights: every weight gets its weight word in nameID 1 (including the regular one)
    and the bold flag is cleared.
    """,
)
@click.option(
    "-x",
    "--exclude-namerecords",
    type=_int_choice(NAME_IDS),
    multiple=True,
    help="Name IDs not to write. Can be repeated: ``-x 3 -x 5``.",
)
@click.option(
    "-swdt",
    "--shorten-width",
    type=_int_choice(SHORTEN_WIDTH_IDS),
    multiple=True,
    help="""
    Name IDs where the short width word is used ('Cn' instead of 'Condensed'). Can be repeated:
    ``-swdt 1 -swdt 16``.
    """,
)
@click.option(
    "-swgt",
    "--shorten-weight",
    type=_int_choice(SHORTEN_WEIGHT_IDS),
    multiple=True,
    help="""
    Name IDs where the short weight word is used ('Md' instead of 'Medium'). Can be repeated:
    ``-swgt 4 -swgt 6``.
    """,
)
@click.option(
    "-sslp",
    "--shorten-slope",
    type=_int_choice(SHORTEN_SLOPE_IDS),
    multiple=True,
    help="""
    Name IDs where the short slope word is used ('It' instead of 'Italic'). Can be repeated:
    ``-sslp 4 -sslp 6``.
    """,
)
@click.option(
    "-sopt",
    "--shorten-optical",
    type=_int_choice(SHORTEN_OPTICAL_IDS),
    multiple=True,
    help="""
    Name IDs where the short optical size word is used ('Capt' instead of 'Caption'). Can be
    repeated: ``-sopt 1 -sopt 6``.
    """,
)
@click.option(
    "-kwdt",
    "--keep-width-elidable",
    is_flag=True,
    help="Keep the elidable width word (by default 'Normal') in the names.",
)
@click.option(
    "-kwgt",
    "--keep-weight-elidable",
    is_flag=True,
    help="Keep the elidable weight word (by default 'Regular') in the names.",
)
@click.option(
    "-kopt",
    "--keep-optical-elidable",
    is_flag=True,
    help="Keep the elidable optical size word (see --optical-elidable) in the names.",
)
@click.option(
    "-sf",
    "--super-family",
    is_flag=True,
    help="""
    Superfamily mode: the width and optical size words go in the subfamily names instead of the
    family names. nameID 6 becomes 'FamilyName-WidthOpticalWeightSlope' and nameID 16/17
    'Family Name' / 'Width Optical Weight Slope'.
    """,
)
@click.option(
    "-aui",
    "--alt-uid",
    is_flag=True,
    help="""
    Build nameID 3 as 'Manufacturer: Family-Subfamily: Year' instead of 'Version;Vendor;PostScript
    name'.
    """,
)
@click.option(
    "-obni",
    "--oblique-not-italic",
    is_flag=True,
    help="""
    Don't set the italic flags on oblique fonts. Use it when a family has both italic and oblique
    styles: the oblique slope word then goes in nameID 1.
    """,
)
@click.option(
    "--auto-shorten/--no-auto-shorten",
    default=True,
    show_default=True,
    help="""
    When nameID 1, 4 or 6 are longer than 31, 31 and 63 characters, use the short slope, weight,
    optical size and width words until they fit. Regular, Bold and Italic at the end of nameID 4
    don't count.
    """,
)
@click.option(
    "-cff",
    "--cff",
    is_flag=True,
    help="Also write fontNames, FullName, FamilyName, Weight and version in the CFF table.",
)
@click.option(
    "--save-options",
    is_flag=True,
    help="""
    Save the naming options of this run in ``ftCLI_files/assistant_options.json``. When the file
    exists, ``commit`` reads it and uses the saved value of each option not given on the command
    line.
    """,
)
def commit(  # pylint: disable=too-many-arguments, too-many-locals
    input_path: Path,
    width_elidable: str,
    weight_elidable: str,
    optical_elidable: str,
    linked_styles: tuple[int, int] | None,
    no_linked_styles: bool,
    exclude_namerecords: tuple[str, ...],
    shorten_width: tuple[str, ...],
    shorten_weight: tuple[str, ...],
    shorten_slope: tuple[str, ...],
    shorten_optical: tuple[str, ...],
    keep_width_elidable: bool,
    keep_weight_elidable: bool,
    keep_optical_elidable: bool,
    super_family: bool,
    alt_uid: bool,
    oblique_not_italic: bool,
    auto_shorten: bool,
    cff: bool,
    save_options: bool,
    **options: dict[str, Any],
) -> None:
    """
    Write the data of the selected rows of ``fonts_data.json`` to the fonts.

    Nothing is written if two selected rows would get the same PostScript name or the same
    family and subfamily names.
    """
    naming_options = NamingOptions(
        width_elidable=width_elidable,
        weight_elidable=weight_elidable,
        keep_width_elidable=keep_width_elidable,
        keep_weight_elidable=keep_weight_elidable,
        optical_elidable=optical_elidable,
        keep_optical_elidable=keep_optical_elidable,
        linked_styles=_resolve_linked_styles(linked_styles, no_linked_styles),
        exclude_name_ids={int(v) for v in exclude_namerecords},
        shorten_width={int(v) for v in shorten_width},
        shorten_weight={int(v) for v in shorten_weight},
        shorten_slope={int(v) for v in shorten_slope},
        shorten_optical={int(v) for v in shorten_optical},
        super_family=super_family,
        alt_uid=alt_uid,
        oblique_not_italic=oblique_not_italic,
        auto_shorten=auto_shorten,
        cff=cff,
    )

    project = AssistantProject(input_path)
    if not _merge_saved_options(project, naming_options):
        click.get_current_context().exit(1)
    if save_options:
        logger.success(f"Options saved to {project.save_options(naming_options)}")  # type: ignore[attr-defined]

    fonts_data_file = project.fonts_data_source
    rows_by_file = _load_rows(project, naming_options)
    if rows_by_file is None:
        return

    def task(font: Font) -> bool:
        if font.file is None:
            return False
        row = rows_by_file.get(font.file.resolve())
        if row is None:
            logger.skip(f"Not listed in {fonts_data_file.name}")  # type: ignore[attr-defined]
            return False
        if not row.selected:
            logger.skip("Not selected")  # type: ignore[attr-defined]
            return False
        result = commit_row(font, row, naming_options)
        for warning in result.warnings:
            logger.warning(warning)
        return result.modified

    runner = TaskRunner(input_path=input_path, task=task, **options)
    runner.filter.filter_out_variable = True
    runner.run()
