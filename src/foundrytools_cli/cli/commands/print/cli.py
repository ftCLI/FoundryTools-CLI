from pathlib import Path

import click

from foundrytools_cli.cli.commands.print.font_info import main as print_font_info
from foundrytools_cli.cli.commands.print.font_names import main as print_names
from foundrytools_cli.cli.commands.print.vf_instances import main as print_vf_instances
from foundrytools_cli.cli.utils.task_runner import TaskRunner

cli = click.Group(help="Prints various font's information.")

_input_path = click.argument(
    "input_path", type=click.Path(exists=True, resolve_path=True, path_type=Path)
)
_recursive = click.option(
    "-r",
    "--recursive",
    is_flag=True,
    help="Also print the fonts in the subfolders of INPUT_PATH.",
)


def _print_runner(input_path: Path, task: object, **options: object) -> TaskRunner:
    runner = TaskRunner(input_path=input_path, task=task, **options)  # type: ignore[arg-type]
    runner.save_if_modified = False
    runner.show_progress = False
    return runner


@cli.command("instances", no_args_is_help=True)
@_input_path
@_recursive
def instances(input_path: Path, recursive: bool) -> None:
    """
    Prints a table with the variable font instances.
    """
    runner = _print_runner(input_path, print_vf_instances, recursive=recursive)
    runner.filter.filter_out_static = True
    runner.run()


@cli.command("font-info", no_args_is_help=True)
@_input_path
@_recursive
def font_info(input_path: Path, recursive: bool) -> None:
    """
    Prints a table with the font's basic information, vertical metrics, font tables, and font
    features.
    """
    _print_runner(input_path, print_font_info, recursive=recursive).run()


@cli.command("font-names", no_args_is_help=True)
@_input_path
@_recursive
@click.option(
    "-ml",
    "--max-lines",
    type=click.IntRange(min=1),
    help="Maximum number of lines to print for each NameRecord",
)
@click.option(
    "-min",
    "--minimal",
    is_flag=True,
    help="""
    Prints a minimal set of NameRecords, omitting the ones with nameID not in 1, 2, 3, 4, 5, 6, 16,
    17, 18, 21, 22, 25""",
)
def font_names(
    input_path: Path, recursive: bool, max_lines: int | None = None, minimal: bool = False
) -> None:
    """
    Prints the name table.
    """
    _print_runner(
        input_path, print_names, recursive=recursive, max_lines=max_lines, minimal=minimal
    ).run()
