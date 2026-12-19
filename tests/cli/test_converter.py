"""End-to-end checks of the ``ftcli converter`` commands."""

import shutil
from pathlib import Path

import pytest
from click.testing import CliRunner
from fontTools.ttLib import TTFont

from foundrytools_cli.__main__ import cli


def _run(*args: str) -> None:
    result = CliRunner().invoke(cli, ["converter", *args], catch_exceptions=False)
    assert result.exit_code == 0, result.output


def test_ttf2otf(ttf_path: Path, tmp_path: Path) -> None:
    out = tmp_path / "out"
    _run("ttf2otf", str(ttf_path), "-out", str(out), "--simplify", "2")
    with TTFont(out / "test.otf") as font:
        assert "CFF " in font


@pytest.mark.parametrize("mode", ["qu2cu", "tx"])
def test_ttf2otf_recalculates_hinting_data(ttf_path: Path, tmp_path: Path, mode: str) -> None:
    out = tmp_path / "out"
    _run("ttf2otf", str(ttf_path), "-m", mode, "--recalc-hinting-data", "-out", str(out))
    with TTFont(out / "test.otf") as font:
        private = font["CFF "].cff.topDictIndex[0].Private
        # IBM Plex Sans: baseline, x-height, cap height and descender zones.
        assert private.BlueValues[:6] == [-12, 0, 516, 528, 698, 710]
        assert private.OtherBlues == [-212, -200]
        assert private.StdHW > 0
        assert private.StdVW > 0

    # The converted font can be autohinted, which needs BlueValues.
    result = CliRunner().invoke(cli, ["otf", "autohint", str(out / "test.otf")])
    assert result.exit_code == 0, result.output
    assert "Autohinting failed" not in result.output


def test_ttf2otf_does_not_recalculate_hinting_data_by_default(
    ttf_path: Path, tmp_path: Path
) -> None:
    out = tmp_path / "out"
    _run("ttf2otf", str(ttf_path), "-out", str(out))
    with TTFont(out / "test.otf") as font:
        assert "BlueValues" not in font["CFF "].cff.topDictIndex[0].Private.rawDict


def test_otf2ttf(otf_path: Path, tmp_path: Path) -> None:
    out = tmp_path / "out"
    _run("otf2ttf", str(otf_path), "-out", str(out))
    with TTFont(out / "test.ttf") as font:
        assert "glyf" in font


def test_ft2wf_with_web_options(ttf_path: Path, tmp_path: Path) -> None:
    out = tmp_path / "out"
    _run(
        "ft2wf",
        str(ttf_path),
        "-out",
        str(out),
        "--obfuscate-names",
        "--remove-unused-glyphs",
        "--remove-non-windows-names",
        "--css-kit",
    )
    css = (out / "fonts.css").read_text(encoding="utf-8")
    web_fonts = sorted(p.name for p in out.iterdir() if p.suffix in (".woff", ".woff2"))
    assert len(web_fonts) == 2
    assert all(name in css for name in web_fonts)
    assert "IBM" not in css


def test_ft2wf_css_kit_of_a_variable_font_has_the_axis_ranges(
    fonts_dir: Path, tmp_path: Path
) -> None:
    font = tmp_path / "SourceSans3VF-Upright.ttf"
    shutil.copy(fonts_dir / "SourceSans3VF-Upright.ttf", font)
    out = tmp_path / "out"
    _run("ft2wf", str(font), "-f", "woff2", "-out", str(out), "--css-kit")
    css = (out / "fonts.css").read_text(encoding="utf-8")
    assert "font-weight: 200 900;" in css
    assert ".ft-smcp { --ft-smcp: on; font-variant-caps: small-caps; }" in css
    assert ".ft-kern" not in css
    assert ":root {\n  --sourcesans3vf-wght: 200;\n}" in css
    assert ".sourcesans3vf-bold { --sourcesans3vf-wght: 700; }" in css
    assert "  font-weight: var(--sourcesans3vf-wght);" in css


def test_ttc2sfnt(fonts_dir: Path, tmp_path: Path) -> None:
    ttc = tmp_path / "fonts.ttc"
    shutil.copy(fonts_dir / "IBMPlexSans.ttc", ttc)
    out = tmp_path / "out"
    out.mkdir()
    _run("ttc2sfnt", str(ttc), "-out", str(out))
    assert len(list(out.iterdir())) >= 2


@pytest.mark.parametrize("output_in_input_dir", [True, False])
def test_var2static(vf_path: Path, tmp_path: Path, output_in_input_dir: bool) -> None:
    args = ["var2static", str(vf_path)]
    out = vf_path.parent
    if not output_in_input_dir:
        out = tmp_path / "out"
        args += ["-out", str(out)]
    _run(*args)
    statics = [p for p in out.iterdir() if p.name != vf_path.name]
    assert len(statics) == 1


def test_otf2ttf_no_correct_contours(otf_path: Path, tmp_path: Path) -> None:
    out = tmp_path / "out"
    _run("otf2ttf", str(otf_path), "-out", str(out), "--no-correct-contours")
    (font,) = out.iterdir()
    assert "glyf" in TTFont(font)


def test_otf2ttf_autohint(otf_path: Path, tmp_path: Path) -> None:
    out = tmp_path / "out"
    _run("otf2ttf", str(otf_path), "-out", str(out))
    with TTFont(out / "test.ttf") as font:
        assert "fpgm" not in font
    _run("otf2ttf", str(otf_path), "-out", str(out), "--autohint", "-ow")
    with TTFont(out / "test.ttf") as font:
        assert "fpgm" in font


@pytest.mark.parametrize("command", ["ttf2otf", "otf2ttf"])
def test_tolerance_from_0_1(command: str, ttf_path: Path, otf_path: Path, tmp_path: Path) -> None:
    source = ttf_path if command == "ttf2otf" else otf_path
    args = ["converter", command, str(source), "-out", str(tmp_path), "-t", "0"]
    result = CliRunner().invoke(cli, args)
    assert result.exit_code == 2
    assert "0.1<=x<=3.0" in result.output
