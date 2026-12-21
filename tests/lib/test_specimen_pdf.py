"""The PDF specimen (``lib.specimen.pdf``)."""

from pathlib import Path

import pytest

from foundrytools_cli.lib.specimen import PdfSpecimenOptions, build_pdf_specimen
from foundrytools_cli.lib.specimen.pdf import _ranges, _replace, _write_fonts, charsets, pdf_data

FONTS = Path(__file__).parents[1] / "fixtures" / "fonts"
PLEX = [FONTS / "IBMPlexSans-Regular.ttf", FONTS / "IBMPlexSans-Bold.ttf"]


def test_ranges() -> None:
    assert _ranges("0020-0022 00A0") == {0x20, 0x21, 0x22, 0xA0}


def test_helper_fonts(tmp_path: Path) -> None:
    reference = _write_fonts(PLEX, 0, tmp_path)
    assert sorted(p.name for p in tmp_path.iterdir()) == [
        "glyphs.ttf",
        "style-0.ttf",
        "style-1.ttf",
    ]
    assert reference["maxp"].numGlyphs > 0


def test_pdf_data(tmp_path: Path) -> None:
    reference = _write_fonts(PLEX, 0, tmp_path)
    data = pdf_data(PLEX, reference, PdfSpecimenOptions(languages=False, sample_text="Hamburg"))
    assert data["family"] == "IBM Plex Sans"
    assert data["sample"] == "Hamburg"
    assert [s["style"] for s in data["styles"]] == ["Regular", "Bold"]
    assert [s["font"] for s in data["styles"]] == ["FTSpec S0", "FTSpec S1"]
    assert len(data["glyphs"]) == reference["maxp"].numGlyphs
    assert data["blocks"][0]["name"] == "Basic Latin"
    assert {f["tag"] for f in data["features"]["gsub"]} >= {"liga", "frac"}
    assert data["languages"] == {}
    assert data["tech"]["identification"][0][2] == "IBMPlexSans-Regular.ttf"


def test_charsets() -> None:
    from fontTools.ttLib import TTFont

    groups = charsets(TTFont(PLEX[0]))
    assert [g["group"] for g in groups] == [
        "Adobe",
        "ISO 8859",
        "Windows code pages",
        "Mac OS encodings",
    ]
    latin1 = groups[0]["sets"][0]
    assert latin1["label"] == "Adobe Latin 1"
    assert latin1["have"] == latin1["total"]


def test_pdf_specimen(tmp_path: Path) -> None:
    pytest.importorskip("typst")
    out = build_pdf_specimen(
        PLEX, tmp_path / "plex" / "plex.pdf", PdfSpecimenOptions(languages=False)
    )
    assert out.read_bytes()[:5] == b"%PDF-"


def test_pdf_specimen_needs_a_font(tmp_path: Path) -> None:
    with pytest.raises(ValueError):
        build_pdf_specimen([], tmp_path / "x.pdf")


@pytest.mark.parametrize("winerror", [None, 32])
def test_replace_keeps_a_locked_pdf(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, winerror: int | None
) -> None:
    built = tmp_path / "build.pdf"
    built.write_bytes(b"%PDF- new")
    output = tmp_path / "out" / "Sohne.pdf"
    output.parent.mkdir()
    output.write_bytes(b"%PDF- old")

    def locked(src: str, dst: str) -> None:
        if winerror is None:
            raise OSError(13, "Permission denied")  # a PermissionError
        exc = OSError(22, "The process cannot access the file")
        exc.winerror = winerror  # type: ignore[attr-defined]
        raise exc

    monkeypatch.setattr("foundrytools_cli.lib.specimen.pdf.os.replace", locked)
    with pytest.raises(PermissionError, match="Sohne.pdf is open in another program"):
        _replace(built, output)
    assert output.read_bytes() == b"%PDF- old"
    assert sorted(p.name for p in output.parent.iterdir()) == ["Sohne.pdf"]


def test_replace(tmp_path: Path) -> None:
    built = tmp_path / "build.pdf"
    built.write_bytes(b"%PDF- new")
    output = tmp_path / "out" / "Sohne.pdf"
    _replace(built, output)
    assert output.read_bytes() == b"%PDF- new"
    assert sorted(p.name for p in output.parent.iterdir()) == ["Sohne.pdf"]
