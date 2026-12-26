"""Tests for the data model and naming logic of ``ftcli assistant``."""

import csv
import itertools
import json
import re
import shutil
from pathlib import Path
from typing import Any

import pytest

from foundrytools_cli.lib import Font
from foundrytools_cli.lib.app import assistant_commit
from foundrytools_cli.lib.assistant.fonts_data import (
    FIELD_NAMES,
    SOURCE_FILE_NAME,
    FontRow,
    FontsDataError,
    StyleMatch,
    match_style_words,
    read_fonts_data,
    recalc_row,
    resolve_file_name,
    row_from_font,
    write_fonts_data,
)
from foundrytools_cli.lib.assistant.naming import (
    DEFAULT_LINKED_STYLES,
    FontInfo,
    NamingOptions,
    build_names,
    built_postscript_name_error,
    find_similar_names,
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
        ("MyFont-Ultra", "MyFont", 950, None, False, False),
        # Style words written as separate words.
        ("My Font Extra Bold", "My Font", 800, None, False, False),
        ("My Font Extra Light Italic", "My Font", 275, None, True, False),
        ("My Font Semi Bold Italic", "My Font", 600, None, True, False),
        ("MyFont-Semi-Bold", "MyFont", 600, None, False, False),
        ("my_font_extra_bolditalic", "My Font", 800, None, True, False),
        ("My Font Extra Condensed Extra Bold", "My Font", 800, 2, False, False),
        # Style words in the family name are ignored.
        ("Blackletter-Bold", "Blackletter", 700, None, False, False),
        ("Highlight Light", "Highlight", 300, None, False, False),
        # Nothing is recognized when some of the style is not in the mapping.
        ("MyFont-ExtraBlack", "MyFont", None, None, False, False),
        ("MyFont-DemiBold", "MyFont", None, None, False, False),
        ("My Font Alt Bold Italic", "My Font", None, None, False, False),
        ("My Font Highlight", "My Font", None, None, False, False),
        ("My Font Bold", "Other Name", None, None, False, False),
        # The style of a PostScript name is what follows the dash.
        ("Highlight-Light", "Other Name", 300, None, False, False),
        ("MyFontPro-Semi-Bold", "My Font", 600, None, False, False),
        ("MyFontPro-DemiBold", "My Font", None, None, False, False),
        ("My Font Demi-Bold", "My Font", None, None, False, False),
        # Two weights are no weight.
        ("My Font Light Bold", "My Font", None, None, False, False),
        ("My Font Ultra Light Condensed", "My Font", None, 3, False, False),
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


def spellings(words: list[str]) -> set[str]:
    """The ways a style can be written: glued, or with its words separated."""
    glued = " ".join(words)
    split = re.sub(r"(?<=[a-z])(?=[A-Z])", " ", glued)
    forms = {glued, split, split.replace(" ", "-"), split.replace(" ", "_"), "".join(words)}
    return forms | {f.lower() for f in forms} | {f.upper() for f in forms}


@pytest.mark.parametrize("weight_first", [True, False])
def test_match_style_words_every_spelling(weight_first: bool) -> None:
    """Every weight and width of the mapping is recognized however it is written."""
    wrong = []
    for (weight, (_, wgt)), (width, (_, wdt)) in itertools.product(
        MAPPING.weights.items(), MAPPING.widths.items()
    ):
        words = [wgt, wdt] if weight_first else [wdt, wgt]
        if words in (["Ultra", "Condensed"], ["Ultra", "Expanded"]):
            continue  # The same string as the widths UltraCondensed and UltraExpanded
        for style in spellings([*words, "Italic"]):
            match = match_style_words(f"My Font {style}", MAPPING, "My Font")
            if (match.weight_class, match.width_class, match.italic) != (weight, width, True):
                wrong.append(style)
    assert wrong == []


def test_match_style_words_mapping_with_separators() -> None:
    """The words of the mapping may have separators too, whatever the string has."""
    mapping = StylesMapping()
    mapping.weights[800] = ("X Bold", "Extra-Bold")
    for style in ("ExtraBold", "Extra Bold", "Extra-Bold", "XBold", "X Bold"):
        assert match_style_words(f"MyFont {style}", mapping, "MyFont").weight_class == 800


def test_match_style_words_custom_mapping() -> None:
    """Only the mapping says what the styles are."""
    mapping = StylesMapping(
        weights={400: ("Nm", "Normale"), 600: ("DBd", "DemiBold"), 700: ("Nr", "Nero")},
        widths={3: ("Str", "Stretto"), 5: ("Std", "Standard")},
        italic=("Cors", "Corsivo"),
    )
    match = match_style_words("My Font Stretto Demi Bold Corsivo", mapping, "My Font")
    assert (match.weight_class, match.width_class, match.italic) == (600, 3, True)
    assert match_style_words("My Font Bold", mapping, "My Font") == StyleMatch()


def test_match_style_words_word_inside_another() -> None:
    """The longest word wins: with a width named Extra, Extra Bold is still a weight."""
    mapping = StylesMapping()
    mapping.widths[8] = ("Ex", "Extra")
    match = match_style_words("My Font Extra Bold", mapping, "My Font")
    assert (match.weight_class, match.width_class) == (800, None)
    match = match_style_words("My Font Extra Light Extra", mapping, "My Font")
    assert (match.weight_class, match.width_class) == (275, 8)


# Names ------------------------------------------------------------------------------------------


def test_regular() -> None:
    names = build_names(make_row(), INFO, NamingOptions())
    assert names.names == {
        1: "My Font",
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


def test_default_links_regular_and_bold() -> None:
    assert NamingOptions().linked_styles == DEFAULT_LINKED_STYLES == (400, 700)
    regular = build_names(make_row(), INFO, NamingOptions())
    bold = build_names(make_row(weight=700, italic=True), INFO, NamingOptions())
    light = build_names(make_row(weight=300), INFO, NamingOptions())
    assert (regular.names[1], regular.names[2], regular.is_bold) == ("My Font", "Regular", False)
    assert (bold.names[1], bold.names[2], bold.is_bold) == ("My Font", "Bold Italic", True)
    assert (light.names[1], light.names[2]) == ("My Font Light", "Regular")


def test_no_linked_styles_keeps_the_weight_in_family_names() -> None:
    options = NamingOptions(linked_styles=None)
    regular = build_names(make_row(), INFO, options)
    bold = build_names(make_row(weight=700), INFO, options)
    assert (regular.names[1], regular.names[2]) == ("My Font Regular", "Regular")
    assert (bold.names[1], bold.names[2], bold.is_bold) == ("My Font Bold", "Regular", False)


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
    assert names.names[1] == "My Font Oblique"
    assert names.names[2] == "Regular"
    names = build_names(row, INFO, NamingOptions(oblique_not_italic=True, linked_styles=None))
    assert names.names[1] == "My Font Regular Oblique"


def test_auto_shorten() -> None:
    row = make_row(family="A Very Long Family", weight=800, width=2, italic=True)
    names = build_names(row, INFO, NamingOptions())
    assert names.names[1] == "A Very Long Family XCn XBd"
    assert names.names[4] == "A Very Long Family XCn XBd Italic"
    # A PostScript name can have 63 characters.
    assert names.names[6] == "AVeryLongFamilyExtraCondensed-ExtraBoldItalic"
    assert names.warnings == []
    names = build_names(row, INFO, NamingOptions(auto_shorten=False))
    assert names.names[1] == "A Very Long Family ExtraCondensed ExtraBold"
    assert [w.split(" is ")[0] for w in names.warnings] == ["nameID 1", "nameID 4"]


@pytest.mark.parametrize(
    ("family", "weight", "expected"),
    [
        # 27 to 31 characters fit in nameID 1; Italic doesn't count in nameID 4.
        ("Inter", 275, ("Inter Condensed ExtraLight", "Inter Condensed ExtraLight Italic")),
        ("IBM Plex Sans", 500, ("IBM Plex Sans Condensed Medium",) * 2),
        # The short slope would make nameID 4 longer, as it counts: only the weight is shortened.
        ("IBM Plex Sans", 275, ("IBM Plex Sans Condensed XLt",) * 2),
    ],
)
def test_length_limits(family: str, weight: int, expected: tuple[str, str]) -> None:
    names = build_names(
        make_row(family=family, weight=weight, width=3, italic=True), INFO, NamingOptions()
    )
    assert names.names[1] == expected[0]
    assert names.names[4] == f"{expected[1].removesuffix(' Italic')} Italic"
    assert names.warnings == []


def test_postscript_name_over_63_characters() -> None:
    names = build_names(make_row(family="A" * 55, weight=275), INFO, NamingOptions())
    assert names.names[6] == "A" * 55 + "-XLt"
    assert built_postscript_name_error(names.names) is None
    names = build_names(make_row(family="A" * 62, weight=275), INFO, NamingOptions())
    assert any("nameID 6 is 66 characters" in w for w in names.warnings)
    assert "1 to 63" in str(built_postscript_name_error(names.names))


def test_postscript_name_characters() -> None:
    names = build_names(make_row(family="Café (Text) No. 1é"), INFO, NamingOptions())
    assert names.names[6] == "CafeTextNo1e-Regular"
    assert any("plain letters (é as e)" in w for w in names.warnings)
    assert any("leaves out" in w and "(( ))" in w for w in names.warnings)
    # Spaces and separators are left out without a warning, and an excluded name has none.
    assert build_names(make_row(family="A-B: C"), INFO, NamingOptions()).warnings == []
    options = NamingOptions(exclude_name_ids={6})
    assert build_names(make_row(family="Café"), INFO, options).warnings == []
    # Nothing of the family name is left.
    names = build_names(make_row(family="Ж"), INFO, NamingOptions())
    assert "family name" in str(built_postscript_name_error(names.names))


def test_cff_names_have_plain_letters(fonts_dir: Path, tmp_path: Path) -> None:
    with Font(fonts_dir / "IBMPlexSans-Regular.otf") as font:
        row = row_from_font(font, MAPPING, fonts_dir)
        row.family_name = "Łódź"
        assistant_commit.run(font, row, NamingOptions(cff=True))
        font.save(tmp_path / "font.otf")
    with Font(tmp_path / "font.otf") as font:
        assert font.t_name.get_debug_name(6) == "Lodz-Regular"
        assert font.t_name.table.getName(4, 3, 1, 0x409).toUnicode() == "Łódź Regular"
        assert font.t_cff_.top_dict.FullName == "Lodz Regular"
        assert font.t_cff_.top_dict.FamilyName == "Lodz"
        row.family_name = "Ж Sans"
        with pytest.raises(ValueError, match="CFF FullName.*Ж"):
            assistant_commit.run(font, row, NamingOptions(cff=True))


def test_similar_names() -> None:
    rows = [make_row(family="IBM Plex Sans", weight=w, width=2) for w in (800, 275, 400, 700)]
    for i, row in enumerate(rows):
        row.file_name = f"{i}.ttf"
    # "IBM Plex Sans ExtraCondensed Ex", then "traBold" and "traLight".
    (message,) = find_similar_names(rows, NamingOptions())
    assert "'IBM Plex Sans ExtraCondensed Ex'" in message and "0.ttf, 1.ttf" in message
    assert find_similar_names(rows, NamingOptions(shorten_width={16})) == []


def test_explicit_shortenings() -> None:
    row = make_row(weight=600, width=3, italic=True)
    options = NamingOptions(shorten_width={16}, shorten_weight={17}, shorten_slope={17})
    names = build_names(row, INFO, options)
    assert names.names[16] == "My Font Cn"
    assert names.names[17] == "SBd It"


def test_postscript_name_is_valid() -> None:
    assert postscript_safe("Café (Text) [x]/%") == "CafeTextx"
    row = make_row(family="Café Grotesk")
    assert build_names(row, INFO, NamingOptions()).names[6] == "CafeGrotesk-Regular"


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


def write_legacy_csv(file: Path, rows: list[FontRow]) -> None:
    """Writes a fonts_data.csv as FoundryTools-CLI 1.x to 3.0 did."""
    with open(file, "w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=FIELD_NAMES)
        writer.writeheader()
        writer.writerows(
            {k: int(v) if isinstance(v, bool) else v for k, v in row.to_dict().items()}
            for row in rows
        )


def test_fonts_data_round_trip_utf8(tmp_path: Path) -> None:
    file = tmp_path / "fonts_data.json"
    rows = [make_row(family="Ünïcödé Ж", italic=True)]
    write_fonts_data(file, rows)
    assert read_fonts_data(file) == rows
    data = json.loads(file.read_text(encoding="utf-8"))
    assert data["version"] == 1
    assert data["fonts"][0]["is_italic"] is True
    assert data["fonts"][0]["us_weight_class"] == rows[0].us_weight_class
    assert "Ünïcödé Ж" in file.read_text(encoding="utf-8")


def test_fonts_data_reads_legacy_csv(tmp_path: Path) -> None:
    rows = [make_row(family="Ünïcödé Ж", italic=True), make_row()]
    rows[1].selected = False
    file = tmp_path / "fonts_data.csv"
    write_legacy_csv(file, rows)
    assert read_fonts_data(file) == rows


@pytest.mark.parametrize(
    ("content", "message"),
    [
        ("{", "not valid JSON"),
        ("[]", "'fonts' list"),
        ('{"fonts": []}', "unsupported version None"),
        ('{"version": 2, "fonts": []}', "unsupported version 2"),
        ('{"version": 1, "fonts": [1]}', "expected an object"),
    ],
)
def test_fonts_data_invalid_json(tmp_path: Path, content: str, message: str) -> None:
    file = tmp_path / "fonts_data.json"
    file.write_text(content, encoding="utf-8")
    with pytest.raises(FontsDataError, match=message):
        read_fonts_data(file)


@pytest.mark.parametrize(
    ("key", "value", "message"),
    [
        ("is_bold", 1, "true or false"),
        ("us_weight_class", True, "an integer"),
        ("us_weight_class", "400", "an integer"),
        ("family_name", None, "a string"),
    ],
)
def test_fonts_data_checks_types(tmp_path: Path, key: str, value: object, message: str) -> None:
    file = tmp_path / "fonts_data.json"
    write_fonts_data(file, [make_row()])
    data = json.loads(file.read_text(encoding="utf-8"))
    data["fonts"][0][key] = value
    file.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(FontsDataError, match=f"{key}.*{message}"):
        read_fonts_data(file)


def test_fonts_data_optional_keys(tmp_path: Path) -> None:
    file = tmp_path / "fonts_data.json"
    write_fonts_data(file, [make_row()])
    data = json.loads(file.read_text(encoding="utf-8"))
    for key in ("selected", "opt", "optical"):
        del data["fonts"][0][key]
    file.write_text(json.dumps(data), encoding="utf-8")
    (row,) = read_fonts_data(file)
    assert row.selected and (row.opt, row.optical) == ("", "")
    del data["fonts"][0]["family_name"]
    file.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(FontsDataError, match="missing 'family_name'"):
        read_fonts_data(file)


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


@pytest.mark.parametrize(
    ("file_name", "family", "weight"),
    [
        # The family name of the row was changed, that of the font is in the file name.
        ("IBM Plex Sans SemiBold.ttf", "New Name", 600),
        # The style is not in the mapping: the weight is that of the font.
        ("IBMPlexSans-DemiBold.ttf", "IBM Plex Sans", 400),
    ],
)
def test_recalc_family_and_unknown_style(
    tmp_path: Path, fonts_dir: Path, file_name: str, family: str, weight: int
) -> None:
    path = tmp_path / file_name
    shutil.copy(fonts_dir / "IBMPlexSans-Regular.ttf", path)
    with Font(path) as font:
        row = row_from_font(font, MAPPING, tmp_path)
        row.family_name = family
        recalc_row(row, font, MAPPING, SOURCE_FILE_NAME)
    assert (row.family_name, row.us_weight_class) == (family, weight)


# Commit -----------------------------------------------------------------------------------------


def test_commit_refuses_an_invalid_postscript_name(fonts_dir: Path) -> None:
    with Font(fonts_dir / "IBMPlexSans-Regular.ttf") as font:
        row = row_from_font(font, MAPPING, fonts_dir)
        row.family_name = "A" * 70
        with pytest.raises(ValueError, match="1 to 63"):
            assistant_commit.run(font, row, NamingOptions())
        assert not font.t_name.is_modified and not font.t_os_2.is_modified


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


# Optical sizes ----------------------------------------------------------------------------------


def optical_row(weight: int = 900, optical: str = "", italic: bool = False) -> FontRow:
    row = make_row(family="Tribune", weight=weight, italic=italic)
    row.set_optical(optical, MAPPING)
    return row


@pytest.mark.parametrize(
    ("string", "weight", "optical", "italic"),
    [
        ("TribuneVariable-BlackCaptionItalic", 900, "Caption", True),
        ("TribuneVariable-ExtraLightDisplay", 275, "Display", False),
        ("TribuneVariable-Headline", None, "Headline", False),
        ("TribuneVariable-Black", 900, None, False),
        ("tribunevariable-boldsubheaditalic", 700, "Subhead", True),
    ],
)
def test_match_optical_size(string: str, weight: int, optical: str, italic: bool) -> None:
    match = match_style_words(string, MAPPING, "Tribune Variable")
    assert match.weight_class == weight
    assert match.italic == italic
    found = None if match.optical is None else MAPPING.optical_sizes[match.optical][1]
    assert found == optical


def test_optical_size_in_family() -> None:
    names = build_names(optical_row(optical="Caption", italic=True), INFO, NamingOptions()).names
    assert names[1] == "Tribune Caption Black"
    assert names[2] == "Italic"
    assert names[4] == "Tribune Caption Black Italic"
    assert names[6] == "TribuneCaption-BlackItalic"
    assert names[16] == "Tribune Caption"
    assert names[17] == "Black Italic"


def test_optical_size_super_family_and_shortening() -> None:
    row = optical_row(optical="Caption")
    names = build_names(row, INFO, NamingOptions(super_family=True)).names
    assert names[16] == "Tribune"
    assert names[17] == "Caption Black"
    assert names[6] == "Tribune-CaptionBlack"
    names = build_names(row, INFO, NamingOptions(shorten_optical={6, 16})).names
    assert names[6] == "TribuneCapt-Black"
    assert names[16] == "Tribune Capt"


def test_elidable_optical_size() -> None:
    def family(optical: str, **options: Any) -> str:
        names = build_names(optical_row(optical=optical), INFO, NamingOptions(**options)).names
        return names.get(16, names[1])

    # By default every optical size is in the names: only a font without one has no word.
    assert family("") == "Tribune"
    assert family("Text") == "Tribune Text"
    assert family("Text", optical_elidable="Text") == "Tribune"
    assert family("Text", optical_elidable="Text", keep_optical_elidable=True) == "Tribune Text"


def test_name_collisions() -> None:
    from foundrytools_cli.lib.assistant.naming import find_name_collisions

    rows = [optical_row(), optical_row(), optical_row(optical="Caption")]
    for i, row in enumerate(rows):
        row.file_name = f"{i}.ttf"
    collisions = find_name_collisions(rows, NamingOptions())
    assert len(collisions) == 2  # PostScript name and family/subfamily
    assert all("0.ttf, 1.ttf" in c for c in collisions)
    rows[1].set_optical("Display", MAPPING)
    assert find_name_collisions(rows, NamingOptions()) == []


def test_optical_size_from_stat(ttf_path: Path) -> None:
    from fontTools.otlLib.builder import buildStatTable

    with Font(ttf_path) as font:
        assert row_from_font(font, MAPPING, ttf_path.parent).optical == ""
        axes = [
            {"tag": "opsz", "name": "Optical size", "values": [{"value": 8, "name": "Caption"}]}
        ]
        buildStatTable(font.ttfont, axes)
        row = row_from_font(font, MAPPING, ttf_path.parent)
        assert (row.opt, row.optical) == ("Capt", "Caption")
        # An elidable value (the text size) means no optical size word.
        axes[0]["values"] = [{"value": 12, "name": "Text", "flags": 0x2}]
        buildStatTable(font.ttfont, axes)
        assert row_from_font(font, MAPPING, ttf_path.parent).optical == ""


def test_files_without_optical_sizes(tmp_path: Path) -> None:
    mapping_file = tmp_path / "styles_mapping.json"
    StylesMapping().save(mapping_file)
    data = json.loads(mapping_file.read_text())
    del data["optical_sizes"]
    mapping_file.write_text(json.dumps(data))
    assert StylesMapping.load(mapping_file).optical_sizes == MAPPING.optical_sizes

    csv_file = tmp_path / "fonts_data.csv"
    write_legacy_csv(csv_file, [make_row()])
    lines = csv_file.read_text().splitlines()
    csv_file.write_text("\n".join(",".join(line.split(",")[:-2]) for line in lines) + "\n")
    (row,) = read_fonts_data(csv_file)
    assert (row.opt, row.optical) == ("", "")


# WWS bit and nameID 21/22 -----------------------------------------------------------------------


def test_wws_consistent_when_optical_size_in_family() -> None:
    names = build_names(optical_row(optical="Caption"), INFO, NamingOptions())
    assert names.wws_consistent
    assert 21 not in names.names and 22 not in names.names


def test_wws_names_when_optical_size_in_subfamily() -> None:
    row = optical_row(optical="Caption", italic=True)
    row.us_width_class = 3
    row.wdt, row.width = MAPPING.width_words(3)
    names = build_names(row, INFO, NamingOptions(super_family=True))
    assert not names.wws_consistent
    assert names.names[17] == "Condensed Caption Black Italic"
    assert names.names[21] == "Tribune Caption"
    assert names.names[22] == "Condensed Black Italic"
    # The elided text size keeps the names WWS-consistent.
    options = NamingOptions(super_family=True, optical_elidable="Text")
    text = build_names(optical_row(optical="Text"), INFO, options)
    assert text.wws_consistent and 21 not in text.names


@pytest.mark.parametrize("fixture", ["ttf_path", "otf_path"])
def test_commit_wws_bit(fixture: str, request: pytest.FixtureRequest) -> None:
    path: Path = request.getfixturevalue(fixture)
    with Font(path) as font:
        assert font.t_os_2.version >= 4
        row = row_from_font(font, MAPPING, path.parent)
        row.family_name = "Tribune"
        row.set_optical("Caption", MAPPING)

        assistant_commit.run(font, row, NamingOptions(super_family=True))
        assert not font.t_os_2.fs_selection.wws_consistent
        assert font.t_name.get_debug_name(21) == "Tribune Caption"
        assert font.t_name.get_debug_name(22) == "Regular"
        assert font.t_name.get_debug_name(17) == "Caption"

        assistant_commit.run(font, row, NamingOptions())
        assert font.t_os_2.fs_selection.wws_consistent
        assert font.t_name.table.getDebugName(21) is None
        assert font.t_name.table.getDebugName(22) is None
        # The regular weight is linked by default: nameID 16 equals nameID 1 and is removed.
        assert font.t_name.get_debug_name(1) == "Tribune Caption"
        assert font.t_name.table.getDebugName(16) is None


@pytest.mark.parametrize("oblique", [False, True])
def test_commit_os2_version_3(fonts_dir: Path, tmp_path: Path, oblique: bool) -> None:
    # fsSelection bit 9 doesn't exist before OS/2 version 4: commit must not fail on it.
    path = tmp_path / "SourceSans3-Regular.otf"
    shutil.copy(fonts_dir / "SourceSans3-Regular.otf", path)
    with Font(path) as font:
        assert font.t_os_2.version == 3
        row = row_from_font(font, MAPPING, path.parent)
        row.family_name = "Version Three"
        row.set_oblique(oblique, MAPPING)
        modified, name_set = assistant_commit.run(font, row, NamingOptions())
        assert modified
        assert font.t_name.get_debug_name(1) == "Version Three"
        assert font.t_os_2.fs_selection.italic is oblique
        assert any("oblique bit" in w for w in name_set.warnings) is oblique
