"""End-to-end tests for ``ftcli assistant``."""

import shutil
from pathlib import Path

import pytest
from click.testing import CliRunner

from foundrytools_cli.__main__ import cli
from foundrytools_cli.lib import Font
from foundrytools_cli.lib.assistant.fonts_data import read_fonts_data, write_fonts_data


@pytest.fixture
def family_dir(tmp_path: Path, fonts_dir: Path) -> Path:
    folder = tmp_path / "fonts"
    folder.mkdir()
    shutil.copy(fonts_dir / "IBMPlexSans-Regular.ttf", folder / "MyFam-BoldItalic.ttf")
    shutil.copy(fonts_dir / "IBMPlexSans-Regular.otf", folder / "MyFam-CondensedBlack.otf")
    shutil.copy(fonts_dir / "TestVF.ttf", folder / "TestVF.ttf")
    return folder


def invoke(*args: str, input_: str | None = None) -> str:
    result = CliRunner().invoke(cli, ["assistant", *args], input=input_)
    assert result.exit_code == 0, result.output
    return result.output


def test_init_skips_variable_fonts(family_dir: Path) -> None:
    invoke("init", str(family_dir))
    rows = read_fonts_data(family_dir / "ftCLI_files" / "fonts_data.csv")
    assert [r.file_name for r in rows] == ["MyFam-BoldItalic.ttf", "MyFam-CondensedBlack.otf"]
    assert (family_dir / "ftCLI_files" / "styles_mapping.json").exists()


def test_init_single_file(family_dir: Path) -> None:
    invoke("init", str(family_dir / "MyFam-BoldItalic.ttf"))
    rows = read_fonts_data(family_dir / "ftCLI_files" / "fonts_data.csv")
    assert [r.file_name for r in rows] == ["MyFam-BoldItalic.ttf"]


def test_init_keeps_existing_files_when_declined(family_dir: Path) -> None:
    invoke("init", str(family_dir))
    data = family_dir / "ftCLI_files" / "fonts_data.csv"
    data.write_text("edited", encoding="utf-8")
    invoke("init", str(family_dir), input_="n\nn\n")
    assert data.read_text(encoding="utf-8") == "edited"
    invoke("init", str(family_dir), "-q")
    assert data.read_text(encoding="utf-8") != "edited"


def test_commit(family_dir: Path, monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    invoke("init", str(family_dir))
    data = family_dir / "ftCLI_files" / "fonts_data.csv"
    rows = read_fonts_data(data)
    for row in rows:
        row.family_name = "My Fam"
    rows[1].selected = False
    write_fonts_data(data, rows)

    # Paths in the CSV don't depend on the working directory.
    monkeypatch.chdir(tmp_path)
    invoke("commit", str(family_dir), "-ls", "400", "700")
    with Font(family_dir / "MyFam-BoldItalic.ttf") as font:
        assert font.t_name.get_debug_name(6) == "MyFam-Regular"
        assert font.t_name.get_debug_name(1) == "My Fam"
        assert not font.flags.is_bold
    with Font(family_dir / "MyFam-CondensedBlack.otf") as font:
        assert font.t_name.get_debug_name(6) == "IBMPlexSans"


def test_linked_styles_must_differ(family_dir: Path) -> None:
    result = CliRunner().invoke(cli, ["assistant", "commit", str(family_dir), "-ls", "400", "400"])
    assert result.exit_code != 0


def test_ui_recalc_and_commit(family_dir: Path) -> None:
    # Set the family name, recalculate data from the file names, exit.
    keys = "f\nMy Fam\ny\nc\n0\ny\nx\n"
    invoke("ui", str(family_dir), input_=keys)
    rows = read_fonts_data(family_dir / "ftCLI_files" / "fonts_data.csv")
    bold_italic, condensed_black = rows
    assert (bold_italic.us_weight_class, bold_italic.is_italic, bold_italic.slope) == (
        700,
        True,
        "Italic",
    )
    assert (condensed_black.us_weight_class, condensed_black.us_width_class) == (900, 3)

    invoke("commit", str(family_dir), "-cff")
    with Font(family_dir / "MyFam-CondensedBlack.otf") as font:
        assert font.t_name.get_debug_name(6) == "MyFamCondensed-Black"
        assert font.t_name.get_debug_name(16) == "My Fam Condensed"
        assert font.t_os_2.width_class == 3
        assert font.t_cff_.table.cff.fontNames == ["MyFamCondensed-Black"]
    with Font(family_dir / "MyFam-BoldItalic.ttf") as font:
        assert font.t_name.get_debug_name(17) == "Bold Italic"
        assert font.t_name.get_debug_name(2) == "Italic"
        assert font.flags.is_italic


def test_ui_styles_mapping_editor(family_dir: Path) -> None:
    # Open the styles mapping editor, add weight 450, change the italic words, exit twice.
    keys = "m\ng\na\n450\nBk2\nBook2\ny\nx\ni\nIt\nKursiv\ny\nx\nx\n"
    invoke("ui", str(family_dir), input_=keys)
    text = (family_dir / "ftCLI_files" / "styles_mapping.json").read_text(encoding="utf-8")
    assert '"450"' in text and "Kursiv" in text
