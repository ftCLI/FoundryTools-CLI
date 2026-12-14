"""Loading the library, or the command line, must not load the heavy optional dependencies.

afdko, ttfautohint, defcon, ufo2ft, cffsubr and skia-pathops are imported in the functions that use
them, so that a program (or a command) that does not need them starts faster, and an application
bundle can leave out the ones it never calls.
"""

import subprocess
import sys

import pytest

HEAVY = ("afdko", "ttfautohint", "defcon", "ufo2ft", "cffsubr", "pathops")

MODULES = (
    "foundrytools_cli.lib",
    "foundrytools_cli.lib.convert",
    "foundrytools_cli.lib.batch",
    "foundrytools_cli.lib.assistant.session",
    "foundrytools_cli.lib.operations.recipe",
    "foundrytools_cli.__main__",
)


@pytest.mark.parametrize("module", MODULES)
def test_import_does_not_load_heavy_dependencies(module: str) -> None:
    code = (
        "import sys\n"
        f"import {module}\n"
        f"print(','.join(sorted(m for m in {HEAVY!r} if m in sys.modules)))\n"
    )
    result = subprocess.run(
        [sys.executable, "-c", code], capture_output=True, text=True, check=True
    )
    assert result.stdout.strip() == "", f"{module} loads {result.stdout.strip()}"
