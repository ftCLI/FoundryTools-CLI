import json
from pathlib import Path

from click.testing import CliRunner

from foundrytools_cli.__main__ import cli
from foundrytools_cli.lib import Font


def _recipe(tmp_path: Path, steps: list[dict]) -> Path:
    file = tmp_path / "recipe.json"
    file.write_text(json.dumps({"version": 1, "steps": steps}), encoding="utf-8")
    return file


def test_run(fonts_dir: Path, tmp_path: Path, log: list[str]) -> None:
    recipe = _recipe(
        tmp_path,
        [{"op": "fix.overlaps-bit", "params": {"mode": "set"}}, {"op": "fix.italic-angle"}],
    )
    out = tmp_path / "out"
    result = CliRunner().invoke(
        cli, ["run", str(recipe), str(fonts_dir / "IBMPlexSans-Regular.otf"), "-out", str(out)]
    )
    assert result.exit_code == 0, result.output
    assert "[1/2] fix.overlaps-bit: TrueType fonts only" in log
    assert "[2/2] fix.italic-angle" in log


def test_run_saves_once(fonts_dir: Path, tmp_path: Path, log: list[str]) -> None:
    font_file = tmp_path / "font.ttf"
    font_file.write_bytes((fonts_dir / "IBMPlexSans-Regular.ttf").read_bytes())
    with Font(font_file) as font:
        font.t_head.set_bit("flags", 3, False)
        font.t_post.italic_angle = -10
        font.save(font_file)
    recipe = _recipe(tmp_path, [{"op": "fix.integer-ppem-if-hinted"}, {"op": "fix.italic-angle"}])
    result = CliRunner().invoke(cli, ["run", str(recipe), str(font_file)])
    assert result.exit_code == 0, result.output
    assert sum("File saved to" in m for m in log) == 1
    with Font(font_file) as font:
        assert font.t_head.table.flags & (1 << 3)
        assert font.t_post.italic_angle == 0


def test_run_invalid_recipe(fonts_dir: Path, tmp_path: Path) -> None:
    recipe = _recipe(tmp_path, [{"op": "fix.nothing"}])
    result = CliRunner().invoke(cli, ["run", str(recipe), str(fonts_dir)])
    assert result.exit_code == 2
    assert "Unknown operation fix.nothing" in result.output


def test_run_dry_run(fonts_dir: Path, tmp_path: Path, log: list[str]) -> None:
    font_file = tmp_path / "font.ttf"
    font_file.write_bytes((fonts_dir / "IBMPlexSans-Regular.ttf").read_bytes())
    with Font(font_file) as font:
        font.t_post.italic_angle = -10
        font.save(font_file)
    before = font_file.read_bytes()
    recipe = _recipe(tmp_path, [{"op": "fix.italic-angle"}])
    result = CliRunner().invoke(cli, ["run", str(recipe), str(font_file), "--dry-run"])
    assert result.exit_code == 0, result.output
    assert any(m.startswith("Dry run: would be saved to") for m in log)
    assert "  post  italicAngle: -10 -> 0" in log
    assert font_file.read_bytes() == before
