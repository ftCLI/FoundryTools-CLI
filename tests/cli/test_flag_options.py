"""Flags that turn off a default (``--keep-*``) must reach the task as False."""

import shutil
from pathlib import Path

import pytest
from click.testing import CliRunner

from foundrytools_cli.__main__ import cli
from foundrytools_cli.lib import Font


@pytest.mark.parametrize(
    ("flag", "option"),
    [
        ("--keep-hinting", "remove_hinting"),
        ("--keep-unused-subroutines", "remove_unused_subroutines"),
    ],
)
def test_keep_flags_reach_correct_contours(
    fonts_dir: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, flag: str, option: str
) -> None:
    seen: dict = {}

    def fake(self: Font, **kwargs: object) -> set[str]:
        seen.update(kwargs)
        return set()

    monkeypatch.setattr(Font, "correct_contours", fake)
    shutil.copy(fonts_dir / "IBMPlexSans-Regular.ttf", tmp_path)
    for args, expected in (([], True), ([flag], False)):
        result = CliRunner().invoke(
            cli, ["font", "correct-contours", str(tmp_path / "IBMPlexSans-Regular.ttf"), *args]
        )
        assert result.exit_code == 0, result.output
        assert seen[option] is expected
