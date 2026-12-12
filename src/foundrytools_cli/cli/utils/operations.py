"""Build ``ftcli`` commands from the operations catalog (:mod:`foundrytools_cli.lib.operations`)."""

import inspect
from pathlib import Path
from typing import Any

import click

from foundrytools_cli.cli.utils import BaseCommand
from foundrytools_cli.cli.utils.logger import logger
from foundrytools_cli.cli.utils.task_runner import TaskRunner
from foundrytools_cli.lib import Font
from foundrytools_cli.lib.operations import Operation, OperationError, OperationResult, Param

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


def option_from(param: Param) -> click.Option:
    """The command line option of a parameter."""
    kwargs: dict[str, Any] = {
        "default": param.default,
        "required": param.required,
        "help": param.help,
        "show_default": param.show_default and param.default is not None,
    }
    if param.type is bool:
        kwargs["is_flag"] = True
        kwargs["default"] = bool(param.default)
    elif param.choices is not None:
        kwargs["type"] = click.Choice(list(param.choices))
    elif param.type is int and (param.min is not None or param.max is not None):
        kwargs["type"] = click.IntRange(
            None if param.min is None else int(param.min),
            None if param.max is None else int(param.max),
        )
    elif param.type is float and (param.min is not None or param.max is not None):
        kwargs["type"] = click.FloatRange(param.min, param.max)
    else:
        kwargs["type"] = param.type
    return click.Option([*param.cli_flags, param.name], **kwargs)


def command_from(operation: Operation) -> click.Command:
    """
    An ``ftcli`` command that runs an operation on the fonts of ``INPUT_PATH``, with an option for
    each parameter and the options shared by every command.
    """

    def callback(input_path: Path, **options: Any) -> None:
        values = {param.name: options.pop(param.name) for param in operation.params}
        try:
            params = operation.bind(**values)
        except OperationError as e:
            raise click.UsageError(str(e)) from e

        def task(font: Font) -> bool:
            result = operation.run(font, **params)
            log_result(result)
            return result.modified

        runner = TaskRunner(input_path=input_path, task=task, **options)
        runner.filter = operation.finder_filter()
        runner.run()

    return BaseCommand(
        name=operation.name,
        callback=callback,
        params=[option_from(param) for param in operation.params],
        help=help_text(operation.description),
    )
