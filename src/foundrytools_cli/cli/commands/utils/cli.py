from collections.abc import Callable
from pathlib import Path
from typing import Any, cast

import click

from foundrytools_cli.cli.utils import choice_to_int_callback, make_options
from foundrytools_cli.cli.utils.task_runner import TaskRunner
from foundrytools_cli.lib import Font
from foundrytools_cli.lib.specimen.data import DEFAULT_SAMPLE_TEXT


def recursive_flag() -> Callable:
    """
    Add the ``recursive`` option to a click command.

    :return: A decorator that adds the ``recursive`` option to a click command
    :rtype: Callable
    """
    _recursive_flag = [
        click.option(
            "-r",
            "--recursive",
            is_flag=True,
            default=False,
            help="""
            If ``input_path`` is a directory, the font finder will search for fonts recursively in
            subdirectories.
            """,
        )
    ]
    return make_options(_recursive_flag)


_dry_run_flag = click.option(
    "--dry-run",
    is_flag=True,
    help="Log the old and new paths without moving the files.",
)


cli = click.Group(help="Miscellaneous utilities.")


@cli.command("font-renamer", no_args_is_help=True)
@click.argument("input_path", type=click.Path(exists=True, resolve_path=True, path_type=Path))
@click.option(
    "-s",
    "--source",
    type=click.Choice(choices=["1", "2", "3", "4", "5", "6"]),
    default="1",
    show_default=True,
    callback=choice_to_int_callback,
    help="""
        The source string(s) from which to extract the new file name. 1 (FamilyName-StyleName) is
        also used as fallback name when 4 or 5 are passed but the font is TrueType.

        \b
        1: FamilyName-StyleName
        2: PostScript Name
        3: Full Font Name
        4: CFF fontNames (CFF fonts only)
        5: CFF TopDict FullName (CFF fonts only)
        6: Macintosh LWFN (LaserWriter Font Naming) using 5:3:3 rule
        """,
)
@recursive_flag()
@_dry_run_flag
def font_renamer(input_path: Path, **options: dict[str, Any]) -> None:
    """
    Renames the given font files.
    """
    from foundrytools_cli.cli.commands.utils.font_renamer import main
    from foundrytools_cli.cli.commands.utils.simulated_files import SimulatedFiles

    files = SimulatedFiles()

    def task(font: Font, source: int = 1, dry_run: bool = False) -> None:
        main(font, source=source, dry_run=dry_run, files=files)

    runner = TaskRunner(input_path=input_path, task=task, **options)
    runner.save_if_modified = False
    runner.run()


@cli.command("font-organizer", no_args_is_help=True)
@click.argument("input_path", type=click.Path(exists=True, resolve_path=True, path_type=Path))
@click.option(
    "-m",
    "--sort-by-manufacturer",
    is_flag=True,
    help="Sort the font files by manufacturer.",
)
@click.option(
    "-rev",
    "--sort-by-font-revision",
    is_flag=True,
    help="Sort the font files by font revision.",
)
@click.option(
    "-e",
    "--sort-by-extension",
    is_flag=True,
    help="Sort the font files by extension.",
)
@click.option(
    "-d",
    "--delete-empty-directories",
    is_flag=True,
    help="Delete empty directories after moving the font files.",
)
@recursive_flag()
@_dry_run_flag
def font_organizer(input_path: Path, **options: dict[str, Any]) -> None:
    """
    Organizes the given font files based on specified sorting options.
    """
    # This is a workaround to make the task work with the current TaskRunner
    options["in_path"] = cast(Any, input_path)

    from foundrytools_cli.cli.commands.utils.font_organizer import main
    from foundrytools_cli.cli.commands.utils.simulated_files import SimulatedFiles

    files = SimulatedFiles()

    def task(  # pylint: disable=too-many-arguments
        font: Font,
        in_path: Path,
        sort_by_manufacturer: bool = False,
        sort_by_font_revision: bool = False,
        sort_by_extension: bool = False,
        delete_empty_directories: bool = False,
        dry_run: bool = False,
    ) -> None:
        main(
            font,
            in_path,
            sort_by_manufacturer=sort_by_manufacturer,
            sort_by_font_revision=sort_by_font_revision,
            sort_by_extension=sort_by_extension,
            delete_empty_directories=delete_empty_directories,
            dry_run=dry_run,
            files=files,
        )

    runner = TaskRunner(input_path=input_path, task=task, **options)
    runner.save_if_modified = False
    runner.run()


@cli.command("sync-timestamps", no_args_is_help=True)
@click.argument("input_path", type=click.Path(exists=True, resolve_path=True, path_type=Path))
@recursive_flag()
@click.option(
    "--dry-run",
    is_flag=True,
    help="Log the current and the new timestamps without changing them.",
)
def align_timestamps(input_path: Path, recursive: bool = False, dry_run: bool = False) -> None:
    """
    Syncs the modified and created timestamps of the font files in the given path with the
    created and modified timestamps stored in their head table.
    """

    from foundrytools_cli.cli.commands.utils.sync_timestamps import main as task

    task(input_path, recursive=recursive, dry_run=dry_run)


