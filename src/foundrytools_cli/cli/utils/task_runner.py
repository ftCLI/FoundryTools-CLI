from collections.abc import Callable, Generator
from pathlib import Path
from typing import Any, get_type_hints

import click

from foundrytools_cli.cli.utils.logger import is_debug, log_exception, logger
from foundrytools_cli.cli.utils.timer import Timer
from foundrytools_cli.lib import Font
from foundrytools_cli.lib.batch import FontResult, FontStatus, SaveOptions, SavePolicy, run_batch
from foundrytools_cli.lib.utils.font_finder import (
    FinderError,
    FinderFilter,
    FinderOptions,
    FontFinder,
)


class NoFontsFoundError(Exception):
    """Raised when no fonts are found by the FontFinder"""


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
        on_filtered (Callable | None): Called with each font left out by the filter.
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
        self.on_filtered: Callable[[Font], None] | None = None
        self.save_if_modified = True
        self.force_modified = False
        self.show_progress = True
        self.config = TaskRunnerConfig(options=options, task_callable=task)
        self.filtered_out = 0
        self.saved = 0
        self.unchanged = 0
        self.failed = 0
        self._changes: dict[str, list[str]] = {}

    def run(self) -> None:
        """
        Executes a task processing multiple fonts. When a font fails, or when no font is found,
        the command exits with status 1 after processing all the fonts.
        """
        total_timer = Timer(
            logger=logger.opt(colors=True).info if self.show_progress else None,
            text="Elapsed time <cyan>{:0.4f} seconds</>",
        )
        total_timer.start()
        # A font fails when the task raises or logs an error: the errors logged while a font is
        # processed are collected here.
        self._errors: list[str] = []
        sink_id = logger.add(self._errors.append, level="ERROR", format="{message}")
        found = 0
        try:
            # Fonts are opened one at a time, so that large folders do not keep every file open.
            batch = run_batch(
                self.generate_fonts(),
                self._run_task,
                save_options=self.config.save_options,
                policy=self._save_policy(),
                on_start=self._on_start,
                on_result=self._on_result,
                reraise=(click.exceptions.Exit,),
                on_output_conflict=self._on_output_conflict,
            )
            found = len(batch.results)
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
        finally:
            logger.remove(sink_id)
        total_timer.stop()
        if found > 1 and self.show_progress:
            saving = self.save_if_modified or self.force_modified
            if saving and self.config.save_options.dry_run:
                summary = f"{self.saved} would be saved, {self.unchanged} unchanged"
            elif saving:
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
        finder.on_filtered = self.on_filtered
        self.filtered_out = 0
        yield from finder.generate_fonts()
        self.filtered_out = finder.filtered_out

    def _save_policy(self) -> SavePolicy:
        if self.force_modified:
            return SavePolicy.ALWAYS
        if self.save_if_modified:
            return SavePolicy.IF_CHANGED
        return SavePolicy.NEVER

    def _run_task(self, font: Font) -> bool:
        # The error is logged here, so that the font counts as failed and is not saved (unless
        # ``force_modified`` is set), as the commands have always done.
        try:
            changed = bool(self.task(font, **self.config.task_options))
            # The report is taken before saving: saving can reload the font and its tables.
            if changed and (self.config.save_options.dry_run or is_debug()):
                self._changes = font.changes()
            return changed
        except click.exceptions.Exit:
            raise
        except Exception as e:  # pylint: disable=broad-except
            log_exception(e)
            return False

    def _on_start(self, font: Font) -> None:
        self._errors.clear()
        self._changes = {}
        if self.show_progress:
            logger.info(f"Processing file {font.file}")

    def _log_changes(self, log: Callable[[str], None]) -> None:
        """Log the changes of the font, table by table (``OS/2  usWeightClass: 400 -> 500``)."""
        for tag, lines in self._changes.items():
            for line in lines:
                log(f"  {tag:<4}  {line}")

    @staticmethod
    def _on_output_conflict(wanted: Path, used: Path) -> None:
        logger.warning(
            f"{wanted} was already saved by another font of this run: saving to {used.name} instead"
        )

    def _on_result(self, _font: Font, result: FontResult) -> None:
        if result.status is FontStatus.FAILED and result.error is not None:
            log_exception(result.error)
        elif result.status is FontStatus.SAVED:
            if result.dry_run:
                logger.info(f"Dry run: would be saved to {result.out_file}")
                self._log_changes(logger.info)
            else:
                self._log_changes(logger.debug)
                logger.success(f"File saved to {result.out_file}")
        elif self.save_if_modified:
            logger.skip("No changes made")  # type: ignore
        if self.show_progress:
            logger.opt(colors=True).info(f"Processing time: <cyan>{result.elapsed:0.4f} seconds</>")
            print()  # add a newline after each font
        if self._errors:
            self.failed += 1
        elif result.status is FontStatus.SAVED:
            self.saved += 1
        else:
            self.unchanged += 1
