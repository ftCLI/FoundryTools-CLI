"""
Run a task on many fonts and save the results.

This is the engine behind the ``ftcli`` commands, usable without the command line: it does not
print or log anything. Each font gives a :class:`FontResult`, and callbacks report progress.

.. code-block:: python

    from foundrytools_cli.lib import FontFinder
    from foundrytools_cli.lib.batch import SaveOptions, run_batch


    def task(font):
        font.t_os_2.weight_class = 400
        return True


    result = run_batch(FontFinder("fonts").generate_fonts(), task, SaveOptions(suffix="_fixed"))
    print(result.saved, result.unchanged, result.failed)
"""

import time
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Any

from foundrytools_cli.lib.core.font import Font
from foundrytools_cli.lib.utils.output_files import claim_output, collect_outputs

__all__ = [
    "BatchResult",
    "FontResult",
    "FontStatus",
    "SaveOptions",
    "SavePolicy",
    "output_path",
    "process_font",
    "run_batch",
    "save_font",
]


@dataclass
class SaveOptions:
    """
    How to save a font.

    :param reorder_tables: ``True`` sorts the tables by tag, ``False`` keeps their order, ``None``
        orders them by dependency (fastest).
    :param suffix: A suffix added to the file name.
    :param output_dir: The output folder; ``None`` saves next to the input file.
    :param overwrite: Overwrite an existing file; if ``False``, a number is added to the name.
    :param dry_run: Do everything but write the file.
    """

    reorder_tables: bool | None = True
    suffix: str = ""
    output_dir: Path | None = None
    overwrite: bool = False
    dry_run: bool = False


class SavePolicy(Enum):
    """When :func:`process_font` saves a font."""

    #: Save when the task returns a truthy value (it changed the font).
    IF_CHANGED = "if_changed"
    #: Always save, whatever the task returns.
    ALWAYS = "always"
    #: Never save (the task reads the font, or saves it itself).
    NEVER = "never"


class FontStatus(Enum):
    """The outcome of a task on one font."""

    #: The font was saved (or, in a dry run, would have been).
    SAVED = "saved"
    #: The font was not saved: the task changed nothing, or the policy is ``NEVER``.
    UNCHANGED = "unchanged"
    #: The task or the save raised an exception (see :attr:`FontResult.error`).
    FAILED = "failed"


@dataclass
class FontResult:
    """
    The outcome of a task on one font.

    :param file: The input file (``None`` for a font not read from a file).
    :param status: Saved, unchanged or failed.
    :param out_file: The file written, or that would be written in a dry run; ``None`` if the font
        was not saved.
    :param error: The exception raised by the task or by the save, if any.
    :param elapsed: The seconds spent on the task and the save.
    :param dry_run: ``True`` if the font was not written because of a dry run.
    """

    file: Path | None
    status: FontStatus
    out_file: Path | None = None
    error: BaseException | None = None
    elapsed: float = 0.0
    dry_run: bool = False


@dataclass
class BatchResult:
    """The outcome of :func:`run_batch`."""

    results: list[FontResult] = field(default_factory=list)

    def _count(self, status: FontStatus) -> int:
        return sum(1 for result in self.results if result.status is status)

    @property
    def saved(self) -> int:
        """The number of fonts saved."""
        return self._count(FontStatus.SAVED)

    @property
    def unchanged(self) -> int:
        """The number of fonts not saved."""
        return self._count(FontStatus.UNCHANGED)

    @property
    def failed(self) -> int:
        """The number of fonts that failed."""
        return self._count(FontStatus.FAILED)


def output_path(font: Font, options: SaveOptions) -> Path:
    """
    Return the file a font would be saved to with ``options``.

    The extension follows the font's current flavor (``.woff2`` after a conversion to WOFF2).
    Without ``overwrite``, a number is added to the name of an existing file, so the path of the
    next fonts of a batch may differ from a preview made before the batch.

    :param font: The font.
    :param options: The save options.
    :return: The output file.
    :raises ValueError: If the font was not read from a file.
    """
    return font.get_file_path(
        output_dir=options.output_dir,
        extension=font.get_file_ext(),
        overwrite=options.overwrite,
        suffix=options.suffix,
    )


