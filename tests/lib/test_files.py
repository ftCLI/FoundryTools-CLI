"""lib.files: the new names, folders and dates of font files, and the moves of a batch."""

import os
from pathlib import Path

import pytest
from fontTools.misc.timeTools import epoch_diff

from foundrytools_cli.lib import Font
from foundrytools_cli.lib.files import (
    MoveStatus,
    file_stem,
    file_timestamps,
    folder_timestamps,
    head_timestamps,
    lwfn_name,
    move_file,
    organized_dir,
    organized_file,
    plan_moves,
    remove_empty_dirs,
    renamed_file,
    set_modified_timestamp,
)


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        ("Helvetica-BoldOblique", "HelveBolObl"),
        ("AGaramond-Bold", "AGarBol"),
        ("Palatino-Roman", "PalatRom"),
        ("Optima", "Optim"),
        ("lowercase-only-name", "lowercaseon"),
    ],
)
def test_lwfn_name(name: str, expected: str) -> None:
    assert lwfn_name(name) == expected


def test_file_stem_sources(otf_path: Path, ttf_path: Path) -> None:
    otf = Font(otf_path)
    assert file_stem(otf, 1) == "IBMPlexSans-Regular"
    assert file_stem(otf, 2) == "IBMPlexSans"
    assert file_stem(otf, 3) == "IBM Plex Sans"
    assert file_stem(otf, 4) == "IBMPlexSans"
    assert file_stem(otf, 6) == "IBMPleSanReg"
    # CFF names on a TrueType font: source 1.
    assert file_stem(Font(ttf_path), 4) == file_stem(Font(ttf_path), 1)
    with pytest.raises(ValueError, match="Invalid source"):
        file_stem(otf, 7)


def test_file_stem_variable(vf_path: Path) -> None:
    font = Font(vf_path)
    stem = file_stem(font, 3)
    assert stem.endswith("]") and "[" in stem


def test_renamed_file_keeps_a_dot_of_the_name(ttf_path: Path) -> None:
    font = Font(ttf_path)
    font.t_name.table.removeNames(nameID=6)
    font.t_name.table.setName("Font1.5-Regular", 6, 3, 1, 0x409)
    assert renamed_file(font, 2) == ttf_path.parent / "Font1.5-Regular.ttf"
    assert renamed_file(font, 1, directory=Path("/elsewhere")) == Path(
        "/elsewhere/IBMPlexSans-Regular.ttf"
    )


def test_organized_dir(otf_path: Path, tmp_path: Path) -> None:
    font = Font(otf_path)
    manufacturer = font.t_name.table.getDebugName(8)
    assert manufacturer
    assert organized_dir(font, tmp_path) == tmp_path / "IBM Plex Sans"
    assert (
        organized_dir(
            font, tmp_path, by_manufacturer=True, by_font_revision=True, by_extension=True
        )
        == tmp_path / manufacturer / f"IBM Plex Sans v{font.t_head.table.fontRevision:.3f}" / "otf"
    )
    # Renamed and organized in one move.
    assert organized_file(font, tmp_path, name="New.otf") == tmp_path / "IBM Plex Sans" / "New.otf"
    assert organized_file(font, tmp_path) == tmp_path / "IBM Plex Sans" / otf_path.name


def test_plan_moves(tmp_path: Path) -> None:
    a, b, c, there = (tmp_path / n for n in ("a.otf", "b.otf", "c.otf", "there.otf"))
    for f in (a, b, c, there):
        f.write_bytes(b"")
    plan = plan_moves(
        [
            (a, a),  # already there
            (b, there),  # another file has the name
            (c, tmp_path / "new.otf"),
            (a, tmp_path / "new.otf"),  # taken by the move before
            (there, c),  # freed by an earlier move
        ]
    )
    assert [m.status for m in plan] == [
        MoveStatus.SAME,
        MoveStatus.EXISTS,
        MoveStatus.MOVE,
        MoveStatus.EXISTS,
        MoveStatus.MOVE,
    ]


def test_plan_moves_change_of_case(tmp_path: Path) -> None:
    source = tmp_path / "font.otf"
    source.write_bytes(b"")
    target = tmp_path / "Font.otf"
    # On a file system that ignores case the target is the source itself: it can be moved.
    assert plan_moves([(source, target)])[0].status == MoveStatus.MOVE


def test_move_file(tmp_path: Path) -> None:
    source = tmp_path / "a.otf"
    source.write_bytes(b"x")
    target = tmp_path / "Family" / "otf" / "A.otf"
    move_file(source, target)
    assert target.read_bytes() == b"x" and not source.exists()
    other = tmp_path / "b.otf"
    other.write_bytes(b"")
    with pytest.raises(FileExistsError):
        move_file(other, target)


def test_remove_empty_dirs(tmp_path: Path) -> None:
    nested = tmp_path / "a" / "b" / "c"
    nested.mkdir(parents=True)
    (tmp_path / "keep").mkdir()
    assert remove_empty_dirs(nested, stop_at=tmp_path) == [
        nested,
        tmp_path / "a" / "b",
        tmp_path / "a",
    ]
    assert tmp_path.is_dir() and (tmp_path / "keep").is_dir()


def test_timestamps(otf_path: Path, tmp_path: Path) -> None:
    _, modified = head_timestamps(Font(otf_path))
    set_modified_timestamp(otf_path, modified)
    assert file_timestamps(otf_path)[1] == modified
    assert os.stat(otf_path).st_mtime == modified + epoch_diff

    sub = tmp_path / "sub" / "x.otf"
    files = {otf_path: (10, 20), sub: (5, 30)}
    assert folder_timestamps(files) == {tmp_path: (5, 30), tmp_path / "sub": (5, 30)}
