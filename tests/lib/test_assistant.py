"""Tests for the data model and naming logic of ``ftcli assistant``."""

import json
import shutil
from pathlib import Path

import pytest

from foundrytools_cli.lib import Font
from foundrytools_cli.lib.app import assistant_commit
from foundrytools_cli.lib.assistant.fonts_data import (
    SOURCE_FILE_NAME,
    FontRow,
    match_style_words,
    read_fonts_data,
    recalc_row,
    resolve_file_name,
    row_from_font,
    write_fonts_data,
)
from foundrytools_cli.lib.assistant.naming import (
    FontInfo,
    NamingOptions,
    build_names,
    postscript_safe,
)
from foundrytools_cli.lib.assistant.styles_mapping import StylesMapping

MAPPING = StylesMapping()
INFO = FontInfo(font_revision=1.5, vendor_id="ACME", manufacturer="Acme Type", year_created="2020")


def make_row(
    family: str = "My Font",
    weight: int = 400,
    width: int = 5,
    italic: bool = False,
    oblique: bool = False,
) -> FontRow:
    row = FontRow(
        file_name="f.otf",
        family_name=family,
        is_bold=False,
        is_italic=False,
        is_oblique=False,
        us_width_class=width,
        wdt=MAPPING.width_words(width)[0],
        width=MAPPING.width_words(width)[1],
        us_weight_class=weight,
        wgt=MAPPING.weight_words(weight)[0],
        weight=MAPPING.weight_words(weight)[1],
        slp="",
        slope="",
    )
    row.set_italic(italic, MAPPING)
    row.set_oblique(oblique, MAPPING)
    return row


# Style words recognition ------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("string", "family", "weight", "width", "italic", "oblique"),
    [
        ("MyFont-ExtraBoldCondensed", "MyFont", 800, 3, False, False),
        ("MyFont-BoldItalic", "MyFont", 700, None, True, False),
        ("MyFont-ThinCondensedItalic", "MyFont", 250, 3, True, False),
        ("MyFont-BlackOblique", "MyFont", 900, None, False, True),
        ("MyFont-XBdCn", "MyFont", 800, 3, False, False),
        ("MyFont-SemiCondensed", "MyFont", None, 4, False, False),
        ("MyFont-ExpandedItalic", "MyFont", None, 7, True, False),
        ("MyFont-UltraCondensedBold", "MyFont", 700, 1, False, False),
        ("myfont-extrabolditalic", "myfont", 800, None, True, False),
        ("MYFONT-BOLD", "MyFont", 700, None, False, False),
        ("My Font SemiBold It", "My Font", 600, None, True, False),
        # Short words are not matched inside longer ones ("Ext" in "ExtraBlack").
        ("MyFont-ExtraBlack", "MyFont", 900, None, False, False),
        # Style words in the family name are ignored.
        ("Blackletter-Bold", "Blackletter", 700, None, False, False),
        ("Highlight Light", "Highlight", 300, None, False, False),
        # The family name in the data differs from the one in the string.
        ("Highlight-Light", "Other Name", 300, None, False, False),
    ],
)
def test_match_style_words(
    string: str, family: str, weight: int, width: int, italic: bool, oblique: bool
) -> None:
    match = match_style_words(string, MAPPING, family)
    assert (match.weight_class, match.width_class, match.italic, match.oblique) == (
        weight,
        width,
        italic,
        oblique,
    )


# Names ------------------------------------------------------------------------------------------


def test_regular() -> None:
    names = build_names(make_row(), INFO, NamingOptions())
    assert names.names == {
        1: "My Font Regular",
        2: "Regular",
        3: "1.500;ACME;MyFont-Regular",
        4: "My Font Regular",
        5: "Version 1.500",
        6: "MyFont-Regular",
        16: "My Font",
        17: "Regular",
    }
    assert (names.is_bold, names.is_italic, names.is_oblique) == (False, False, False)


