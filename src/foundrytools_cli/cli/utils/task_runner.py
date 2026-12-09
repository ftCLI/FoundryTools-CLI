from collections.abc import Callable, Generator
from dataclasses import dataclass
from pathlib import Path
from typing import Any, get_type_hints

import click

from foundrytools_cli.cli.utils.logger import log_exception, logger
from foundrytools_cli.cli.utils.timer import Timer
from foundrytools_cli.lib import Font
from foundrytools_cli.lib.utils.font_finder import (
    FinderError,
    FinderFilter,
    FinderOptions,
    FontFinder,
)


class FontSaveError(Exception):
    """Raised when there is an error saving a font"""


class NoFontsFoundError(Exception):
    """Raised when no fonts are found by the FontFinder"""


@dataclass
class SaveOptions:
    """
    A class that specifies how to save the font.
    """

    reorder_tables: bool | None = True
    suffix: str = ""
    output_dir: Path | None = None
    overwrite: bool = False
    dry_run: bool = False


class TaskRunnerConfig:
    """
    Handle options for TaskRunner.
    """

    def __init__(self, task_callable: Callable, options: dict[str, Any]):
        self.task = task_callable
        self.filter = FinderFilter()
        self.finder_options = FinderOptions()
        self.save_options = SaveOptions()
        self.task_options: dict[str, Any] = {}
        self._handle_options(options)

    def _handle_options(self, options: dict[str, Any]) -> None:
        self._parse_finder_options(options)
        self._parse_save_options(options)
        self._parse_task_options(options)

    def _parse_finder_options(self, options: dict[str, Any]) -> None:
        self._set_options(self.finder_options, options)

    def _parse_save_options(self, options: dict[str, Any]) -> None:
        self._set_options(self.save_options, options)

    def _parse_task_options(self, options: dict[str, Any]) -> None:
        if "kwargs" in get_type_hints(self.task):
            self.task_options.update(
                {
                    k: v
                    for k, v in options.items()
                    if k not in get_type_hints(FinderOptions)
                    and k not in get_type_hints(SaveOptions)
                }
            )
        for key, value in options.items():
            if key in get_type_hints(self.task):
                self.task_options.update({key: value})

    @staticmethod
    def _set_options(
        options_group: dict | FinderOptions | SaveOptions, options: dict[str, Any]
    ) -> None:
        """
        Update attributes of an options_group with provided options if the attribute exists.
        """
        for key, value in options.items():
            if hasattr(options_group, key):
                setattr(options_group, key, value)


