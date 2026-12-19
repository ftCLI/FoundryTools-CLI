"""The names of the ``CFF`` table: ``ftcli cff set-names``, ``del-names`` and ``find-replace``."""

from pathlib import Path
from typing import Any

import pytest
from click.testing import CliRunner, Result
from fontTools.cffLib import FDArrayIndex, FDSelect, FontDict
from fontTools.fontBuilder import FontBuilder
from fontTools.pens.t2CharStringPen import T2CharStringPen
from fontTools.ttLib import TTFont

from foundrytools_cli.__main__ import cli
from foundrytools_cli.lib import Font
from foundrytools_cli.lib.constants import MAX_UNIQUE_ID


def _invoke(*args: object) -> Result:
    return CliRunner().invoke(cli, [str(a) for a in args])


def _top_dict(path: Path) -> dict[str, Any]:
    with TTFont(path) as font:
        top_dict = font["CFF "].cff.topDictIndex[0]
        return {k: getattr(top_dict, k) for k in top_dict.rawDict}


def test_the_unique_id_is_set_and_deleted(otf_path: Path) -> None:
    assert "UniqueID" not in _top_dict(otf_path)
    result = _invoke("cff", "set-names", otf_path, "--unique-id", 4012345)
    assert result.exit_code == 0, result.output
    # A number in the font, not the string of the option.
    assert _top_dict(otf_path)["UniqueID"] == 4012345
    # Set again to the same value, the font is not saved again.
    before = otf_path.read_bytes()
    assert _invoke("cff", "set-names", otf_path, "--unique-id", 4012345).exit_code == 0
    assert otf_path.read_bytes() == before
    assert _invoke("cff", "del-names", otf_path, "--unique-id").exit_code == 0
    assert "UniqueID" not in _top_dict(otf_path)


def test_the_unique_id_goes_with_the_names(otf_path: Path) -> None:
    result = _invoke("cff", "set-names", otf_path, "--unique-id", 0, "--weight", "Book")
    assert result.exit_code == 0, result.output
    top_dict = _top_dict(otf_path)
    assert (top_dict["UniqueID"], top_dict["Weight"]) == (0, "Book")


@pytest.mark.parametrize("value", [-1, MAX_UNIQUE_ID + 1, "abc", "1.5"])
def test_the_unique_id_is_validated(otf_path: Path, value: object) -> None:
    before = otf_path.read_bytes()
    assert _invoke("cff", "set-names", otf_path, "--unique-id", value).exit_code == 2
    assert otf_path.read_bytes() == before


@pytest.mark.parametrize("value", [-1, MAX_UNIQUE_ID + 1, "abc", True])
def test_the_table_refuses_a_unique_id_out_of_range(otf_path: Path, value: Any) -> None:
    with Font(otf_path) as font, pytest.raises(ValueError, match="UniqueID must be"):
        font.t_cff_.set_names(UniqueID=value)


def test_the_table_sets_the_unique_id(otf_path: Path) -> None:
    with Font(otf_path) as font:
        assert font.t_cff_.set_names(UniqueID=MAX_UNIQUE_ID) is True
        assert font.t_cff_.top_dict.UniqueID == MAX_UNIQUE_ID
        assert font.t_cff_.set_names(UniqueID=str(MAX_UNIQUE_ID)) is False
        assert font.t_cff_.del_names(UniqueID=True) is True


def _font_name(path: Path) -> str:
    with TTFont(path) as font:
        return str(font["CFF "].cff.fontNames[0])


@pytest.fixture
def cid_path(tmp_path: Path) -> Path:
    """A CID-keyed font with two Font DICTs, one named after the font and one not."""
    glyph_order = [".notdef", "cid00001"]
    pen = T2CharStringPen(600, None)
    pen.moveTo((100, 0))
    pen.lineTo((400, 0))
    pen.lineTo((400, 700))
    pen.closePath()
    builder = FontBuilder(1000, isTTF=False)
    builder.setupGlyphOrder(glyph_order)
    builder.setupCharacterMap({0x41: "cid00001"})
    builder.setupCFF(
        "Synthetic-Regular",
        {"FullName": "Synthetic Regular", "FamilyName": "Synthetic"},
        {".notdef": T2CharStringPen(600, None).getCharString(), "cid00001": pen.getCharString()},
        {},
    )
    builder.setupHorizontalMetrics(dict.fromkeys(glyph_order, (600, 100)))
    builder.setupHorizontalHeader(ascent=800, descent=-200)
    builder.setupNameTable({"familyName": "Synthetic", "styleName": "Regular"})
    builder.setupOS2()
    builder.setupPost()

    top_dict = builder.font["CFF "].cff.topDictIndex[0]
    top_dict.ROS = ("Adobe", "Identity", 0)
    top_dict.CIDCount = len(glyph_order)
    top_dict.CIDFontVersion = 1.002
    fd_array = FDArrayIndex()
    for name in ("Synthetic-Regular-Latin", "Generic"):
        font_dict = FontDict()
        font_dict.FontName = name
        font_dict.Private = top_dict.Private
        fd_array.append(font_dict)
    top_dict.FDArray = fd_array
    top_dict.FDSelect = FDSelect()
    top_dict.FDSelect.format = 3
    top_dict.FDSelect.gidArray = [0] * len(glyph_order)
    del top_dict.Private
    top_dict.rawDict.pop("Private", None)

    path = tmp_path / "cid.otf"
    builder.save(path)
    with Font(path) as font:
        assert font.t_cff_.is_cid
    assert "version" not in _top_dict(path)
    return path


def _fd_names(path: Path) -> list[str]:
    with TTFont(path) as font:
        return [fd.FontName for fd in font["CFF "].cff.topDictIndex[0].FDArray]