def test_linked_bold_italic() -> None:
    row = make_row(weight=700, italic=True)
    names = build_names(row, INFO, NamingOptions(linked_styles=(400, 700)))
    assert names.names[1] == "My Font"
    assert names.names[2] == "Bold Italic"
    assert names.names[4] == "My Font Bold Italic"
    assert names.names[17] == "Bold Italic"
    assert names.is_bold and names.is_italic


def test_linked_styles_keep_family_words() -> None:
    # The weight word is removed from nameID 1, not from the family name.
    row = make_row(family="Highlight", weight=300)
    names = build_names(row, INFO, NamingOptions(linked_styles=(300, 600)))
    assert names.names[1] == "Highlight"
    names = build_names(row, INFO, NamingOptions(shorten_weight={1}))
    assert names.names[1] == "Highlight Lt"


def test_elidable_weight_with_slope() -> None:
    names = build_names(make_row(italic=True), INFO, NamingOptions())
    assert names.names[17] == "Italic"
    assert names.names[6] == "MyFont-Italic"
    assert names.names[2] == "Italic"


def test_width_and_super_family() -> None:
    row = make_row(weight=500, width=3)
    names = build_names(row, INFO, NamingOptions())
    assert names.names[16] == "My Font Condensed"
    assert names.names[17] == "Medium"
    assert names.names[6] == "MyFontCondensed-Medium"
    names = build_names(row, INFO, NamingOptions(super_family=True))
    assert names.names[16] == "My Font"
    assert names.names[17] == "Condensed Medium"
    assert names.names[6] == "MyFont-CondensedMedium"


def test_oblique_not_italic() -> None:
    row = make_row(oblique=True)
    names = build_names(row, INFO, NamingOptions())
    assert names.is_italic and names.is_oblique
    assert names.names[2] == "Italic"
    names = build_names(row, INFO, NamingOptions(oblique_not_italic=True))
    assert not names.is_italic and names.is_oblique
    assert names.names[1] == "My Font Regular Oblique"
    assert names.names[2] == "Regular"


def test_auto_shorten() -> None:
    row = make_row(family="A Very Long Family", weight=800, width=2, italic=True)
    names = build_names(row, INFO, NamingOptions())
    assert len(names.names[1]) <= 27
    assert len(names.names[4]) <= 31
    assert len(names.names[6]) <= 29
    names = build_names(row, INFO, NamingOptions(auto_shorten=False))
    assert names.names[6] == "AVeryLongFamilyExtraCondensed-ExtraBoldItalic"
    assert any("nameID 6" in w for w in names.warnings)


def test_explicit_shortenings() -> None:
    row = make_row(weight=600, width=3, italic=True)
    options = NamingOptions(shorten_width={16}, shorten_weight={17}, shorten_slope={17})
    names = build_names(row, INFO, options)
    assert names.names[16] == "My Font Cn"
    assert names.names[17] == "SBd It"


def test_postscript_name_is_valid() -> None:
    assert postscript_safe("Café (Text) [x]/%") == "CafTextx"
    row = make_row(family="Café Grotesk")
    assert build_names(row, INFO, NamingOptions()).names[6] == "CafGrotesk-Regular"


def test_unique_id_and_version() -> None:
    info = FontInfo(font_revision=10.25, vendor_id="ACME", version_suffix="; ttfautohint")
    names = build_names(make_row(), info, NamingOptions(alt_uid=True))
    assert names.names[3] == "ACME: My Font-Regular: "
    assert names.names[5] == "Version 10.250; ttfautohint"


def test_excluded_names() -> None:
    info = FontInfo(font_revision=1.0, postscript_name="Old-PS")
    names = build_names(make_row(), info, NamingOptions(exclude_name_ids={1, 6}))
    assert 1 not in names.names and 6 not in names.names
    assert names.names[3] == "1.000;;Old-PS"


# Files ------------------------------------------------------------------------------------------


