"""The ``hhea`` and ``post`` operations of the catalog."""

import json
from pathlib import Path

import pytest
from click.testing import CliRunner
from fontTools.ttLib import TTFont

from foundrytools_cli.__main__ import cli
from foundrytools_cli.lib import Font
from foundrytools_cli.lib.operations import OperationError, all_operations, get_operation


def test_catalog() -> None:
    assert sorted(op.id for op in all_operations("hhea")) == [
        "hhea.recalc-caret-offset",
        "hhea.set-attrs",
    ]
    assert [op.id for op in all_operations("post")] == ["post.set-attrs"]


@pytest.mark.parametrize("op_id", ["hhea.set-attrs", "post.set-attrs"])
def test_set_attrs_requires_a_value(op_id: str) -> None:
    with pytest.raises(OperationError, match="no attributes provided"):
        get_operation(op_id).bind()


def test_hhea_set_attrs_and_caret_offset(fonts_dir: Path) -> None:
    with Font(fonts_dir / "SourceSans3-It.otf") as font:
        assert get_operation("hhea.set-attrs")(font, ascent=1100, caret_offset=99).modified
        assert font.t_hhea.ascent == 1100
        result = get_operation("hhea.recalc-caret-offset")(font)
        assert font.t_hhea.caret_offset == font.t_hhea.calc_caret_offset()
        assert str(result.messages[0]).startswith("Recalculated caret offset from 99 to ")


def test_post_set_attrs_messages(fonts_dir: Path) -> None:
    with Font(fonts_dir / "IBMPlexSans-Regular.ttf") as font:
        result = get_operation("post.set-attrs")(font, underline_thickness=77, fixed_pitch=True)
        assert result.modified
        assert font.t_post.underline_thickness == 77
        assert font.t_post.fixed_pitch
        assert [m.text for m in result.messages] == ["underline_thickness", "fixed_pitch"]


def test_recipe_with_hhea_and_post_steps(fonts_dir: Path, tmp_path: Path) -> None:
    recipe_file = tmp_path / "recipe.json"
    recipe_file.write_text(
        json.dumps(
            {
                "version": 1,
                "steps": [
                    {"op": "hhea.set-attrs", "params": {"line_gap": 0}},
                    {"op": "post.set-attrs", "params": {"underline_position": -150}},
                ],
            }
        ),
        encoding="utf-8",
    )
    out = tmp_path / "out"
    result = CliRunner().invoke(
        cli, ["run", str(recipe_file), str(fonts_dir / "IBMPlexSans-Regular.ttf"), "-out", str(out)]
    )
    assert result.exit_code == 0, result.output
    with TTFont(out / "IBMPlexSans-Regular.ttf") as font:
        assert font["hhea"].lineGap == 0
        assert font["post"].underlinePosition == -150
