"""The library layer must not depend on the command line layer."""

import ast
from pathlib import Path

LIB_DIR = Path(__file__).parents[1] / "src" / "foundrytools_cli" / "lib"
FORBIDDEN = ("foundrytools_cli.cli", "click", "rich", "loguru")


def _imported_modules(path: Path) -> set[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    modules = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            modules.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            modules.add(node.module)
    return modules


def test_lib_does_not_import_cli_layer() -> None:
    offenders = []
    for path in LIB_DIR.rglob("*.py"):
        for module in _imported_modules(path):
            if any(module == f or module.startswith(f + ".") for f in FORBIDDEN):
                offenders.append(f"{path.relative_to(LIB_DIR)}: {module}")
    assert not offenders, "\n".join(offenders)
