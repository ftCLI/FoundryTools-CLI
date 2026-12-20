"""The data and the web page of the font specimens (``lib.specimen``)."""

import json
import re
from pathlib import Path
from typing import Any

import pytest
from fontTools.ttLib import TTFont

from foundrytools_cli.lib import Font
from foundrytools_cli.lib.specimen import WebSpecimenOptions, build_web_specimen, specimen_groups
from foundrytools_cli.lib.specimen.data import (
    languages,
    layout_features,
    mark_anchors,
    outlines,
    reference_index,
    specimen_data,
    unicode_blocks,
)
from foundrytools_cli.lib.specimen.web import page_html, safe_name

FONTS = Path(__file__).parents[1] / "fixtures" / "fonts"
PLEX = [FONTS / "IBMPlexSans-Regular.ttf", FONTS / "IBMPlexSans-Bold.ttf"]
VF = FONTS / "SourceSans3VF-Upright.ttf"


def _embedded(page: Path) -> dict:
    match = re.search(r"const D = (.*?);\n", page.read_text(encoding="utf-8"))
    assert match, "no data in the page"
    return json.loads(match.group(1))


def test_reference_is_the_upright_closest_to_400() -> None:
    bold, regular, italic = (
        TTFont(FONTS / n)
        for n in ("IBMPlexSans-Bold.ttf", "IBMPlexSans-Regular.ttf", "SourceSans3-It.otf")
    )
    assert reference_index([bold, regular, italic]) == 1
    assert reference_index([italic]) == 0


def test_reference_prefers_the_upright_variable_font() -> None:
    fonts = [TTFont(FONTS / "SourceSans3-Regular.otf"), TTFont(VF)]
    assert reference_index(fonts) == 1


def test_blocks_skip_spaces_and_controls() -> None:
    blocks = unicode_blocks(TTFont(PLEX[0]))
    basic = next(b for b in blocks if b["name"] == "Basic Latin")
    cps = [cp for cp, _ in basic["chars"]]
    assert 0x41 in cps and 0x20 not in cps
    assert [0x61, "a"] in basic["chars"]


def test_features_have_names_and_samples() -> None:
    features = {f["tag"]: f for f in layout_features(TTFont(PLEX[0]))}
    assert features["frac"]["sample"].startswith("1/2")
    assert features["frac"]["name"] == "Fractions"
    assert "mark" not in features and "ccmp" not in features
    # A stylistic set keeps the name the font gives it.
    assert features["ss01"]["label"]


def test_anchors_and_components() -> None:
    font = TTFont(PLEX[0])
    anchors = mark_anchors(font)
    assert any(label.startswith("top") for label, _x, _y in anchors["a"])
    glyphs = {g["n"]: g for g in outlines(font)["glyphs"]}
    assert [c[0] for c in glyphs["Aacute"]["k"]] == ["A", "acute.case"]
    a = glyphs["a"]
    assert a["u"] == [0x61] and a["c"]
    # Points: x, y, segment type (None off the curve), smooth flag.
    assert all(len(p) == 4 for contour in a["c"] for p in contour)
    assert any(p[2] is None for contour in a["c"] for p in contour)


def test_variable_outlines_have_one_entry_per_sample() -> None:
    data = outlines(TTFont(VF))
    assert data["axis"] == "wght"
    assert data["samples"][0] == 200 and data["samples"][-1] == 900
    g = next(g for g in data["glyphs"] if g["n"] == "g")
    points = sum(len(c) for c in g["c"])
    assert len(g["v"]) == len(data["samples"])
    assert all(len(flat) == 2 * points for _w, flat in g["v"])
    # Heavier is wider.
    assert g["v"][-1][0] > g["v"][0][0]


def test_specimen_data_without_glyph_view_or_languages() -> None:
    fonts = [(TTFont(p), p) for p in PLEX]
    data = specimen_data(
        fonts, sample_text="Hamburgefonstiv", glyph_view=False, with_languages=False
    )
    assert data["family"] == "IBM Plex Sans"
    assert [f["style"] for f in data["fonts"]] == ["Regular", "Bold"]
    assert data["settings"]["sample"] == "Hamburgefonstiv"
    assert "outlines" not in data and data["languages"] == {}


def test_specimen_data_needs_a_font() -> None:
    with pytest.raises(ValueError):
        specimen_data([])


