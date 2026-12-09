"""Run the AFDKO command line tools (tx, sfntedit, makeotf...)."""

import os
import subprocess  # nosec B404
import sys
import sysconfig
from pathlib import Path


def _scripts_dirs() -> list[str]:
    dirs = [sysconfig.get_path("scripts"), str(Path(sys.executable).parent)]
    return list(dict.fromkeys(d for d in dirs if d))


def run_afdko_tool(args: list[str]) -> bool:
    """
    Run an AFDKO command line tool, with its output suppressed.

    The tools are installed next to the Python interpreter, which is not always on ``PATH`` (a
    virtual environment that is not activated, pipx, uv tool), and some of them (``makeotf``) run
    other tools: the folder of the interpreter's scripts is put first on ``PATH``.

    :param args: The tool name followed by its arguments.
    :type args: list[str]
    :return: ``True`` if the tool succeeded, ``False`` otherwise.
    :rtype: bool
    """
    env = dict(os.environ)
    env["PATH"] = os.pathsep.join([*_scripts_dirs(), env.get("PATH", "")])
    try:
        # Fixed tool names; the arguments are file paths.
        subprocess.run(  # nosec B603
            args,
            env=env,
            check=True,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
    except (subprocess.CalledProcessError, OSError):
        return False
    return True
