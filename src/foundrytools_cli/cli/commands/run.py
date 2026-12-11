"""``ftcli run``: run a recipe of operations on fonts."""

import inspect
from pathlib import Path
from typing import Any

import click

from foundrytools_cli.cli.utils import BaseCommand
from foundrytools_cli.cli.utils.logger import logger
from foundrytools_cli.cli.utils.operations import log_result
from foundrytools_cli.cli.utils.task_runner import TaskRunner
from foundrytools_cli.lib import Font
from foundrytools_cli.lib.operations import all_operations
from foundrytools_cli.lib.operations.recipe import Recipe, RecipeError


def _load_recipe(ctx: click.Context, _: click.Parameter, value: Path | None) -> Recipe | None:
    if value is None or ctx.resilient_parsing:
        return None
    try:
        return Recipe.load(value)
    except RecipeError as e:
        raise click.BadParameter(str(e)) from e


def _help() -> str:
    operations = "\n".join(f"    {op.id}" for op in all_operations())
    return f"""
    Run the operations of a recipe on each font: the font is opened once, the operations run in
    order and the font is saved once, if an operation changed it. Operations that do not apply to
    a font (for example TrueType-only operations on a CFF font) are skipped.

    Experimental: the recipe format may change in any release.

    ``RECIPE`` is a JSON file. Each step names an operation and, optionally, its parameters, with
    the names of the command line options (``min_slant`` for ``--min-slant``)::

    \b
        {{
            "version": 1,
            "steps": [
                {{"op": "fix.empty-notdef"}},
                {{"op": "fix.italic-angle", "params": {{"mode": 3, "min_slant": 1.5}}}}
            ]
        }}

    Available operations (the options of the command of the same name are their parameters):

    \b
{operations}
    """


def _run(input_path: Path, recipe: Recipe, **options: Any) -> None:
    total = len(recipe.steps)

    def task(font: Font) -> bool:
        modified = False
        for number, step_result in enumerate(recipe.run(font), start=1):
            prefix = f"[{number}/{total}] {step_result.step.operation.id}"
            if step_result.result is None:
                logger.skip(f"{prefix}: {step_result.skipped}")  # type: ignore[attr-defined]
                continue
            logger.info(prefix)
            log_result(step_result.result)
            modified = modified or step_result.result.modified
        return modified

    runner = TaskRunner(input_path=input_path, task=task, **options)
    runner.run()


cli = BaseCommand(
    name="run",
    callback=_run,
    params=[
        click.Argument(
            ["recipe"],
            type=click.Path(exists=True, dir_okay=False, path_type=Path),
            callback=_load_recipe,
        )
    ],
    help=inspect.cleandoc(_help()),
)
