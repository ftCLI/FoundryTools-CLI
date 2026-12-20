from pathlib import Path

from foundrytools_cli.cli.utils.logger import logger
from foundrytools_cli.lib import Font
from foundrytools_cli.lib.files import SimulatedFiles, organized_dir, remove_empty_dirs

__all__ = ["main"]


def _remove_empty_directories(directory: Path, stop_at: Path | None = None) -> None:
    """Removes empty directories recursively, never ``stop_at`` nor above it, and logs them."""
    for removed in remove_empty_dirs(directory, stop_at=stop_at):
        logger.opt(colors=True).success(f"{removed} <magenta>--></> <red>Deleted</>")


def main(
    font: Font,
    in_path: Path,
    sort_by_manufacturer: bool = False,
    sort_by_font_revision: bool = False,
    sort_by_extension: bool = False,
    delete_empty_directories: bool = False,
    dry_run: bool = False,
    files: SimulatedFiles | None = None,
) -> None:
    """
    Organizes the given font files based on specified sorting options.

    Args:
        font (Font): The font object to be organized.
        in_path (Path): The input path where the font file is located.
        sort_by_manufacturer (bool, optional): Whether to sort by manufacturer. Defaults to False.
        sort_by_font_revision (bool, optional): Whether to sort by font revision. Defaults to False.
        sort_by_extension (bool, optional): Whether to sort by file extension. Defaults to False.
        delete_empty_directories (bool, optional): Whether to delete empty directories after moving
            the font file. Defaults to False.
        dry_run (bool, optional): Only log where the font would be moved. Defaults to False.
        files (SimulatedFiles, optional): In a dry run, the files of the batch as the real run
            would leave them, so that conflicts between fonts of the batch are reported.

    Raises:
        AttributeError: If the font file is None.
    """
    if font.file is None:
        raise AttributeError("Font file is None")

    # The folders are created in the input folder, or in the folder of the input file.
    base_dir = in_path if in_path.is_dir() else in_path.parent
    with font:
        out_dir = organized_dir(
            font,
            base_dir,
            by_manufacturer=sort_by_manufacturer,
            by_font_revision=sort_by_font_revision,
            by_extension=sort_by_extension,
        )
        if not dry_run:
            out_dir.mkdir(parents=True, exist_ok=True)

        new_file = font.get_file_path(file=out_dir.joinpath(font.file.name), overwrite=True)
        simulated = dry_run and files is not None

        if font.file == new_file:
            logger.skip("No changes made")  # type: ignore
        elif files.exists(new_file) if simulated and files is not None else new_file.exists():
            logger.opt(colors=True).warning(
                f"<red>{new_file.relative_to(base_dir)}</> already exists"
            )
        elif dry_run:
            if files is not None:
                files.move(font.file, new_file)
            logger.opt(colors=True).info(
                f"Dry run: {font.file.relative_to(base_dir)} <magenta>--></> "
                f"<green>{new_file.relative_to(base_dir)}</>"
            )
        else:
            font.file.rename(new_file)
            logger.opt(colors=True).success(
                f"{font.file.relative_to(base_dir)} <magenta>--></> "
                f"<green>{new_file.relative_to(base_dir)}</>"
            )

        if delete_empty_directories and not dry_run:
            _remove_empty_directories(font.file.parent, stop_at=base_dir)