class TaskRunner:
    """
    A class for running tasks on multiple fonts.

    Attributes:
        input_path (Path): The input path to search for fonts.
        task (Callable): The task to be executed.
        filter (FinderFilter): The filter to apply to the FontFinder.
        save_if_modified (bool): Whether to save the font if it has been modified. Set to False
            when the saving process is handled by the task itself. Defaults to True.
        force_modified (bool): Whether to force the font to be saved even if it has not been
            modified. Set to True when it's not possible to determine if the font has been modified,
            or when it's too expensive to check. Defaults to False.
        config (TaskRunnerConfig): A configuration object containing FinderOptions, SaveOptions,
            and specific task options.
    """

    def __init__(
        self,
        input_path: Path,
        task: Callable,
        **options: dict[str, Any],
    ) -> None:
        """
        Initialize a new instance of the class.

        Args:
            input_path (Path): The input path to search for fonts.
            task (Callable): The task to be executed.
            **options (Dict[str, Any]): A dictionary containing the options to be parsed.
        """
        self.input_path = input_path
        self.task = task
        self.filter = FinderFilter()
        self.save_if_modified = True
        self.force_modified = False
        self.show_progress = True
        self.config = TaskRunnerConfig(options=options, task_callable=task)
        self.filtered_out = 0
        self.saved = 0
        self.unchanged = 0
        self.failed = 0

    def run(self) -> None:
        """
        Executes a task processing multiple fonts. When a font fails, or when no font is found,
        the command exits with status 1 after processing all the fonts.
        """
        timer = Timer(
            logger=logger.opt(colors=True).info if self.show_progress else None,
            text="Processing time: <cyan>{:0.4f} seconds</>",
        )
        total_timer = Timer(
            logger=logger.opt(colors=True).info if self.show_progress else None,
            text="Elapsed time <cyan>{:0.4f} seconds</>",
        )
        total_timer.start()
        # Fonts are opened one at a time, so that large folders do not keep every file open.
        found = 0
        try:
            for font in self.generate_fonts():
                found += 1
                self._process_font(font, timer=timer)
            if not found and self.filtered_out:
                # The fonts found are not the kind the command works on: nothing failed.
                logger.warning(
                    f"No fonts to process in {self.input_path}: {self.filtered_out} font(s) "
                    "skipped, this command does not apply to them"
                )
            elif not found:
                raise NoFontsFoundError(f"No fonts found in {self.input_path}")
        except (FinderError, NoFontsFoundError) as e:
            logger.error(str(e))
            self.failed += 1
        total_timer.stop()
        if found > 1 and self.show_progress:
            if self.config.save_options.dry_run:
                summary = f"{self.saved} would be saved, {self.unchanged} unchanged"
            elif self.save_if_modified or self.force_modified:
                summary = f"{self.saved} saved, {self.unchanged} unchanged"
            else:
                summary = f"{self.saved + self.unchanged} processed"
            logger.info(f"{found} fonts: {summary}, {self.failed} failed")
        if self.failed:
            ctx = click.get_current_context(silent=True)
            if ctx is not None:
                ctx.exit(1)

    def generate_fonts(self) -> Generator[Font, None, None]:
        """Yield the fonts found with the runner's finder options and filter."""
        finder = FontFinder(
            input_path=self.input_path, options=self.config.finder_options, filter_=self.filter
        )
        self.filtered_out = 0
        yield from finder.generate_fonts()
        self.filtered_out = finder.filtered_out

    def _process_font(self, font: Font, timer: Timer) -> None:
        # A font fails when the task raises or logs an error.
        errors: list[str] = []
        sink_id = logger.add(lambda m: errors.append(m), level="ERROR", format="{message}")
        try:
            with font:
                timer.start()
                if self.show_progress:
                    logger.info(f"Processing file {font.file}")
                task_result = bool(self._execute_task(font))
                saved = self._save_or_skip(font, task_status=task_result)
                timer.stop()
                if self.show_progress:
                    print()  # add a newline after each font
        finally:
            logger.remove(sink_id)
        if errors:
            self.failed += 1
        elif saved:
            self.saved += 1
        else:
            self.unchanged += 1

    def _execute_task(self, font: Font) -> bool:
        try:
            return bool(self.task(font, **self.config.task_options))
        except click.exceptions.Exit:
            raise
        except Exception as e:
            log_exception(e)
            return False

    def _save_or_skip(self, font: Font, task_status: bool) -> bool:
        """Save the font if needed; return True if it was saved."""
        if not self._font_should_be_saved(task_status=task_status):
            if self.save_if_modified:
                logger.skip("No changes made")  # type: ignore
            return False
        return self._save_font_to_file(font)

    def _font_should_be_saved(self, task_status: bool) -> bool:
        return (self.save_if_modified and task_status) or self.force_modified

    def _save_font_to_file(self, font: Font) -> bool:
        if self.config.save_options.dry_run:
            logger.info("Dry run: the font is not saved")
            return True
        try:
            out_file = self._get_out_file_name(font)
            font.save(out_file, reorder_tables=self.config.save_options.reorder_tables)
            logger.success(f"File saved to {out_file}")
            return True
        except Exception as e:
            log_exception(e)
            return False

    def _get_out_file_name(self, font: Font) -> Path:
        return font.get_file_path(
            output_dir=self.config.save_options.output_dir,
            extension=font.get_file_ext(),
            overwrite=self.config.save_options.overwrite,
            suffix=self.config.save_options.suffix,
        )
