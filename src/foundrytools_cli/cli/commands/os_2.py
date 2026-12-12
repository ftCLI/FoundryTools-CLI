import click

from foundrytools_cli.cli.utils.operations import command_from
from foundrytools_cli.lib.operations import all_operations

cli = click.Group(help="Utilities for editing the ``OS/2`` table.")

for _operation in all_operations("os2"):
    cli.add_command(command_from(_operation))
