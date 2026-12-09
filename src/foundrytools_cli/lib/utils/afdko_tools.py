"""Run the AFDKO command line tools (tx, sfntedit, makeotf...)."""

import os
import subprocess  # nosec B404
import sys
import sysconfig
from pathlib import Path


def _scripts_dirs() -> list[str]:
    dirs = [sysconfig.get_path("scripts"), str(Path(sys.executable).parent)]
    return list(dict.fromkeys(d for d in dirs if d))


def ensure_afdko_on_path() -> None:
    """
    Put the folder of the interpreter's scripts, where the AFDKO executables are installed, first
    on ``PATH``. It is not always there (a virtual environment that is not activated, pipx, uv
    tool), and the AFDKO Python tools (``checkoutlinesufo``, ``makeotf``) run ``tx`` and others
    through ``PATH``.
    """
    paths = os.environ.get("PATH", "").split(os.pathsep)
    missing = [d for d in _scripts_dirs() if d not in paths]
    if missing:
        os.environ["PATH"] = os.pathsep.join([*missing, *paths])


def run_afdko_tool(args: list[str]) -> bool:
    """
    Run an AFDKO command line tool, with its output suppressed.

    The tools are found next to the Python interpreter (see :func:`ensure_afdko_on_path`).

    :param args: The tool name followed by its arguments.
    :type args: list[str]
    :return: ``True`` if the tool succeeded, ``False`` otherwise.
    :rtype: bool
    """
    ensure_afdko_on_path()
    try:
        # Fixed tool names; the arguments are file paths.
        subprocess.run(  # nosec B603
            args,
            check=True,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
    except (subprocess.CalledProcessError, OSError):
        return False
    return True
