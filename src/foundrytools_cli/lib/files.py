"""
The names, folders and dates of font files: what ``ftcli utils font-renamer``, ``font-organizer``
and ``sync-timestamps`` do, without logging, so that a caller can show the result before any file
is moved.

The new place of each font is computed first (:func:`renamed_file`, :func:`organized_dir`); then
:func:`plan_moves` tells, for a batch, which moves can be done in their order (a file already
there, or taken by an earlier move of the batch, stops a move); :func:`move_file` moves one.
"""

from __future__ import annotations

import os
import platform
import re
from collections.abc import Iterable
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path

from fontTools.misc.timeTools import epoch_diff
from pathvalidate import sanitize_filename, sanitize_filepath

from foundrytools_cli.lib.constants import T_HEAD, T_NAME
from foundrytools_cli.lib.core.font import Font

__all__ = [
    "NAME_SOURCES",
    "Move",
    "MoveStatus",
    "SimulatedFiles",
    "file_stem",
    "file_timestamps",
    "folder_timestamps",
    "head_timestamps",
    "lwfn_name",
    "move_file",
    "organized_dir",
    "organized_file",
    "plan_moves",
    "remove_empty_dirs",
    "renamed_file",
    "set_created_timestamp",
    "set_file_timestamps",
    "set_modified_timestamp",
]

#: The sources of a new file name, by the number ``font-renamer -s`` takes.
NAME_SOURCES: dict[int, str] = {
    1: "FamilyName-StyleName",
    2: "PostScript Name",
    3: "Full Font Name",
    4: "CFF fontNames (CFF fonts only)",
    5: "CFF TopDict FullName (CFF fonts only)",
    6: "Macintosh LWFN (LaserWriter Font Naming) using 5:3:3 rule",
}

#: The length of a 5:3:3 name of a PostScript name without capitals (5 + 3 + 3).
_LWFN_FALLBACK_LENGTH = 11


def lwfn_name(postscript_name: str) -> str:
    """
    Apply the Macintosh LaserWriter Font Naming (LWFN) 5:3:3 rule.

    The name is divided into words, each starting with a capital letter: the first word keeps
    up to 5 characters, the others up to 3; hyphens are dropped.

    >>> lwfn_name("Helvetica-BoldOblique")
    'HelveBolObl'
    >>> lwfn_name("AGaramond-Bold")
    'AGarBol'
    >>> lwfn_name("Optima")
    'Optim'
    """
    name = postscript_name.replace("-", "")
    words = re.findall(r"[A-Z][a-z]*", name)
    if not words:
        # PostScript names should start with a capital; a name without any is cut instead.
        return name[:_LWFN_FALLBACK_LENGTH]
    return "".join(word[: 5 if i == 0 else 3] for i, word in enumerate(words))


def _family_style(font: Font) -> str:
    family_name = str(font.t_name.table.getBestFamilyName())
    subfamily_name = str(font.t_name.table.getBestSubFamilyName())
    return f"{family_name}-{subfamily_name}".replace(" ", "").replace(".", "")


def _variable_stem(font: Font) -> str:
    family_name = font.t_name.table.getBestFamilyName().replace(" ", "").strip()
    if font.flags.is_italic:
        family_name += "-Italic"
    axes = font.t_fvar.table.axes
    if not axes:
        raise RuntimeError("No axes found in the variable font.")
    file_name = f"{family_name}[{','.join([axis.axisTag for axis in axes])}]"
    return str(sanitize_filename(file_name, platform="auto"))


def file_stem(font: Font, source: int = 1) -> str:
    """
    The new file name of a font, without its extension, from one of :data:`NAME_SOURCES`.

    A variable font is always named ``FamilyName[axes]`` (``-Italic`` added for an italic
    font). A TrueType font takes source 1 when source 4 or 5 (CFF names) is asked.

    :param font: The font.
    :param source: The source of the name (1 to 6).
    :return: The name, sanitized for the file system.
    :raises ValueError: If ``source`` is not one of :data:`NAME_SOURCES`.
    :raises RuntimeError: If a variable font has no axes.
    """
    if source not in NAME_SOURCES:
        raise ValueError("Invalid source value.")
    if font.is_variable:
        return _variable_stem(font)
    if font.is_tt and source in (4, 5):
        source = 1
    if source == 1:
        file_name = _family_style(font)
    elif source == 2:
        file_name = str(font.t_name.table.getDebugName(6))
    elif source == 3:
        file_name = str(font.t_name.table.getBestFullName())
    elif source == 4 and font.is_cff:
        file_name = font.t_cff_.table.cff.fontNames[0]
    elif source == 5 and font.is_cff:
        file_name = font.t_cff_.top_dict.FullName
    elif source == 6:
        file_name = lwfn_name(_family_style(font))
    else:
        raise ValueError("Invalid source value.")
    return str(sanitize_filename(file_name, platform="auto"))


