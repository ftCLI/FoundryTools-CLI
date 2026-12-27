"""Build ``ftcli`` commands from the operations catalog (:mod:`foundrytools_cli.lib.operations`)."""

import inspect
from pathlib import Path
from typing import Any

import click

from foundrytools_cli.cli.utils import BaseCommand
from foundrytools_cli.cli.utils.logger import logger
from foundrytools_cli.cli.utils.task_runner import TaskRunner
from foundrytools_cli.lib import Font
from foundrytools_cli.lib.operations import (
    Operation,
    OperationError,
    OperationResult,
    Param,
    is_given,
)

_BULLETS = ("* ", "- ")


def help_text(description: str) -> str:
    """
    Prepare a description for the help of a Click command.

    Click rewraps each paragraph, keeping the indentation of continuation lines inside the text,
    and runs the items of a bulleted list together. Here continuation lines lose their indentation
    and each bullet becomes its own paragraph, which Click then wraps. Paragraphs that start with
    ``\\b`` (not rewrapped by Click) are kept as they are.
    """
    out: list[str] = []
    for paragraph in inspect.cleandoc(description).split("\n\n"):
        lines = paragraph.splitlines()
        if not lines or lines[0].strip() == "\b":
            out.append(paragraph)
            continue
        items: list[list[str]] = []
        for line in lines:
            stripped = line.strip()
            if not items or stripped.startswith(_BULLETS):
                items.append([stripped])
            else:
                items[-1].append(stripped)
        out.extend(" ".join(item) for item in items)
    return "\n\n".join(out)


def log_result(result: OperationResult) -> None:
    """Log the messages of an operation, with the items and the values highlighted."""
    for message in result.messages:
        log = logger.opt(colors=True)
        if message.old is not None and message.new is None:
            log.log(message.level.value, "{}: {} -> <green>OK</>", message.text, message.old)
        elif message.old is not None:
            log.log(
                message.level.value,
                "{}: <red>{}</> -> <green>{}</>",
                message.text,
                message.old,
                message.new,
            )
        elif message.items:
            # The texts are passed as arguments, so that "<" in them is not read as a color tag.
            log.log(message.level.value, "{}: <lc>{}</lc>", message.text, ", ".join(message.items))
        else:
            logger.log(message.level.value, message.text)


def _click_type(param: Param) -> Any:
    """The Click type of a parameter that is not a flag and has no choices."""
    if param.type is Path:
        return click.Path(exists=True, dir_okay=False, path_type=Path)
    if param.type is int and (param.min is not None or param.max is not None):
        return click.IntRange(
            None if param.min is None else int(param.min),
            None if param.max is None else int(param.max),
        )
    if param.type is float and (param.min is not None or param.max is not None):
        return click.FloatRange(param.min, param.max)
    return param.type


def option_from(param: Param) -> click.Option:
    """The command line option of a parameter."""
    kwargs: dict[str, Any] = {
        "required": param.required,
        "multiple": param.multiple,
        "help": param.help,
        "show_default": param.show_default and param.default is not None,
    }
    if param.default is not None:
        # An explicit None would count as a default: a required option would never be missing.
        kwargs["default"] = param.default
    if param.validate is not None:
        validate = param.validate

        def callback(_ctx: click.Context, _param: click.Parameter, value: Any) -> Any:
            values = value if param.multiple else () if value is None else (value,)
            reason = next((r for r in map(validate, values) if r is not None), None)
            if reason is not None:
                raise click.BadParameter(reason)
            return value

        kwargs["callback"] = callback
    if param.type is bool:
        kwargs["is_flag"] = True
        # None: the option is not given (--flag/--no-flag spellings set True or False).
        kwargs["default"] = None if param.default is None else bool(param.default)
    elif param.choices is not None:
        kwargs["type"] = click.Choice([str(choice) for choice in param.choices])
        if param.type is not str:
            kwargs["callback"] = lambda _ctx, _param, value: (
                None
                if value is None
                else tuple(map(param.type, value))
                if param.multiple
                else param.type(value)
            )
    else:
        kwargs["type"] = _click_type(param)
    return click.Option([*param.cli_flags, param.name], **kwargs)


def command_from(operation: Operation, dry_run: bool = True) -> click.Command:
    """
    An ``ftcli`` command that runs an operation on the fonts of ``INPUT_PATH``, with an option for
    each parameter and the options shared by every command.

    :param dry_run: Add the ``--dry-run`` option (see :class:`BaseCommand`).
    """

    def callback(input_path: Path, **options: Any) -> None:
        values = {param.name: options.pop(param.name) for param in operation.params}
        if operation.requires_any and not any(map(is_given, values.values())):
            raise click.UsageError(operation.requires_any_message)
        try:
            params = operation.bind(**values)
        except OperationError as e:
            raise click.UsageError(str(e)) from e

        def task(font: Font) -> bool:
            result = operation.run(font, **params)
            log_result(result)
            return result.modified

        def on_filtered(font: Font) -> None:
            # Only the reasons worth knowing: a TrueType font in an ``otf`` command is no news.
            reason = operation.not_applicable_reason(font)
            if reason and reason == operation.static_only_reason:
                logger.warning(f"Skipped {font.file}: {reason}")

        runner = TaskRunner(input_path=input_path, task=task, **options)
        runner.filter = operation.finder_filter()
        runner.on_filtered = on_filtered
        runner.run()

    return BaseCommand(
        dry_run=dry_run,
        name=operation.name,
        callback=callback,
        params=[option_from(param) for param in operation.params],
        help=help_text(operation.description),
    )
