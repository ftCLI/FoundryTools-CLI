"""Run the AFDKO command line tools (tx, sfntedit, makeotf...)."""

import contextlib
import io
import os
import subprocess  # nosec B404
import sys
import sysconfig
from collections.abc import Callable
from pathlib import Path
from typing import Any

#: Environment variable naming a folder that holds the AFDKO executables. It is searched first.
AFDKO_BIN_ENV = "FOUNDRYTOOLS_AFDKO_BIN"

#: ``creationflags`` that keep a child process from opening a console window on Windows.
CREATE_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)

_bin_dir: Path | None = None


def set_afdko_bin_dir(path: str | Path | None) -> None:
    """
    Set the folder that holds the AFDKO executables (``tx``, ``sfntedit``, ``makeotfexe``...).

    Applications that bundle the executables in another place, such as one frozen with
    PyInstaller, call this once at startup. ``None`` goes back to the default search.

    :param path: The folder, or ``None``.
    :type path: str | Path | None
    """
    global _bin_dir  # noqa: PLW0603
    _bin_dir = Path(path) if path is not None else None


def _scripts_dirs() -> list[str]:
    dirs: list[str] = []
    if _bin_dir is not None:
        dirs.append(str(_bin_dir))
    if os.environ.get(AFDKO_BIN_ENV):
        dirs.append(os.environ[AFDKO_BIN_ENV])
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        dirs.append(str(sys._MEIPASS))
    dirs += [sysconfig.get_path("scripts"), str(Path(sys.executable).parent)]
    return list(dict.fromkeys(d for d in dirs if d))


def ensure_afdko_on_path() -> None:
    """
    Put the folders where the AFDKO executables can be first on ``PATH``: the folder set with
    :func:`set_afdko_bin_dir`, the one named by the ``FOUNDRYTOOLS_AFDKO_BIN`` environment
    variable, the bundle folder of a frozen application, and the folder of the interpreter's
    scripts. The latter is not always on ``PATH`` (a virtual environment that is not activated,
    pipx, uv tool), and the AFDKO Python tools (``checkoutlinesufo``, ``makeotf``) run ``tx`` and
    others through ``PATH``.
    """
    paths = os.environ.get("PATH", "").split(os.pathsep)
    missing = [d for d in _scripts_dirs() if d not in paths]
    if missing:
        os.environ["PATH"] = os.pathsep.join([*missing, *paths])


def _run_makeotf(args: list[str]) -> bool:
    """
    Run ``makeotf`` in this process. ``makeotf`` is a Python script, not an executable: an
    application frozen with PyInstaller has no ``makeotf`` command to run.
    """
    from afdko import makeotf  # noqa: PLC0415

    sink = io.StringIO()
    try:
        with contextlib.redirect_stdout(sink), contextlib.redirect_stderr(sink):
            code = makeotf.main(args)
    except SystemExit as error:
        code = error.code
    return code in (None, 0)


_IN_PROCESS: dict[str, Callable[[list[str]], bool]] = {"makeotf": _run_makeotf}


def run_afdko_tool(args: list[str]) -> bool:
    """
    Run an AFDKO command line tool, with its output suppressed.

    The executables are found as :func:`ensure_afdko_on_path` describes. ``makeotf`` runs in this
    process. On Windows no console window is opened.

    :param args: The tool name followed by its arguments.
    :type args: list[str]
    :return: ``True`` if the tool succeeded, ``False`` otherwise.
    :rtype: bool
    """
    ensure_afdko_on_path()
    in_process = _IN_PROCESS.get(args[0])
    if in_process is not None:
        return in_process(args[1:])
    try:
        # Fixed tool names; the arguments are file paths.
        subprocess.run(  # nosec B603
            args,
            check=True,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=CREATE_NO_WINDOW,
        )
    except (subprocess.CalledProcessError, OSError):
        return False
    return True


def hide_console_windows() -> None:
    """
    Keep the command line tools that cffsubr and ttfautohint-py start from opening a console
    window on Windows.

    A GUI application on Windows has no console, so every child process opens a console window
    that closes at once but takes the focus. Call this once at startup of such an application;
    command line programs do not need it. It does nothing on other systems.

    It wraps ``cffsubr._run_embedded_tx`` (private: check it when upgrading cffsubr; tested with
    0.4.0) and ``ttfautohint.run`` (tested with ttfautohint-py 0.6.1) so that they pass
    ``CREATE_NO_WINDOW``. :func:`run_afdko_tool` passes it already.
    """
    if sys.platform != "win32":
        return

    import cffsubr  # noqa: PLC0415
    import ttfautohint  # noqa: PLC0415

    def without_console(original: Callable[..., Any]) -> Callable[..., Any]:
        if getattr(original, "_foundrytools_no_console", False):
            return original

        def wrapper(*args: Any, **kwargs: Any) -> Any:
            kwargs.setdefault("creationflags", CREATE_NO_WINDOW)
            return original(*args, **kwargs)

        wrapper._foundrytools_no_console = True  # type: ignore[attr-defined]
        return wrapper

    cffsubr._run_embedded_tx = without_console(cffsubr._run_embedded_tx)  # type: ignore[attr-defined]
    ttfautohint.run = without_console(ttfautohint.run)
