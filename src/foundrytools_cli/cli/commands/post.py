import click

from foundrytools_cli.cli.utils.operations import command_from
from foundrytools_cli.lib.operations import all_operations

cli = click.Group(help="Utilities for editing the ``post`` table.")

for _operation in all_operations("post"):
    cli.add_command(command_from(_operation))
