"""
Builds the ``name`` table strings, the style flags and the CFF names for a row of the fonts data.

Names are assembled from their parts (family, width, optical size, weight, slope), so shortening
or removing a style word never touches the family name.
"""

import re
from collections import defaultdict
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field

from foundrytools_cli.lib.assistant.fonts_data import FontRow
from foundrytools_cli.lib.utils.ps_names import (
    MAX_POSTSCRIPT_NAME_LENGTH,
    ascii_changes,
    postscript_name_dropped,
    postscript_name_error,
    to_ascii,
)

# Word on Windows reads at most 31 characters of a font name (``lfFaceName`` of ``LOGFONT``).
MAX_FAMILY_NAME_LEN = 31
#: The words of the four linked styles at the end of the full name don't count.
MAX_FULL_NAME_LEN = 31
MAX_POSTSCRIPT_NAME_LEN = MAX_POSTSCRIPT_NAME_LENGTH
#: Word on Windows shows only these first characters of nameID 16 and 17 in its font menu.
MENU_NAME_LEN = 31

_LINKED_STYLE_WORDS = re.compile(r" (?:Regular|Bold Italic|Bold|Italic)$")

NAME_IDS = (1, 2, 3, 4, 5, 6, 16, 17, 21, 22)
SHORTEN_WIDTH_IDS = (1, 4, 6, 16, 17)
SHORTEN_WEIGHT_IDS = (1, 4, 6, 17)
SHORTEN_SLOPE_IDS = (4, 6, 17)
SHORTEN_OPTICAL_IDS = (1, 4, 6, 16, 17)

WIDTH, OPTICAL, WEIGHT, SLOPE = "width", "optical", "weight", "slope"
# Order in which auto-shortening switches to the short words.
AUTO_SHORTEN_ORDER = (SLOPE, WEIGHT, OPTICAL, WIDTH)

# Characters not allowed in PostScript names, plus separators removed for readability.
_PS_REMOVED = set("[](){}<>/%") | set(".,:;-")


#: The weights linked as regular and bold when no other pair is chosen.
DEFAULT_LINKED_STYLES: tuple[int, int] = (400, 700)


@dataclass
class NamingOptions:  # pylint: disable=too-many-instance-attributes
    """Options for building names. They mirror the options of ``ftcli assistant commit``."""

    width_elidable: str = "Normal"
    weight_elidable: str = "Regular"
    keep_width_elidable: bool = False
    keep_weight_elidable: bool = False
    #: No word by default: a font without an optical size (the standard one) has none to elide.
    optical_elidable: str = ""
    keep_optical_elidable: bool = False
    #: The regular and bold weights linked in one family; ``None`` links none.
    linked_styles: tuple[int, int] | None = DEFAULT_LINKED_STYLES
    exclude_name_ids: set[int] = field(default_factory=set)
    shorten_width: set[int] = field(default_factory=set)
    shorten_weight: set[int] = field(default_factory=set)
    shorten_slope: set[int] = field(default_factory=set)
    shorten_optical: set[int] = field(default_factory=set)
    super_family: bool = False
    alt_uid: bool = False
    oblique_not_italic: bool = False
    auto_shorten: bool = True
    cff: bool = False

    def short_words(self, name_id: int) -> frozenset[str]:
        """The components whose short word is used in a name ID."""
        return frozenset(
            kind
            for kind, ids in (
                (WIDTH, self.shorten_width),
                (OPTICAL, self.shorten_optical),
                (WEIGHT, self.shorten_weight),
                (SLOPE, self.shorten_slope),
            )
            if name_id in ids
        )


@dataclass
class FontInfo:
    """Values read from the font that the names depend on."""

    font_revision: float
    vendor_id: str = ""
    manufacturer: str = ""
    year_created: str = ""
    version_suffix: str = ""
    postscript_name: str = ""
    full_name: str = ""


@dataclass
class NameSet:  # pylint: disable=too-many-instance-attributes
    """The values to write to a font."""

    names: dict[int, str]
    is_bold: bool
    is_italic: bool
    is_oblique: bool
    weight_class: int
    width_class: int
    cff_font_name: str
    cff_full_name: str
    cff_family_name: str
    cff_weight: str
    cff_version: str
    wws_consistent: bool = True
    warnings: list[str] = field(default_factory=list)


