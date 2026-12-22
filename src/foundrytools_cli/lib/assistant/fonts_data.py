"""
The fonts data used by ``ftcli assistant``: one row per font, stored as JSON::

    {"version": 1, "fonts": [{"file_name": "Font-Bold.otf", "family_name": "Font", ...}]}

The ``fonts_data.csv`` files written by earlier versions (FoundryTools-CLI 1.x to 3.0) can still be
read: their columns are the same keys. File names are stored relative to the fonts folder (the
parent of the folder holding the data file), so the data does not depend on the directory the
commands are run from.
"""

import csv
import json
import re
from dataclasses import MISSING, asdict, dataclass, fields
from pathlib import Path
from typing import Any

from foundrytools_cli.lib.assistant.styles_mapping import StylesMapping, StyleWords
from foundrytools_cli.lib.core.font import Font

PROJECT_DIR_NAME = "ftCLI_files"
STYLES_MAPPING_FILE_NAME = "styles_mapping.json"
FONTS_DATA_FILE_NAME = "fonts_data.json"
LEGACY_FONTS_DATA_FILE_NAME = "fonts_data.csv"
FONTS_DATA_FORMAT_VERSION = 1

# Sources of the string used to recalculate style data.
SOURCE_FILE_NAME = 0
SOURCE_FAMILY_SUBFAMILY = 1
SOURCE_POSTSCRIPT_NAME = 2
SOURCE_FULL_NAME = 3
SOURCE_CFF_FONT_NAME = 4
SOURCE_CFF_FULL_NAME = 5
SOURCES = {
    SOURCE_FILE_NAME: "File name",
    SOURCE_FAMILY_SUBFAMILY: "Family name + Subfamily name",
    SOURCE_POSTSCRIPT_NAME: "PostScript name",
    SOURCE_FULL_NAME: "Full font name",
    SOURCE_CFF_FONT_NAME: "CFF fontNames",
    SOURCE_CFF_FULL_NAME: "CFF FullName",
}


class FontsDataError(Exception):
    """Raised when a fonts data file cannot be read."""


def get_project_dir(input_path: Path) -> Path:
    """
    Returns the ``ftCLI_files`` folder for a fonts folder or a font file.
    """
    input_path = Path(input_path)
    base = input_path.parent if input_path.is_file() else input_path
    return base / PROJECT_DIR_NAME


def get_styles_mapping_path(input_path: Path) -> Path:
    """Returns the path of the ``styles_mapping.json`` file."""
    return get_project_dir(input_path) / STYLES_MAPPING_FILE_NAME


def get_fonts_data_path(input_path: Path) -> Path:
    """Returns the path of the ``fonts_data.json`` file."""
    return get_project_dir(input_path) / FONTS_DATA_FILE_NAME


def get_legacy_fonts_data_path(input_path: Path) -> Path:
    """Returns the path of the ``fonts_data.csv`` file written by earlier versions."""
    return get_project_dir(input_path) / LEGACY_FONTS_DATA_FILE_NAME


