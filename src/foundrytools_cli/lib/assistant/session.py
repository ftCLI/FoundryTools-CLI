"""
An ``ftcli assistant`` project: the ``ftCLI_files`` folder of a fonts folder, with its styles
mapping, fonts data and commit options, and the operations that ``ftcli assistant`` and a
graphical interface share. Nothing here prints, logs or asks: errors go to an optional
``on_error`` callable or are raised.
"""

import json
from collections.abc import Callable, Iterable
from dataclasses import asdict, dataclass, field, fields
from pathlib import Path
from typing import Any

from foundrytools_cli.lib.app import assistant_commit
from foundrytools_cli.lib.assistant.fonts_data import (
    FontRow,
    fonts_root,
    get_fonts_data_path,
    get_legacy_fonts_data_path,
    get_project_dir,
    get_styles_mapping_path,
    read_fonts_data,
    recalc_row,
    resolve_file_name,
    row_from_font,
    write_fonts_data,
)
from foundrytools_cli.lib.assistant.naming import (
    FontInfo,
    NameSet,
    NamingOptions,
    build_names,
    find_name_collisions,
    find_similar_names,
)
from foundrytools_cli.lib.assistant.styles_mapping import StylesMapping
from foundrytools_cli.lib.core.font import Font
from foundrytools_cli.lib.utils.font_finder import FinderFilter, FinderOptions, FontFinder

__all__ = [
    "OPTIONS_FILE_NAME",
    "AssistantOptionsError",
    "AssistantProject",
    "CommitResult",
    "commit_row",
    "options_from_dict",
    "options_to_dict",
]

OPTIONS_FILE_NAME = "assistant_options.json"
OPTIONS_FORMAT_VERSION = 1

#: Receives the file and the error of a font that cannot be read.
FontErrorCallback = Callable[[Path | None, Exception], None]

_SET_FIELDS = (
    "exclude_name_ids",
    "shorten_width",
    "shorten_weight",
    "shorten_slope",
    "shorten_optical",
)


class AssistantOptionsError(Exception):
    """Raised when an options file cannot be read."""


def options_to_dict(options: NamingOptions) -> dict[str, Any]:
    """Return the naming options as JSON-ready values (sorted lists for the sets)."""
    data = asdict(options)
    for name in _SET_FIELDS:
        data[name] = sorted(data[name])
    if data["linked_styles"] is not None:
        data["linked_styles"] = list(data["linked_styles"])
    return data


def options_from_dict(data: dict[str, Any]) -> NamingOptions:
    """
    Return naming options from the values of :func:`options_to_dict`. Unknown keys are ignored
    and missing keys take the default. ``"linked_styles": null`` links no weights, as it did
    when it was written (in earlier versions it was the default).

    :raises AssistantOptionsError: If a value has the wrong type.
    """
    known = {f.name for f in fields(NamingOptions)}
    values = {k: v for k, v in data.items() if k in known}
    try:
        for name in _SET_FIELDS:
            if name in values:
                values[name] = {int(v) for v in values[name]}
        if values.get("linked_styles") is not None:
            low, high = (int(v) for v in values["linked_styles"])
            values["linked_styles"] = (low, high)
        for name in ("width_elidable", "weight_elidable", "optical_elidable"):
            if name in values and not isinstance(values[name], str):
                raise TypeError(f"{name} must be a string")
    except (TypeError, ValueError) as e:
        raise AssistantOptionsError(f"Invalid options: {e}") from e
    return NamingOptions(**values)


@dataclass
class CommitResult:
    """The outcome of :func:`commit_row`."""

    modified: bool
    name_set: NameSet
    #: Messages for the user: the bold flag not matching ``is_bold``, names shortened...
    warnings: list[str] = field(default_factory=list)


