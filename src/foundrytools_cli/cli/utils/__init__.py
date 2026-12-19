import os
from collections.abc import Callable
from pathlib import Path
from textwrap import TextWrapper
from typing import Any

import click


class BaseCommand(click.Command):
    """
    Base command for all commands in the CLI.
    """

    def __init__(self, *args, dry_run: bool = True, **kwargs) -> None:  # type: ignore[no-untyped-def]
        """
        :param dry_run: Add the ``--dry-run`` option. Pass ``False`` for the commands where it is
            not offered: the converters, and the ``ttf`` and ``otf`` commands, which run external
            tools.
        """
        shared_options = [
            click.Argument(
                ["input_path"],
                type=click.Path(exists=True, resolve_path=True, path_type=Path),
            ),
            click.Option(
                ["-r", "--recursive"],
                is_flag=True,
                default=False,
                help="""
                Recursively find font files both in input directory and its subdirectories.

                Only applicable if ``INPUT_PATH`` is a directory.
                """,
            ),
            click.Option(
                ["-out", "--output-dir"],
                type=click.Path(path_type=Path, file_okay=False, writable=True),
                callback=output_dir_callback,
                help="""
                The directory where output files are to be saved.

                If not specified, files will be saved to the same folder.

                If the output directory doesn't exist, it will be created, as well as any missing
                parent directories.
                """,
            ),
            click.Option(
                ["-ow/-no-ow", "--overwrite/--no-overwrite"],
                is_flag=True,
                default=True,
                show_default=True,
                help="""
                Overwrite existing files on save. With ``-no-ow``, an existing file is
                kept and the new one gets a number suffix (``#1``, ``#2``, etc.).
                """,
            ),
            click.Option(
                ["-rbb/-no-rbb", "--recalc-bboxes/--no-recalc-bboxes"],
                is_flag=True,
                default=True,
                show_default=True,
                help="""
                Recalculate the bounding boxes on save: the ``glyf``, ``CFF `` and
                ``head`` bounding boxes and the ``hhea``/``vhea`` min/max values. With ``-no-rbb``
                they are kept as they are.
                """,
            ),
            click.Option(
                ["-rtb", "--reorder-tables"],
                is_flag=True,
                default=False,
                help="""
                Reorder the font's tables on save.

                When this option is active, tables are sorted by tag on save (recommended by the
                OpenType specification).
                """,
            ),
            click.Option(
                ["-rts", "--recalc-timestamp"],
                is_flag=True,
                default=False,
                help="""
                Set the ``modified`` timestamp in the ``head`` table on save.

                By default, the original ``modified`` timestamp is kept.
                """,
            ),
        ]
        if dry_run:
            shared_options.append(
                click.Option(
                    ["--dry-run"],
                    is_flag=True,
                    default=False,
                    help="Run the command and log the changes, without saving the fonts.",
                )
            )
        kwargs.setdefault("params", []).extend(shared_options)
        kwargs.setdefault("no_args_is_help", True)
        kwargs.setdefault("context_settings", {"help_option_names": ["-h", "--help"]})
        super().__init__(*args, **kwargs)

    def invoke(self, ctx: click.Context) -> Any:
        """Create the output directory, except in a dry run, then run the command."""
        output_dir = ctx.params.get("output_dir")
        if output_dir is not None and not ctx.params.get("dry_run"):
            try:
                output_dir.mkdir(parents=True, exist_ok=True)
            except OSError as e:
                raise click.BadParameter(
                    f"Could not create output directory: {e}", ctx=ctx, param_hint="'-out'"
                ) from e
        return super().invoke(ctx)


def make_options(options: list[Callable]) -> Callable:
    """
    Add options to a click command.

    :param options: A list of click options
    :type options: list[Callable]
    :return: A decorator that adds the options to a click command
    :rtype: Callable
    """

    def _add_options(func: Callable) -> Callable:
        for option in reversed(options):
            func = option(func)
        return func

    return _add_options


def choice_to_int_callback(
    ctx: click.Context, _: click.Parameter, value: str | tuple[str, ...]
) -> int | tuple[int, ...] | None:
    """
    Callback for click options that accept a choice. Converts the choice to an integer or a tuple
    of integers.

    If the value is None or the click context is resilient, returns None. If the parameter is
    multiple, converts a click choice tuple of strings to a tuple of integers. Otherwise, converts
    a click choice string to an integer.

    :param ctx: click Context
    :type ctx: click.Context
    :param _: click Parameter
    :type _: click.Parameter
    :param value: The value to convert
    :type value: Union[str, tuple[str, ...]]
    :return: The converted value
    :rtype: int | tuple[int, ...] | None
    """

    # we do not check if the values can be converted to integers here because the click.Choice
    # should be correctly built.

    def _to_int(val: str) -> int:
        return int(val)

    if not value or ctx.resilient_parsing:
        return None
    if isinstance(value, tuple):
        return tuple(_to_int(v) for v in value)
    return _to_int(value)