@dataclass
class FontRow:  # pylint: disable=too-many-instance-attributes
    """A row of the fonts data file."""

    file_name: str
    family_name: str
    is_bold: bool
    is_italic: bool
    is_oblique: bool
    us_width_class: int
    wdt: str
    width: str
    us_weight_class: int
    wgt: str
    weight: str
    slp: str
    slope: str
    selected: bool = True
    opt: str = ""
    optical: str = ""

    @classmethod
    def from_csv(cls, data: dict[str, str]) -> "FontRow":
        """Builds a row from a CSV record."""

        def as_bool(key: str) -> bool:
            return str(data.get(key, "0")).strip() not in ("", "0", "False", "false")

        try:
            return cls(
                file_name=data["file_name"],
                family_name=data["family_name"],
                is_bold=as_bool("is_bold"),
                is_italic=as_bool("is_italic"),
                is_oblique=as_bool("is_oblique"),
                us_width_class=int(data["us_width_class"]),
                wdt=data.get("wdt") or "",
                width=data.get("width") or "",
                us_weight_class=int(data["us_weight_class"]),
                wgt=data.get("wgt") or "",
                weight=data.get("weight") or "",
                slp=data.get("slp") or "",
                slope=data.get("slope") or "",
                opt=data.get("opt") or "",
                optical=data.get("optical") or "",
                selected=as_bool("selected"),
            )
        except (KeyError, ValueError) as e:
            raise FontsDataError(f"Invalid row {data}: {e}") from e

    @classmethod
    def from_dict(cls, data: Any) -> "FontRow":
        """Builds a row from a JSON object, checking the type of each value."""
        if not isinstance(data, dict):
            raise FontsDataError(f"Invalid row {data!r}: expected an object")
        values: dict[str, Any] = {}
        for f in fields(cls):
            if f.name not in data:
                if f.default is MISSING:
                    raise FontsDataError(f"Invalid row {data}: missing {f.name!r}")
                continue
            value = data[f.name]
            expected = _FIELD_TYPES[f.name]
            # bool is a subclass of int: don't accept true/false where a number is expected.
            if not isinstance(value, expected) or (expected is int and isinstance(value, bool)):
                raise FontsDataError(
                    f"Invalid row {data}: {f.name!r} must be {_TYPE_NAMES[expected]}"
                )
            values[f.name] = value
        return cls(**values)

    def to_dict(self) -> dict[str, Any]:
        """Returns the row as a JSON object."""
        return asdict(self)

    def set_italic(self, value: bool, mapping: StylesMapping) -> None:
        """Sets the italic flag and the slope words accordingly."""
        self.is_italic = value
        self._update_slope(mapping)

    def set_oblique(self, value: bool, mapping: StylesMapping) -> None:
        """Sets the oblique flag and the slope words accordingly."""
        self.is_oblique = value
        self._update_slope(mapping)

    def set_optical(self, word: str, mapping: StylesMapping) -> None:
        """Sets the optical size words from a short or long word; an empty word clears them."""
        self.opt, self.optical = mapping.optical_words(word)

    def _update_slope(self, mapping: StylesMapping) -> None:
        # The oblique words win when both flags are set, as in FoundryTools-CLI 1.x.
        if self.is_oblique:
            self.slp, self.slope = mapping.oblique
        elif self.is_italic:
            self.slp, self.slope = mapping.italic
        else:
            self.slp, self.slope = "", ""


FIELD_NAMES = tuple(f.name for f in fields(FontRow))
_FIELD_TYPES: dict[str, type] = {f.name: f.type for f in fields(FontRow)}  # type: ignore[misc]
_TYPE_NAMES = {bool: "true or false", int: "an integer", str: "a string"}


def read_fonts_data(file: Path) -> list[FontRow]:
    """
    Reads the rows of a fonts data file: JSON, or the CSV written by earlier versions when the
    file name ends with ``.csv``.

    :raises FontsDataError: If the file cannot be read or is not valid.
    """
    file = Path(file)
    if file.suffix.lower() == ".csv":
        return _read_csv(file)
    try:
        data = json.loads(file.read_text(encoding="utf-8"))
    except OSError as e:
        raise FontsDataError(f"Cannot read {file}: {e}") from e
    except ValueError as e:
        raise FontsDataError(f"{file} is not valid JSON: {e}") from e
    if not isinstance(data, dict) or not isinstance(data.get("fonts"), list):
        raise FontsDataError(f"{file}: expected an object with a 'fonts' list")
    version = data.get("version")
    if version != FONTS_DATA_FORMAT_VERSION:
        raise FontsDataError(
            f"{file}: unsupported version {version!r} (expected {FONTS_DATA_FORMAT_VERSION})"
        )
    return [FontRow.from_dict(record) for record in data["fonts"]]


def _read_csv(file: Path) -> list[FontRow]:
    try:
        with open(file, encoding="utf-8-sig", newline="") as f:
            return [FontRow.from_csv(record) for record in csv.DictReader(f)]
    except OSError as e:
        raise FontsDataError(f"Cannot read {file}: {e}") from e


def write_fonts_data(file: Path, rows: list[FontRow]) -> None:
    """Writes the rows to a JSON fonts data file, creating the parent directory if needed."""
    file = Path(file)
    file.parent.mkdir(parents=True, exist_ok=True)
    data = {"version": FONTS_DATA_FORMAT_VERSION, "fonts": [row.to_dict() for row in rows]}
    file.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def fonts_root(fonts_data_file: Path) -> Path:
    """Returns the fonts folder a fonts data file refers to."""
    return Path(fonts_data_file).resolve().parent.parent


def relative_file_name(file: Path, root: Path) -> str:
    """Returns the path stored in the fonts data: relative to ``root`` when possible."""
    file = Path(file).resolve()
    try:
        return file.relative_to(root).as_posix()
    except ValueError:
        return file.as_posix()


def resolve_file_name(file_name: str, root: Path) -> Path:
    """
    Returns the absolute path of a font stored in the fonts data.

    Relative paths are resolved against the fonts folder. Files written by FoundryTools-CLI 1.x
    stored paths relative to the working directory, so that location is tried as a fallback.
    """
    path = Path(file_name)
    if path.is_absolute():
        return path
    candidate = (root / path).resolve()
    if candidate.exists():
        return candidate
    legacy = path.resolve()
    return legacy if legacy.exists() else candidate


