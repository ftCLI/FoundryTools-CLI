import click

from foundrytools_cli.cli.utils.operations import command_from
from foundrytools_cli.lib.operations import all_operations

cli = click.Group(help="Utilities for editing OpenType-TT fonts.")

# The ttf commands run external tools: no --dry-run.
for _operation in all_operations("ttf"):
    cli.add_command(command_from(_operation, dry_run=False))