def format_revision(font_revision: float) -> str:
    """Formats ``head.fontRevision`` with three decimals (``1.5`` -> ``1.500``)."""
    return f"{round(font_revision, 3):.3f}"


def postscript_safe(string: str) -> str:
    """
    Writes the letters with accents as plain ones, and keeps the printable ASCII characters allowed
    in PostScript names, dropping spaces too.
    """
    return "".join(c for c in to_ascii(string) if 33 <= ord(c) <= 126 and c not in _PS_REMOVED)


def full_name_len(string: str) -> int:
    """The length of a full name without Regular, Bold, Italic or Bold Italic at its end."""
    return len(_LINKED_STYLE_WORDS.sub("", string))


def _join(*parts: str) -> str:
    return " ".join(p for p in parts if p)


Short = frozenset[str]


class _Builder:
    def __init__(self, row: FontRow, options: NamingOptions) -> None:
        self.row = row
        self.o = options

        def elided(word: str, elidable: str, keep: bool) -> bool:
            return not keep and word.lower() == elidable.lower()

        self.width_elided = elided(row.width, options.width_elidable, options.keep_width_elidable)
        self.optical_elided = elided(
            row.optical, options.optical_elidable, options.keep_optical_elidable
        )
        self.weight_elidable = elided(
            row.weight, options.weight_elidable, options.keep_weight_elidable
        )

    def word(self, kind: str, short: Short) -> str:
        row = self.row
        if (kind == WIDTH and self.width_elided) or (kind == OPTICAL and self.optical_elided):
            return ""
        short_word, long_word = {
            WIDTH: (row.wdt, row.width),
            OPTICAL: (row.opt, row.optical),
            WEIGHT: (row.wgt, row.weight),
            SLOPE: (row.slp, row.slope),
        }[kind]
        return short_word if kind in short else long_word

    def ot_family(self, short: Short) -> str:
        """Typographic family: the family name, followed by width and optical size words."""
        if self.o.super_family:
            return self.row.family_name
        return _join(self.row.family_name, self.word(WIDTH, short), self.word(OPTICAL, short))

    def ot_subfamily(self, short: Short, wws_only: bool = False) -> str:
        """Typographic subfamily: weight and slope, preceded by width and optical size words in
        super-family mode. With ``wws_only``, the optical size word is left out."""
        width = self.word(WIDTH, short) if self.o.super_family else ""
        optical = self.word(OPTICAL, short) if self.o.super_family and not wws_only else ""
        weight = self.word(WEIGHT, short)
        slope = self.word(SLOPE, short)
        # The elidable weight is dropped, unless it's the only word left.
        if self.weight_elidable and (width or optical or slope):
            weight = ""
        return _join(width, optical, weight, slope)

    def wws_names(self) -> dict[int, str]:
        """
        nameID 21/22, needed only when nameID 17 holds words other than weight, width and slope:
        that happens when the optical size goes in the subfamily (super-family mode). The font is
        then not WWS-consistent (``fsSelection`` bit 8), as in the OpenType spec example of
        Minion Pro. Returns an empty dict for WWS-consistent names.
        """
        none: Short = frozenset()
        optical = self.word(OPTICAL, none)
        if not (self.o.super_family and optical):
            return {}
        return {
            21: _join(self.row.family_name, optical),
            22: self.ot_subfamily(none, wws_only=True),
        }


def _shorten(
    build: Callable[[Short], str],
    short: Short,
    max_len: int,
    auto_shorten: bool,
    length: Callable[[str], int] = len,
) -> str:
    """
    Builds a name; if it's too long and ``auto_shorten`` is on, uses the short slope, weight,
    optical size and width words, one at a time, until it fits. A short word that doesn't make
    the name shorter, as ``length`` measures it, is not used: "It" counts in a full name, "Italic"
    doesn't.
    """
    string = build(short)
    if not auto_shorten:
        return string
    for kind in AUTO_SHORTEN_ORDER:
        if length(string) <= max_len:
            break
        shorter = build(short | {kind})
        if length(shorter) < length(string):
            short = short | {kind}
            string = shorter
    return string


