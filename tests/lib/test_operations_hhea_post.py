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


def _cff_values(font: Font) -> tuple[float, int, int, int]:
    top_dict = font.t_cff_.top_dict
    return (
        top_dict.ItalicAngle,
        top_dict.UnderlinePosition,
        top_dict.UnderlineThickness,
        top_dict.isFixedPitch,
    )


def test_post_set_attrs_updates_the_cff_table(fonts_dir: Path, tmp_path: Path) -> None:
    out = tmp_path / "out.otf"
    with Font(fonts_dir / "SourceSans3-Regular.otf") as font:
        # The fixture follows the rule: the middle of the underline is half its thickness lower.
        assert (font.t_post.underline_position, font.t_post.underline_thickness) == (-50, 50)
        assert _cff_values(font) == (0, -75, 50, 0)
        result = get_operation("post.set-attrs")(
            font, italic_angle=-9.5, underline_position=-120, underline_thickness=60
        )
        assert result.modified
        assert font.t_cff_.is_modified
        assert _cff_values(font) == (-9.5, -150, 60, 0)
        assert "CFF UnderlinePosition" in [m.text for m in result.messages]
        font.save(out)
    with Font(out) as font:
        assert _cff_values(font) == (-9.5, -150, 60, 0)
        # The thickness alone moves the middle of the underline; the flag is 0 or 1.
        get_operation("post.set-attrs")(font, underline_thickness=40, fixed_pitch=True)
        assert font.t_post.underline_position == -120  # noqa: PLR2004
        assert _cff_values(font) == (-9.5, -140, 40, 1)


def test_post_set_attrs_leaves_a_cff_table_that_agrees(fonts_dir: Path) -> None:
    with Font(fonts_dir / "SourceSans3-Regular.otf") as font:
        result = get_operation("post.set-attrs")(font, underline_position=-50, italic_angle=0)
        assert not result.modified
        assert not font.t_cff_.is_modified


def test_post_set_attrs_on_fonts_without_a_cff_table(fonts_dir: Path) -> None:
    for name in ("IBMPlexSans-Regular.ttf", "SourceSans3VF-Upright.otf"):
        with Font(fonts_dir / name) as font:
            result = get_operation("post.set-attrs")(font, underline_thickness=77)
            assert result.modified
            assert font.t_post.underline_thickness == 77  # noqa: PLR2004