def test_web_specimen(tmp_path: Path) -> None:
    page = build_web_specimen(PLEX, tmp_path / "plex", WebSpecimenOptions(languages=False))
    assert page == tmp_path / "plex" / "index.html"
    data = _embedded(page)
    assert [f["woff2"] for f in data["fonts"]] == [
        "fonts/IBMPlexSans-Regular.woff2",
        "fonts/IBMPlexSans-Bold.woff2",
    ]
    for entry in data["fonts"]:
        woff2 = TTFont(tmp_path / "plex" / entry["woff2"])
        assert woff2.flavor == "woff2"
    assert data["outlines"]["glyphs"]
    assert data["generator"].startswith("foundrytools-cli ")
    # The outlines of the reference font are in the page, those of the other style in a file.
    assert "outlines" not in data["fonts"][data["reference"]]
    assert data["fonts"][1]["outlines"] == "outlines/f1.js"
    script = (tmp_path / "plex" / "outlines" / "f1.js").read_text(encoding="utf-8")
    assert script.startswith('ftspecOutlines("f1",{')
    bold = json.loads(script[len('ftspecOutlines("f1",') : script.rindex(")")])
    regular = {g["n"]: g for g in data["outlines"]["glyphs"]}
    heavier = {g["n"]: g for g in bold["glyphs"]}
    assert heavier["a"]["c"] and heavier["a"]["c"] != regular["a"]["c"]
    # The sources are untouched.
    assert TTFont(PLEX[0]).flavor is None


def test_web_specimen_without_glyph_view_drops_old_outlines(tmp_path: Path) -> None:
    build_web_specimen(PLEX, tmp_path, WebSpecimenOptions(languages=False))
    assert (tmp_path / "outlines" / "f1.js").is_file()
    page = build_web_specimen(PLEX, tmp_path, WebSpecimenOptions(languages=False, glyph_view=False))
    assert not (tmp_path / "outlines").exists()
    assert all("outlines" not in f for f in _embedded(page)["fonts"])


def test_web_specimen_obfuscated_and_subset(tmp_path: Path) -> None:
    options = WebSpecimenOptions(
        subset=True, obfuscate_names=True, glyph_view=False, languages=False
    )
    page = build_web_specimen(PLEX[:1], tmp_path, options)
    data = _embedded(page)
    woff2 = TTFont(tmp_path / data["fonts"][0]["woff2"])
    assert woff2["name"].getName(1, 3, 1, 0x409) is None
    assert "IBMPlex" not in data["fonts"][0]["file"]
    # Only what the page shows, and what its features reach.
    assert woff2["maxp"].numGlyphs <= TTFont(PLEX[0])["maxp"].numGlyphs
    assert "outlines" not in data


def test_page_cannot_be_closed_by_a_name() -> None:
    html = page_html({"family": "</script><b>x</b>", "fonts": []})
    assert "</script><b>" not in html


def test_groups_by_family_or_font() -> None:
    fonts = [Font(p) for p in (*PLEX, VF)]
    try:
        assert [(n, len(m)) for n, m in specimen_groups(fonts)] == [
            ("IBM-Plex-Sans", 2),
            ("SourceSans3VF", 1),
        ]
        assert [n for n, _ in specimen_groups(fonts, per_font=True)] == [
            "IBMPlexSans-Regular",
            "IBMPlexSans-Bold",
            "SourceSans3VF-Upright",
        ]
        twice = specimen_groups([fonts[0], fonts[0]], per_font=True)
        assert [n for n, _ in twice] == ["IBMPlexSans-Regular", "IBMPlexSans-Regular-2"]
    finally:
        for font in fonts:
            font.close()


def test_safe_name() -> None:
    assert safe_name("Source Sans 3") == "Source-Sans-3"
    assert safe_name("Ünïcode/../x") == "n-code-..-x"
    assert safe_name("***") == "font"


def test_languages_with_hyperglot() -> None:
    pytest.importorskip("hyperglot")
    from foundrytools_cli.lib.specimen.data import languages

    found = languages(PLEX[0])
    assert "English" in found.get("Latin", [])


def test_languages_read_a_copy(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    pytest.importorskip("hyperglot")
    from hyperglot import checker  # pylint: disable=import-outside-toplevel

    font = tmp_path / PLEX[0].name
    font.write_bytes(PLEX[0].read_bytes())
    seen: list[str] = []
    real = checker.FontChecker

    def spy(fontpath: str) -> Any:
        seen.append(fontpath)
        return real(fontpath)

    monkeypatch.setattr(checker, "FontChecker", spy)
    found = languages(font)
    assert found and "Latin" in found
    # Hyperglot never opens the font itself (HarfBuzz maps the file it reads, and Windows
    # would then refuse to save over it), and its copy is gone.
    assert seen and Path(seen[0]) != font and not Path(seen[0]).exists()