@cli.command("build-specimen", no_args_is_help=True)
@click.argument("input_path", type=click.Path(exists=True, resolve_path=True, path_type=Path))
@click.option(
    "-f",
    "--format",
    "formats",
    type=click.Choice(["web", "pdf"]),
    multiple=True,
    default=["web"],
    show_default=True,
    help="""
    What to make: ``web`` (a page with the fonts in WOFF2) or ``pdf`` (a technical document,
    needs Typst: ``pip install foundrytools-cli[specimen]``). Repeat it for both: ``-f web -f
    pdf``.
    """,
)
@click.option(
    "-pf",
    "--per-font",
    is_flag=True,
    help="""
    Make one specimen per font instead of one per family. A family specimen shows the characters,
    features and outlines of its upright variable font, else of its upright font closest to weight
    400; a font specimen shows those of its font.
    """,
)
@click.option(
    "-out",
    "--output-dir",
    type=click.Path(path_type=Path, file_okay=False, writable=True),
    help="""
    The folder of the specimens, one subfolder each (named after the family, or the font with
    ``--per-font``), with ``index.html`` and the PDF. By default, a ``specimen`` folder next to the
    fonts.
    """,
)
@click.option(
    "-t",
    "--sample-text",
    default=DEFAULT_SAMPLE_TEXT,
    show_default=True,
    help="The sentence of the type tester, the styles and the waterfall (in the PDF, the styles).",
)
@click.option(
    "-ngv",
    "--no-glyph-view",
    is_flag=True,
    help="""
    Leave out the outlines of the glyphs from the web page: no glyph view (points, components,
    anchors) and no glyphs without Unicode. The page is about four times lighter.
    """,
)
@click.option(
    "--subset",
    is_flag=True,
    help="""
    Keep in the web fonts only the characters that the page shows and the glyphs their features
    reach. Text typed outside them falls back to the system font.
    """,
)
@click.option(
    "--obfuscate-names",
    is_flag=True,
    help="""
    Remove the names that identify the web fonts (as ``converter ft2wf --obfuscate-names``), so
    that a font saved from the page cannot be installed with its name.
    """,
)
@recursive_flag()
def build_specimen(  # pylint: disable=too-many-arguments
    input_path: Path,
    formats: tuple[str, ...] = ("web",),
    per_font: bool = False,
    output_dir: Path | None = None,
    sample_text: str = DEFAULT_SAMPLE_TEXT,
    no_glyph_view: bool = False,
    subset: bool = False,
    obfuscate_names: bool = False,
    recursive: bool = False,
) -> None:
    """
    Make a specimen of each family (or font): a web page, a PDF, or both.

    The web specimen is a folder with ``index.html`` and the fonts in WOFF2, ready to publish: a
    type tester (editable text, size, leading, tracking, the axes and the named instances, the
    OpenType features), the styles, a waterfall, paragraphs, the glyphs by Unicode block with a
    glyph view (points, components, anchors, metrics), a sample of each feature, the languages and
    the information of the name table.

    The PDF specimen is a technical document: the styles, the glyph map, the characters by Unicode
    block, the OpenType features with samples and substitutions, the languages, the character
    sets, the values of the tables and the vertical metrics.

    The languages and the PDF need ``pip install foundrytools-cli[specimen]`` (Hyperglot and
    Typst).
    """
    from foundrytools_cli.cli.utils.logger import log_exception, logger
    from foundrytools_cli.lib import FontFinder
    from foundrytools_cli.lib.specimen import (
        PdfSpecimenOptions,
        WebSpecimenOptions,
        build_pdf_specimen,
        build_web_specimen,
        hyperglot_available,
        specimen_groups,
        typst_available,
    )

    if "pdf" in formats and not typst_available():
        raise click.ClickException(
            "The PDF specimen needs Typst: install foundrytools-cli[specimen]"
        )

    finder = FontFinder(input_path)
    finder.options.recursive = recursive
    fonts = finder.find_fonts()
    try:
        if not fonts:
            logger.warning(f"No fonts found in {input_path}")
            return
        base = output_dir or (input_path if input_path.is_dir() else input_path.parent) / "specimen"
        options = WebSpecimenOptions(
            sample_text=sample_text,
            glyph_view=not no_glyph_view,
            subset=subset,
            obfuscate_names=obfuscate_names,
        )
        pdf_options = PdfSpecimenOptions(sample_text=sample_text)
        if not hyperglot_available():
            logger.info("No languages section: install foundrytools-cli[specimen] to add it")
            options.languages = pdf_options.languages = False
        # The web fonts of earlier specimens are not fonts to show.
        sources = [f for f in fonts if f.file is None or not f.file.is_relative_to(base)]
        for name, members in specimen_groups(sources, per_font=per_font):
            files = [font.file for font in members if font.file is not None]
            logger.info(f"{name}: {len(files)} font{'s' if len(files) != 1 else ''}")
            try:
                if "web" in formats:
                    build_web_specimen(files, base / name, options, on_log=logger.log)
                if "pdf" in formats:
                    build_pdf_specimen(files, base / name / f"{name}.pdf", pdf_options, logger.log)
            except Exception as e:  # noqa: BLE001  # pylint: disable=broad-exception-caught
                log_exception(e)
    finally:
        for font in fonts:
            font.close()
