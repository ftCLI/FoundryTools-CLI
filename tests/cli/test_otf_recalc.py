"""End-to-end checks of ``ftcli otf recalc-stems`` and ``ftcli otf recalc-zones``."""

from pathlib import Path

from click.testing import CliRunner
from fontTools.ttLib import TTFont

from foundrytools_cli.__main__ import cli
from foundrytools_cli.lib import Font


def _run(*args: str, exit_code: int = 0) -> str:
    result = CliRunner().invoke(cli, ["otf", *args], catch_exceptions=False)
    assert result.exit_code == exit_code, result.output
    return result.output


def _private(path: Path):  # type: ignore[no-untyped-def]
    return TTFont(path)["CFF "].cff.topDictIndex[0].Private


def test_recalc_zones_keeps_the_zones_it_does_not_measure(otf_path: Path, tmp_path: Path) -> None:
    out = tmp_path / "out"
    _run("recalc-zones", str(otf_path), "-out", str(out))
    private = _private(out / otf_path.name)
    # IBM Plex Sans: 369-375 and 323-329 are not measured and are kept.
    assert private.BlueValues == [-12, 0, 369, 375, 516, 528, 698, 710, 740, 740]
    assert private.OtherBlues == [-212, -200, 323, 329]


def test_recalc_zones_replace_and_manual_zones(otf_path: Path, tmp_path: Path) -> None:
    out = tmp_path / "out"
    _run("recalc-zones", str(otf_path), "--replace", "-z", "ascender=740,752", "-out", str(out))
    private = _private(out / otf_path.name)
    assert private.BlueValues == [-12, 0, 516, 528, 698, 710, 740, 752]
    assert private.OtherBlues == [-212, -200]


def test_recalc_zones_rejects_malformed_zones(otf_path: Path) -> None:
    output = _run("recalc-zones", str(otf_path), "-z", "x-height=486", exit_code=2)
    assert "NAME=FLAT,OVERSHOOT" in output


def test_recalc_stems_includes_std_values_in_stem_snap(otf_path: Path, tmp_path: Path) -> None:
    out = tmp_path / "out"
    _run("recalc-stems", str(otf_path), "-out", str(out))
    private = _private(out / otf_path.name)
    assert private.StdHW in private.StemSnapH
    assert private.StdVW in private.StemSnapV
    assert private.StemSnapH == sorted(private.StemSnapH)


def test_recalc_stems_report_does_not_change_the_font(otf_path: Path, tmp_path: Path) -> None:
    out = tmp_path / "out"
    _run("recalc-stems", str(otf_path), "--report", "-out", str(out))
    assert not (out / otf_path.name).exists()


def test_recalc_zones_sets_blue_scale_when_missing(otf_path: Path, tmp_path: Path) -> None:
    # Fonts converted from TrueType have an empty Private dict.
    with TTFont(otf_path) as font:
        private = font["CFF "].cff.topDictIndex[0].Private
        for key in ("BlueValues", "OtherBlues", "BlueScale", "BlueShift", "BlueFuzz"):
            private.rawDict.pop(key, None)
            vars(private).pop(key, None)
        font.save(otf_path)
    out = tmp_path / "out"
    _run("recalc-zones", str(otf_path), "-out", str(out))
    private = _private(out / otf_path.name)
    # fontTools does not write values equal to the defaults, which are the values for 1000 UPM.
    assert private.BlueScale == 0.039625
    assert private.BlueShift == 7
    assert private.BlueValues[:2] == [-12, 0]


def test_recalc_zones_second_run_changes_nothing(otf_path: Path, tmp_path: Path) -> None:
    # A font converted from TrueType: an empty Private dict, at 1000 and at 2048 UPM.
    for upm in (1000, 2048):
        with TTFont(otf_path) as font:
            private = font["CFF "].cff.topDictIndex[0].Private
            for key in ("BlueValues", "OtherBlues", "BlueScale", "BlueShift", "BlueFuzz"):
                private.rawDict.pop(key, None)
                vars(private).pop(key, None)
            path = tmp_path / f"font-{upm}.otf"
            font.save(path)
        if upm != 1000:  # noqa: PLR2004
            scaled = Font(path)
            scaled.scale_upm(upm)
            scaled.save(path)
        _run("recalc-zones", str(path))
        before = path.stat().st_mtime_ns
        _run("recalc-zones", str(path))
        # The second run finds nothing to change and does not save the font.
        assert path.stat().st_mtime_ns == before
