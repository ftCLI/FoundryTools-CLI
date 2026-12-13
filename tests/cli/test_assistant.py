"""End-to-end tests for ``ftcli assistant``."""

import csv
import shutil
from pathlib import Path

import pytest
from click.testing import CliRunner

from foundrytools_cli.__main__ import cli
from foundrytools_cli.cli.utils.logger import logger
from foundrytools_cli.lib import Font
from foundrytools_cli.lib.assistant.fonts_data import (
    FIELD_NAMES,
    read_fonts_data,
    write_fonts_data,
)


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
    rows = read_fonts_data(family_dir / "ftCLI_files" / "fonts_data.json")
    assert [r.file_name for r in rows] == ["MyFam-BoldItalic.ttf", "MyFam-CondensedBlack.otf"]
    assert (family_dir / "ftCLI_files" / "styles_mapping.json").exists()


def test_init_single_file(family_dir: Path) -> None:
    invoke("init", str(family_dir / "MyFam-BoldItalic.ttf"))
    rows = read_fonts_data(family_dir / "ftCLI_files" / "fonts_data.json")
    assert [r.file_name for r in rows] == ["MyFam-BoldItalic.ttf"]


def test_init_keeps_existing_files_when_declined(family_dir: Path) -> None:
    invoke("init", str(family_dir))
    data = family_dir / "ftCLI_files" / "fonts_data.json"
    data.write_text("edited", encoding="utf-8")
    invoke("init", str(family_dir), input_="n\nn\n")
    assert data.read_text(encoding="utf-8") == "edited"
    invoke("init", str(family_dir), "-y")
    assert data.read_text(encoding="utf-8") != "edited"


