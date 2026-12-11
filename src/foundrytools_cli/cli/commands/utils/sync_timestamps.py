import os
import platform
from pathlib import Path

from fontTools.misc.timeTools import epoch_diff, timestampToString

from foundrytools_cli.cli.utils.logger import logger
from foundrytools_cli.lib import FontFinder
from foundrytools_cli.lib.constants import T_HEAD

# Placeholder for `setctime`, and `import_error`
SETCTIME = None
IMPORT_ERROR = None

# Conditionally import win32_setctime if running on Windows
if platform.system() == "Windows":
    try:
        from win32_setctime import setctime

        SETCTIME = setctime
    except (ImportError, Exception) as exc:
        SETCTIME = None
        IMPORT_ERROR = exc


__all__ = ["main"]


def _get_file_timestamps(input_path: Path, recursive: bool = True) -> dict[Path, tuple[int, int]]:
    finder = FontFinder(input_path)
    finder.options.recursive = recursive
    font_timestamps = {}
    # One font open at a time.
    for font in finder.generate_fonts():
        with font:
            if font.file:
                head = font.ttfont[T_HEAD]
                font_timestamps[font.file] = (head.created, head.modified)

    return font_timestamps


def _get_folder_timestamps(
    folders: set[Path],
    files_timestamps: dict[Path, tuple[int, int]],
) -> dict[Path, tuple[int, int]]:
    folder_timestamps = {
        folder: (
            min(
                files_timestamps[file][0]
                for file in files_timestamps
                if file.is_relative_to(folder)
            ),
            max(
                files_timestamps[file][1]
                for file in files_timestamps
                if file.is_relative_to(folder)
            ),
        )
        for folder in folders
    }

    return folder_timestamps


def _log_planned_timestamps(path: Path, timestamps: tuple[int, int]) -> None:
    """Log the current and the new modified timestamp (and created timestamp on Windows)."""
    current_mtime = int(path.stat().st_mtime) - epoch_diff
    if platform.system() == "Windows":
        current_ctime = int(path.stat().st_ctime) - epoch_diff
        logger.info(
            f"Dry run: created timestamp  : {timestampToString(current_ctime)} -> "
            f"{timestampToString(timestamps[0])}"
        )
    logger.info(
        f"Dry run: modified timestamp : {timestampToString(current_mtime)} -> "
        f"{timestampToString(timestamps[1])}"
    )


def _set_timestamps(path_timestamps: dict[Path, tuple[int, int]], dry_run: bool = False) -> None:
    for path, timestamps in path_timestamps.items():
        logger.opt(colors=True).info(f"Current path: <light-cyan>{path}</>")
        if dry_run:
            _log_planned_timestamps(path, timestamps)
            print()
            continue

        # Set the file creation time on Windows. Figure out a way to do this on other platforms.
        if platform.system() == "Windows":
            _set_windows_ctime(path, timestamps[0])
        _set_mtime_and_atime(path, timestamps[1])
        print()


def _set_windows_ctime(path: Path, timestamp: int) -> None:
    if SETCTIME is None:
        raise ImportError(
            "Unable to set file creation time on Windows. Please install the "
            "win32_setctime package."
        ) from IMPORT_ERROR

    try:
        SETCTIME(path, timestamp + epoch_diff)
        logger.info(f"created timestamp  : {timestampToString(timestamp)}")
    except Exception as e:
        logger.error(f"Error setting file creation time: {e}")


def _set_mtime_and_atime(path: Path, timestamp: int) -> None:
    try:
        os.utime(path, (timestamp + epoch_diff, timestamp + epoch_diff))
        logger.info(f"modified timestamp : {timestampToString(timestamp)}")
        logger.info(f"access timestamp   : {timestampToString(timestamp)}")
    except Exception as e:
        logger.error(f"Error setting file timestamps: {e}")


def main(input_path: Path, recursive: bool = False, dry_run: bool = False) -> None:
    """
    Aligns files created and modified timestamps with the created and modified values stored in the
    head table. With ``dry_run``, only logs the current and the new timestamps.
    """

    logger.info("Collecting file and folder timestamps...")
    file_timestamps = _get_file_timestamps(input_path, recursive=recursive)
    if not file_timestamps:
        logger.error("No valid font files found.")
        return

    folders = {file.parent for file in file_timestamps}
    folder_timestamps = _get_folder_timestamps(folders, file_timestamps)

    _set_timestamps(file_timestamps, dry_run=dry_run)
    _set_timestamps(folder_timestamps, dry_run=dry_run)
