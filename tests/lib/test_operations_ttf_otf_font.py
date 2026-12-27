"""The ``ttf``, ``otf`` and ``font`` operations of the catalog, and the features they use."""

import json
import shutil
from pathlib import Path

import pytest
from click.testing import CliRunner
from fontTools.ttLib import TTFont

from foundrytools_cli.__main__ import cli
from foundrytools_cli.lib import Font
from foundrytools_cli.lib.app.ttf_autohint import TTFAutohintError
from foundrytools_cli.lib.operations import (
    Level,
    OperationError,
    Param,
    all_operations,
    get_operation,
)
from foundrytools_cli.lib.operations.recipe import Recipe


def test_catalog() -> None:
    assert sorted(op.id for op in all_operations("ttf")) == [
        "ttf.autohint",
        "ttf.decompose",
        "ttf.dehint",
        "ttf.scale-upm",
    ]
    assert sorted(op.id for op in all_operations("otf")) == [
        "otf.autohint",
        "otf.check-outlines",
        "otf.dehint",
        "otf.desubr",
        "otf.fix-hintmasks",
        "otf.round-coordinates",
        "otf.subr",
    ]
    assert sorted(op.id for op in all_operations("font")) == [
        "font.add-extremes",
        "font.correct-contours",
        "font.rebuild",
        "font.remove-glyphs",
        "font.rename-glyph",
        "font.rename-glyphs",
        "font.set-production-names",
        "font.simplify-contours",
        "font.sort-glyphs",
    ]
    assert sorted(op.id for op in all_operations("cmap")) == ["cmap.drop-mac", "cmap.rebuild"]


def test_ttf_and_otf_commands_have_no_dry_run() -> None:
    for group in ("ttf", "otf"):
        for name in ("autohint", "dehint"):
            result = CliRunner().invoke(cli, [group, name, "--help"])
            assert "--dry-run" not in result.output
    result = CliRunner().invoke(cli, ["otf", "recalc-zones", "--help"])
    assert "--dry-run" in result.output


def test_path_param(fonts_dir: Path, tmp_path: Path) -> None:
    source = Param("source", Path, required=True)
    font_file = fonts_dir / "TestVF.ttf"
    assert source.check(str(font_file)) == font_file
    with pytest.raises(OperationError, match="does not exist"):
        source.check(str(tmp_path / "missing.ttf"))
    rename = get_operation("font.rename-glyphs")
    not_a_font = tmp_path / "notes.txt"
    not_a_font.write_text("hello", encoding="utf-8")
    with pytest.raises(OperationError, match="cannot read"):
        rename.bind(source_file=str(not_a_font))


def test_remove_glyphs_requires_a_selection(fonts_dir: Path) -> None:
    with pytest.raises(OperationError, match="you must provide at least one glyph name"):
        get_operation("font.remove-glyphs").bind(glyph_names=[])
    result = CliRunner().invoke(cli, ["font", "remove-glyphs", str(fonts_dir / "TestVF.ttf")])
    assert result.exit_code == 2
    assert "You must provide at least one glyph name, pattern or ID to remove" in result.output


def test_remove_and_rename_glyphs(fonts_dir: Path) -> None:
    with Font(fonts_dir / "IBMPlexSans-Regular.ttf") as font:
        result = get_operation("font.remove-glyphs")(font, glyph_names=["nope"], glyph_ids=[99999])
        assert not result.modified
        assert [m.text for m in result.messages] == [
            "Glyphs not found in the font",
            "Glyph IDs out of range",
        ]
        renamed = get_operation("font.rename-glyph")(font, old_name="A", new_name="Aaa")
        assert renamed.modified
        assert "Aaa" in font.ttfont.getGlyphOrder()
        clash = get_operation("font.rename-glyph")(font, old_name="Aaa", new_name="B")
        assert clash.failed


def test_scale_upm_and_decompose(fonts_dir: Path) -> None:
    with Font(fonts_dir / "IBMPlexSans-Regular.ttf") as font:
        same = get_operation("ttf.scale-upm")(font, target_upm=font.t_head.units_per_em)
        assert not same.modified
        assert str(same.messages[0]).startswith("The font already has")
        decomposed = get_operation("ttf.decompose")(font)
        assert decomposed.modified
        items = decomposed.messages[0].items
        assert list(items) == sorted(items)


