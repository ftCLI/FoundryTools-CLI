import subprocess  # nosec B404
import sys
from pathlib import Path
from typing import Any

import pytest

from foundrytools_cli.lib.utils import afdko_tools


def test_scripts_dirs_include_the_interpreter_folder() -> None:
    assert str(Path(sys.executable).parent) in afdko_tools._scripts_dirs()


def test_ensure_afdko_on_path_prepends(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PATH", "/nowhere")
    afdko_tools.ensure_afdko_on_path()
    paths = afdko_tools.os.environ["PATH"].split(afdko_tools.os.pathsep)
    assert paths[-1] == "/nowhere"
    assert paths[0] == afdko_tools._scripts_dirs()[0]


def test_executable_runs_with_output_suppressed(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[dict[str, Any]] = []

    def fake_run(args: list[str], **kwargs: Any) -> None:
        calls.append({"args": args, **kwargs})

    monkeypatch.setattr(afdko_tools.subprocess, "run", fake_run)
    assert afdko_tools.run_afdko_tool(["tx", "-t1", "a", "b"])
    assert calls[0]["args"] == ["tx", "-t1", "a", "b"]
    assert calls[0]["stdout"] is subprocess.DEVNULL


def test_failing_executable_returns_false(monkeypatch: pytest.MonkeyPatch) -> None:
    def fake_run(args: list[str], **kwargs: Any) -> None:
        raise subprocess.CalledProcessError(1, args)

    monkeypatch.setattr(afdko_tools.subprocess, "run", fake_run)
    assert not afdko_tools.run_afdko_tool(["tx"])
