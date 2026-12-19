"""End-to-end checks on the real fonts of ``tests/fixtures/fonts`` (see its README)."""

import shutil
from pathlib import Path

import pytest
from click.testing import CliRunner
from fontTools.ttLib import TTCollection, TTFont

from foundrytools_cli.__main__ import cli

FONTS_DIR = Path(__file__).parent.parent / "fixtures" / "fonts"
SFNT_FONTS = sorted(
    p.name for p in FONTS_DIR.iterdir() if p.suffix in (".ttf", ".otf", ".woff", ".woff2")
)


def _copy(name: str, tmp_path: Path) -> Path:
    path = tmp_path / name
    shutil.copy(FONTS_DIR / name, path)
    return path


def _run(*args: str, exit_code: int = 0) -> str:
    result = CliRunner().invoke(cli, list(args), catch_exceptions=False)
    assert result.exit_code == exit_code, result.output
    return result.output


@pytest.mark.parametrize("name", SFNT_FONTS)
def test_fixture_fonts_open_and_have_a_cmap(name: str) -> None:
    font = TTFont(FONTS_DIR / name)
    assert font["cmap"].tables
    assert font.getGlyphOrder()[0] == ".notdef"


@pytest.mark.parametrize("name", ["IBMPlexSans.ttc", "SourceSans3.otc"])
def test_collections_are_split(name: str, tmp_path: Path) -> None:
    path = _copy(name, tmp_path)
    out = tmp_path / "out"
    _run("converter", "ttc2sfnt", str(path), "-out", str(out))
    fonts = sorted(out.iterdir())
    assert len(fonts) == len(TTCollection(FONTS_DIR / name).fonts) == 2


@pytest.mark.parametrize(
    ("name", "fixed_pitch"),
    [
        ("IBMPlexMono-Regular.ttf", 1),
        ("IBMPlexSans-Bold.ttf", 0),
        ("SourceSans3-It.otf", 0),
        ("SourceSans3VF-Upright.otf", 0),
    ],
)
def test_fix_monospace_keeps_the_right_flag(name: str, fixed_pitch: int, tmp_path: Path) -> None:
    path = _copy(name, tmp_path)
    before = path.read_bytes()
    _run("fix", "monospace", str(path))
    assert path.read_bytes() == before  # already right: nothing to save
    assert TTFont(path)["post"].isFixedPitch == fixed_pitch


def test_fix_monospace_on_a_symbol_font(tmp_path: Path) -> None:
    path = _copy("TestSymbol.ttf", tmp_path)
    _run("fix", "monospace", str(path))
    # The (3, 0) subtable is read: 'space' at U+F020 is a space, 'square' at U+F06E a letter.
    assert TTFont(path)["post"].isFixedPitch == 1


@pytest.mark.parametrize("name", ["SourceSans3-It.otf", "SourceSans3-Regular.otf"])
def test_fix_italic_angle_leaves_correct_angles(name: str, tmp_path: Path) -> None:
    path = _copy(name, tmp_path)
    before = path.read_bytes()
    _run("fix", "italic-angle", str(path))
    assert path.read_bytes() == before


@pytest.mark.parametrize(
    "args",
    [
        ("cff", "set-names", "--font-name", "X"),
        ("cff", "del-names", "--notice"),
        ("otf", "dehint"),
    ],
)
def test_cff2_font_is_skipped_by_cff_commands(args: tuple[str, ...], tmp_path: Path) -> None:
    path = _copy("SourceSans3VF-Upright.otf", tmp_path)
    before = path.read_bytes()
    _run(*args, str(path))
    assert path.read_bytes() == before


def test_var2static_on_variable_truetype(tmp_path: Path) -> None:
    path = _copy("SourceSans3VF-Upright.ttf", tmp_path)
    out = tmp_path / "out"
    _run("converter", "var2static", str(path), "-out", str(out))
    statics = sorted(out.iterdir())
    assert statics
    for static in statics:
        assert "fvar" not in TTFont(static)


@pytest.mark.parametrize(
    ("name", "sfnt_version"),
    [("IBMPlexSans-Regular.woff", "OTTO"), ("IBMPlexSans-Regular.woff2", "\x00\x01\x00\x00")],
)
def test_web_fonts_are_decompressed(name: str, sfnt_version: str, tmp_path: Path) -> None:
    path = _copy(name, tmp_path)
    out = tmp_path / "out"
    _run("converter", "wf2ft", str(path), "-out", str(out))
    (font,) = out.iterdir()
    result = TTFont(font)
    assert result.flavor is None
    assert result.sfntVersion == sfnt_version


def test_web_fonts_get_back_their_name(tmp_path: Path) -> None:
    path = _copy("IBMPlexSans-Regular.woff2", tmp_path)
    named = path.with_name("IBMPlexSans-Regular.ttf.woff2")
    path.rename(named)
    out = tmp_path / "out"
    _run("converter", "wf2ft", str(named), "-out", str(out))
    assert [f.name for f in out.iterdir()] == ["IBMPlexSans-Regular.ttf"]


def test_symbol_font_cmap_commands(tmp_path: Path) -> None:
    path = _copy("TestSymbol.ttf", tmp_path)
    _run("cmap", "check", str(path))
    _run("cmap", "rebuild", str(path))
    assert [(t.platformID, t.platEncID) for t in TTFont(path)["cmap"].tables] == [(3, 0)]
