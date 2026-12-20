from foundrytools_cli.cli.utils.logger import logger
from foundrytools_cli.lib import Font
from foundrytools_cli.lib.files import SimulatedFiles, renamed_file

__all__ = ["main"]


def main(
    font: Font, source: int = 1, dry_run: bool = False, files: SimulatedFiles | None = None
) -> None:
    """
    Renames the given font files.

    :param files: In a dry run, the files of the batch as the real run would leave them, so that
        two fonts that would get the same name are reported as in the real run.
    """
    if font.file is None:
        raise AttributeError("Font file is None")
    old_file = font.file
    if source in (4, 5) and font.is_tt:
        logger.warning(
            f"source=4 and source=5 can be used for OTF files only. Using source=1 for "
            f"{old_file.name}"
        )

    new_file = renamed_file(font, source=source)
    if new_file == old_file:
        logger.skip(f"{old_file.name} is already named correctly")  # type: ignore
        return

    exists = files.exists(new_file) if dry_run and files is not None else new_file.exists()
    if exists:
        logger.warning(f"Another file named {new_file.name} already exists")
        logger.skip(f"{old_file.name} was not renamed")  # type: ignore
        return

    if dry_run:
        if files is not None:
            files.move(old_file, new_file)
        logger.info(f"Dry run: {old_file.name} --> {new_file.name}")
        return

    try:
        old_file.rename(new_file)
        logger.opt(colors=True).info(
            f"<light-black>{old_file.name}</> --> <bold><magenta>{new_file.name}</></>"
        )
    except Exception as e:
        logger.error(f"Error renaming {old_file.name}: {e}")
        return