def test_commit(family_dir: Path, monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    invoke("init", str(family_dir))
    data = family_dir / "ftCLI_files" / "fonts_data.json"
    rows = read_fonts_data(data)
    for row in rows:
        row.family_name = "My Fam"
    rows[1].selected = False
    write_fonts_data(data, rows)

    # Paths in the fonts data don't depend on the working directory.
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
    rows = read_fonts_data(family_dir / "ftCLI_files" / "fonts_data.json")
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
        # 400 and 700 are linked by default: Bold Italic goes to nameID 2, nameID 17 is removed.
        assert font.t_name.get_debug_name(1) == "My Fam"
        assert font.t_name.get_debug_name(2) == "Bold Italic"
        assert font.t_name.table.getDebugName(17) is None
        assert font.flags.is_italic and font.flags.is_bold

    invoke("commit", str(family_dir), "--no-linked-styles")
    with Font(family_dir / "MyFam-BoldItalic.ttf") as font:
        assert font.t_name.get_debug_name(1) == "My Fam Bold"
        assert font.t_name.get_debug_name(2) == "Italic"
        assert font.t_name.get_debug_name(17) == "Bold Italic"
        assert not font.flags.is_bold


def test_ui_styles_mapping_editor(family_dir: Path) -> None:
    # Open the styles mapping editor, add weight 450, change the italic words, exit twice.
    keys = "m\ng\na\n450\nBk2\nBook2\ny\nx\ni\nIt\nKursiv\ny\nx\nx\n"
    invoke("ui", str(family_dir), input_=keys)
    text = (family_dir / "ftCLI_files" / "styles_mapping.json").read_text(encoding="utf-8")
    assert '"450"' in text and "Kursiv" in text


def test_optical_sizes_and_collisions(tmp_path: Path, fonts_dir: Path) -> None:
    folder = tmp_path / "tribune"
    folder.mkdir()
    styles = ("Black", "BlackCaption", "BlackDisplayItalic")
    for style in styles:
        shutil.copy(fonts_dir / "IBMPlexSans-Regular.ttf", folder / f"TribuneVariable-{style}.ttf")
    invoke("init", str(folder))
    before = {p.name: p.read_bytes() for p in folder.glob("*.ttf")}

    # Every font has the same names: commit refuses to write.
    messages: list[str] = []
    sink = logger.add(messages.append, level="ERROR", format="{message}")
    try:
        invoke("commit", str(folder))
    finally:
        logger.remove(sink)
    assert any("Same PostScript name" in m for m in messages)
    assert {p.name: p.read_bytes() for p in folder.glob("*.ttf")} == before

    # Set the family name and recalculate from the file names: optical sizes are recognized.
    invoke("ui", str(folder), input_="f\nTribune\ny\nc\n0\ny\nx\n")
    rows = read_fonts_data(folder / "ftCLI_files" / "fonts_data.json")
    assert [r.optical for r in rows] == ["", "Caption", "Display"]

    invoke("commit", str(folder))
    with Font(folder / "TribuneVariable-BlackDisplayItalic.ttf") as font:
        assert font.t_name.get_debug_name(6) == "TribuneDisplay-BlackItalic"
        assert font.t_name.get_debug_name(16) == "Tribune Display"
        assert font.t_name.get_debug_name(17) == "Black Italic"
    with Font(folder / "TribuneVariable-Black.ttf") as font:
        assert font.t_name.get_debug_name(6) == "Tribune-Black"


def test_ui_set_optical_size(family_dir: Path) -> None:
    # Select only the first row, set its optical size to Caption, exit.
    invoke("ui", str(family_dir), input_="d\n2\n2\np\ncapt\ny\nx\n")
    rows = read_fonts_data(family_dir / "ftCLI_files" / "fonts_data.json")
    assert [(r.opt, r.optical) for r in rows] == [("Capt", "Caption"), ("", "")]


def test_commit_save_options(family_dir: Path, log: list[str]) -> None:
    invoke("init", str(family_dir))
    options_file = family_dir / "ftCLI_files" / "assistant_options.json"
    assert not options_file.exists()

    invoke("commit", str(family_dir), "-sf", "-swgt", "4", "--save-options")
    assert options_file.exists()
    assert any("Options saved to" in m for m in log)

    # The saved options apply when not given; the command line wins over them.
    from foundrytools_cli.lib.assistant.session import AssistantProject

    project = AssistantProject(family_dir)
    saved = project.load_options()
    assert saved is not None and saved.super_family and saved.shorten_weight == {4}

    log.clear()
    invoke("commit", str(family_dir), "--weight-elidable", "Book")
    assert any("Reading the commit options" in m for m in log)
    assert project.load_options() == saved  # not saved again


def test_no_linked_styles_and_saved_options(family_dir: Path) -> None:
    invoke("init", str(family_dir))
    # Both fonts are IBM Plex Sans Regular: commit only one, or their names collide.
    data = family_dir / "ftCLI_files" / "fonts_data.json"
    rows = read_fonts_data(data)
    rows[1].selected = False
    write_fonts_data(data, rows)
    invoke("commit", str(family_dir), "--no-linked-styles", "--save-options")
    from foundrytools_cli.lib.assistant.session import AssistantProject

    project = AssistantProject(family_dir)
    saved = project.load_options()
    assert saved is not None and saved.linked_styles is None
    # The saved "no linked styles" applies when neither option is given...
    invoke("commit", str(family_dir))
    with Font(family_dir / "MyFam-BoldItalic.ttf") as font:
        assert font.t_name.get_debug_name(1) == "IBM Plex Sans Regular"
        assert not font.flags.is_bold
    # ...and -ls wins over it (the rows of init have weight 400).
    invoke("commit", str(family_dir), "-ls", "300", "400")
    with Font(family_dir / "MyFam-BoldItalic.ttf") as font:
        assert font.flags.is_bold


def test_linked_styles_options_exclude_each_other(family_dir: Path) -> None:
    invoke("init", str(family_dir))
    result = CliRunner().invoke(
        cli, ["assistant", "commit", str(family_dir), "-ls", "300", "600", "--no-linked-styles"]
    )
    assert result.exit_code != 0
    assert "cannot be used together" in result.output


def test_commit_bad_options_file(family_dir: Path) -> None:
    invoke("init", str(family_dir))
    (family_dir / "ftCLI_files" / "assistant_options.json").write_text("{", encoding="utf-8")
    result = CliRunner().invoke(cli, ["assistant", "commit", str(family_dir)])
    assert result.exit_code == 1


def _make_legacy_project(family_dir: Path) -> Path:
    """Turns the fonts data of a new project into the fonts_data.csv of earlier versions."""
    invoke("init", str(family_dir))
    project_dir = family_dir / "ftCLI_files"
    rows = read_fonts_data(project_dir / "fonts_data.json")
    for row in rows:
        row.family_name = "Legacy Fam"
    rows[1].selected = False  # both fonts are IBM Plex Sans Regular: avoid a name collision
    (project_dir / "fonts_data.json").unlink()
    legacy = project_dir / "fonts_data.csv"
    with open(legacy, "w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=FIELD_NAMES)
        writer.writeheader()
        writer.writerows(
            {k: int(v) if isinstance(v, bool) else v for k, v in row.to_dict().items()}
            for row in rows
        )
    return legacy


def test_commit_reads_legacy_csv(family_dir: Path, log: list[str]) -> None:
    legacy = _make_legacy_project(family_dir)
    log.clear()
    invoke("commit", str(family_dir))
    assert any("CSV format of earlier versions" in m for m in log)
    assert not (legacy.parent / "fonts_data.json").exists()  # commit doesn't convert
    with Font(family_dir / "MyFam-BoldItalic.ttf") as font:
        assert font.t_name.get_debug_name(1) == "Legacy Fam"


def test_init_converts_legacy_csv(family_dir: Path) -> None:
    legacy = _make_legacy_project(family_dir)
    invoke("init", str(family_dir), input_="n\nn\n")
    rows = read_fonts_data(legacy.parent / "fonts_data.json")
    assert {r.family_name for r in rows} == {"Legacy Fam"}
    assert legacy.exists()  # the CSV is kept


def test_init_rebuilds_legacy_csv(family_dir: Path) -> None:
    legacy = _make_legacy_project(family_dir)
    invoke("init", str(family_dir), "-y")
    rows = read_fonts_data(legacy.parent / "fonts_data.json")
    assert "Legacy Fam" not in {r.family_name for r in rows}
