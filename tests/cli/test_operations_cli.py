import shutil
from pathlib import Path

import click
from click.testing import CliRunner

from foundrytools_cli.cli.utils.operations import command_from, option_from
from foundrytools_cli.lib import Font
from foundrytools_cli.lib.operations import Operation, OperationResult, Param


def test_option_from() -> None:
    flag = option_from(Param("keep", bool, default=False, help="Keep it."))
    assert flag.is_flag and flag.default is False and flag.opts == ["--keep"]
    ranged = option_from(Param("count", int, default=1, min=0, max=9))
    assert isinstance(ranged.type, click.IntRange) and ranged.show_default
    real = option_from(Param("ratio", float, min=0))
    assert isinstance(real.type, click.FloatRange) and not real.show_default
    choice = option_from(Param("mode", str, default="a", choices=("a", "b"), flags=("-m",)))
    assert isinstance(choice.type, click.Choice) and choice.opts == ["-m"]
    assert choice.name == "mode"


def _run(font: Font, size: int, fail: bool) -> OperationResult:
    result = OperationResult(modified=True)
    result.info(f"Size {size}", ["b", "a"])
    if fail:
        result.error("It failed")
    font.t_os_2.weight_class = 100 * size
    return result


OPERATION = Operation(
    id="test.size",
    run=_run,
    description="""
    Set the weight class.

    More text.
    """,
    params=(Param("size", int, default=4, min=1, max=9), Param("fail", bool, default=False)),
    cff_only=True,
)


def test_command_from(fonts_dir: Path, tmp_path: Path, log: list[str]) -> None:
    command = command_from(OPERATION)
    assert command.name == "size"
    runner = CliRunner()
    help_text = runner.invoke(command, ["--help"]).output
    assert "Set the weight class.\n\n  More text." in help_text
    assert "[default: 4; 1<=x<=9]" in help_text

    source = tmp_path / "source"
    source.mkdir()
    for name in ("IBMPlexSans-Regular.otf", "IBMPlexSans-Regular.ttf", "TestVF.ttf"):
        shutil.copy(fonts_dir / name, source)
    out = tmp_path / "out"
    result = runner.invoke(command, [str(source), "--size", "5", "-out", str(out)])
    assert result.exit_code == 0, result.output
    assert "Size 5: b, a" in log
    # cff_only: only the OTF is processed.
    assert [p.name for p in out.iterdir()] == ["IBMPlexSans-Regular.otf"]
    with Font(out / "IBMPlexSans-Regular.otf") as font:
        assert font.t_os_2.weight_class == 500

    result = runner.invoke(command, [str(fonts_dir), "--fail", "--dry-run"])
    assert result.exit_code == 1
    assert "It failed" in log

    result = runner.invoke(command, [str(fonts_dir), "--size", "0"])
    assert result.exit_code == 2


def test_log_result_values(log: list[str]) -> None:
    from foundrytools_cli.cli.utils.operations import log_result

    result = OperationResult()
    result.info("italic_angle", old="-12.0", new="0.0")
    result.info("is_italic", old="False")
    result.warning("Glyphs <a>", ["x<y"])
    log_result(result)
    assert log[-3:] == ["italic_angle: -12.0 -> 0.0", "is_italic: False -> OK", "Glyphs <a>: x<y"]