def _name_warnings(names: dict[int, str], postscript_words: str, o: NamingOptions) -> list[str]:
    """
    Warns about the names that are too long, and about the characters of the words of the
    PostScript name that it can't have. The names excluded by the options are not checked.
    """
    limits: dict[int, tuple[int, Callable[[str], int]]] = {
        1: (MAX_FAMILY_NAME_LEN, len),
        4: (MAX_FULL_NAME_LEN, full_name_len),
        6: (MAX_POSTSCRIPT_NAME_LEN, len),
    }
    warnings = []
    for name_id, (max_len, length) in limits.items():
        value = names[name_id]
        if name_id not in o.exclude_name_ids and length(value) > max_len:
            warnings.append(
                f"nameID {name_id} is {length(value)} characters long (maximum {max_len}): {value}"
            )
    if 6 in o.exclude_name_ids:
        return warnings
    changes = ascii_changes(postscript_words)
    if changes:
        changed = ", ".join(f"{char} as {plain}" for char, plain in changes)
        warnings.append(f"nameID 6 has only plain letters ({changed}): {names[6]}")
    dropped = postscript_name_dropped(to_ascii(postscript_words))
    if dropped:
        warnings.append(
            "nameID 6 leaves out the characters a PostScript name can't have "
            f"({' '.join(dropped)}): {names[6]}"
        )
    return warnings


def build_names(  # pylint: disable=too-many-locals
    row: FontRow, info: FontInfo, options: NamingOptions
) -> NameSet:
    """
    Builds the names and flags to write to a font from a row of the fonts data.

    :param row: The row of the fonts data.
    :param info: Values read from the font.
    :param options: The naming options.
    :return: The values to write.
    """
    b = _Builder(row, options)
    o = options
    none: Short = frozenset()

    # Style flags. The bold flag is set only for the bold member of linked styles.
    is_oblique = row.is_oblique
    is_italic = row.is_italic
    if is_oblique:
        is_italic = not o.oblique_not_italic
    is_bold = bool(o.linked_styles) and row.us_weight_class == o.linked_styles[1]  # type: ignore[index]
    linked = bool(o.linked_styles) and row.us_weight_class in o.linked_styles  # type: ignore[operator]

    # nameID 1: Windows family name.
    def family_win(short: Short) -> str:
        weight_word = "" if linked else b.word(WEIGHT, short)
        # An oblique style that isn't italic needs the slope in the family name.
        slope_word = row.slope if (row.slope and not is_italic) else ""
        return _join(
            row.family_name, b.word(WIDTH, short), b.word(OPTICAL, short), weight_word, slope_word
        )

    name_1 = _shorten(family_win, o.short_words(1), MAX_FAMILY_NAME_LEN, o.auto_shorten)

    # nameID 2: Windows subfamily name, only Regular, Italic, Bold or Bold Italic.
    name_2 = _join("Bold" if is_bold else "", "Italic" if is_italic else "") or "Regular"

    # nameID 4: full font name.
    def full_name(short: Short) -> str:
        return _join(b.ot_family(short), b.ot_subfamily(short))

    name_4 = _shorten(full_name, o.short_words(4), MAX_FULL_NAME_LEN, o.auto_shorten, full_name_len)

    # nameID 6: PostScript name.
    def ps_name(short: Short) -> str:
        family = postscript_safe(b.ot_family(short))
        subfamily = postscript_safe(b.ot_subfamily(short))
        return f"{family}-{subfamily}" if subfamily else family

    name_6 = _shorten(ps_name, o.short_words(6), MAX_POSTSCRIPT_NAME_LEN, o.auto_shorten)

    warnings = _name_warnings({1: name_1, 4: name_4, 6: name_6}, full_name(o.short_words(6)), o)

    # Excluded names keep the values already in the font.
    if 4 in o.exclude_name_ids:
        name_4 = info.full_name
    if 6 in o.exclude_name_ids:
        name_6 = info.postscript_name

    # nameID 16 and 17: typographic family and subfamily names.
    name_16 = b.ot_family(o.short_words(16))
    name_17 = b.ot_subfamily(o.short_words(17))

    wws_names = b.wws_names()
    wws_consistent = not wws_names

    # nameID 3 and 5.
    revision = format_revision(info.font_revision)
    if o.alt_uid:
        manufacturer = info.manufacturer or info.vendor_id or "Unknown"
        name_3 = f"{manufacturer}: {b.ot_family(none)}-{b.ot_subfamily(none)}: {info.year_created}"
    else:
        name_3 = f"{revision};{info.vendor_id};{name_6}"
    name_5 = f"Version {revision}{info.version_suffix}"

    names = {
        1: name_1,
        2: name_2,
        3: name_3,
        4: name_4,
        5: name_5,
        6: name_6,
        16: name_16,
        17: name_17,
        **wws_names,
    }
    names = {k: v for k, v in names.items() if k not in o.exclude_name_ids}

    return NameSet(
        names=names,
        is_bold=is_bold,
        is_italic=is_italic,
        is_oblique=is_oblique,
        weight_class=row.us_weight_class,
        width_class=row.us_width_class,
        cff_font_name=name_6,
        cff_full_name=to_ascii(name_4),
        cff_family_name=to_ascii(b.ot_family(none)),
        cff_weight=to_ascii(row.weight),
        cff_version=revision,
        wws_consistent=wws_consistent,
        warnings=warnings,
    )


