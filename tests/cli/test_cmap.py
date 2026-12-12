"""End-to-end checks of ``ftcli cmap``."""

from pathlib import Path

from click.testing import CliRunner
from fontTools.ttLib import TTFont

from foundrytools_cli.__main__ import cli


def _run(*args: str) -> str:
    result = CliRunner().invoke(cli, ["cmap", *args], catch_exceptions=False)
    assert result.exit_code == 0, result.output
    return result.output


def _drop_eacute(path: Path) -> None:
    font = TTFont(path)
    for table in font["cmap"].tables:
        table.cmap.pop(0xE9, None)
    font.save(path)


def test_rebuild_dry_run_and_save(ttf_path: Path, tmp_path: Path) -> None:
    _drop_eacute(ttf_path)
    out = tmp_path / "out"
    _run("rebuild", str(ttf_path), "--dry-run", "-out", str(out))
    assert not (out / ttf_path.name).exists()
    _run("rebuild", str(ttf_path), "-out", str(out))
    result = TTFont(out / ttf_path.name)
    assert result.getBestCmap()[0xE9] == "eacute"
    assert result["cmap"].getcmap(1, 0) is not None


def test_from_glyph_names_and_deprecated_remap_all(ttf_path: Path, tmp_path: Path) -> None:
    for option in ("--from-glyph-names", "--remap-all"):
        out = tmp_path / option
        _run("rebuild", str(ttf_path), option, "-out", str(out))
        cmap = TTFont(out / ttf_path.name).getBestCmap()
        assert cmap[0x394] == "Delta"  # The name stands for U+0394
        assert cmap[0x2206] == "Delta"  # Claimed by no glyph name: kept


def test_check_does_not_save(ttf_path: Path, tmp_path: Path) -> None:
    _run("check", str(ttf_path))
    assert list(tmp_path.glob("*#*")) == []


def test_drop_mac(ttf_path: Path, tmp_path: Path) -> None:
    out = tmp_path / "out"
    _run("drop-mac", str(ttf_path), "-out", str(out))
    assert TTFont(out / ttf_path.name)["cmap"].getcmap(1, 0) is None