def commit_row(font: Font, row: FontRow, options: NamingOptions) -> CommitResult:
    """
    Write a row of the fonts data to a font (see :func:`assistant_commit.run`).

    :param font: The font.
    :param row: Its row.
    :param options: The naming options.
    :return: Whether the font changed, the values written and the warnings.
    """
    modified, name_set = assistant_commit.run(font, row, options)
    warnings = []
    if row.is_bold != name_set.is_bold:
        action = "set" if name_set.is_bold else "cleared"
        warnings.append(
            f"is_bold is {str(row.is_bold).lower()} in the fonts data, but the bold flag is "
            f"set only for the bold weight of --linked-styles: bold flag {action}"
        )
    warnings.extend(name_set.warnings)
    return CommitResult(modified=modified, name_set=name_set, warnings=warnings)


class AssistantProject:
    """
    The ``ftCLI_files`` folder of a fonts folder (or of the folder of a font file).

    :param input_path: The fonts folder, or a font file.
    :param recursive: Include the fonts in the subfolders when the fonts data is built.
    """

    def __init__(self, input_path: Path, recursive: bool = False) -> None:
        self.input_path = Path(input_path)
        self.recursive = recursive
        self.project_dir = get_project_dir(self.input_path)
        self.styles_mapping_file = get_styles_mapping_path(self.input_path)
        self.fonts_data_file = get_fonts_data_path(self.input_path)
        self.legacy_fonts_data_file = get_legacy_fonts_data_path(self.input_path)
        self.options_file = self.project_dir / OPTIONS_FILE_NAME
        self.root = fonts_root(self.fonts_data_file)

    # Styles mapping ----------------------------------------------------------------------------

    def create_styles_mapping(self) -> StylesMapping:
        """Write the default styles mapping, replacing an existing one, and return it."""
        mapping = StylesMapping()
        mapping.save(self.styles_mapping_file)
        return mapping

    def load_styles_mapping(self) -> StylesMapping:
        """Read the styles mapping."""
        return StylesMapping.load(self.styles_mapping_file)

    def save_styles_mapping(self, mapping: StylesMapping) -> None:
        """Write the styles mapping."""
        mapping.save(self.styles_mapping_file)

    # Fonts data --------------------------------------------------------------------------------

    def scan_rows(
        self, mapping: StylesMapping | None = None, on_error: FontErrorCallback | None = None
    ) -> list[FontRow]:
        """
        Build one row per static font of the input path, reading the fonts one at a time, sorted
        by file name. Nothing is written.

        :param mapping: The styles mapping; by default the one of the project.
        :param on_error: Receives the fonts that cannot be read; without it, the error is raised.
        """
        mapping = mapping or self.load_styles_mapping()
        finder = FontFinder(
            self.input_path,
            options=FinderOptions(recursive=self.recursive, lazy=True),
            filter_=FinderFilter(filter_out_variable=True),
        )
        rows = []
        for font in finder.generate_fonts():
            with font:
                try:
                    rows.append(row_from_font(font, mapping, self.root))
                except Exception as e:  # pylint: disable=broad-except
                    if on_error is None:
                        raise
                    on_error(font.file, e)
        rows.sort(key=lambda r: r.file_name)
        return rows

    @property
    def uses_legacy_fonts_data(self) -> bool:
        """
        True when the project has only the ``fonts_data.csv`` of earlier versions: the rows are read
        from it, and :meth:`save_rows` writes them to ``fonts_data.json``. The CSV is never deleted.
        """
        return not self.fonts_data_file.exists() and self.legacy_fonts_data_file.exists()

    @property
    def fonts_data_source(self) -> Path:
        """The file :meth:`load_rows` reads: ``fonts_data.json``, or the CSV of earlier versions."""
        return self.legacy_fonts_data_file if self.uses_legacy_fonts_data else self.fonts_data_file

    def load_rows(self) -> list[FontRow]:
        """
        Read the fonts data from :attr:`fonts_data_source`.

        :raises FontsDataError: If the file cannot be read.
        """
        return read_fonts_data(self.fonts_data_source)

    def save_rows(self, rows: list[FontRow]) -> None:
        """Write the fonts data to ``fonts_data.json``."""
        write_fonts_data(self.fonts_data_file, rows)

    def font_file(self, row: FontRow) -> Path:
        """Return the absolute path of the font of a row."""
        return resolve_file_name(row.file_name, self.root)

    def recalc_rows(
        self,
        rows: Iterable[FontRow],
        source: int,
        mapping: StylesMapping | None = None,
        on_error: FontErrorCallback | None = None,
    ) -> None:
        """
        Recalculate the style data of the selected rows from a string of their font (see
        :data:`foundrytools_cli.lib.assistant.fonts_data.SOURCES`). The rows are changed in place,
        not saved.

        :param on_error: Receives the fonts that cannot be read; without it, the error is raised.
        """
        mapping = mapping or self.load_styles_mapping()
        for row in rows:
            if not row.selected:
                continue
            file = self.font_file(row)
            try:
                with Font(file, lazy=True) as font:
                    recalc_row(row, font, mapping, source)
            except Exception as e:  # pylint: disable=broad-except
                if on_error is None:
                    raise
                on_error(file, e)

    # Names -------------------------------------------------------------------------------------

    @staticmethod
    def find_collisions(rows: Iterable[FontRow], options: NamingOptions) -> list[str]:
        """
        Return the selected rows that would get the same PostScript name, or the same family and
        subfamily names: one message per collision. ``commit`` writes nothing while there are
        any.
        """
        return find_name_collisions((r for r in rows if r.selected), options)

    @staticmethod
    def find_similar_names(rows: Iterable[FontRow], options: NamingOptions) -> list[str]:
        """
        Return the selected rows whose nameID 16 and 17 have the same first 31 characters, all
        that the font menu of Word on Windows shows: one message per group. They don't keep
        ``commit`` from writing.
        """
        return find_similar_names((r for r in rows if r.selected), options)

    def preview(self, row: FontRow, options: NamingOptions) -> NameSet:
        """
        Return the names and flags that ``commit`` would write for a row, without changing the
        font. Version, vendor and dates are read from the font when it exists.
        """
        file = self.font_file(row)
        if file.exists():
            with Font(file, lazy=True) as font:
                info = assistant_commit.get_font_info(font)
        else:
            info = FontInfo(font_revision=1.0)
        return build_names(row, info, options)

    def rows_by_file(self, rows: Iterable[FontRow]) -> dict[Path, FontRow]:
        """Map each row to the resolved path of its font (the file may not exist)."""
        return {self.font_file(row).resolve(): row for row in rows}

    # Options -----------------------------------------------------------------------------------

    def load_options(self) -> NamingOptions | None:
        """
        Read the commit options saved with ``ftcli assistant commit --save-options``; ``None`` if
        there is no options file.

        :raises AssistantOptionsError: If the file cannot be read.
        """
        if not self.options_file.exists():
            return None
        try:
            data = json.loads(self.options_file.read_text(encoding="utf-8"))
        except (OSError, ValueError) as e:
            raise AssistantOptionsError(f"Cannot read {self.options_file}: {e}") from e
        if not isinstance(data, dict) or not isinstance(data.get("options"), dict):
            raise AssistantOptionsError(f"Cannot read {self.options_file}: no options")
        if data.get("version") != OPTIONS_FORMAT_VERSION:
            raise AssistantOptionsError(
                f"Cannot read {self.options_file}: unknown version {data.get('version')}"
            )
        return options_from_dict(data["options"])

    def save_options(self, options: NamingOptions) -> Path:
        """Write the commit options and return the file."""
        self.project_dir.mkdir(parents=True, exist_ok=True)
        data = {"version": OPTIONS_FORMAT_VERSION, "options": options_to_dict(options)}
        self.options_file.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
        return self.options_file
