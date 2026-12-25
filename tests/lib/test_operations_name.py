"""The ``name`` operations of the catalog, and the catalog features they use."""

import json
from pathlib import Path

import pytest
from click.testing import CliRunner
from fontTools.ttLib import TTFont

from foundrytools_cli.__main__ import cli
from foundrytools_cli.lib import Font
from foundrytools_cli.lib.operations import OperationError, Param, all_operations, get_operation
from foundrytools_cli.lib.operations.recipe import Recipe
from foundrytools_cli.lib.utils.ps_names import to_ascii

NAME_IDS = [
    "name.build-full-name",
    "name.build-mac-names",
    "name.build-postscript-name",
    "name.build-unique-id",
    "name.build-version-string",
    "name.del-empty-names",
    "name.del-mac-names",
    "name.del-names",
    "name.del-unused-names",
    "name.find-replace",
    "name.set-name",
    "name.strip-names",
]


def test_name_catalog() -> None:
    assert sorted(op.id for op in all_operations("name")) == NAME_IDS


def test_param_multiple() -> None:
    ids = Param("ids", int, multiple=True, required=True, min=0, max=32767)
    assert ids.check([1, 2]) == (1, 2)
    assert ids.check((3,)) == (3,)
    with pytest.raises(OperationError):
        ids.check([])
    with pytest.raises(OperationError):
        ids.check([1, -1])
    optional = Param("ids", int, multiple=True)
    assert optional.check(None) is None


def test_del_names_requires_name_ids(fonts_dir: Path) -> None:
    with pytest.raises(OperationError):
        get_operation("name.del-names").bind()
    result = CliRunner().invoke(cli, ["name", "del-names", str(fonts_dir / "TestVF.ttf")])
    assert result.exit_code == 2
    assert "Missing option '-n' / '--name-ids'" in result.output


def test_del_names_and_set_name(fonts_dir: Path) -> None:
    with Font(fonts_dir / "IBMPlexSans-Regular.ttf") as font:
        assert get_operation("name.del-names")(font, name_ids=[3]).modified
        assert font.ttfont["name"].getName(3, 3, 1, 0x409) is None
        assert get_operation("name.set-name")(font, name_id=256, name_string="Hello").modified
        assert font.ttfont["name"].getDebugName(256) == "Hello"
    with Font(fonts_dir / "IBMPlexSans-Regular.ttf") as font:
        family = font.ttfont["name"].getDebugName(1)
        assert not get_operation("name.set-name")(font, name_id=1, name_string=family).modified


def test_find_replace_warns_on_cff_name_mismatch(fonts_dir: Path) -> None:
    with Font(fonts_dir / "IBMPlexSans-Regular.otf") as font:
        result = get_operation("name.find-replace")(font, old_string="Plex", new_string="Flex")
        assert result.modified
        assert font.postscript_name_mismatch() is not None
        assert any("CFF FontName" in str(m) for m in result.messages)
        fixed = get_operation("name.build-postscript-name")(font)
        assert fixed.modified
        assert font.postscript_name_mismatch() is None


def test_find_replace_skips_the_name_ids_to_skip(fonts_dir: Path) -> None:
    with Font(fonts_dir / "IBMPlexSans-Regular.ttf") as font:
        family = font.ttfont["name"].getDebugName(1)
        get_operation("name.find-replace")(
            font, old_string="Plex", new_string="Flex", skip_name_ids=[1]
        )
        assert font.ttfont["name"].getDebugName(1) == family
        assert "Flex" in font.ttfont["name"].getDebugName(4)


def test_recipe_with_name_steps(fonts_dir: Path, tmp_path: Path) -> None:
    recipe_file = tmp_path / "recipe.json"
    recipe_file.write_text(
        json.dumps(
            {
                "version": 1,
                "steps": [
                    {"op": "name.del-names", "params": {"name_ids": [13, 14]}},
                    {"op": "name.set-name", "params": {"name_id": 1, "name_string": "Recipe Sans"}},
                    {"op": "name.build-full-name"},
                ],
            }
        ),
        encoding="utf-8",
    )
    assert len(Recipe.load(recipe_file).steps) == 3
    out = tmp_path / "out"
    result = CliRunner().invoke(
        cli, ["run", str(recipe_file), str(fonts_dir / "IBMPlexSans-Regular.ttf"), "-out", str(out)]
    )
    assert result.exit_code == 0, result.output
    with TTFont(out / "IBMPlexSans-Regular.ttf") as font:
        assert font["name"].getDebugName(1) == "Recipe Sans"
        assert font["name"].getName(13, 3, 1, 0x409) is None
        assert font["name"].getName(14, 3, 1, 0x409) is None
        assert font["name"].getDebugName(4).startswith("Recipe Sans")


@pytest.mark.parametrize("name", ["Has Space", "Café-Regular", "A(b)-Regular", "A" * 64, ""])
def test_set_name_refuses_an_invalid_postscript_name(fonts_dir: Path, name: str) -> None:
    with Font(fonts_dir / "IBMPlexSans-Regular.ttf") as font:
        with pytest.raises(ValueError, match="PostScript name has 1 to 63"):
            get_operation("name.set-name")(font, name_id=6, name_string=name)
        assert not font.t_name.is_modified
        assert get_operation("name.set-name")(font, name_id=6, name_string="Good-Name").modified


@pytest.mark.parametrize("family", ["Жук", "A (b)", "A" * 60])
def test_build_postscript_name_refuses_an_invalid_one(fonts_dir: Path, family: str) -> None:
    with Font(fonts_dir / "IBMPlexSans-Regular.ttf") as font:
        font.t_name.set_name(name_id=16, name_string=family)
        before = font.t_name.get_debug_name(6)
        with pytest.raises(ValueError, match="PostScript name has 1 to 63"):
            get_operation("name.build-postscript-name")(font)
        assert font.t_name.get_debug_name(6) == before


def test_build_postscript_name_writes_plain_letters(fonts_dir: Path) -> None:
    with Font(fonts_dir / "IBMPlexSans-Regular.ttf") as font:
        font.t_name.set_name(name_id=16, name_string="Café Straße")
        assert get_operation("name.build-postscript-name")(font).modified
        assert font.t_name.get_debug_name(6) == "CafeStrasse-Regular"


@pytest.mark.parametrize(
    ("value", "plain"),
    [
        ("Café Ünø ñç", "Cafe Uno nc"),
        ("Cafe\u0301", "Cafe"),
        ("Łódź Straße Æsir ǿ", "Lodz Strasse AEsir o"),
        ("Ж Ω", "Ж Ω"),
    ],
)
def test_to_ascii(value: str, plain: str) -> None:
    assert to_ascii(value) == plain


def test_find_replace_warns_on_an_invalid_postscript_name(fonts_dir: Path) -> None:
    for skip, warned in (((), True), ((6,), False)):
        with Font(fonts_dir / "IBMPlexSans-Regular.ttf") as font:
            result = get_operation("name.find-replace")(
                font, old_string="Plex", new_string="Plex New", skip_name_ids=skip
            )
            assert any("PostScript name has" in str(m) for m in result.messages) is warned
