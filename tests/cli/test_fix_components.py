"""End-to-end checks of ``ftcli fix nested-components`` and ``ftcli ttf decompose``."""

from collections.abc import Callable
from pathlib import Path

from click.testing import CliRunner
from fontTools.ttLib import TTFont

from foundrytools_cli.__main__ import cli
from foundrytools_cli.lib.outlines.components import find_nested_components


def _run(*args: str) -> None:
    result = CliRunner().invoke(cli, list(args), catch_exceptions=False)
    assert result.exit_code == 0, result.output


def test_fix_nested_components(build_nested_font: Callable, tmp_path: Path) -> None:
    path = tmp_path / "NestedVF.ttf"
    build_nested_font(variable=True).save(path)
    out = tmp_path / "out"
    _run("fix", "nested-components", str(path), "-out", str(out))
    with TTFont(out / "NestedVF.ttf") as font:
        assert find_nested_components(font) == []


def test_ttf_decompose_skips_variable_fonts(build_nested_font: Callable, tmp_path: Path) -> None:
    path = tmp_path / "NestedVF.ttf"
    build_nested_font(variable=True).save(path)
    out = tmp_path / "out"
    _run("ttf", "decompose", str(path), "-out", str(out))
    assert not (out / "NestedVF.ttf").exists()
