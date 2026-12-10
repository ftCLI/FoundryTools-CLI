import importlib
import subprocess  # nosec B404
import sys
import types
from pathlib import Path
from typing import Any

import pytest

from foundrytools_cli.lib.utils import afdko_tools


@pytest.fixture(autouse=True)
def _reset_bin_dir() -> Any:
    yield
    afdko_tools.set_afdko_bin_dir(None)


def test_bin_dir_and_env_come_first(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    env_dir = tmp_path / "env"
    monkeypatch.setenv(afdko_tools.AFDKO_BIN_ENV, str(env_dir))
    afdko_tools.set_afdko_bin_dir(tmp_path / "set")
    dirs = afdko_tools._scripts_dirs()
    assert dirs[:2] == [str(tmp_path / "set"), str(env_dir)]
    assert str(Path(sys.executable).parent) in dirs


def test_frozen_bundle_dir_is_searched(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv(afdko_tools.AFDKO_BIN_ENV, raising=False)
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "_MEIPASS", str(tmp_path), raising=False)
    assert afdko_tools._scripts_dirs()[0] == str(tmp_path)


def test_ensure_afdko_on_path_prepends(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PATH", "/usr/bin")
    afdko_tools.set_afdko_bin_dir(tmp_path)
    afdko_tools.ensure_afdko_on_path()
    assert afdko_tools.os.environ["PATH"].split(afdko_tools.os.pathsep)[0] == str(tmp_path)


def test_executables_run_without_console(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[dict[str, Any]] = []

    def fake_run(args: list[str], **kwargs: Any) -> None:
        calls.append({"args": args, **kwargs})

    monkeypatch.setattr(afdko_tools.subprocess, "run", fake_run)
    assert afdko_tools.run_afdko_tool(["tx", "-t1", "a", "b"])
    assert calls[0]["args"] == ["tx", "-t1", "a", "b"]
    assert calls[0]["creationflags"] == afdko_tools.CREATE_NO_WINDOW


def test_failing_executable_returns_false(monkeypatch: pytest.MonkeyPatch) -> None:
    def fake_run(args: list[str], **kwargs: Any) -> None:
        raise subprocess.CalledProcessError(1, args)

    monkeypatch.setattr(afdko_tools.subprocess, "run", fake_run)
    assert not afdko_tools.run_afdko_tool(["tx"])


@pytest.mark.parametrize(("result", "expected"), [(None, True), (0, True), (2, False)])
def test_makeotf_runs_in_process(
    monkeypatch: pytest.MonkeyPatch, result: int | None, expected: bool
) -> None:
    from afdko import makeotf

    seen: list[list[str]] = []

    def fake_main(args: list[str]) -> int | None:
        seen.append(args)
        print("makeotf output")
        return result

    def no_subprocess(*args: Any, **kwargs: Any) -> None:
        raise AssertionError("makeotf must not run as a separate process")

    monkeypatch.setattr(makeotf, "main", fake_main)
    monkeypatch.setattr(afdko_tools.subprocess, "run", no_subprocess)
    assert afdko_tools.run_afdko_tool(["makeotf", "-f", "a.pfa", "-o", "a.otf"]) is expected
    assert seen == [["-f", "a.pfa", "-o", "a.otf"]]


def test_makeotf_sys_exit_is_a_failure(monkeypatch: pytest.MonkeyPatch) -> None:
    from afdko import makeotf

    def fake_main(args: list[str]) -> None:
        sys.exit(1)

    monkeypatch.setattr(makeotf, "main", fake_main)
    assert not afdko_tools.run_afdko_tool(["makeotf"])


def test_hide_console_windows_does_nothing_off_windows(monkeypatch: pytest.MonkeyPatch) -> None:
    import cffsubr

    monkeypatch.setattr(sys, "platform", "linux")
    original = cffsubr._run_embedded_tx
    afdko_tools.hide_console_windows()
    assert cffsubr._run_embedded_tx is original


def test_hide_console_windows_wraps_once(monkeypatch: pytest.MonkeyPatch) -> None:
    fake_cffsubr = types.ModuleType("cffsubr")
    fake_ttfautohint = types.ModuleType("ttfautohint")
    seen: list[dict[str, Any]] = []
    fake_cffsubr._run_embedded_tx = lambda *a, **k: seen.append(k)  # type: ignore[attr-defined]
    fake_ttfautohint.run = lambda *a, **k: seen.append(k)  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "cffsubr", fake_cffsubr)
    monkeypatch.setitem(sys.modules, "ttfautohint", fake_ttfautohint)
    monkeypatch.setattr(sys, "platform", "win32")

    afdko_tools.hide_console_windows()
    wrapped = fake_cffsubr._run_embedded_tx  # type: ignore[attr-defined]
    afdko_tools.hide_console_windows()
    assert fake_cffsubr._run_embedded_tx is wrapped  # type: ignore[attr-defined]

    fake_cffsubr._run_embedded_tx("tx")  # type: ignore[attr-defined]
    fake_ttfautohint.run("in", "out")  # type: ignore[attr-defined]
    assert seen == [
        {"creationflags": afdko_tools.CREATE_NO_WINDOW},
        {"creationflags": afdko_tools.CREATE_NO_WINDOW},
    ]


def test_css_kit_is_a_deprecated_alias() -> None:
    sys.modules.pop("foundrytools_cli.lib.utils.css_kit", None)
    with pytest.warns(DeprecationWarning, match="css_builder"):
        css_kit = importlib.import_module("foundrytools_cli.lib.utils.css_kit")
    from foundrytools_cli.lib.utils import css_builder

    assert css_kit.write_css_kits is css_builder.write_css_kits
    assert css_kit.WebFontEntry is css_builder.WebFontEntry