def renamed_file(font: Font, source: int = 1, directory: Path | None = None) -> Path:
    """
    The file a font gets when renamed from ``source`` (see :func:`file_stem`): in its own folder,
    or in ``directory``, with the extension of its kind (``.otf``, ``.woff2``...).

    :raises AttributeError: If the font has no file and no ``directory`` is given.
    """
    if directory is None:
        if font.file is None:
            raise AttributeError("Font file is None")
        directory = font.file.parent
    # The extension goes in the name given, so that a dot in the name ("Font 1.5") stays in it.
    name = Path(file_stem(font, source=source) + font.get_file_ext())
    return font.get_file_path(file=name, extension=font.get_file_ext(), output_dir=directory)


def organized_dir(
    font: Font,
    base_dir: Path,
    by_manufacturer: bool = False,
    by_font_revision: bool = False,
    by_extension: bool = False,
) -> Path:
    """
    The folder a font goes to when organized in ``base_dir``: a folder for its family
    (``Family vX.XXX`` by font revision), in a folder for its manufacturer (name ID 8) when
    asked and it has one, with a folder for each kind of file inside when asked.
    """
    family_name = sanitize_filename(font.ttfont[T_NAME].getBestFamilyName() or "Unknown family")
    manufacturer_name = sanitize_filename(font.ttfont[T_NAME].getDebugName(8) or "")
    font_revision = sanitize_filename(f"v{font.ttfont[T_HEAD].fontRevision:.3f}")
    extension = font.get_file_ext().replace(".", "")

    out_dir = base_dir
    if by_manufacturer and manufacturer_name:
        out_dir = out_dir.joinpath(manufacturer_name)
    if by_font_revision and font_revision:
        out_dir = out_dir.joinpath(f"{family_name} {font_revision}")
    else:
        out_dir = out_dir.joinpath(family_name)
    if by_extension:
        out_dir = out_dir.joinpath(extension)
    return Path(sanitize_filepath(out_dir, platform="auto"))


def organized_file(
    font: Font,
    base_dir: Path,
    by_manufacturer: bool = False,
    by_font_revision: bool = False,
    by_extension: bool = False,
    name: str | None = None,
) -> Path:
    """
    The file a font gets when organized (see :func:`organized_dir`), with its own file name or
    ``name`` (as :func:`renamed_file` gives it, to rename and organize in one move).

    :raises AttributeError: If the font has no file and no ``name`` is given.
    """
    if name is None:
        if font.file is None:
            raise AttributeError("Font file is None")
        name = font.file.name
    out_dir = organized_dir(font, base_dir, by_manufacturer, by_font_revision, by_extension)
    return font.get_file_path(file=out_dir.joinpath(name))


class SimulatedFiles:
    """
    The files of a batch of moves as they would be at each point of the batch: a later move sees
    the files that earlier moves would have taken or freed.
    """

    def __init__(self) -> None:
        self._taken: set[Path] = set()
        self._freed: set[Path] = set()

    def exists(self, path: Path) -> bool:
        """Whether the file would exist at this point of the batch."""
        if path in self._taken:
            return True
        return path.exists() and path not in self._freed

    def taken(self, path: Path) -> bool:
        """Whether an earlier move of the batch takes this file."""
        return path in self._taken

    def move(self, old: Path, new: Path) -> None:
        """Record that ``old`` would be moved to ``new``."""
        self._taken.discard(old)
        self._freed.add(old)
        self._freed.discard(new)
        self._taken.add(new)


class MoveStatus(StrEnum):
    """What :func:`plan_moves` tells of a move."""

    #: The file can be moved.
    MOVE = "move"
    #: The file is there already: nothing to do.
    SAME = "same"
    #: Another file has the name, now or after an earlier move of the batch: not moved.
    EXISTS = "exists"