def built_postscript_name_error(names: dict[int, str]) -> str | None:
    """
    Says why the PostScript name (nameID 6) built by :func:`build_names` can't be written:
    it isn't valid, or no character of the family name can be in it.

    :param names: The names, by name ID.
    :return: The reason, or ``None`` when it's valid or not among the names.
    """
    if 6 not in names:
        return None
    if not names[6] or names[6].startswith("-"):
        return "nameID 6: a PostScript name can't have any of the characters of the family name"
    error = postscript_name_error(names[6])
    return f"nameID 6: {error}" if error else None


def find_similar_names(rows: Iterable[FontRow], options: NamingOptions) -> list[str]:
    """
    Finds rows whose typographic family and subfamily (nameID 16 and 17) differ only after the
    first 31 characters: the font menu of Word on Windows shows them with the same name. Fonts
    whose nameID 16 and 17 are the same as nameID 1 and 2 don't have them, and are left out.

    :param rows: The rows to check, usually the selected ones.
    :param options: The naming options.
    :return: One message per group of names, listing the files involved.
    """
    by_start: dict[str, dict[str, list[str]]] = defaultdict(lambda: defaultdict(list))
    info = FontInfo(font_revision=1.0)
    for row in rows:
        names = build_names(row, info, options).names
        if 16 not in names or 17 not in names:
            continue
        if (names[16], names[17]) == (names.get(1), names.get(2)):
            continue
        name = f"{names[16]} {names[17]}"
        by_start[name[:MENU_NAME_LEN]][name].append(row.file_name)
    return [
        f"Same first {MENU_NAME_LEN} characters of nameID 16 and 17 '{start}' for: "
        f"{', '.join(file for files in group.values() for file in files)}"
        for start, group in by_start.items()
        if len(group) > 1
    ]


def find_name_collisions(rows: Iterable[FontRow], options: NamingOptions) -> list[str]:
    """
    Finds rows that would get the same names: the same PostScript name (nameID 6), or the same
    typographic family and subfamily (nameID 16 and 17, or 1 and 2 where those are missing).

    :param rows: The rows to check, usually the selected ones.
    :param options: The naming options.
    :return: One message per collision, listing the files involved.
    """
    by_key: dict[tuple[str, str], list[str]] = defaultdict(list)
    info = FontInfo(font_revision=1.0)
    for row in rows:
        names = build_names(row, info, options).names
        if 6 in names:
            by_key[("PostScript name", names[6])].append(row.file_name)
        family = names.get(16) or names.get(1)
        subfamily = names.get(17) or names.get(2)
        if family is not None and subfamily is not None:
            by_key[("family/subfamily", f"{family} / {subfamily}")].append(row.file_name)
    return [
        f"Same {kind} '{value}' for: {', '.join(files)}"
        for (kind, value), files in by_key.items()
        if len(files) > 1
    ]