def save_font(font: Font, options: SaveOptions) -> Path:
    """
    Save a font with ``options`` and return the output file; a missing output folder is created.
    In a dry run nothing is written and the file that would be written is returned. Inside
    :func:`run_batch`, a file that another font of the batch was saved to gets a number (see
    :func:`foundrytools_cli.lib.utils.output_files.claim_output`), also with ``overwrite``.

    :param font: The font.
    :param options: The save options.
    :return: The output file.
    """
    out_file = claim_output(output_path(font, options), overwrite=options.overwrite)
    if not options.dry_run:
        out_file.parent.mkdir(parents=True, exist_ok=True)
        font.save(out_file, reorder_tables=options.reorder_tables)
    return out_file


def process_font(
    font: Font,
    task: Callable[..., Any],
    save_options: SaveOptions | None = None,
    policy: SavePolicy = SavePolicy.IF_CHANGED,
    task_options: dict[str, Any] | None = None,
    reraise: tuple[type[BaseException], ...] = (),
) -> FontResult:
    """
    Run ``task(font, **task_options)`` and save the font according to ``policy``.

    The task returns a truthy value when it changed the font. An exception raised by the task or by
    the save is stored in the result, which is then ``FAILED``; the font is not saved after a
    failed task. The font is not closed.

    :param font: The font.
    :param task: The callable to run on the font.
    :param save_options: The save options (defaults to :class:`SaveOptions`).
    :param policy: When to save the font.
    :param task_options: Keyword arguments for the task.
    :param reraise: Exception types that are raised instead of being stored in the result.
    :return: The result.
    """
    save_options = save_options or SaveOptions()
    start = time.perf_counter()

    def result(status: FontStatus, **kwargs: Any) -> FontResult:
        return FontResult(
            file=font.file, status=status, elapsed=time.perf_counter() - start, **kwargs
        )

    try:
        changed = bool(task(font, **(task_options or {})))
    except reraise:
        raise
    except Exception as e:  # pylint: disable=broad-except
        return result(FontStatus.FAILED, error=e)

    if policy is SavePolicy.NEVER or (policy is SavePolicy.IF_CHANGED and not changed):
        return result(FontStatus.UNCHANGED)

    try:
        out_file = save_font(font, save_options)
    except reraise:
        raise
    except Exception as e:  # pylint: disable=broad-except
        return result(FontStatus.FAILED, error=e)
    return result(FontStatus.SAVED, out_file=out_file, dry_run=save_options.dry_run)


def run_batch(
    fonts: Iterable[Font],
    task: Callable[..., Any],
    save_options: SaveOptions | None = None,
    policy: SavePolicy = SavePolicy.IF_CHANGED,
    task_options: dict[str, Any] | None = None,
    on_start: Callable[[Font], None] | None = None,
    on_result: Callable[[Font, FontResult], None] | None = None,
    reraise: tuple[type[BaseException], ...] = (),
    on_output_conflict: Callable[[Path, Path], None] | None = None,
) -> BatchResult:
    """
    Run a task on each font with :func:`process_font`, closing each font after it.

    ``fonts`` can be a generator (``FontFinder.generate_fonts()``), so that only one font is open at
    a time. An exception raised by the generator itself (a folder that cannot be read) is not
    caught.

    :param fonts: The fonts.
    :param task: The callable to run on each font.
    :param save_options: The save options.
    :param policy: When to save the fonts.
    :param task_options: Keyword arguments for the task.
    :param on_start: Called with each font before the task.
    :param on_result: Called with each font and its result, before the font is closed.
    :param reraise: Exception types that are raised instead of being stored in the results.
    :param on_output_conflict: Receives the file a font would be saved to and the one it is saved
        to instead, because another font of the batch was saved there (two fonts of different
        folders with ``output_dir``, or names that differ only by case).
    :return: The results.
    """
    batch = BatchResult()
    with collect_outputs(on_output_conflict):
        _run(fonts, batch, task, save_options, policy, task_options, on_start, on_result, reraise)
    return batch


def _run(
    fonts: Iterable[Font],
    batch: BatchResult,
    task: Callable[..., Any],
    save_options: SaveOptions | None,
    policy: SavePolicy,
    task_options: dict[str, Any] | None,
    on_start: Callable[[Font], None] | None,
    on_result: Callable[[Font, FontResult], None] | None,
    reraise: tuple[type[BaseException], ...],
) -> None:
    for font in fonts:
        try:
            if on_start is not None:
                on_start(font)
            result = process_font(
                font,
                task,
                save_options=save_options,
                policy=policy,
                task_options=task_options,
                reraise=reraise,
            )
            batch.results.append(result)
            if on_result is not None:
                on_result(font, result)
        finally:
            font.close()
