import platform
from pathlib import Path

from fontTools.misc.timeTools import timestampToString

from foundrytools_cli.cli.utils.logger import logger
from foundrytools_cli.lib import FontFinder
from foundrytools_cli.lib.files import (
    file_timestamps,
    folder_timestamps,
    head_timestamps,
    set_created_timestamp,
    set_modified_timestamp,
)

__all__ = ["main"]


def _get_file_timestamps(input_path: Path, recursive: bool = True) -> dict[Path, tuple[int, int]]:
    finder = FontFinder(input_path)
    finder.options.recursive = recursive
    font_timestamps = {}
    # One font open at a time.
    for font in finder.generate_fonts():
        with font:
            if font.file:
                font_timestamps[font.file] = head_timestamps(font)

    return font_timestamps


def _log_planned_timestamps(path: Path, timestamps: tuple[int, int]) -> None:
    """Log the current and the new modified timestamp (and created timestamp on Windows)."""
    current_ctime, current_mtime = file_timestamps(path)
    if current_ctime is not None:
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
    try:
        set_created_timestamp(path, timestamp)
        logger.info(f"created timestamp  : {timestampToString(timestamp)}")
    except ImportError:
        raise
    except Exception as e:
        logger.error(f"Error setting file creation time: {e}")


def _set_mtime_and_atime(path: Path, timestamp: int) -> None:
    try:
        set_modified_timestamp(path, timestamp)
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
    file_times = _get_file_timestamps(input_path, recursive=recursive)
    if not file_times:
        logger.error("No valid font files found.")
        return

    _set_timestamps(file_times, dry_run=dry_run)
    _set_timestamps(folder_timestamps(file_times), dry_run=dry_run)
