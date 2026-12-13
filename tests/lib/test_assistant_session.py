import csv
import json
import shutil
from pathlib import Path

import pytest

from foundrytools_cli.lib import Font
from foundrytools_cli.lib.assistant.fonts_data import FIELD_NAMES, SOURCE_FILE_NAME
from foundrytools_cli.lib.assistant.naming import NamingOptions
from foundrytools_cli.lib.assistant.session import (
    AssistantOptionsError,
    AssistantProject,
    commit_row,
    options_from_dict,
    options_to_dict,
)


@pytest.fixture
def project(tmp_path: Path, fonts_dir: Path) -> AssistantProject:
    folder = tmp_path / "fonts"
    folder.mkdir()
    shutil.copy(fonts_dir / "IBMPlexSans-Regular.ttf", folder / "MyFam-BoldItalic.ttf")
    shutil.copy(fonts_dir / "IBMPlexSans-Regular.otf", folder / "MyFam-CondensedBlack.otf")
    shutil.copy(fonts_dir / "TestVF.ttf", folder / "TestVF.ttf")
    project = AssistantProject(folder)
    project.create_styles_mapping()
    return project


def test_paths(project: AssistantProject) -> None:
    assert project.project_dir == project.input_path / "ftCLI_files"
    assert project.fonts_data_file.name == "fonts_data.json"
    assert project.options_file.name == "assistant_options.json"
    assert project.root == project.input_path.resolve()


def test_scan_save_load_rows(project: AssistantProject) -> None:
    rows = project.scan_rows()
    assert [r.file_name for r in rows] == ["MyFam-BoldItalic.ttf", "MyFam-CondensedBlack.otf"]
    assert not project.fonts_data_file.exists()  # scanning writes nothing
    project.save_rows(rows)
    assert project.load_rows() == rows
    assert project.font_file(rows[0]) == project.input_path.resolve() / "MyFam-BoldItalic.ttf"


def test_scan_rows_errors(project: AssistantProject, monkeypatch: pytest.MonkeyPatch) -> None:
    def boom(*_args: object) -> None:
        raise ValueError("unreadable")

    monkeypatch.setattr("foundrytools_cli.lib.assistant.session.row_from_font", boom)
    errors: list[tuple[Path | None, Exception]] = []
    assert project.scan_rows(on_error=lambda f, e: errors.append((f, e))) == []
    assert len(errors) == 2
    with pytest.raises(ValueError):
        project.scan_rows()


def test_recalc_rows_only_selected(project: AssistantProject) -> None:
    rows = project.scan_rows()
    for row in rows:
        row.weight, row.us_weight_class = "X", 1
    rows[1].selected = False
    project.recalc_rows(rows, SOURCE_FILE_NAME)
    assert (rows[0].weight, rows[0].us_weight_class) == ("Bold", 700)
    assert (rows[1].weight, rows[1].us_weight_class) == ("X", 1)


def test_preview_and_collisions(project: AssistantProject) -> None:
    rows = project.scan_rows()
    for row in rows:
        row.family_name = "My Fam"
    names = project.preview(rows[0], NamingOptions())
    assert names.names[1].startswith("My Fam")
    with Font(project.font_file(rows[0])) as font:
        assert font.t_name.get_best_family_name() == "IBM Plex Sans"  # not changed
    # Both fonts are IBM Plex Sans Regular: same names.
    assert len(project.find_collisions(rows, NamingOptions())) == 2
    rows[1].selected = False  # only the selected rows count
    assert project.find_collisions(rows, NamingOptions()) == []


def test_commit_row(project: AssistantProject) -> None:
    rows = project.scan_rows()
    row = rows[0]
    row.family_name = "My Fam"
    row.is_bold = True
    with Font(project.font_file(row)) as font:
        result = commit_row(font, row, NamingOptions())
        assert result.modified
        assert font.t_name.get_best_family_name() == "My Fam"
    assert any("bold flag cleared" in w for w in result.warnings)


def test_options_roundtrip(project: AssistantProject) -> None:
    assert project.load_options() is None
    options = NamingOptions(
        linked_styles=(400, 700), shorten_weight={4, 6}, super_family=True, weight_elidable="Book"
    )
    file = project.save_options(options)
    data = json.loads(file.read_text(encoding="utf-8"))
    assert data["version"] == 1
    assert data["options"]["shorten_weight"] == [4, 6]
    assert project.load_options() == options
    assert options_from_dict(options_to_dict(options)) == options


def test_options_errors(project: AssistantProject) -> None:
    project.project_dir.mkdir(exist_ok=True)
    for text in ("{", "[]", '{"version": 2, "options": {}}', '{"version": 1}'):
        project.options_file.write_text(text, encoding="utf-8")
        with pytest.raises(AssistantOptionsError):
            project.load_options()
    with pytest.raises(AssistantOptionsError):
        options_from_dict({"linked_styles": [400]})
    assert options_from_dict({"unknown": 1}) == NamingOptions()


def test_options_linked_styles_null_links_nothing() -> None:
    # Files saved by earlier versions without -ls hold null: they keep linking no weights.
    assert options_from_dict({"linked_styles": None}).linked_styles is None
    assert options_from_dict({}).linked_styles == (400, 700)
    unlinked = NamingOptions(linked_styles=None)
    assert options_from_dict(options_to_dict(unlinked)) == unlinked


def test_legacy_fonts_data(project: AssistantProject) -> None:
    rows = project.scan_rows()
    assert not project.uses_legacy_fonts_data
    assert project.fonts_data_source == project.fonts_data_file
    with open(project.legacy_fonts_data_file, "w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=FIELD_NAMES)
        writer.writeheader()
        writer.writerows(
            {k: int(v) if isinstance(v, bool) else v for k, v in row.to_dict().items()}
            for row in rows
        )
    assert project.uses_legacy_fonts_data
    assert project.fonts_data_source == project.legacy_fonts_data_file
    assert project.load_rows() == rows
    project.save_rows(rows)
    assert project.fonts_data_file.exists() and project.legacy_fonts_data_file.exists()
    assert not project.uses_legacy_fonts_data
