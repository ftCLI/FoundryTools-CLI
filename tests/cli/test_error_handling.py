"""Exit codes, error messages and the commands that do not save fonts."""

from collections.abc import Iterator
from pathlib import Path

import pytest
from click.testing import CliRunner, Result
from fontTools.ttLib import TTCollection, TTFont

from foundrytools_cli.__main__ import cli
from foundrytools_cli.cli.utils.logger import log_exception, set_verbosity


def _invoke(*args: object) -> Result:
    return CliRunner().invoke(cli, [str(a) for a in args])


@pytest.fixture(autouse=True)
def _reset_verbosity() -> Iterator[None]:
    yield
    set_verbosity()


def test_no_fonts_found_exits_with_1(tmp_path: Path, log: list[str]) -> None:
    result = _invoke("fix", "fs-selection", tmp_path)
    assert result.exit_code == 1
    assert any("No fonts found" in m for m in log)


def test_fonts_skipped_by_the_filter_are_not_an_error(otf_path: Path, log: list[str]) -> None:
    result = _invoke("ttf", "dehint", otf_path)
    assert result.exit_code == 0, result.output
    assert any("1 font(s) skipped" in m for m in log)


def test_summary_of_several_fonts(ttf_path: Path, otf_path: Path, log: list[str]) -> None:
    result = _invoke("fix", "fs-selection", ttf_path.parent)
    assert result.exit_code == 0, result.output
    assert "2 fonts: 0 saved, 2 unchanged, 0 failed" in log


def test_errors_are_logged_on_one_line(log: list[str]) -> None:
    log_exception(ValueError("<tag> is not </closed>"))
    assert len(log) == 1
    assert "ValueError" in log[0]
    assert "<tag> is not </closed>" in log[0]


def test_quiet_and_debug_options(ttf_path: Path) -> None:
    assert _invoke("--quiet", "fix", "fs-selection", ttf_path).exit_code == 0
    assert _invoke("--debug", "fix", "fs-selection", ttf_path).exit_code == 0


def test_print_font_names_escapes_markup(ttf_path: Path, tmp_path: Path) -> None:
    out = tmp_path / "out"
    _invoke("name", "set-name", ttf_path, "-n", 0, "-s", "Copyright [/bold] [red]", "-out", out)
    result = _invoke("print", "font-names", out / ttf_path.name)
    assert result.exit_code == 0, result.output
    assert "Copyright [/bold] [red]" in result.output


def test_print_recursive(ttf_path: Path, tmp_path: Path) -> None:
    sub = tmp_path / "sub"
    sub.mkdir()
    ttf_path.rename(sub / ttf_path.name)
    assert "Font file" not in _invoke("print", "font-info", tmp_path).output
    assert "Font file" in _invoke("print", "font-info", "-r", tmp_path).output


def test_ttc2sfnt_keeps_fonts_with_the_same_name(ttf_path: Path, tmp_path: Path) -> None:
    collection = TTCollection()
    collection.fonts = [TTFont(ttf_path), TTFont(ttf_path)]
    ttc = tmp_path / "fonts.ttc"
    collection.save(ttc)
    out = tmp_path / "out"
    result = _invoke("converter", "ttc2sfnt", ttc, "-out", out)
    assert result.exit_code == 0, result.output
    assert len(list(out.iterdir())) == 2


def test_ttc2sfnt_without_collections(ttf_path: Path) -> None:
    assert _invoke("converter", "ttc2sfnt", ttf_path).exit_code == 1


def test_font_organizer_with_a_file(ttf_path: Path) -> None:
    result = _invoke("utils", "font-organizer", ttf_path)
    assert result.exit_code == 0, result.output
    assert (ttf_path.parent / "IBM Plex Sans" / ttf_path.name).exists()


def test_rename_glyphs_needs_the_same_number_of_glyphs(
    ttf_path: Path, vf_path: Path, log: list[str]
) -> None:
    result = _invoke("font", "rename-glyphs", ttf_path, "-s", vf_path)
    assert result.exit_code == 1
    assert any("must have the same length" in m for m in log)
