"""The ``head.modified`` timestamp is set on save only with ``--recalc-timestamp``."""

from pathlib import Path

import pytest
from click.testing import CliRunner
from fontTools.ttLib import TTFont

from foundrytools_cli.__main__ import cli
from foundrytools_cli.lib.core.font import Font

OLD = 3_000_000_000  # Jan 24 2019


def _set_old_timestamp(path: Path) -> None:
    font = TTFont(path, recalcTimestamp=False)
    font["head"].modified = OLD
    font.save(path)


def _modified(path: Path) -> int:
    with TTFont(path, lazy=True) as font:
        return int(font["head"].modified)


@pytest.mark.parametrize(
    "command",
    [["otf", "autohint"], ["otf", "dehint"], ["otf", "recalc-stems"], ["otf", "recalc-zones"]],
)
def test_otf_commands_keep_timestamp(command: list[str], otf_path: Path, tmp_path: Path) -> None:
    _set_old_timestamp(otf_path)
    out = tmp_path / "out"
    result = CliRunner().invoke(cli, [*command, str(otf_path), "-out", str(out)])
    assert result.exit_code == 0, result.output
    assert _modified(out / otf_path.name) == OLD


@pytest.mark.parametrize("command", [["otf", "autohint"], ["ttf", "autohint"]])
def test_recalc_timestamp_is_honoured(
    command: list[str], otf_path: Path, ttf_path: Path, tmp_path: Path
) -> None:
    path = otf_path if command[0] == "otf" else ttf_path
    _set_old_timestamp(path)
    out = tmp_path / "out"
    result = CliRunner().invoke(cli, [*command, str(path), "-out", str(out), "-rts"])
    assert result.exit_code == 0, result.output
    assert _modified(out / path.name) > OLD


def test_font_from_ttfont_does_not_set_timestamp(otf_path: Path) -> None:
    ttfont = TTFont(otf_path)  # recalcTimestamp=True, the fontTools default
    ttfont["head"].modified = OLD
    font = Font(ttfont)
    assert font.t_head.modified_timestamp == OLD
    assert ttfont["head"].modified == OLD
    assert ttfont.recalcTimestamp is True


def test_reload_does_not_set_timestamp(otf_path: Path) -> None:
    _set_old_timestamp(otf_path)
    font = Font(otf_path, recalc_timestamp=True)
    font.reload()
    assert font.t_head.modified_timestamp == OLD
    assert font.ttfont.recalcTimestamp is True


def test_replaced_ttfont_keeps_save_options(otf_path: Path) -> None:
    font = Font(otf_path, recalc_timestamp=True, recalc_bboxes=False)
    font.ttfont = TTFont(otf_path, recalcTimestamp=False)
    assert font.ttfont.recalcTimestamp is True
    assert font.ttfont.recalcBBoxes is False