def row_from_font(font: Font, mapping: StylesMapping, root: Path) -> FontRow:
    """Builds a row reading the current values from a font."""
    if font.file is None:
        raise FontsDataError("The font has no file path")
    weight_class = font.t_os_2.weight_class
    width_class = font.t_os_2.width_class
    wgt, weight = mapping.weight_words(weight_class)
    wdt, width = mapping.width_words(width_class)
    row = FontRow(
        file_name=relative_file_name(font.file, root),
        family_name=font.t_name.get_best_family_name(),
        is_bold=font.flags.is_bold,
        is_italic=font.flags.is_italic,
        is_oblique=font.flags.is_oblique,
        us_width_class=width_class,
        wdt=wdt,
        width=width,
        us_weight_class=weight_class,
        wgt=wgt,
        weight=weight,
        slp="",
        slope="",
    )
    row._update_slope(mapping)  # pylint: disable=protected-access
    row.set_optical(get_stat_optical_size(font), mapping)
    return row


STAT_ELIDABLE = 0x2


def get_stat_optical_size(font: Font) -> str:
    """
    Returns the optical size name of a static font from its ``STAT`` table.

    The name is returned only when the ``opsz`` axis has exactly one axis value, as in static
    fonts instantiated from a variable font. An elidable value (usually the text size) gives an
    empty string, as does a font without ``STAT`` or ``opsz``.
    """
    if "STAT" not in font.ttfont:
        return ""
    stat = font.ttfont["STAT"].table
    axes = stat.DesignAxisRecord.Axis if stat.DesignAxisRecord else []
    indexes = [i for i, axis in enumerate(axes) if axis.AxisTag == "opsz"]
    if not indexes or not stat.AxisValueArray:
        return ""
    values = [
        v
        for v in stat.AxisValueArray.AxisValue
        if v.Format in (1, 2, 3) and v.AxisIndex == indexes[0]
    ]
    if len(values) != 1 or values[0].Flags & STAT_ELIDABLE:
        return ""
    name = font.ttfont["name"].getDebugName(values[0].ValueNameID)
    return str(name or "")


def get_source_string(font: Font, source: int) -> str:
    """
    Returns the string used to recalculate the style data of a font.

    CFF sources (4 and 5) fall back to family + subfamily name (1) for TrueType fonts.
    """
    if source in (SOURCE_CFF_FONT_NAME, SOURCE_CFF_FULL_NAME) and not font.is_cff:
        source = SOURCE_FAMILY_SUBFAMILY
    if source == SOURCE_FILE_NAME:
        if font.file is None:
            raise FontsDataError("The font has no file path")
        return font.file.stem
    if source == SOURCE_FAMILY_SUBFAMILY:
        return f"{font.t_name.get_best_family_name()}-{font.t_name.get_best_subfamily_name()}"
    if source == SOURCE_POSTSCRIPT_NAME:
        return font.t_name.get_debug_name(6)
    if source == SOURCE_FULL_NAME:
        return str(font.t_name.table.getBestFullName())
    if source == SOURCE_CFF_FONT_NAME:
        return str(font.t_cff_.table.cff.fontNames[0])
    if source == SOURCE_CFF_FULL_NAME:
        return str(font.t_cff_.top_dict.FullName)
    raise ValueError(f"Invalid source: {source}")


@dataclass
class StyleMatch:
    """The style words recognized in a string."""

    weight_class: int | None = None
    width_class: int | None = None
    italic: bool = False
    oblique: bool = False
    optical: int | None = None


_SEPARATORS = re.compile(r"[\s\-_.,]+")


def _strip_family_name(string: str, family_name: str) -> str:
    """
    Removes the family name from a string, ignoring spaces, dashes and underscores. If the family
    name is not found, the part after the first dash is kept (``Family-Style`` strings).
    """
    norm_family = _SEPARATORS.sub("", family_name).lower()
    kept = [(i, c) for i, c in enumerate(string) if not _SEPARATORS.match(c)]
    norm_string = "".join(c for _, c in kept).lower()
    if norm_family:
        start = norm_string.find(norm_family)
        if start != -1:
            first = kept[start][0]
            last = kept[start + len(norm_family) - 1][0]
            return string[:first] + " " + string[last + 1 :]
    if "-" in string:
        return string.split("-", 1)[1]
    return string


