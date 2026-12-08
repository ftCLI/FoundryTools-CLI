from pathlib import Path
from typing import Any

import click

from foundrytools_cli.cli.utils import BaseCommand
from foundrytools_cli.cli.utils.logger import logger
from foundrytools_cli.cli.utils.task_runner import TaskRunner
from foundrytools_cli.lib import Font
from foundrytools_cli.lib.app import cmap_check

cli = click.Group(help="Utilities for editing the ``cmap`` table.")

# Number of items logged for each list of ``cmap check``, unless --verbose is passed.
_MAX_ITEMS = 20


def _cp(codepoint: int) -> str:
    """Format a codepoint as ``U+XXXX``."""
    return f"U+{codepoint:04X}"


def _log_items(title: str, items: list[str], level: str = "warning", limit: int = 0) -> None:
    """Log a title followed by indented items (at most ``limit`` of them, all if 0)."""
    if not items:
        return
    log = logger.opt(colors=True)
    getattr(log, level)(f"{title} ({len(items)}):")
    shown = items if not limit else items[:limit]
    for item in shown:
        log.info(f"  {item}")
    if len(shown) < len(items):
        log.info(f"  ... and {len(items) - len(shown)} more (use --verbose to show all)")


@cli.command("rebuild", cls=BaseCommand)
@click.option(
    "--from-glyph-names",
    is_flag=True,
    help="""
    Replace the cmap with the mappings the glyph names stand for. Every mapping of a glyph whose
    name does not stand for a codepoint (``a.alt``, ``glyph7``, a second codepoint of ``space``...)
    is lost: the lost and changed mappings are listed. Macintosh subtables are dropped.
    """,
)
@click.option("--remap-all", is_flag=True, hidden=True, help="Deprecated: use --from-glyph-names.")
@click.option(
    "--dry-run",
    is_flag=True,
    help="Log the changes without saving the fonts.",
)
def rebuild_cmap(input_path: Path, **options: dict[str, Any]) -> None:
    """
    Map the unmapped glyphs whose name stands for a codepoint (``eacute``, ``uni00E9``,
    ``u1F600``).

    Existing mappings and subtables are kept: the new mappings are added to the Unicode
    subtables, and format 12 subtables are created only if a codepoint above U+FFFF is added.
    Unmapped glyphs whose codepoint is already mapped to another glyph are listed.
    """
    if options.pop("remap_all", False):
        logger.warning("--remap-all is deprecated: use --from-glyph-names")
        options["from_glyph_names"] = True  # type: ignore[assignment]

    def task(font: Font, from_glyph_names: bool = False, dry_run: bool = False) -> bool:
        if font.t_cmap.is_symbol_only():
            logger.warning("Symbol fonts (cmap subtable 3, 0 only) are not supported")
            return False

        if from_glyph_names:
            diff = font.t_cmap.diff_from_glyph_names()
            _log_items("Mappings removed", [f"{_cp(cp)} {g}" for cp, g in diff.removed])
            _log_items(
                "Mappings changed",
                [f"{_cp(cp)} {old} -> <lc>{new}</lc>" for cp, old, new in diff.changed],
            )
            _log_items(
                "Mappings added", [f"{_cp(cp)} -> <lc>{g}</lc>" for cp, g in diff.added], "info"
            )
            if dry_run:
                logger.info("Dry run: the font is not saved")
                return False
            font.t_cmap.rebuild_from_glyph_names()
            return font.t_cmap.is_modified

        to_add, duplicates = font.t_cmap.find_mappings_from_glyph_names()
        _log_items(
            "Remapped glyphs",
            [f"{g} -> <lc>{_cp(cp)}</lc>" for cp, g in sorted(to_add.items())],
            "info",
        )
        _log_items(
            "Not mapped, codepoint already used",
            [f"{g}: {_cp(cp)} is mapped to {mapped}" for cp, g, mapped in duplicates],
        )
        if dry_run:
            logger.info("Dry run: the font is not saved")
            return False
        if not to_add:
            return False
        font.t_cmap.add_mappings(to_add)
        return True

    runner = TaskRunner(input_path=input_path, task=task, **options)
    if options.get("dry_run"):
        runner.save_if_modified = False
    runner.run()


@cli.command("drop-mac", cls=BaseCommand)
def drop_mac_subtables(input_path: Path, **options: dict[str, Any]) -> None:
    """
    Remove the legacy Macintosh (platform 1) cmap subtables. Modern systems use the Unicode
    subtables.
    """

    def task(font: Font) -> bool:
        removed = font.t_cmap.remove_mac_subtables()
        if removed:
            logger.info(f"Removed {removed} Macintosh subtable(s)")
        return bool(removed)

    runner = TaskRunner(input_path=input_path, task=task, **options)
    runner.run()


@cli.command("check", no_args_is_help=True)
@click.argument("input_path", type=click.Path(exists=True, resolve_path=True, path_type=Path))
@click.option(
    "-r",
    "--recursive",
    is_flag=True,
    help="Recursively find font files both in input directory and its subdirectories.",
)
@click.option("-v", "--verbose", is_flag=True, help="List all the items, not only the first ones.")
def check_cmap(input_path: Path, **options: dict[str, Any]) -> None:
    """
    Check the cmap table without changing the fonts.

    Reports the subtables, missing Windows Unicode subtables, legacy Macintosh subtables, Unicode
    subtables that disagree with each other, unmapped glyphs that ``cmap rebuild`` would map,
    unmapped glyphs whose codepoint is taken, glyph names that stand for another codepoint than
    the mapped one (e.g. ``eacute`` mapped to U+00E8), and glyphs mapped to several codepoints.
    """

    def task(font: Font, verbose: bool = False) -> bool:
        report = cmap_check.run(font)
        limit = 0 if verbose else _MAX_ITEMS
        _log_items(
            "Subtables",
            [f"({p}, {e}) format {f}: {n} mappings" for p, e, f, n in report.subtables],
            "info",
        )
        if report.symbol_only:
            logger.info("Symbol font: only the (3, 0) subtable is checked")
            return False
        if report.missing_windows_unicode:
            logger.warning("No Windows Unicode subtable (3, 1) or (3, 10)")
        if report.has_mac_roman:
            logger.warning("Legacy Macintosh (1, 0) subtable: remove it with cmap drop-mac")
        _log_items(
            "Unicode subtables that disagree with the others",
            [f"({p}, {e})" for p, e in report.inconsistent_subtables],
        )
        _log_items(
            "Unmapped glyphs that cmap rebuild would map",
            [f"{g} -> {_cp(cp)}" for cp, g in report.mappable],
            limit=limit,
        )
        _log_items(
            "Unmapped glyphs whose codepoint is already used",
            [f"{g}: {_cp(cp)} is mapped to {mapped}" for cp, g, mapped in report.duplicates],
            limit=limit,
        )
        _log_items(
            "Glyph names that stand for another codepoint",
            [
                f"{g} is mapped to {', '.join(_cp(c) for c in cps)}, the name stands for {_cp(n)}"
                for g, cps, n in report.name_mismatches
            ],
            limit=limit,
        )
        _log_items(
            "Glyphs mapped to more than one codepoint",
            [f"{g}: {', '.join(_cp(c) for c in cps)}" for g, cps in report.multi_mapped],
            "info",
            limit=limit,
        )
        logger.info(f"Glyphs not mapped: {report.unmapped_count}")
        if not report.has_issues:
            logger.success("No issues found")
        return False

    runner = TaskRunner(input_path=input_path, task=task, **options)
    runner.save_if_modified = False
    runner.run()
