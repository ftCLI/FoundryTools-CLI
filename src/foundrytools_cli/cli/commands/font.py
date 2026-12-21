from pathlib import Path
from typing import Any

import click

from foundrytools_cli.cli.utils import BaseCommand, tag_callback
from foundrytools_cli.cli.utils.logger import logger
from foundrytools_cli.cli.utils.operations import command_from
from foundrytools_cli.cli.utils.task_runner import TaskRunner
from foundrytools_cli.lib.core.font import Font
from foundrytools_cli.lib.operations import all_operations

cli = click.Group(help="Font level utilities.")


@cli.command("del-table", cls=BaseCommand)
@click.option(
    "-t",
    "--table-tag",
    required=True,
    callback=tag_callback,
    help="The table tag to delete. Tags shorter than 4 characters are padded with spaces.",
)
@click.option(
    "--force",
    is_flag=True,
    help="Also delete a table that the font needs (head, maxp, cmap, glyf, CFF...).",
)
def del_table(input_path: Path, **options: dict[str, Any]) -> None:
    """
    Delete a table from the font file.

    The tables that a font cannot work without (``head``, ``hhea``, ``maxp``, ``OS/2``, ``name``,
    ``cmap``, ``post``, ``hmtx``, ``glyf``, ``loca``, ``CFF ``, ``CFF2``) are deleted only with
    ``--force``.
    """
    required_tables = {"head", "hhea", "maxp", "OS/2", "name", "cmap", "post", "hmtx"}
    required_tables |= {"glyf", "loca", "CFF ", "CFF2"}
    table_tag = str(options["table_tag"])
    if table_tag in required_tables and not options.get("force"):
        raise click.UsageError(
            f"'{table_tag.strip()}' is a required table: use --force to delete it."
        )

    def task(font: Font, table_tag: str) -> bool:
        if table_tag not in font.ttfont:
            logger.warning(f"Table '{table_tag}' not found in the font.")
            return False
        return font.del_table(table_tag=table_tag)

    runner = TaskRunner(input_path=input_path, task=task, **options)
    runner.run()


for _operation in all_operations("font"):
    cli.add_command(command_from(_operation))
