"""End-to-end checks of ``ftcli fix vertical-metrics``."""

import shutil
from pathlib import Path

from click.testing import CliRunner
from fontTools.ttLib import TTFont

from foundrytools_cli.__main__ import cli
from foundrytools_cli.cli.utils.logger import logger


def _run(*args: str) -> str:
    result = CliRunner().invoke(cli, ["fix", "vertical-metrics", *args], catch_exceptions=False)
    assert result.exit_code == 0, result.output
    return result.output


def _win(path: Path) -> tuple[int, int]:
    with TTFont(path) as font:
        return font["OS/2"].usWinAscent, font["OS/2"].usWinDescent


def test_recursive_measures_subfolders(fonts_dir: Path, tmp_path: Path) -> None:
    # A font in a subfolder used to be saved with the metrics of the parent folder only.
    family = tmp_path / "family"
    (family / "sub").mkdir(parents=True)
    shutil.copy(fonts_dir / "TestVF.ttf", family)
    shutil.copy(fonts_dir / "IBMPlexSans-Regular.ttf", family / "sub")
    out = tmp_path / "out"
    _run(str(family), "-r", "--single-family", "-out", str(out))
    assert _win(out / "IBMPlexSans-Regular.ttf") == (1119, 245)
    assert _win(out / "TestVF.ttf") == (1119, 245)


def test_families_are_kept_apart(fonts_dir: Path, tmp_path: Path) -> None:
    family = tmp_path / "family"
    family.mkdir()
    shutil.copy(fonts_dir / "TestVF.ttf", family)
    shutil.copy(fonts_dir / "IBMPlexSans-Regular.ttf", family)
    out = tmp_path / "out"
    _run(str(family), "-out", str(out))
    assert _win(out / "IBMPlexSans-Regular.ttf") == (1119, 245)
    assert _win(out / "TestVF.ttf") == (950, 250)


def test_method_option(ttf_path: Path, tmp_path: Path) -> None:
    out = tmp_path / "out"
    _run(str(ttf_path), "-m", "bbox", "-out", str(out))
    with TTFont(out / "test.ttf") as font:
        assert (font["hhea"].ascent, font["hhea"].descent) == (1119, -245)


def test_family_warnings_shown_once(vf_path: Path, tmp_path: Path) -> None:
    shutil.copy(vf_path, tmp_path / "TestVF-Copy.ttf")
    out = tmp_path / "out"
    messages: list[str] = []
    sink = logger.add(messages.append, level="WARNING", format="{message}")
    try:
        _run(str(tmp_path), "--min-line-height", "0", "-out", str(out))
    finally:
        logger.remove(sink)
    text = "".join(messages)
    assert text.count("line height is 70% of the em") == 1
    assert text.count("no reference glyph for the ascender") == 1


def test_log_shows_sources_and_old_values(ttf_path: Path, tmp_path: Path) -> None:
    messages: list[str] = []
    sink = logger.add(messages.append, level="INFO", format="{message}")
    try:
        _run(str(ttf_path), "-out", str(tmp_path / "out"))
    finally:
        logger.remove(sink)
    text = "".join(messages)
    assert "IBM Plex Sans: ascender uni1EAE in test.ttf, descender g in test.ttf" in text
    assert "typo 1061/-212/0 (was 780/-220/300)" in text
