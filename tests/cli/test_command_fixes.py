"""Fixes found by the audit of the CLI commands (December 2026)."""

import shutil
import tempfile
from pathlib import Path

import pytest
from click.testing import CliRunner, Result
from fontTools.pens.basePen import BasePen
from fontTools.pens.recordingPen import RecordingPen
from fontTools.ttLib import TTFont

from foundrytools_cli.__main__ import cli
from foundrytools_cli.cli.commands import gsub


def _invoke(*args: str) -> Result:
    return CliRunner().invoke(cli, [str(a) for a in args])


def _names(path: Path, name_id: int) -> dict[int, str]:
    with TTFont(path) as font:
        return {n.platformID: n.toUnicode() for n in font["name"].names if n.nameID == name_id}


def test_name_find_replace_platform(ttf_path: Path, tmp_path: Path) -> None:
    out = tmp_path / "out"
    args = ("-os", "Plex", "-ns", "Flex", "-p", 1, "-out", out)
    result = _invoke("name", "find-replace", ttf_path, *args)
    assert result.exit_code == 0, result.output
    names = _names(out / ttf_path.name, 1)
    assert names[1] == "IBM Flex Sans"
    assert names[3] == "IBM Plex Sans"


def test_rename_glyph_missing_is_not_saved(ttf_path: Path, tmp_path: Path, log: list[str]) -> None:
    out = tmp_path / "out"
    result = _invoke("font", "rename-glyph", ttf_path, "-old", "nothere", "-new", "x", "-out", out)
    assert result.exit_code == 1, result.output
    assert "Glyph 'nothere' not found" in "\n".join(log)
    assert not (out / ttf_path.name).exists()


def test_os2_upgrade(ttf_path: Path, tmp_path: Path) -> None:
    assert _invoke("os2", "upgrade", ttf_path).exit_code == 2
    out = tmp_path / "out"
    result = _invoke("os2", "upgrade", ttf_path, "-t", 3, "-out", out)
    assert result.exit_code == 0, result.output
    assert not (out / ttf_path.name).exists()


@pytest.mark.parametrize("tag", ["toolong", "lìga", ""])
def test_gsub_copy_feature_rejects_bad_tags(ttf_path: Path, tag: str) -> None:
    result = _invoke("gsub", "copy-feature", ttf_path, "-old", "liga", "-new", tag)
    assert result.exit_code == 2


def test_gsub_copy_feature_merges_and_warns(
    fonts_dir: Path, tmp_path: Path, log: list[str]
) -> None:
    font = tmp_path / "SourceSans3-Regular.otf"
    shutil.copy(fonts_dir / font.name, font)
    out = tmp_path / "out"
    result = _invoke(
        "gsub", "copy-feature", font, "-old", "smcp", "-old", "c2sc", "-old", "xxxx",
        "-new", "ss20", "--ui-name", "Small Caps", "-out", out,
    )  # fmt: skip
    assert result.exit_code == 0, result.output
    tags = {r.FeatureTag for r in TTFont(out / font.name)["GSUB"].table.FeatureList.FeatureRecord}
    assert {"smcp", "c2sc", "ss20"} <= tags
    assert any("Feature not found, skipped: xxxx" in line for line in log)

    result = _invoke("gsub", "copy-feature", font, "-old", "xxxx", "-new", "ss20", "-out", out)
    assert result.exit_code == 0, result.output
    assert any("Feature not found: xxxx" in line for line in log)


def test_gsub_copy_feature_remove_old(fonts_dir: Path, tmp_path: Path) -> None:
    font = tmp_path / "SourceSans3-Regular.otf"
    shutil.copy(fonts_dir / font.name, font)
    out = tmp_path / "out"
    result = _invoke(
        "gsub", "copy-feature", font, "-old", "smcp", "-new", "ss20", "--remove-old", "-out", out
    )
    assert result.exit_code == 0, result.output
    tags = {r.FeatureTag for r in TTFont(out / font.name)["GSUB"].table.FeatureList.FeatureRecord}
    assert "ss20" in tags
    assert "smcp" not in tags


def _feature_tags(path: Path) -> set[str]:
    return {r.FeatureTag for r in TTFont(path)["GSUB"].table.FeatureList.FeatureRecord}