def _boundaries(segment: str) -> set[int]:
    """
    Positions where a style word may start or end. In mixed-case segments (``ExtraBoldItalic``)
    words must follow the camel case; in single-case segments (``extrabolditalic``) any position
    is allowed.
    """
    if segment.islower() or segment.isupper() or not any(c.isalpha() for c in segment):
        return set(range(len(segment) + 1))
    positions = {0, len(segment)}
    for i in range(1, len(segment)):
        if segment[i].isupper() or (segment[i].isdigit() and not segment[i - 1].isdigit()):
            positions.add(i)
    return positions


def _vocabulary(mapping: StylesMapping) -> list[tuple[str, str, int, bool]]:
    """
    Returns the style words as (normalized word, kind, value, can span), longest first.

    A word that can span is also found when it is written as separate words (``Extra Bold``). The
    short words can't, unless the mapping writes them so: ``Font C N`` is not condensed.
    """
    pairs: list[tuple[StyleWords, str, int]] = []
    pairs.extend((words, "weight", value) for value, words in mapping.weights.items())
    pairs.extend((words, "width", value) for value, words in mapping.widths.items())
    pairs.append((mapping.italic, "italic", 0))
    pairs.append((mapping.oblique, "oblique", 0))
    pairs.extend((words, "optical", i) for i, words in enumerate(mapping.optical_sizes))

    vocabulary: list[tuple[str, str, int, bool]] = []
    for (short, long), kind, value in pairs:
        for word, is_long in ((short, False), (long, True)):
            normalized = _SEPARATORS.sub("", word).lower()
            if normalized:
                can_span = is_long or bool(_SEPARATORS.search(word.strip()))
                vocabulary.append((normalized, kind, value, can_span))
    vocabulary.sort(key=lambda item: len(item[0]), reverse=True)
    return vocabulary


def _record(match: StyleMatch, kind: str, value: int) -> None:
    """Records a recognized word. The first weight and width found win."""
    if kind == "weight" and match.weight_class is None:
        match.weight_class = value
    elif kind == "width" and match.width_class is None:
        match.width_class = value
    elif kind == "italic":
        match.italic = True
    elif kind == "oblique":
        match.oblique = True
    elif kind == "optical" and match.optical is None:
        match.optical = value


def match_style_words(string: str, mapping: StylesMapping, family_name: str = "") -> StyleMatch:
    """
    Recognizes weight, width, slope and optical size words in a string such as
    ``MyFont-ExtraBoldCondensedCaptionIt``.

    Words are matched as whole words, longest first, so that short words like ``Ext`` are not
    found inside longer ones like ``ExtraBlack``. A word may also be written with separators
    inside, as ``Extra Bold`` or ``Semi-Condensed``.
    """
    vocabulary = _vocabulary(mapping)
    match = StyleMatch()
    style = _strip_family_name(string, family_name) if family_name else string

    # The segments are joined, keeping where each one ends and where words may start or end
    text = ""
    bounds: set[int] = set()
    segment_ends: list[int] = []
    for segment in filter(None, _SEPARATORS.split(style)):
        bounds.update(len(text) + position for position in _boundaries(segment))
        text += segment.lower()
        segment_ends.append(len(text))

    i = 0
    while i < len(text):
        segment_end = min(end for end in segment_ends if end > i)
        for word, kind, value, can_span in vocabulary:
            end = i + len(word)
            if end in bounds and text.startswith(word, i) and (can_span or end <= segment_end):
                _record(match, kind, value)
                i = end
                break
        else:
            i = min(b for b in bounds if b > i)
    return match


def recalc_row(row: FontRow, font: Font, mapping: StylesMapping, source: int) -> FontRow:
    """
    Recalculates weight, width, slope and optical size of a row from a name string of the font.

    Values not found in the string are read from the font (the optical size from ``STAT``). The
    italic and oblique flags are set when either the string or the font says so.
    """
    current = row_from_font(font, mapping, root=Path("/"))
    match = match_style_words(get_source_string(font, source), mapping, row.family_name)

    weight_class = match.weight_class or current.us_weight_class
    width_class = match.width_class or current.us_width_class
    row.us_weight_class = weight_class
    row.wgt, row.weight = mapping.weight_words(weight_class)
    row.us_width_class = width_class
    row.wdt, row.width = mapping.width_words(width_class)
    row.is_italic = match.italic or font.flags.is_italic
    row.is_oblique = match.oblique or font.flags.is_oblique
    row._update_slope(mapping)  # pylint: disable=protected-access
    if match.optical is not None:
        row.opt, row.optical = mapping.optical_sizes[match.optical]
    else:
        row.opt, row.optical = current.opt, current.optical
    return row
