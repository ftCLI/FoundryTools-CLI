"""The interactive editor of ``ftcli assistant``."""

from collections.abc import Callable
from pathlib import Path

import click
from rich import box
from rich.console import Console
from rich.table import Table

from foundrytools_cli.cli.utils.logger import logger
from foundrytools_cli.lib.assistant.fonts_data import (
    SOURCES,
    FontRow,
    fonts_root,
    get_fonts_data_path,
    get_styles_mapping_path,
    read_fonts_data,
    recalc_row,
    resolve_file_name,
    row_from_font,
    write_fonts_data,
)
from foundrytools_cli.lib.assistant.styles_mapping import StylesMapping
from foundrytools_cli.lib.core.font import Font
from foundrytools_cli.lib.utils.font_finder import FinderFilter, FinderOptions, FontFinder

EXIT = "x"


def _confirm(text: str = "Save changes?") -> bool:
    return click.confirm(
        f"{text} {click.style('[Y/n]', bold=True, fg='cyan')}", default=True, show_default=False
    )


def build_rows(input_path: Path, mapping: StylesMapping, recursive: bool = False) -> list[FontRow]:
    """Reads one row per static font in ``input_path``, opening one font at a time."""
    root = fonts_root(get_fonts_data_path(input_path))
    finder = FontFinder(
        input_path,
        options=FinderOptions(recursive=recursive, lazy=True),
        filter_=FinderFilter(filter_out_variable=True),
    )
    rows = []
    for font in finder.generate_fonts():
        with font:
            try:
                rows.append(row_from_font(font, mapping, root))
            except Exception as e:  # pylint: disable=broad-except
                logger.error(f"{font.file}: {e}")
    rows.sort(key=lambda r: r.file_name)
    return rows


def create_project_files(
    input_path: Path, recursive: bool = False, overwrite: bool = False, ask: bool = True
) -> None:
    """
    Creates ``styles_mapping.json`` and ``fonts_data.csv``.

    Existing files are overwritten when ``overwrite`` is True, or when ``ask`` is True and the user
    confirms; otherwise they are kept.
    """
    styles_mapping_file = get_styles_mapping_path(input_path)
    fonts_data_file = get_fonts_data_path(input_path)

    def should_write(file: Path) -> bool:
        if not file.exists() or overwrite:
            return True
        return ask and click.confirm(f"{file} already exists. Overwrite?", default=False)

    if should_write(styles_mapping_file):
        StylesMapping().save(styles_mapping_file)
        logger.success(f"File saved to {styles_mapping_file}")  # type: ignore[attr-defined]
    else:
        logger.skip(f"{styles_mapping_file} not changed")  # type: ignore[attr-defined]

    if should_write(fonts_data_file):
        mapping = StylesMapping.load(styles_mapping_file)
        rows = build_rows(input_path, mapping, recursive=recursive)
        if not rows:
            logger.warning(f"No static fonts found in {input_path}")
        write_fonts_data(fonts_data_file, rows)
        logger.success(f"File saved to {fonts_data_file}")  # type: ignore[attr-defined]
    else:
        logger.skip(f"{fonts_data_file} not changed")  # type: ignore[attr-defined]