def test_styles_mapping_round_trip(tmp_path: Path) -> None:
    file = tmp_path / "ftCLI_files" / "styles_mapping.json"
    mapping = StylesMapping()
    mapping.weights[450] = ("Regular", "Rg")  # words are sorted short-first on load
    mapping.save(file)
    loaded = StylesMapping.load(file)
    assert loaded.weights[450] == ("Rg", "Regular")
    assert loaded.widths == mapping.widths
    assert json.loads(file.read_text())["italics"] == ["It", "Italic"]


def test_fonts_data_round_trip_utf8(tmp_path: Path) -> None:
    file = tmp_path / "fonts_data.csv"
    rows = [make_row(family="Ünïcödé Ж", italic=True)]
    write_fonts_data(file, rows)
    assert read_fonts_data(file) == rows


def test_legacy_relative_paths(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    root = tmp_path / "fonts"
    root.mkdir()
    font = root / "a.ttf"
    font.touch()
    assert resolve_file_name("a.ttf", root) == font
    # FoundryTools-CLI 1.x stored paths relative to the working directory.
    monkeypatch.chdir(tmp_path)
    assert resolve_file_name("fonts/a.ttf", root) == font


def test_set_slope_flags_update_words() -> None:
    row = make_row()
    row.set_italic(True, MAPPING)
    assert (row.slp, row.slope) == ("It", "Italic")
    row.set_oblique(True, MAPPING)
    assert (row.slp, row.slope) == ("Obl", "Oblique")
    row.set_oblique(False, MAPPING)
    row.set_italic(False, MAPPING)
    assert (row.slp, row.slope) == ("", "")


def test_recalc_from_file_name(tmp_path: Path, fonts_dir: Path) -> None:
    path = tmp_path / "IBMPlexSans-SemiCondensedBoldItalic.ttf"
    shutil.copy(fonts_dir / "IBMPlexSans-Regular.ttf", path)
    with Font(path) as font:
        row = row_from_font(font, MAPPING, tmp_path)
        assert row.file_name == path.name
        recalc_row(row, font, MAPPING, SOURCE_FILE_NAME)
    assert (row.us_weight_class, row.us_width_class) == (700, 4)
    assert (row.wgt, row.weight, row.wdt, row.width) == ("Bd", "Bold", "SCn", "SemiCondensed")
    assert row.is_italic and row.slope == "Italic"


# Commit -----------------------------------------------------------------------------------------


@pytest.mark.parametrize("fixture", ["ttf_path", "otf_path"])
def test_commit(fixture: str, request: pytest.FixtureRequest) -> None:
    path: Path = request.getfixturevalue(fixture)
    with Font(path) as font:
        font.t_os_2.fs_selection.oblique = True
        row = row_from_font(font, MAPPING, path.parent)
        row.family_name = "My Font"
        row.set_oblique(False, MAPPING)
        row.set_italic(True, MAPPING)
        row.us_weight_class = 700
        row.wgt, row.weight = MAPPING.weight_words(700)
        options = NamingOptions(linked_styles=(400, 700), cff=True)
        modified, _ = assistant_commit.run(font, row, options)
        assert modified
        # The oblique bit is cleared when the data says so.
        assert not font.flags.is_oblique
        assert font.flags.is_bold and font.flags.is_italic and not font.flags.is_regular
        assert font.t_os_2.weight_class == 700
        name = font.t_name.table
        assert name.getName(1, 3, 1, 0x409).toUnicode() == "My Font"
        assert name.getName(2, 3, 1, 0x409).toUnicode() == "Bold Italic"
        assert name.getName(6, 3, 1, 0x409).toUnicode() == "MyFont-BoldItalic"
        # nameID 16 and 17 equal nameID 1 and 2, so they're removed.
        assert name.getName(16, 3, 1, 0x409) is None
        assert name.getName(17, 3, 1, 0x409) is None
        if font.is_ps:
            assert font.t_cff_.table.cff.fontNames == ["MyFont-BoldItalic"]
            assert font.t_cff_.top_dict.FamilyName == "My Font"
        font.save(path)

    with Font(path) as font:
        modified, _ = assistant_commit.run(font, row, options)
        assert not modified