def test_gsub_copy_feature_free_set_is_free_in_all_the_fonts(
    fonts_dir: Path, tmp_path: Path, log: list[str]
) -> None:
    folder = tmp_path / "fonts"
    folder.mkdir()
    names = ("SourceSans3-Regular.otf", "SourceSans3-It.otf")
    for name in names:
        shutil.copy(fonts_dir / name, folder / name)
    # The first set free in the Regular is taken in the Italic only.
    regular = _feature_tags(folder / names[0])
    first = next(t for t in (f"ss{n:02}" for n in range(1, 21)) if t not in regular)
    result = _invoke("gsub", "copy-feature", folder / names[1], "-old", "frac", "-new", first)
    assert result.exit_code == 0, result.output
    used = regular | _feature_tags(folder / names[1])
    expected = next(t for t in (f"ss{n:02}" for n in range(1, 21)) if t not in used)
    assert expected != first

    out = tmp_path / "out"
    result = _invoke("gsub", "copy-feature", folder, "-old", "frac", "--free-set", "-out", out)
    assert result.exit_code == 0, result.output
    assert any(line.endswith(f"free in all the fonts: {expected}") for line in log)
    for name in names:
        assert _feature_tags(out / name) - _feature_tags(folder / name) == {expected}


def test_gsub_copy_feature_free_set_errors(
    fonts_dir: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    font = tmp_path / "SourceSans3-Regular.otf"
    shutil.copy(fonts_dir / font.name, font)
    args = ("gsub", "copy-feature", font, "-old", "smcp")
    assert _invoke(*args).exit_code == 2
    assert _invoke(*args, "-new", "ss20", "--free-set").exit_code == 2
    monkeypatch.setattr(gsub, "first_free_stylistic_set", lambda used: None)
    before = font.read_bytes()
    result = _invoke(*args, "--free-set")
    assert result.exit_code == 1
    assert "no stylistic set" in result.output
    assert font.read_bytes() == before


def test_gsub_copy_feature_ui_name_only_for_stylistic_sets(ttf_path: Path) -> None:
    result = _invoke(
        "gsub", "copy-feature", ttf_path, "-old", "liga", "-new", "salt", "--ui-name", "X"
    )
    assert result.exit_code == 2


def test_os2_vendor_id_must_be_ascii(ttf_path: Path) -> None:
    assert _invoke("os2", "set-attrs", ttf_path, "-vid", "ÀBCD").exit_code == 2


def test_scale_upm_unchanged_is_not_saved(ttf_path: Path, tmp_path: Path) -> None:
    out = tmp_path / "out"
    result = _invoke("ttf", "scale-upm", ttf_path, "-upm", 1000, "-out", out)
    assert result.exit_code == 0, result.output
    assert not (out / ttf_path.name).exists()


def test_del_table_pads_tag(otf_path: Path, tmp_path: Path) -> None:
    out = tmp_path / "out"
    result = _invoke("font", "del-table", otf_path, "-t", "GPOS", "-out", out)
    assert result.exit_code == 0, result.output
    result = _invoke("font", "del-table", out / otf_path.name, "-t", "CFF", "--force")
    assert result.exit_code == 0, result.output
    with TTFont(out / otf_path.name) as font:
        assert "GPOS" not in font
        assert "CFF " not in font


def test_nbsp_width_without_nbsp(vf_path: Path, log: list[str]) -> None:
    result = _invoke("fix", "nbsp-width", vf_path)
    assert result.exit_code == 0
    assert "fix nbsp-missing" in "\n".join(log)


def test_overlaps_bit_mode(ttf_path: Path) -> None:
    assert _invoke("fix", "overlaps-bit", ttf_path, "-m", "nothing").exit_code == 2
    assert _invoke("fix", "overlaps-bit", ttf_path, "-m", "set", "--dry-run").exit_code == 0


def test_font_info_does_not_count_glyph_order(otf_path: Path) -> None:
    result = _invoke("print", "font-info", otf_path)
    assert result.exit_code == 0, result.output
    assert "GlyphOrder" not in result.output
    assert "FONT TABLES (14)" in result.output


def test_dehint_twice(otf_path: Path, tmp_path: Path, log: list[str]) -> None:
    out = tmp_path / "out"
    assert _invoke("otf", "dehint", otf_path, "-out", out).exit_code == 0
    dehinted = out / otf_path.name
    mtime = dehinted.stat().st_mtime_ns
    result = _invoke("otf", "dehint", dehinted)
    assert result.exit_code == 0, result.output
    assert "The font has no hints" in "\n".join(log)
    assert dehinted.stat().st_mtime_ns == mtime


def test_otf_tools_remove_temp_files(
    otf_path: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    temp_dir = tmp_path / "temp"
    temp_dir.mkdir()
    monkeypatch.setattr(tempfile, "tempdir", str(temp_dir))
    for command in (["otf", "check-outlines"], ["otf", "autohint"]):
        result = _invoke(*command, otf_path, "-out", tmp_path / "out")
        assert result.exit_code == 0, result.output
    # afdko leaves an empty folder of its own: only files count.
    assert [path for path in temp_dir.rglob("*") if path.is_file()] == []


class _SegmentCounter(BasePen):
    """Count the segments of a naive conversion: one cubic for each quadratic."""

    segments = 0

    def _moveTo(self, pt: tuple) -> None:
        pass

    def _lineTo(self, pt: tuple) -> None:
        self.segments += 1

    def _curveToOne(self, *pts: tuple) -> None:
        self.segments += 1

    def _qCurveToOne(self, *pts: tuple) -> None:
        self.segments += 1


def test_ttf2otf_tx_keeps_tx_cff_without_correct_contours(ttf_path: Path, tmp_path: Path) -> None:
    out = tmp_path / "out"
    result = _invoke("converter", "ttf2otf", ttf_path, "-m", "tx", "-no-cc", "-out", out)
    assert result.exit_code == 0, result.output

    with TTFont(ttf_path) as font:
        counter = _SegmentCounter(font.getGlyphSet())
        font.getGlyphSet()["a"].draw(counter)
    with TTFont(out / "test.otf") as font:
        pen = RecordingPen()
        font.getGlyphSet()["a"].draw(pen)
    # tx merges the quadratic splines: the naive conversion has one cubic per quadratic.
    segments = [op for op, _ in pen.value if op in ("lineTo", "curveTo")]
    assert len(segments) < counter.segments


def test_ttf2otf_tx_with_target_upm(ttf_path: Path, tmp_path: Path) -> None:
    out = tmp_path / "out"
    result = _invoke("converter", "ttf2otf", ttf_path, "-m", "tx", "-upm", 2000, "-out", out)
    assert result.exit_code == 0, result.output
    with TTFont(out / "test.otf") as font:
        assert font["head"].unitsPerEm == 2000
    assert sorted(p.name for p in out.iterdir()) == ["test.otf"]


def test_hhea_recalc_caret_offset_keeps_web_flavor(otf_path: Path, tmp_path: Path) -> None:
    woff2 = tmp_path / "italic.woff2"
    with TTFont(otf_path) as font:
        font["post"].italicAngle = -12.0
        font.flavor = "woff2"
        font.save(woff2)
    out = tmp_path / "out"
    result = _invoke("hhea", "recalc-caret-offset", woff2, "-out", out)
    assert result.exit_code == 0, result.output
    with TTFont(out / "italic.woff2") as font:
        assert font.flavor == "woff2"
        assert font["hhea"].caretOffset == -74


def test_save_error_is_logged_and_fails(
    ttf_path: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, log: list[str]
) -> None:
    from foundrytools_cli.lib.core.font import Font as LibFont

    def broken_save(*_args: object, **_kwargs: object) -> None:
        raise OSError("disk full")

    monkeypatch.setattr(LibFont, "save", broken_save)
    result = CliRunner().invoke(
        cli, ["os2", "set-attrs", "-wght", "700", str(ttf_path), "-out", str(tmp_path / "o")]
    )
    assert result.exit_code == 1
    assert any("disk full" in message for message in log)
    assert not any("File saved" in message for message in log)


def test_gsub_freeze_features_makes_new_files(
    fonts_dir: Path, tmp_path: Path, log: list[str]
) -> None:
    folder = tmp_path / "fonts"
    folder.mkdir()
    # The Italic has no small caps.
    names = ("SourceSans3-Regular.otf", "SourceSans3-It.otf")
    before = {n: Path(shutil.copy(fonts_dir / n, folder / n)).read_bytes() for n in names}
    args = ("gsub", "freeze-features", folder, "-f", "smcp", "--suffix", "SC")
    assert _invoke(*args, "--dry-run").exit_code == 0
    assert len(list(folder.iterdir())) == 2
    result = _invoke(*args)
    assert result.exit_code == 0, result.output
    assert {p.name for p in folder.iterdir()} == {*names, "SourceSans3SC-Regular.otf"}
    assert {n: (folder / n).read_bytes() for n in names} == before
    assert any("Feature not found: smcp" in line for line in log)
    assert any("Reserved Font Name" in line for line in log)


def test_gsub_remove_features_completes_the_family(
    fonts_dir: Path, tmp_path: Path, log: list[str]
) -> None:
    folder = tmp_path / "fonts"
    folder.mkdir()
    names = ("SourceSans3-Regular.otf", "SourceSans3-It.otf")
    before = {n: Path(shutil.copy(fonts_dir / n, folder / n)).read_bytes() for n in names}
    args = ("gsub", "remove-features", folder, "-f", "smcp")
    # No place for the copies: the folder of the fonts would be the one of the originals.
    assert _invoke(*args).exit_code == 2
    assert _invoke(*args, "-out", folder).exit_code == 1
    assert any("is the original font" in line for line in log)
    out = tmp_path / "out"
    result = _invoke(*args, "-out", out)
    assert result.exit_code == 0, result.output
    assert {p.name for p in out.iterdir()} == set(names)
    assert "smcp" not in _feature_tags(out / names[0])
    assert {n: (folder / n).read_bytes() for n in names} == before