class AssistantUI:
    """A text interface to edit ``styles_mapping.json`` and ``fonts_data.csv``."""

    def __init__(self, input_path: Path, recursive: bool = False, console: Console | None = None):
        self.input_path = input_path
        self.recursive = recursive
        self.mapping_file = get_styles_mapping_path(input_path)
        self.data_file = get_fonts_data_path(input_path)
        self.root = fonts_root(self.data_file)
        self.console = console or Console()

    # Helpers -------------------------------------------------------------------------------------

    @property
    def mapping(self) -> StylesMapping:
        return StylesMapping.load(self.mapping_file)

    @property
    def rows(self) -> list[FontRow]:
        return read_fonts_data(self.data_file)

    def _prompt_command(self, commands: dict[str, str]) -> str:
        click.secho("\nAVAILABLE COMMANDS:\n", bold=True, fg="green")
        for key, label in commands.items():
            click.echo(f" {click.style(key, bold=True, fg='cyan')} : {label}")
        return str(
            click.prompt(
                "\nSelect command",
                type=click.Choice(list(commands), case_sensitive=False),
                show_choices=False,
            )
        ).lower()

    @staticmethod
    def _prompt_int(text: str, min_value: int, max_value: int, default: int | None = None) -> int:
        hint = f"[{default}]" if default is not None else f"[{min_value}-{max_value}]"
        return int(
            click.prompt(
                f"{text} {click.style(hint, bold=True, fg='cyan')}",
                type=click.IntRange(min_value, max_value),
                default=default,
                show_default=False,
            )
        )

    @staticmethod
    def _prompt_optional(text: str) -> str:
        return str(click.prompt(f"{text} (Enter to skip)", default="", show_default=False)).strip()

    def _edit_selected(self, edit: Callable[[FontRow], None]) -> None:
        rows = self.rows
        for row in rows:
            if row.selected:
                edit(row)
        write_fonts_data(self.data_file, rows)

    # Tables --------------------------------------------------------------------------------------

    def fonts_data_table(self) -> Table:
        table = Table(
            title="ftCLI Assistant - Fonts Data Editor",
            title_style="bold green",
            header_style="bold cyan",
            caption=self.data_file.as_posix(),
            box=box.HORIZONTALS,
        )
        for column in (
            "#",
            "[+]",
            "File name",
            "Family name",
            "B",
            "I",
            "O",
            "Width",
            "Weight",
            "Slope",
            "Optical size",
        ):
            table.add_column(column, justify="right" if column == "#" else "left")
        for count, row in enumerate(self.rows, start=1):
            table.add_row(
                str(count),
                "[bold cyan][+]" if row.selected else "[ ]",
                row.file_name,
                row.family_name,
                str(int(row.is_bold)),
                str(int(row.is_italic)),
                str(int(row.is_oblique)),
                f"{row.us_width_class} : {row.wdt}, {row.width}",
                f"{row.us_weight_class} : {row.wgt}, {row.weight}",
                ", ".join(w for w in (row.slp, row.slope) if w),
                ", ".join(w for w in (row.opt, row.optical) if w),
            )
        return table

    def styles_mapping_table(self) -> Table:
        mapping = self.mapping
        table = Table(
            show_header=False,
            title="ftCLI Assistant - Styles Mapping Editor",
            title_style="bold green",
            caption=self.mapping_file.as_posix(),
            box=box.HORIZONTALS,
        )
        table.add_row("Weight", "Short word", "Long word", style="bright_cyan", end_section=True)
        for value, (short, long) in sorted(mapping.weights.items()):
            table.add_row(str(value), short, long)
        table.add_section()
        table.add_row("Width", "Short word", "Long word", style="bright_cyan", end_section=True)
        for value, (short, long) in sorted(mapping.widths.items()):
            table.add_row(str(value), short, long)
        table.add_section()
        table.add_row("Slope", "Short word", "Long word", style="bright_cyan", end_section=True)
        table.add_row("Italic", *mapping.italic)
        table.add_row("Oblique", *mapping.oblique)
        table.add_section()
        table.add_row(
            "Optical size", "Short word", "Long word", style="bright_cyan", end_section=True
        )
        for count, (short, long) in enumerate(mapping.optical_sizes, start=1):
            table.add_row(str(count), short, long)
        return table

    # Fonts data editor ---------------------------------------------------------------------------

    def run(self) -> None:
        """Runs the fonts data editor until the user exits."""
        commands = {
            "m": "Edit Styles Mapping",
            "s": "Select files",
            "d": "Deselect files",
            "f": "Set Family Name",
            "i": "Set/Unset Italic",
            "o": "Set/Unset Oblique",
            "t": "Set Width",
            "g": "Set Weight",
            "l": "Set Slope words",
            "p": "Set Optical size",
            "r": "Reset data",
            "c": "Recalc data",
            EXIT: "Exit",
        }
        actions = {
            "m": self.styles_mapping_editor,
            "s": lambda: self._select(True),
            "d": lambda: self._select(False),
            "f": self._set_family_name,
            "i": lambda: self._set_slope_flag("italic"),
            "o": lambda: self._set_slope_flag("oblique"),
            "t": lambda: self._set_class("width"),
            "g": lambda: self._set_class("weight"),
            "l": self._set_slope_words,
            "p": self._set_optical_size,
            "r": self._reset_data,
            "c": self._recalc_data,
        }
        while True:
            click.clear()
            self.console.print(self.fonts_data_table())
            command = self._prompt_command(commands)
            if command == EXIT:
                return
            actions[command]()

    def _select(self, value: bool) -> None:
        rows = self.rows
        if not rows:
            return
        start = self._prompt_int("From line", 1, len(rows), default=1)
        end = self._prompt_int("To line", start, len(rows), default=len(rows))
        for row in rows[start - 1 : end]:
            row.selected = value
        write_fonts_data(self.data_file, rows)

    def _set_family_name(self) -> None:
        family_name = str(click.prompt("Family name")).strip()
        if family_name and _confirm():
            self._edit_selected(lambda row: setattr(row, "family_name", family_name))

    def _set_slope_flag(self, kind: str) -> None:
        value = (
            click.prompt(
                f"{kind.capitalize()} value {click.style('[0/1]', bold=True, fg='cyan')}",
                type=click.Choice(("0", "1")),
                show_choices=False,
            )
            == "1"
        )
        if not _confirm():
            return
        mapping = self.mapping
        if kind == "italic":
            self._edit_selected(lambda row: row.set_italic(value, mapping))
        else:
            self._edit_selected(lambda row: row.set_oblique(value, mapping))

    def _set_class(self, kind: str) -> None:
        mapping = self.mapping
        max_value = 9 if kind == "width" else 1000
        label = "usWidthClass" if kind == "width" else "usWeightClass"
        raw = self._prompt_optional(
            f"{label} {click.style(f'[1-{max_value}]', bold=True, fg='cyan')}"
        )
        value: int | None = None
        if raw:
            try:
                value = int(raw)
            except ValueError:
                value = 0
            if not 1 <= value <= max_value:
                click.secho(f"Invalid value: {raw}", fg="red")
                click.pause()
                return
        # Words default to the styles mapping for the new value; Enter keeps them.
        default_words = (
            (mapping.width_words(value) if kind == "width" else mapping.weight_words(value))
            if value
            else None
        )
        hint = f" [{default_words[0]}]" if default_words else ""
        short = self._prompt_optional(f"Short word{hint}") or (
            default_words[0] if default_words else ""
        )
        hint = f" [{default_words[1]}]" if default_words else ""
        long = self._prompt_optional(f"Long word{hint}") or (
            default_words[1] if default_words else ""
        )
        if not _confirm():
            return

        def edit(row: FontRow) -> None:
            if kind == "width":
                if value:
                    row.us_width_class = value
                row.wdt = short or row.wdt
                row.width = long or row.width
            else:
                if value:
                    row.us_weight_class = value
                row.wgt = short or row.wgt
                row.weight = long or row.weight

        self._edit_selected(edit)

    def _set_slope_words(self) -> None:
        short = self._prompt_optional("Short word")
        long = self._prompt_optional("Long word")
        if not _confirm():
            return

        def edit(row: FontRow) -> None:
            row.slp = short or row.slp
            row.slope = long or row.slope

        self._edit_selected(edit)

    def _set_optical_size(self) -> None:
        mapping = self.mapping
        known = ", ".join(long for _, long in mapping.optical_sizes)
        click.echo(f"Known optical sizes: {known}")
        word = self._prompt_optional("Optical size word, short or long (Enter for none)")
        opt, optical = mapping.optical_words(word)
        if word and (opt, optical) == (word, word):
            # Not in the styles mapping: ask for the short word.
            opt = self._prompt_optional(f"Short word [{word}]") or word
            opt, optical = sorted((opt, optical), key=len)
        if not _confirm():
            return

        def edit(row: FontRow) -> None:
            row.opt, row.optical = opt, optical

        self._edit_selected(edit)

    def _reset_data(self) -> None:
        if _confirm("Reset data?"):
            write_fonts_data(
                self.data_file, build_rows(self.input_path, self.mapping, recursive=self.recursive)
            )

    def _recalc_data(self) -> None:
        click.echo("\nPlease, select the string to use to recalculate data")
        for key, label in SOURCES.items():
            click.echo(f"{click.style(f'[{key}]', bold=True, fg='cyan')} : {label}")
        source = self._prompt_int("Your selection", 0, max(SOURCES), default=0)
        if not _confirm("Recalc data?"):
            return
        mapping = self.mapping
        rows = self.rows
        for row in rows:
            if not row.selected:
                continue
            file = resolve_file_name(row.file_name, self.root)
            try:
                with Font(file, lazy=True) as font:
                    recalc_row(row, font, mapping, source)
            except Exception as e:  # pylint: disable=broad-except
                logger.error(f"{file}: {e}")
        write_fonts_data(self.data_file, rows)

    # Styles mapping editor -----------------------------------------------------------------------

    def styles_mapping_editor(self) -> None:
        """Runs the styles mapping editor until the user exits."""
        commands = {
            "g": "Edit Weights",
            "t": "Edit Widths",
            "i": "Edit Italic words",
            "o": "Edit Oblique words",
            "p": "Edit Optical sizes",
            "r": "Reset defaults",
            EXIT: "Exit",
        }
        while True:
            click.clear()
            self.console.print(self.styles_mapping_table())
            command = self._prompt_command(commands)
            if command == EXIT:
                return
            if command in ("g", "t"):
                self._classes_editor("weights" if command == "g" else "widths")
            elif command in ("i", "o"):
                self._edit_slope_mapping("italic" if command == "i" else "oblique")
            elif command == "p":
                self._optical_sizes_editor()
            elif command == "r" and _confirm("Reset default values?"):
                StylesMapping().save(self.mapping_file)

    def _optical_sizes_editor(self) -> None:
        commands = {"a": "Add item", "d": "Delete item", "r": "Reset defaults", EXIT: "Exit"}
        while True:
            mapping = self.mapping
            click.clear()
            table = Table(
                show_header=False,
                title="ftCLI Assistant - Optical Sizes Editor",
                title_style="bold green",
                box=box.HORIZONTALS,
            )
            table.add_row("#", "Short word", "Long word", style="bold cyan", end_section=True)
            for count, (short, long) in enumerate(mapping.optical_sizes, start=1):
                table.add_row(str(count), short, long)
            self.console.print(table)
            command = self._prompt_command(commands)
            if command == EXIT:
                return
            if command == "a":
                short = str(click.prompt("Short word")).strip()
                long = str(click.prompt("Long word")).strip()
                if short and long and _confirm():
                    words = tuple(sorted((short, long), key=len))
                    mapping.optical_sizes.append(words)  # type: ignore[arg-type]
                    mapping.save(self.mapping_file)
            elif command == "d" and mapping.optical_sizes:
                index = self._prompt_int("Item to delete", 1, len(mapping.optical_sizes))
                if _confirm():
                    del mapping.optical_sizes[index - 1]
                    mapping.save(self.mapping_file)
            elif command == "r" and _confirm("Reset default values?"):
                mapping.reset_optical_sizes()
                mapping.save(self.mapping_file)

    def _classes_editor(self, key: str) -> None:
        commands = {"a": "Add/edit item", "d": "Delete item", "r": "Reset defaults", EXIT: "Exit"}
        max_value = 1000 if key == "weights" else 9
        while True:
            mapping = self.mapping
            items: dict[int, tuple[str, str]] = getattr(mapping, key)
            click.clear()
            table = Table(
                show_header=False,
                title=f"ftCLI Assistant - {key.capitalize()} Editor",
                title_style="bold green",
                box=box.HORIZONTALS,
            )
            table.add_row(
                key[:-1].capitalize(),
                "Short word",
                "Long word",
                style="bold cyan",
                end_section=True,
            )
            for value, (short, long) in sorted(items.items()):
                table.add_row(str(value), short, long)
            self.console.print(table)
            command = self._prompt_command(commands)
            if command == EXIT:
                return
            if command == "a":
                value = self._prompt_int("Value", 1, max_value)
                short_default, long_default = items.get(value, (None, None))
                short = click.prompt("Short word", default=short_default)
                long = click.prompt("Long word", default=long_default)
                if _confirm():
                    items[value] = tuple(sorted((str(short), str(long)), key=len))  # type: ignore[assignment]
                    mapping.save(self.mapping_file)
            elif command == "d" and items:
                choices = [str(v) for v in sorted(items)]
                value = int(
                    click.prompt(
                        f"Value to delete [{', '.join(choices)}]",
                        type=click.Choice(choices),
                        show_choices=False,
                    )
                )
                if _confirm():
                    del items[value]
                    mapping.save(self.mapping_file)
            elif command == "r" and _confirm("Reset default values?"):
                if key == "weights":
                    mapping.reset_weights()
                else:
                    mapping.reset_widths()
                mapping.save(self.mapping_file)

    def _edit_slope_mapping(self, kind: str) -> None:
        mapping = self.mapping
        current = getattr(mapping, kind)
        short = click.prompt("Short word", default=current[0])
        long = click.prompt("Long word", default=current[1])
        if _confirm():
            setattr(mapping, kind, tuple(sorted((str(short), str(long)), key=len)))
            mapping.save(self.mapping_file)
