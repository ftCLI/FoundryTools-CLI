import shutil
from pathlib import Path

import pytest
from fontTools.ttLib import TTCollection, TTFont

from foundrytools_cli.lib import Font, convert
from foundrytools_cli.lib.batch import SaveOptions, output_path, run_batch
from foundrytools_cli.lib.utils.output_files import (
    claim_output,
    collect_outputs,
    output_file,
)


def _copy(src: Path, dst: Path) -> Path:
    dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy(src, dst)
    return dst


@pytest.mark.parametrize("stem", ["Font 1.5 Regular", "Font.v2", "a.tar"])
def test_output_file_keeps_dots(tmp_path: Path, stem: str) -> None:
    assert output_file(stem, tmp_path, ".ttf").name == f"{stem}.ttf"
    assert output_file(stem, tmp_path, ".ttf", suffix="_x").name == f"{stem}_x.ttf"


def test_output_file_keeps_number_when_overwriting(tmp_path: Path) -> None:
    (tmp_path / "Font.ttf").touch()
    assert output_file("Font#2", tmp_path, ".ttf").name == "Font#2.ttf"


def test_output_file_numbers_existing_file(tmp_path: Path) -> None:
    (tmp_path / "Font.ttf").touch()
    (tmp_path / "Font#1.ttf").touch()
    assert output_file("Font", tmp_path, ".ttf", overwrite=False).name == "Font#2.ttf"
    # A number at the end of the stem is replaced, not repeated.
    assert output_file("Font#1", tmp_path, ".ttf", overwrite=False).name == "Font#2.ttf"


def test_in_place_save_of_numbered_file_keeps_its_name(ttf_path: Path) -> None:
    other = _copy(ttf_path, ttf_path.with_name("Plex.ttf"))
    numbered = _copy(ttf_path, ttf_path.with_name("Plex#2.ttf"))
    with Font(numbered) as font:
        assert output_path(font, SaveOptions(overwrite=True)) == numbered
        assert output_path(font, SaveOptions(overwrite=False)) != other


def test_dots_survive_suffix_and_web_names(ttf_path: Path, tmp_path: Path) -> None:
    src = _copy(ttf_path, tmp_path / "MyFont-v1.002 Regular.ttf")
    with Font(src) as font:
        assert output_path(font, SaveOptions(suffix="_x", overwrite=True)).name == (
            "MyFont-v1.002 Regular_x.ttf"
        )
        entries = convert.sfnt_to_web(font, formats=["woff2"], output_dir=tmp_path / "web")
    assert [e.file.name for e in entries] == ["MyFont-v1.002 Regular.ttf.woff2"]


def test_suffix_removes_extensions_only_at_the_end(ttf_path: Path) -> None:
    src = _copy(ttf_path, ttf_path.with_name("My.ttfamily.woff2.ttf"))
    with Font(src) as font:
        assert output_path(font, SaveOptions(suffix="_x", overwrite=True)).name == (
            "My.ttfamily_x.ttf"
        )


def test_web_font_back_to_desktop(ttf_path: Path, tmp_path: Path) -> None:
    src = _copy(ttf_path, tmp_path / "A v1.5.ttf")
    with Font(src) as font:
        font.to_woff2()
        font.save(tmp_path / "A v1.5.ttf.woff2")
    with Font(tmp_path / "A v1.5.ttf.woff2") as font:
        font.to_sfnt()
        assert output_path(font, SaveOptions(overwrite=True)).name == "A v1.5.ttf"


def test_web_font_saved_as_web_font_keeps_its_name(ttf_path: Path, tmp_path: Path) -> None:
    with Font(ttf_path) as font:
        font.to_woff2()
        font.save(tmp_path / "A.ttf.woff2")
    with Font(tmp_path / "A.ttf.woff2") as font:
        assert output_path(font, SaveOptions(overwrite=True)) == tmp_path / "A.ttf.woff2"


def test_in_place_save_keeps_case_of_extension(ttf_path: Path) -> None:
    src = _copy(ttf_path, ttf_path.with_name("UPPER.TTF"))
    with Font(src) as font:
        assert output_path(font, SaveOptions(overwrite=True)) == src


def test_claim_outside_a_run_is_the_path(tmp_path: Path) -> None:
    path = tmp_path / "A.ttf"
    assert claim_output(path) == path
    assert claim_output(path) == path


def test_claim_numbers_a_file_written_by_the_run(tmp_path: Path) -> None:
    conflicts: list[tuple[str, str]] = []
    with collect_outputs(lambda a, b: conflicts.append((a.name, b.name))):
        assert claim_output(tmp_path / "A.ttf.woff2").name == "A.ttf.woff2"
        # Names that differ only by case are the same file on Windows and macOS.
        assert claim_output(tmp_path / "a.ttf.woff2").name == "a.ttf#1.woff2"
        assert claim_output(tmp_path / "A.ttf.woff2").name == "A.ttf#2.woff2"
    assert conflicts == [("a.ttf.woff2", "a.ttf#1.woff2"), ("A.ttf.woff2", "A.ttf#2.woff2")]


def test_batch_with_output_dir_does_not_overwrite_its_own_files(
    ttf_path: Path, tmp_path: Path
) -> None:
    fonts = [
        Font(_copy(ttf_path, tmp_path / "x" / "A.ttf")),
        Font(_copy(ttf_path, tmp_path / "y" / "A.ttf")),
    ]
    conflicts: list[Path] = []
    options = SaveOptions(output_dir=tmp_path / "out", overwrite=True)
    batch = run_batch(
        fonts, lambda font: True, options, on_output_conflict=lambda a, b: conflicts.append(b)
    )
    assert [r.out_file.name for r in batch.results if r.out_file] == ["A.ttf", "A#1.ttf"]
    assert conflicts == [tmp_path / "out" / "A#1.ttf"]
    # A second run overwrites the same files.
    fonts = [Font(tmp_path / "x" / "A.ttf"), Font(tmp_path / "y" / "A.ttf")]
    batch = run_batch(fonts, lambda font: True, options)
    assert [r.out_file.name for r in batch.results if r.out_file] == ["A.ttf", "A#1.ttf"]


def test_extract_collection_keeps_dots_in_postscript_names(ttf_path: Path, tmp_path: Path) -> None:
    fonts = []
    for name in ("Plex-1.5Regular", "Plex-1.5Regular", "Plex-1.5Bold"):
        ttfont = TTFont(ttf_path)
        ttfont["name"].setName(name, 6, 3, 1, 0x409)
        fonts.append(ttfont)
    collection = TTCollection()
    collection.fonts = fonts
    written = convert.extract_collection(collection, tmp_path / "out")
    assert [p.name for p in written] == [
        "Plex-1.5Regular.ttf",
        "Plex-1.5Regular#1.ttf",
        "Plex-1.5Bold.ttf",
    ]