@dataclass(frozen=True)
class Move:
    """A file and the place it gets."""

    source: Path
    target: Path
    status: MoveStatus


def _same_file(a: Path, b: Path) -> bool:
    """Whether two paths name one file, as a change of case does on Windows and macOS."""
    try:
        return a.exists() and b.exists() and os.path.samefile(a, b)
    except OSError:
        return False


def plan_moves(moves: Iterable[tuple[Path, Path]]) -> list[Move]:
    """
    Tell, for each ``(source, target)`` in its order, whether the move can be done: a target
    that another file has, or that an earlier move of the batch takes, stops it. A target that is
    the source with another case (``font.otf`` -> ``Font.otf``) can be moved.
    """
    files = SimulatedFiles()
    plan = []
    for source, target in moves:
        if source == target:
            status = MoveStatus.SAME
        elif files.exists(target) and not (not files.taken(target) and _same_file(source, target)):
            status = MoveStatus.EXISTS
        else:
            status = MoveStatus.MOVE
            files.move(source, target)
        plan.append(Move(source, target, status))
    return plan


def move_file(source: Path, target: Path) -> None:
    """
    Move a file, creating the folders of ``target``.

    :raises FileExistsError: If another file is at ``target``.
    """
    if target.exists() and not _same_file(source, target):
        raise FileExistsError(f"{target} already exists")
    target.parent.mkdir(parents=True, exist_ok=True)
    source.rename(target)


def remove_empty_dirs(directory: Path, stop_at: Path | None = None) -> list[Path]:
    """
    Remove ``directory`` if empty, then its parents while they are empty, never ``stop_at`` nor
    above it (pass the folder that was organized).

    :return: The folders removed, in their order.
    """
    stop = stop_at.resolve() if stop_at is not None else None
    removed = []
    while directory.is_dir() and (stop is None or directory.resolve() != stop):
        if any(directory.iterdir()):
            break
        directory.rmdir()
        removed.append(directory)
        directory = directory.parent
    return removed


def head_timestamps(font: Font) -> tuple[int, int]:
    """``head.created`` and ``head.modified`` of a font (seconds since 1904, as in the table)."""
    head = font.ttfont[T_HEAD]
    return head.created, head.modified


def folder_timestamps(files: dict[Path, tuple[int, int]]) -> dict[Path, tuple[int, int]]:
    """
    The timestamps of the folders of ``files`` (each file with its created and modified
    timestamps): the oldest created and the newest modified of the files in each folder,
    subfolders included.
    """
    folders = {file.parent for file in files}
    return {
        folder: (
            min(times[0] for file, times in files.items() if file.is_relative_to(folder)),
            max(times[1] for file, times in files.items() if file.is_relative_to(folder)),
        )
        for folder in folders
    }


def file_timestamps(path: Path) -> tuple[int | None, int]:
    """
    The created (on Windows only, else ``None``) and modified timestamps of a file, in the
    seconds since 1904 of the head table.
    """
    stat = path.stat()
    created = int(stat.st_ctime) - epoch_diff if platform.system() == "Windows" else None
    return created, int(stat.st_mtime) - epoch_diff


def set_created_timestamp(path: Path, created: int) -> bool:
    """
    Give a file or a folder the creation time ``created`` (seconds since 1904, as in the head
    table). Only Windows lets it be set.

    :return: Whether it was set (``False`` off Windows).
    :raises ImportError: On Windows, if ``win32_setctime`` is not installed.
    """
    if platform.system() != "Windows":
        return False
    try:
        from win32_setctime import setctime  # noqa: PLC0415 - Windows only
    except ImportError as e:
        raise ImportError(
            "Unable to set file creation time on Windows. Please install the "
            "win32_setctime package."
        ) from e
    setctime(path, created + epoch_diff)
    return True


def set_modified_timestamp(path: Path, modified: int) -> None:
    """Give a file or a folder the modified and access time ``modified`` (seconds since 1904)."""
    os.utime(path, (modified + epoch_diff, modified + epoch_diff))


def set_file_timestamps(path: Path, created: int | None, modified: int) -> None:
    """
    Give a file or a folder the timestamps of a head table: :func:`set_created_timestamp` (when
    ``created`` is given; Windows only) and :func:`set_modified_timestamp`.
    """
    if created is not None:
        set_created_timestamp(path, created)
    set_modified_timestamp(path, modified)