def test_recipe_to_dict_with_path(fonts_dir: Path) -> None:
    source = fonts_dir / "IBMPlexSans-Regular.ttf"
    recipe = Recipe.from_dict(
        {
            "version": 1,
            "steps": [{"op": "font.rename-glyphs", "params": {"source_file": str(source)}}],
        }
    )
    data = recipe.to_dict()
    assert data["steps"][0]["params"] == {"source_file": str(source)}
    json.dumps(data)


def test_recipe_with_ttf_and_font_steps(fonts_dir: Path, tmp_path: Path) -> None:
    recipe_file = tmp_path / "recipe.json"
    recipe_file.write_text(
        json.dumps(
            {
                "version": 1,
                "steps": [
                    {"op": "font.remove-glyphs", "params": {"glyph_names": ["*.alt01"]}},
                    {"op": "ttf.scale-upm", "params": {"target_upm": 2048}},
                    {"op": "otf.subr"},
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
        assert font["head"].unitsPerEm == 2048
        # g.alt01 and tilde.alt01 are kept: other glyphs use them as components.
        assert [g for g in font.getGlyphOrder() if g.endswith(".alt01")] == [
            "g.alt01",
            "tilde.alt01",
        ]


@pytest.mark.parametrize(
    ("op", "file"),
    [
        ("otf.autohint", "SourceSans3VF-Upright.otf"),
        ("otf.subr", "SourceSans3VF-Upright.otf"),
        ("ttf.autohint", "SourceSans3VF-Upright.ttf"),
    ],
)
def test_variable_fonts_are_skipped_with_the_reason(
    fonts_dir: Path, tmp_path: Path, log: list[str], op: str, file: str
) -> None:
    operation = get_operation(op)
    static = file.replace("SourceSans3VF-Upright", "IBMPlexSans-Regular")
    for name in (file, static):
        shutil.copy(fonts_dir / name, tmp_path / name)
    original = (tmp_path / file).read_bytes()
    args = [*op.split("."), str(tmp_path), "-out", str(tmp_path / "out")]
    result = CliRunner().invoke(cli, args)
    assert result.exit_code == 0
    # The static font next to it is written, the variable one is only named.
    assert [path.name for path in (tmp_path / "out").iterdir()] == [static]
    assert (tmp_path / file).read_bytes() == original
    skipped = [line for line in log if line.startswith("Skipped")]
    assert len(skipped) == 1
    assert file in skipped[0]
    assert operation.static_only_reason in skipped[0]
    # The same reason in a recipe; the lib refuses the font too.
    with Font(fonts_dir / file) as font:
        steps = Recipe.from_dict({"version": 1, "steps": [{"op": op}]}).run(font)
        assert steps[0].skipped == operation.static_only_reason
        with pytest.raises(NotImplementedError, match="ariable"):
            operation(font)
        assert not font.is_modified


def test_fonts_of_another_kind_are_skipped_without_a_word(fonts_dir: Path, log: list[str]) -> None:
    result = CliRunner().invoke(cli, ["otf", "subr", str(fonts_dir / "SourceSans3VF-Upright.ttf")])
    assert result.exit_code == 0
    assert not any(line.startswith("Skipped") for line in log)


def test_ttf_autohint_symbol_font(fonts_dir: Path) -> None:
    with Font(fonts_dir / "TestSymbol.ttf") as font:
        assert get_operation("ttf.autohint")(font).modified
        assert "fpgm" in font.ttfont


def test_ttf_autohint_restricted_license(fonts_dir: Path) -> None:
    autohint = get_operation("ttf.autohint")
    with Font(fonts_dir / "IBMPlexSans-Regular.ttf") as font:
        font.t_os_2.table.fsType = 2
        with pytest.raises(TTFAutohintError, match="--ignore-restrictions"):
            autohint(font)
        assert autohint(font, ignore_restrictions=True).modified
        assert font.t_os_2.table.fsType == 2


def test_italic_angle_without_h_warns_and_recipe_goes_on(fonts_dir: Path) -> None:
    font = Font(fonts_dir / "TestSymbol.ttf")
    recipe = Recipe.from_dict(
        {"version": 1, "steps": [{"op": "fix.italic-angle"}, {"op": "os2.recalc-avg-width"}]}
    )
    results = recipe.run(font)
    italic = results[0].result
    assert italic is not None and not italic.modified
    assert [m.level for m in italic.messages] == [Level.WARNING]
    assert results[1].result is not None
