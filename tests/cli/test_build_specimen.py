"""``ftcli utils build-specimen``."""

import shutil
from pathlib import Path

import pytest
from click.testing import CliRunner

from foundrytools_cli.__main__ import cli

FONTS = Path(__file__).parents[1] / "fixtures" / "fonts"


def _folder(tmp_path: Path) -> Path:
    folder = tmp_path / "fonts"
    folder.mkdir()
    for name in ("IBMPlexSans-Regular.ttf", "IBMPlexSans-Bold.ttf", "SourceSans3-It.otf"):
        shutil.copy(FONTS / name, folder)
    return folder


def _run(*args: str) -> None:
    result = CliRunner().invoke(cli, ["utils", "build-specimen", *args])
    assert result.exit_code == 0, result.output


def test_one_specimen_per_family(tmp_path: Path) -> None:
    folder = _folder(tmp_path)
    _run(str(folder), "-ngv")
    out = folder / "specimen"
    assert sorted(p.name for p in out.iterdir()) == ["IBM-Plex-Sans", "Source-Sans-3"]
    assert sorted(p.name for p in (out / "IBM-Plex-Sans" / "fonts").iterdir()) == [
        "IBMPlexSans-Bold.woff2",
        "IBMPlexSans-Regular.woff2",
    ]
    assert (out / "Source-Sans-3" / "index.html").is_file()


def test_per_font_in_an_output_folder(tmp_path: Path) -> None:
    folder = _folder(tmp_path)
    out = tmp_path / "out"
    _run(str(folder), "-pf", "-ngv", "-out", str(out), "-t", "Hamburgefonstiv")
    assert sorted(p.name for p in out.iterdir()) == [
        "IBMPlexSans-Bold",
        "IBMPlexSans-Regular",
        "SourceSans3-It",
    ]
    assert "Hamburgefonstiv" in (out / "SourceSans3-It" / "index.html").read_text(encoding="utf-8")


def test_earlier_specimens_are_not_fonts(tmp_path: Path) -> None:
    folder = _folder(tmp_path)
    _run(str(folder), "-ngv")
    _run(str(folder), "-ngv", "-r")
    # No specimen of the web fonts written by the first run.
    assert sorted(p.name for p in (folder / "specimen").iterdir()) == [
        "IBM-Plex-Sans",
        "Source-Sans-3",
    ]


def test_no_fonts(tmp_path: Path, log: list[str]) -> None:
    _run(str(tmp_path))
    assert any("No fonts found" in m for m in log)


def test_pdf_needs_typst(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    import foundrytools_cli.lib.specimen as specimen

    monkeypatch.setattr(specimen, "typst_available", lambda: False)
    folder = _folder(tmp_path)
    result = CliRunner().invoke(cli, ["utils", "build-specimen", str(folder), "-f", "pdf"])
    assert result.exit_code == 1
    assert "foundrytools-cli[specimen]" in result.output
    assert not (folder / "specimen").exists()


def test_web_and_pdf(tmp_path: Path) -> None:
    pytest.importorskip("typst")
    folder = _folder(tmp_path)
    _run(str(folder), "-f", "web", "-f", "pdf", "-ngv")
    plex = folder / "specimen" / "IBM-Plex-Sans"
    assert (plex / "index.html").is_file()
    assert (plex / "IBM-Plex-Sans.pdf").read_bytes()[:5] == b"%PDF-"
