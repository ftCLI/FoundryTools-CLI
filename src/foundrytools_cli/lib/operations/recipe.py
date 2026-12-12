"""
Recipes: several operations of the catalog run in sequence on each font, which is opened and saved
once.

A recipe is a JSON file::

    {
        "version": 1,
        "steps": [
            {"op": "fix.empty-notdef"},
            {"op": "fix.overlaps-bit", "params": {"mode": "set"}},
        ],
    }

.. warning::

    Recipes are experimental, like the catalog: the format may change in any release.
"""

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from foundrytools_cli.lib.core.font import Font
from foundrytools_cli.lib.operations import (
    Operation,
    OperationError,
    OperationResult,
    get_operation,
)

__all__ = ["RECIPE_FORMAT_VERSION", "Recipe", "RecipeError", "Step", "StepResult"]

RECIPE_FORMAT_VERSION = 1


class RecipeError(Exception):
    """Raised when a recipe cannot be read or is not valid."""


@dataclass(frozen=True)
class Step:
    """An operation of a recipe, with its parameters (defaults included)."""

    operation: Operation
    params: dict[str, Any] = field(default_factory=dict)


@dataclass
class StepResult:
    """
    What a step did to a font: ``result`` is None when the step was skipped, and ``skipped`` says
    why.
    """

    step: Step
    result: OperationResult | None = None
    skipped: str | None = None


@dataclass(frozen=True)
class Recipe:
    """A sequence of operations."""

    steps: tuple[Step, ...]

    @classmethod
    def from_dict(cls, data: Any) -> "Recipe":
        """
        Build a recipe from its JSON object, checking the operations and their parameters.

        :raises RecipeError: If the recipe is not valid.
        """
        if not isinstance(data, dict):
            raise RecipeError("A recipe is a JSON object")
        unknown = set(data) - {"version", "steps"}
        if unknown:
            raise RecipeError(f"Unknown key(s): {', '.join(sorted(unknown))}")
        version = data.get("version")
        if version != RECIPE_FORMAT_VERSION:
            raise RecipeError(f"Unsupported version {version!r} (expected {RECIPE_FORMAT_VERSION})")
        raw_steps = data.get("steps")
        if not isinstance(raw_steps, list) or not raw_steps:
            raise RecipeError("'steps' must be a non-empty list")
        return cls(tuple(_step(i, raw) for i, raw in enumerate(raw_steps, start=1)))

    @classmethod
    def load(cls, file: Path) -> "Recipe":
        """
        Read a recipe file.

        :raises RecipeError: If the file cannot be read or is not valid.
        """
        try:
            data = json.loads(Path(file).read_text(encoding="utf-8"))
        except OSError as e:
            raise RecipeError(f"Cannot read {file}: {e}") from e
        except ValueError as e:
            raise RecipeError(f"{file} is not valid JSON: {e}") from e
        return cls.from_dict(data)

    def to_dict(self) -> dict[str, Any]:
        """The JSON object of the recipe, with every parameter."""
        return {
            "version": RECIPE_FORMAT_VERSION,
            "steps": [
                {"op": s.operation.id, "params": {k: _json_value(v) for k, v in s.params.items()}}
                for s in self.steps
            ],
        }

    def run(self, font: Font) -> list[StepResult]:
        """
        Run the steps on a font, skipping those that do not apply to it. An exception raised by a
        step stops the recipe.
        """
        results = []
        for step in self.steps:
            reason = step.operation.not_applicable_reason(font)
            if reason is not None:
                results.append(StepResult(step, skipped=reason))
                continue
            results.append(StepResult(step, result=step.operation.run(font, **step.params)))
        return results


def _json_value(value: Any) -> Any:
    """A parameter value as JSON: a path as a string, a tuple as a list."""
    if isinstance(value, Path):
        return str(value)
    if isinstance(value, tuple):
        return [_json_value(item) for item in value]
    return value


def _step(number: int, raw: Any) -> Step:
    if not isinstance(raw, dict) or not isinstance(raw.get("op"), str):
        raise RecipeError(f"Step {number}: expected an object with an 'op' string")
    unknown = set(raw) - {"op", "params"}
    if unknown:
        raise RecipeError(f"Step {number}: unknown key(s) {', '.join(sorted(unknown))}")
    params = raw.get("params", {})
    if not isinstance(params, dict):
        raise RecipeError(f"Step {number}: 'params' must be an object")
    try:
        operation = get_operation(raw["op"])
        return Step(operation, operation.bind(**params))
    except OperationError as e:
        raise RecipeError(f"Step {number}: {e}") from e
