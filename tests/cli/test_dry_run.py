import os
import shutil
from pathlib import Path

from click.testing import CliRunner

from foundrytools_cli.__main__ import cli
from foundrytools_cli.lib import Font


def _invoke(*args: object) -> int:
    result = CliRunner().invoke(cli, [str(a) for a in args])
    return result.exit_code


def test_dry_run_reports_path_and_changes(ttf_path: Path, tmp_path: Path, log: list[str]) -> None:
    out = tmp_path / "out"
    before = ttf_path.read_bytes()
    assert (
        _invoke("os2", "set-attrs", ttf_path, "--weight-class", 500, "--dry-run", "-out", out) == 0
    )
    assert f"Dry run: would be saved to {out / ttf_path.name}" in log
    assert "  OS/2  usWeightClass: 400 -> 500" in log
    assert not out.exists()  # D3: no folder in a dry run
    assert ttf_path.read_bytes() == before


def test_dry_run_name_and_table_changes(ttf_path: Path, log: list[str]) -> None:
    assert _invoke("name", "set-name", ttf_path, "-n", 1, "-s", "Foo Sans", "--dry-run") == 0
    assert '  name  (3, 1, 0x409) ID 1: "IBM Plex Sans" -> "Foo Sans"' in log
    log.clear()
    assert _invoke("font", "del-table", ttf_path, "-t", "DSIG", "--dry-run") == 0
    assert "  DSIG  removed" in log


def test_dry_run_suffix_with_no_overwrite(ttf_path: Path, log: list[str]) -> None:
    assert _invoke("os2", "set-attrs", ttf_path, "--weight-class", 500, "--dry-run", "-no-ow") == 0
    assert any(m.startswith("Dry run: would be saved to") and "#1" in m for m in log)


def test_output_dir_created_when_saving(ttf_path: Path, tmp_path: Path) -> None:
    out = tmp_path / "a" / "b"
    assert _invoke("os2", "set-attrs", ttf_path, "--weight-class", 500, "-out", out) == 0
    assert (out / ttf_path.name).exists()


def test_debug_logs_changes(ttf_path: Path, tmp_path: Path, log: list[str]) -> None:
    args = ("os2", "set-attrs", ttf_path, "--weight-class", 600, "-out", tmp_path)
    assert _invoke("--debug", *args) == 0
    assert "  OS/2  usWeightClass: 400 -> 600" in log
    log.clear()
    assert _invoke(*args) == 0
    assert not any("usWeightClass" in m for m in log)


def test_no_dry_run_in_ttf_otf_converter(ttf_path: Path, otf_path: Path) -> None:
    assert _invoke("ttf", "dehint", ttf_path, "--dry-run") == 2
    assert _invoke("otf", "dehint", otf_path, "--dry-run") == 2
    assert _invoke("converter", "ttf2otf", ttf_path, "--dry-run") == 2


def test_dry_run_in_otf_recalc_zones_and_stems(otf_path: Path, log: list[str]) -> None:
    # The two commands that only change Private dict values keep --dry-run.
    font = Font(otf_path)
    private = font.ttfont["CFF "].cff.topDictIndex[0].Private
    private.BlueValues = [-20, 0]
    private.StdVW = 50
    font.save(otf_path)
    before = otf_path.read_bytes()
    for command in ("recalc-zones", "recalc-stems"):
        log.clear()
        assert _invoke("otf", command, otf_path, "--dry-run") == 0
        assert f"Dry run: would be saved to {otf_path}" in log
        assert "  CFF   changed" in log
    assert otf_path.read_bytes() == before


def test_font_renamer_dry_run_sees_batch_conflicts(
    fonts_dir: Path, tmp_path: Path, log: list[str]
) -> None:
    for name in ("a.ttf", "b.ttf"):
        shutil.copy(fonts_dir / "IBMPlexSans-Regular.ttf", tmp_path / name)
    assert _invoke("utils", "font-renamer", tmp_path, "--dry-run") == 0
    dry = [m for m in log if "-->" in m or "was not renamed" in m]
    log.clear()
    assert _invoke("utils", "font-renamer", tmp_path) == 0
    real = [m for m in log if "-->" in m or "was not renamed" in m]
    assert len(dry) == len(real) == 2
    assert sum("was not renamed" in m for m in dry) == 1


def test_sync_timestamps_dry_run(ttf_path: Path, log: list[str]) -> None:
    mtime = os.stat(ttf_path).st_mtime
    assert _invoke("utils", "sync-timestamps", ttf_path.parent, "--dry-run") == 0
    assert any(m.startswith("Dry run: modified timestamp") for m in log)
    assert os.stat(ttf_path).st_mtime == mtime


def test_assistant_init_yes(ttf_path: Path) -> None:
    assert _invoke("assistant", "init", ttf_path.parent, "-y") == 0
    assert _invoke("assistant", "init", ttf_path.parent, "-q") == 2


def test_font_changes(ttf_path: Path) -> None:
    with Font(ttf_path) as font:
        assert font.changes() == {}
        font.t_os_2.weight_class = 500
        font.t_post.italic_angle = -12.5
        font.t_glyf.mark_modified()
        del font.ttfont["DSIG"]
        changes = font.changes()
    assert changes == {
        "DSIG": ["removed"],
        "OS/2": ["usWeightClass: 400 -> 500"],
        "glyf": ["changed"],
        "post": ["italicAngle: 0 -> -12.5"],
    }
