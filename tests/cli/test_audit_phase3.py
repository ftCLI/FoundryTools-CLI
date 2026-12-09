"""Consistency changes and new options from the CLI audit, phase 3 (December 2026)."""

from pathlib import Path

import pytest
from click.testing import CliRunner, Result
from fontTools.ttLib import TTFont

from foundrytools_cli.__main__ import cli


def _invoke(*args: object) -> Result:
    return CliRunner().invoke(cli, [str(a) for a in args])


def test_dry_run_does_not_save(ttf_path: Path, log: list[str]) -> None:
    before = ttf_path.read_bytes()
    result = _invoke("post", "set-attrs", ttf_path, "--italic-angle", -12, "--dry-run")
    assert result.exit_code == 0, result.output
    assert ttf_path.read_bytes() == before
    assert any("Dry run" in m for m in log)


def test_cmap_dry_run_uses_shared_option(ttf_path: Path) -> None:
    before = ttf_path.read_bytes()
    result = _invoke("cmap", "rebuild", ttf_path, "--dry-run")
    assert result.exit_code == 0, result.output
    assert ttf_path.read_bytes() == before


def test_post_set_attrs(ttf_path: Path) -> None:
    result = _invoke("post", "set-attrs", ttf_path, "--italic-angle", -12, "--ul-thickness", 60)
    assert result.exit_code == 0, result.output
    with TTFont(ttf_path) as font:
        assert font["post"].italicAngle == -12
        assert font["post"].underlineThickness == 60


def test_name_del_names_all_languages(ttf_path: Path) -> None:
    with TTFont(ttf_path) as font:
        font["name"].setName("Deutsch", 1, 3, 1, 0x407)
        font.save(ttf_path)
    result = _invoke("name", "del-names", ttf_path, "-n", 1, "-p", 3)
    assert result.exit_code == 0, result.output
    with TTFont(ttf_path) as font:
        assert not [n for n in font["name"].names if n.nameID == 1 and n.platformID == 3]


def test_name_set_name_language(ttf_path: Path) -> None:
    result = _invoke("name", "set-name", ttf_path, "-n", 300, "-s", "Kursiv", "-l", "de", "-p", 3)
    assert result.exit_code == 0, result.output
    with TTFont(ttf_path) as font:
        assert font["name"].getName(300, 3, 1, 0x407).toUnicode() == "Kursiv"


@pytest.mark.parametrize("name", ["Has Space", "Has/Slash", "x" * 64])
def test_cff_font_name_is_validated(otf_path: Path, name: str) -> None:
    assert _invoke("cff", "set-names", otf_path, "--font-name", name).exit_code == 2


def test_cff_font_name_valid(otf_path: Path) -> None:
    result = _invoke("cff", "set-names", otf_path, "--font-name", "Test-Regular")
    assert result.exit_code == 0, result.output
    with TTFont(otf_path) as font:
        assert font["CFF "].cff.fontNames == ["Test-Regular"]


def test_del_table_required_needs_force(ttf_path: Path, tmp_path: Path) -> None:
    assert _invoke("font", "del-table", ttf_path, "-t", "post").exit_code == 2
    out = tmp_path / "out"
    result = _invoke("font", "del-table", ttf_path, "-t", "post", "--force", "-out", out)
    assert result.exit_code == 0, result.output


def test_recalc_x_height(ttf_path: Path, log: list[str]) -> None:
    with TTFont(ttf_path) as font:
        font["OS/2"].sxHeight = 1
        font.save(ttf_path)
    result = _invoke("os2", "recalc-x-height", ttf_path)
    assert result.exit_code == 0, result.output
    with TTFont(ttf_path) as font:
        assert font["OS/2"].sxHeight > 1


def test_recalc_x_height_old_os2_version(ttf_path: Path, log: list[str]) -> None:
    with TTFont(ttf_path) as font:
        font["OS/2"].version = 1
        font.save(ttf_path)
    before = ttf_path.read_bytes()
    result = _invoke("os2", "recalc-x-height", ttf_path)
    assert result.exit_code == 1, result.output
    assert ttf_path.read_bytes() == before


def test_font_renamer_dry_run(ttf_path: Path, log: list[str]) -> None:
    result = _invoke("utils", "font-renamer", ttf_path, "--dry-run")
    assert result.exit_code == 0, result.output
    assert ttf_path.exists()
    assert any("Dry run" in m for m in log)


def test_font_organizer_dry_run(ttf_path: Path, log: list[str]) -> None:
    folders = {p for p in ttf_path.parent.iterdir() if p.is_dir()}
    result = _invoke("utils", "font-organizer", ttf_path, "--dry-run")
    assert result.exit_code == 0, result.output
    assert ttf_path.exists()
    assert {p for p in ttf_path.parent.iterdir() if p.is_dir()} == folders
    assert any("Dry run" in m for m in log)


def test_overlaps_bit_rejects_bad_mode(ttf_path: Path) -> None:
    assert _invoke("fix", "overlaps-bit", ttf_path, "-m", "flip").exit_code == 2


def test_autohint_decimal_option(otf_path: Path) -> None:
    help_text = _invoke("otf", "autohint", "-h").output
    assert "--decimal" in help_text
    assert "-subr, --subroutinize / -no-subr, --no-subroutinize" in help_text


def test_otf2ttf_reorder_tables(otf_path: Path, tmp_path: Path) -> None:
    out = tmp_path / "out"
    result = _invoke("converter", "otf2ttf", otf_path, "-out", out, "-rtb")
    assert result.exit_code == 0, result.output
    with TTFont(out / "test.ttf") as font:
        assert "glyf" in font
