"""The ``os2`` operations of the catalog, and the catalog features they use."""

import json
from pathlib import Path

import pytest
from click.testing import CliRunner
from fontTools.ttLib import TTFont

from foundrytools_cli.__main__ import cli
from foundrytools_cli.lib import Font
from foundrytools_cli.lib.operations import OperationError, Param, all_operations, get_operation
from foundrytools_cli.lib.operations.recipe import Recipe

OS2_IDS = [
    "os2.fsselection",
    "os2.fstype",
    "os2.panose",
    "os2.recalc-avg-width",
    "os2.recalc-cap-height",
    "os2.recalc-codepage-ranges",
    "os2.recalc-max-context",
    "os2.recalc-unicode-ranges",
    "os2.recalc-x-height",
    "os2.set-attrs",
    "os2.upgrade",
]


def test_os2_catalog() -> None:
    assert [op.id for op in all_operations("os2")] == OS2_IDS


def test_param_int_choices_and_validate() -> None:
    level = Param("level", int, choices=(0, 2, 4, 8))
    assert level.check(4) == 4
    with pytest.raises(OperationError, match="3 is not one of 0, 2, 4, 8"):
        level.check(3)
    vendor = get_operation("os2.set-attrs").params[2]
    assert vendor.name == "vendor_id"
    assert vendor.check("ABCD") == "ABCD"
    with pytest.raises(OperationError, match="1 to 4 printable ASCII"):
        vendor.check("TOOLONG")


def test_requires_any() -> None:
    set_attrs = get_operation("os2.set-attrs")
    with pytest.raises(OperationError, match="no attributes provided"):
        set_attrs.bind()
    assert set_attrs.bind(weight_class=700)["weight_class"] == 700


def test_tristate_flags(fonts_dir: Path) -> None:
    fs_selection = get_operation("os2.fsselection")
    with Font(fonts_dir / "IBMPlexSans-Regular.ttf") as font:
        result = fs_selection(font, italic=True, use_typo_metrics=False)
        assert result.modified
        assert font.flags.is_italic
        assert not font.t_os_2.fs_selection.use_typo_metrics
        assert font.t_os_2.fs_selection.underscore is False  # left as it was


def test_underscore_and_outline_set_mac_style_too(fonts_dir: Path) -> None:
    fs_selection = get_operation("os2.fsselection")
    with Font(fonts_dir / "IBMPlexSans-Regular.ttf") as font:
        mac_style = font.t_head.mac_style
        assert fs_selection(font, underscore=True, outline=True).modified
        assert font.t_os_2.fs_selection.underscore and font.t_os_2.fs_selection.outlined
        assert mac_style.underline and mac_style.outline
        assert font.ttfont["head"].macStyle == 0b1100
        fs_selection(font, underscore=False)
        assert not mac_style.underline and mac_style.outline
        # Negative and strikeout have no counterpart in macStyle.
        fs_selection(font, negative=True, strikeout=True, outline=False)
        assert font.ttfont["head"].macStyle == 0


def test_heights_and_messages(fonts_dir: Path) -> None:
    with Font(fonts_dir / "IBMPlexSans-Regular.ttf") as font:
        result = get_operation("os2.recalc-x-height")(font, glyph_name="H")
        assert result.modified
        assert str(result.messages[0]).startswith("x_height: ")
        assert font.t_os_2.x_height == font.t_os_2.cap_height
        missing = get_operation("os2.recalc-cap-height")(font, glyph_name="nope")
        assert missing.failed and not missing.modified


def test_upgrade_needs_target_version(fonts_dir: Path) -> None:
    result = CliRunner().invoke(cli, ["os2", "upgrade", str(fonts_dir / "TestVF.ttf")])
    assert result.exit_code == 2
    assert "Missing option '-t' / '--target-version'" in result.output


def test_recipe_with_os2_steps(fonts_dir: Path, tmp_path: Path) -> None:
    recipe_file = tmp_path / "recipe.json"
    recipe_file.write_text(
        json.dumps(
            {
                "version": 1,
                "steps": [
                    {"op": "os2.set-attrs", "params": {"vendor_id": "TEST", "weight_class": 500}},
                    {"op": "os2.fstype", "params": {"embed_level": 0}},
                    {"op": "os2.recalc-avg-width"},
                ],
            }
        ),
        encoding="utf-8",
    )
    recipe = Recipe.load(recipe_file)
    out = tmp_path / "out"
    result = CliRunner().invoke(
        cli, ["run", str(recipe_file), str(fonts_dir / "IBMPlexSans-Regular.ttf"), "-out", str(out)]
    )
    assert result.exit_code == 0, result.output
    assert len(recipe.steps) == 3
    with TTFont(out / "IBMPlexSans-Regular.ttf") as font:
        assert font["OS/2"].achVendID == "TEST"
        assert font["OS/2"].usWeightClass == 500
        assert font["OS/2"].fsType == 0
