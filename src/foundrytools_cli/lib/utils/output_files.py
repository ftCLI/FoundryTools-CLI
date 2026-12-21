"""
The names of the files that the commands write.

:func:`output_file` takes the place of ``fontTools.misc.cliTools.makeOutputFileName``, which splits
the name at its last dot (``Font 1.5 Regular`` became ``Font 1``) and removed a ``#N`` from the
end of the name even when overwriting, so that ``Font#2.ttf`` saved in place overwrote
``Font.ttf``.

Within :func:`collect_outputs` (:func:`foundrytools_cli.lib.batch.run_batch` opens one), the files
written are remembered: :func:`claim_output` gives a font of the run that would write a file
already written by another font the next free number instead, also when overwriting, so that one
font does not silently take the place of another. The names are compared without regard to case,
as Windows and macOS do.
"""

import os
import re
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from pathlib import Path

__all__ = ["OutputFiles", "claim_output", "collect_outputs", "output_file"]

_NUMBER = re.compile(r"#\d+$")

ConflictCallback = Callable[[Path, Path], None]


def _numbered(base: str, directory: Path, extension: str, n: int) -> Path:
    return directory / f"{base}#{n}{extension}"


def output_file(
    stem: str,
    directory: Path,
    extension: str,
    suffix: str = "",
    overwrite: bool = True,
) -> Path:
    """
    The file ``directory/stem + suffix + extension``. The stem is taken as it is: a dot in it is
    not the start of an extension. Without ``overwrite``, a file that exists gets the first number
    free (``#1``, ``#2``...) before the extension; a number already at the end of the stem is
    replaced, not added to (``Font#1`` gives ``Font#2``, not ``Font#1#1``).

    :param stem: The name of the file without its extension.
    :param directory: The folder of the file.
    :param extension: The extension, with its dot (``".ttf"``).
    :param suffix: A suffix added to the stem.
    :param overwrite: Return the file even if it exists.
    :return: The file.
    """
    path = directory / f"{stem}{suffix}{extension}"
    if overwrite or not path.exists():
        return path
    base = _NUMBER.sub("", stem) + suffix
    n = 1
    while (path := _numbered(base, directory, extension, n)).exists():
        n += 1
    return path


def _key(path: Path) -> str:
    return os.path.abspath(path).casefold()


class OutputFiles:
    """The files written by one run of a command."""

    def __init__(self, on_conflict: ConflictCallback | None = None) -> None:
        """
        :param on_conflict: Receives the file asked for and the one given instead, when the first
            is already written by the run.
        """
        self.on_conflict = on_conflict
        self._files: set[str] = set()

    def __contains__(self, path: Path) -> bool:
        return _key(path) in self._files

    def claim(self, path: Path, overwrite: bool = True) -> Path:
        """
        Remember ``path`` as written and return it; if the run wrote it already, return the first
        numbered file free instead (also not existing, without ``overwrite``).
        """
        if path not in self:
            self._files.add(_key(path))
            return path
        base = _NUMBER.sub("", path.stem)
        n = 1
        while True:
            new = _numbered(base, path.parent, path.suffix, n)
            if new not in self and (overwrite or not new.exists()):
                break
            n += 1
        self._files.add(_key(new))
        if self.on_conflict is not None:
            self.on_conflict(path, new)
        return new


_ACTIVE: ContextVar[OutputFiles | None] = ContextVar("foundrytools_output_files", default=None)


@contextmanager
def collect_outputs(on_conflict: ConflictCallback | None = None) -> Iterator[OutputFiles]:
    """
    Remember the files written inside the block (see :func:`claim_output`). Inside another
    block, the files of that one are used, and ``on_conflict`` is ignored.
    """
    active = _ACTIVE.get()
    if active is not None:
        yield active
        return
    outputs = OutputFiles(on_conflict)
    token = _ACTIVE.set(outputs)
    try:
        yield outputs
    finally:
        _ACTIVE.reset(token)


def claim_output(path: Path, overwrite: bool = True) -> Path:
    """
    The file to write ``path`` to: ``path`` itself, unless another font of the run inside
    :func:`collect_outputs` wrote it (see :meth:`OutputFiles.claim`). Outside such a run, ``path``.
    """
    active = _ACTIVE.get()
    return path if active is None else active.claim(path, overwrite)