def tuple_to_set_callback(
    ctx: click.Context, _: click.Parameter, value: tuple[Any, ...]
) -> set[Any]:
    """
    Callback for click options that accept a tuple. Converts the tuple to a set.

    If the value is None or the click context is resilient, returns None. Otherwise, converts the
    tuple to a set.

    :param ctx: click Context
    :type ctx: click.Context
    :param _: click Parameter
    :type _: click.Parameter
    :param value: The value to convert
    :type value: tuple[Any, ...]
    :return: The converted value
    :rtype: set[Any]
    """

    if not value or ctx.resilient_parsing:
        return set()
    return set(value)


def tag_callback(ctx: click.Context, _: click.Parameter, value: str | None) -> str | None:
    """
    Callback for options that take an OpenType tag (table or feature tag). Checks that the tag has 1
    to 4 printable ASCII characters and pads it with spaces to 4 characters (``CFF`` becomes
    ``CFF ``).

    :raises click.BadParameter: If the tag is not valid.
    """
    if value is None or ctx.resilient_parsing:
        return value
    if not 1 <= len(value) <= 4 or not all(0x20 <= ord(c) <= 0x7E for c in value):
        raise click.BadParameter(f"'{value}': a tag has 1 to 4 printable ASCII characters.")
    return value.ljust(4)


def vendor_id_callback(ctx: click.Context, _: click.Parameter, value: str | None) -> str | None:
    """
    Callback for the ``--vendor-id`` option: the vendor ID has 1 to 4 printable ASCII characters.

    :raises click.BadParameter: If the vendor ID is not valid.
    """
    if value is None or ctx.resilient_parsing:
        return value
    if not 1 <= len(value) <= 4 or not all(0x20 <= ord(c) <= 0x7E for c in value):
        raise click.BadParameter(f"'{value}': a vendor ID has 1 to 4 printable ASCII characters.")
    return value


def postscript_name_callback(
    ctx: click.Context, _: click.Parameter, value: str | None
) -> str | None:
    """
    Callback for options that take a PostScript name: at most 63 printable ASCII characters, no
    spaces and none of ``[](){}<>/%``.

    :raises click.BadParameter: If the name is not valid.
    """
    if value is None or ctx.resilient_parsing:
        return value
    from foundrytools_cli.lib.utils.ps_names import postscript_name_error

    error = postscript_name_error(value)
    if error:
        raise click.BadParameter(error)
    return value


def cff_string_callback(ctx: click.Context, _: click.Parameter, value: str | None) -> str | None:
    """
    Callback for options that take a name of the ``CFF`` table: printable ASCII, not empty.

    :raises click.BadParameter: If the string is not valid.
    """
    if value is None or ctx.resilient_parsing:
        return value
    from foundrytools_cli.lib.utils.ps_names import cff_string_error

    error = cff_string_error(value)
    if error:
        raise click.BadParameter(error)
    return value


def output_dir_callback(ctx: click.Context, _: click.Parameter, value: Path | None) -> Path | None:
    """
    Callback for the ``--output-dir`` option: an existing directory must be writable.

    The directory is created by :meth:`BaseCommand.invoke`, and not in a dry run, so that a dry
    run leaves nothing behind.

    :raises click.BadParameter: If the directory exists and is not writable.
    """
    if not value or ctx.resilient_parsing:
        return None
    if value.exists() and not os.access(value, os.W_OK):
        raise click.BadParameter(f"Output directory is not writable: {value}")
    return value


def ensure_at_least_one_param(ctx: click.Context) -> None:
    """
    Checks if any attributes are provided to set, except for the ignored ones.

    If no attributes are provided, raises a click.UsageError exception.

    :param ctx: click Context
    :type ctx: click.Context
    :raises click.UsageError: If no attributes are provided to set
    """
    ignored = [
        "dry_run",
        "input_path",
        "output_dir",
        "recursive",
        "recalc_timestamp",
        "reorder_tables",
        "recalc_bboxes",
        "overwrite",
    ]

    if all(value is None for key, value in ctx.params.items() if key not in ignored):
        raise click.UsageError("No attributes provided to set.")


def wrap_string(
    string: str, width: int, initial_indent: int, indent: int, max_lines: int | None = None
) -> str:
    """
    Wraps a string to a specified width.
    """
    wrapped_string = TextWrapper(
        width=width,
        initial_indent=" " * initial_indent,
        subsequent_indent=" " * indent,
        max_lines=max_lines,
        break_on_hyphens=False,
        break_long_words=True,
    ).fill(string)
    return wrapped_string