@pytest.mark.parametrize("option", ["--xuid", "--postscript", "--base-font-name"])
def test_the_values_fonts_no_longer_need_are_deleted(otf_path: Path, option: str) -> None:
    key = {"--xuid": "XUID", "--postscript": "PostScript", "--base-font-name": "BaseFontName"}[
        option
    ]
    value: Any = [1, 2, 3] if key == "XUID" else "/FSType 8 def"
    with TTFont(otf_path) as font:
        setattr(font["CFF "].cff.topDictIndex[0], key, value)
        font.save(otf_path)
    assert _top_dict(otf_path)[key] == value
    result = _invoke("cff", "del-names", otf_path, option)
    assert result.exit_code == 0, result.output
    assert key not in _top_dict(otf_path)
    # Nothing left to delete: the font is not saved again.
    before = otf_path.read_bytes()
    assert _invoke("cff", "del-names", otf_path, option).exit_code == 0
    assert otf_path.read_bytes() == before


@pytest.mark.parametrize("value", ["", "   ", "Sørce", "Bold ✓", "Tab\there"])
@pytest.mark.parametrize("option", ["--weight", "--full-name", "--notice"])
def test_set_names_refuses_empty_and_non_ascii_names(
    otf_path: Path, option: str, value: str
) -> None:
    before = otf_path.read_bytes()
    result = _invoke("cff", "set-names", otf_path, option, value)
    assert result.exit_code == 2, result.output
    assert otf_path.read_bytes() == before


@pytest.mark.parametrize("value", ["", "Sørce", "Bold ✓"])
def test_the_table_refuses_empty_and_non_ascii_names(otf_path: Path, value: str) -> None:
    with Font(otf_path) as font:
        with pytest.raises(ValueError, match="Weight"):
            # The valid name that comes with it is not written either.
            font.t_cff_.set_names(FullName="Valid Name", Weight=value)
        assert font.t_cff_.top_dict.FullName != "Valid Name"
        assert not font.t_cff_.is_modified


def test_find_replace_changes_only_the_values_with_the_string(otf_path: Path) -> None:
    with TTFont(otf_path) as font:
        top_dict = font["CFF "].cff.topDictIndex[0]
        top_dict.Notice = "Two  spaces and no match "
        font.save(otf_path)
    result = _invoke("cff", "find-replace", otf_path, "-os", "IBM Plex", "-ns", "ACME Plex")
    assert result.exit_code == 0, result.output
    top_dict = _top_dict(otf_path)
    assert top_dict["FamilyName"] == "ACME Plex Sans"
    assert top_dict["Notice"] == "Two  spaces and no match "


@pytest.mark.parametrize(
    ("old", "new"),
    [
        ("Plex", " Plex Pro"),  # a space in the font name
        ("Regular", ""),  # the font name cut at the hyphen
        ("IBMPlexSans-Regular", ""),  # no font name
        ("Plex", "Pléx"),  # not ASCII
        ("Plex", "P" * 70),  # too long
        ("IBM Plex Sans", ""),  # an empty family name
    ],
)
def test_find_replace_leaves_no_invalid_name(otf_path: Path, old: str, new: str) -> None:
    assert (
        _invoke("cff", "set-names", otf_path, "--font-name", "IBMPlexSans-Regular").exit_code == 0
    )
    before = otf_path.read_bytes()
    result = _invoke("cff", "find-replace", otf_path, "-os", old, "-ns", new)
    assert result.exit_code == 1, result.output
    assert "ValueError" in result.output
    assert otf_path.read_bytes() == before


def test_the_font_dicts_of_a_cid_font_follow_the_font_name(cid_path: Path) -> None:
    result = _invoke("cff", "set-names", cid_path, "--font-name", "Other-Bold")
    assert result.exit_code == 0, result.output
    assert _font_name(cid_path) == "Other-Bold"
    assert _fd_names(cid_path) == ["Other-Bold-Latin", "Generic"]
    # The same name again changes nothing.
    before = cid_path.read_bytes()
    assert _invoke("cff", "set-names", cid_path, "--font-name", "Other-Bold").exit_code == 0
    assert cid_path.read_bytes() == before
    result = _invoke("cff", "find-replace", cid_path, "-os", "Other", "-ns", "Another")
    assert result.exit_code == 0, result.output
    assert _fd_names(cid_path) == ["Another-Bold-Latin", "Generic"]


def test_the_version_of_a_cid_font_is_its_number(cid_path: Path) -> None:
    result = _invoke("cff", "set-names", cid_path, "--version", "2.5")
    assert result.exit_code == 0, result.output
    top_dict = _top_dict(cid_path)
    assert top_dict["CIDFontVersion"] == 2.5  # noqa: PLR2004
    assert "version" not in top_dict
    # A version that is not a number has no other place than the name.
    assert _invoke("cff", "set-names", cid_path, "--version", "2.5;beta").exit_code == 0
    top_dict = _top_dict(cid_path)
    assert (top_dict["CIDFontVersion"], top_dict["version"]) == (2.5, "2.5;beta")
    # Once the font has the name, a number goes to both.
    assert _invoke("cff", "set-names", cid_path, "--version", "3").exit_code == 0
    top_dict = _top_dict(cid_path)
    assert (top_dict["CIDFontVersion"], top_dict["version"]) == (3, "3")


def test_the_version_of_a_name_keyed_font_stays_a_name(otf_path: Path) -> None:
    assert _invoke("cff", "set-names", otf_path, "--version", "2.5").exit_code == 0
    top_dict = _top_dict(otf_path)
    assert top_dict["version"] == "2.5"
    assert "CIDFontVersion" not in top_dict
