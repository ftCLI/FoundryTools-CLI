from collections.abc import Callable
from pathlib import Path
from typing import Any

import click

from foundrytools_cli.cli.utils import (
    BaseCommand,
    cff_string_callback,
    ensure_at_least_one_param,
    make_options,
    postscript_name_callback,
)
from foundrytools_cli.cli.utils.postscript import warn_postscript_name_mismatch
from foundrytools_cli.cli.utils.task_runner import TaskRunner
from foundrytools_cli.lib import Font
from foundrytools_cli.lib.constants import MAX_UNIQUE_ID, TOP_DICT_NAMES

#: The values ``del-names`` deletes besides the names that ``set-names`` sets.
_DELETE_ONLY = {
    "base-font-name": "BaseFontName",
    "postscript": "PostScript",
    "unique-id": "UniqueID",
    "xuid": "XUID",
}

_SET_HELP = {
    "version": "Sets the ``cff.topDictIndex[0].version`` value. In a CID-keyed font a number "
    "is written to ``CIDFontVersion``, where those fonts keep their version.",
}


def _top_dict_names_flags() -> Callable:
    flags = [
        click.option(
            f"--{option_param}",
            var_name,
            is_flag=True,
            default=None,
            help=f"Deletes the ``{var_name}`` value",
        )
        for option_param, var_name in sorted((TOP_DICT_NAMES | _DELETE_ONLY).items())
    ]

    return make_options(flags)


def _top_dict_names_options() -> Callable:
    options = [
        click.option(
            f"--{option_param}",
            var_name,
            type=str,
            callback=cff_string_callback,
            help=_SET_HELP.get(var_name, f"Sets the ``cff.topDictIndex[0].{var_name}`` value"),
        )
        for option_param, var_name in sorted(TOP_DICT_NAMES.items())
    ]

    return make_options(options)


cli = click.Group("cff", help="Utilities for editing the ``CFF`` table.")


@cli.command("set-names", cls=BaseCommand)
@click.option(
    "--font-name",
    "fontNames",
    type=str,
    callback=postscript_name_callback,
    help="Sets the ``cff.fontNames`` value (the PostScript name). In a CID-keyed font, the "
    "names of the Font DICTs that begin with the old name follow it.",
)
@_top_dict_names_options()
@click.option(
    "--unique-id",
    "UniqueID",
    type=click.IntRange(0, MAX_UNIQUE_ID),
    help="Sets the ``cff.topDictIndex[0].UniqueID`` value. Fonts no longer need one: "
    "``del-names --unique-id`` removes it.",
)
def set_names(input_path: Path, **options: dict[str, Any]) -> None:
    """
    Sets the ``cff.fontNames[0]`` and/or ``topDictIndex[0]`` values.
    """
    ensure_at_least_one_param(click.get_current_context())

    def task(font: Font, **kwargs: str | int | None) -> bool:
        modified = font.t_cff_.set_names(**kwargs)
        if modified:
            warn_postscript_name_mismatch(font)
        return modified

    runner = TaskRunner(input_path=input_path, task=task, **options)
    runner.filter.filter_out_tt = True
    # Variable PostScript fonts have a CFF2 table, which has no names.
    runner.filter.filter_out_variable = True
    runner.run()


@cli.command("del-names", cls=BaseCommand)
@_top_dict_names_flags()
def del_names(input_path: Path, **options: dict[str, Any]) -> None:
    """
    Deletes values from ``topDictIndex[0]``: the names, and the values fonts no longer need
    (``UniqueID``, ``XUID``, ``PostScript``, ``BaseFontName``).
    """
    ensure_at_least_one_param(click.get_current_context())

    def task(font: Font, **kwargs: bool | None) -> bool:
        return font.t_cff_.del_names(**kwargs)

    runner = TaskRunner(input_path=input_path, task=task, **options)
    runner.filter.filter_out_tt = True
    # Variable PostScript fonts have a CFF2 table, which has no names.
    runner.filter.filter_out_variable = True
    runner.run()


@cli.command("find-replace", cls=BaseCommand)
@click.option(
    "-os",
    "--old-string",
    required=True,
    help="The string to be replaced in the CFF TopDictIndex[0] fields.",
)
@click.option(
    "-ns",
    "--new-string",
    required=True,
    help="The string to replace the old string with in the CFF TopDictIndex[0] fields.",
)
def find_replace(input_path: Path, **options: dict[str, Any]) -> None:
    """
    Finds and replaces a string in the ``CFF`` table. It performs the replacement in
    ``cff.fontNames[0]`` and in the following ``topDictIndex[0]`` fields:

    \b
    * version
    * FullName
    * FamilyName
    * Weight
    * Copyright
    * Notice

    The values that don't contain the old string are left as they are. A font is left untouched,
    with an error, when the replacement would leave a name empty or not ASCII, or a font name
    that is not a valid PostScript name. In a CID-keyed font, the names of the Font DICTs that
    begin with the old font name follow it.
    """

    def task(font: Font, old_string: str, new_string: str) -> bool:
        modified = font.t_cff_.find_replace(old_string, new_string)
        if modified:
            warn_postscript_name_mismatch(font)
        return modified

    runner = TaskRunner(input_path=input_path, task=task, **options)
    runner.filter.filter_out_tt = True
    # Variable PostScript fonts have a CFF2 table, which has no names.
    runner.filter.filter_out_variable = True
    runner.run()
