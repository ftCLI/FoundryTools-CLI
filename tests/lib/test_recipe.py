import json
from pathlib import Path

import pytest

from foundrytools_cli.lib import Font
from foundrytools_cli.lib.operations.recipe import Recipe, RecipeError

RECIPE = {
    "version": 1,
    "steps": [
        {"op": "fix.nbsp-missing"},
        {"op": "fix.overlaps-bit", "params": {"mode": "set"}},
        {"op": "fix.italic-angle", "params": {"min_slant": 1}},
    ],
}


def test_from_dict_and_to_dict() -> None:
    recipe = Recipe.from_dict(RECIPE)
    assert [s.operation.id for s in recipe.steps] == [
        "fix.nbsp-missing",
        "fix.overlaps-bit",
        "fix.italic-angle",
    ]
    # Defaults are filled in, and ints become floats where a float is expected.
    assert recipe.steps[2].params == {"min_slant": 1.0, "mode": 1}
    data = recipe.to_dict()
    assert data["steps"][1] == {"op": "fix.overlaps-bit", "params": {"mode": "set"}}
    assert Recipe.from_dict(data) == recipe


@pytest.mark.parametrize(
    ("data", "message"),
    [
        ([], "JSON object"),
        ({"version": 1, "steps": [], "x": 1}, "Unknown key"),
        ({"steps": [{"op": "fix.monospace"}]}, "Unsupported version None"),
        ({"version": 2, "steps": [{"op": "fix.monospace"}]}, "Unsupported version 2"),
        ({"version": 1, "steps": []}, "non-empty list"),
        ({"version": 1, "steps": ["fix.monospace"]}, "Step 1: expected an object"),
        ({"version": 1, "steps": [{"op": "fix.monospace", "when": 1}]}, "Step 1: unknown key"),
        ({"version": 1, "steps": [{"op": "fix.monospace", "params": []}]}, "must be an object"),
        ({"version": 1, "steps": [{"op": "fix.nothing"}]}, "Step 1: Unknown operation"),
        (
            {
                "version": 1,
                "steps": [
                    {"op": "fix.monospace"},
                    {"op": "fix.italic-angle", "params": {"mode": 9}},
                ],
            },
            "Step 2: fix.italic-angle: mode",
        ),
        (
            {"version": 1, "steps": [{"op": "fix.monospace", "params": {"x": 1}}]},
            "unknown parameter",
        ),
    ],
)
def test_invalid_recipes(data: object, message: str) -> None:
    with pytest.raises(RecipeError, match=message):
        Recipe.from_dict(data)


def test_load(tmp_path: Path) -> None:
    file = tmp_path / "recipe.json"
    file.write_text(json.dumps(RECIPE), encoding="utf-8")
    assert len(Recipe.load(file).steps) == 3
    file.write_text("{", encoding="utf-8")
    with pytest.raises(RecipeError, match="not valid JSON"):
        Recipe.load(file)
    with pytest.raises(RecipeError, match="Cannot read"):
        Recipe.load(tmp_path / "missing.json")


def test_run_skips_steps(fonts_dir: Path) -> None:
    recipe = Recipe.from_dict(
        {"version": 1, "steps": [{"op": "fix.overlaps-bit"}, {"op": "fix.nbsp-missing"}]}
    )
    with Font(fonts_dir / "IBMPlexSans-Regular.otf") as font:
        overlaps, nbsp = recipe.run(font)
    assert overlaps.result is None and overlaps.skipped == "TrueType fonts only"
    assert nbsp.result is not None and nbsp.skipped is None
