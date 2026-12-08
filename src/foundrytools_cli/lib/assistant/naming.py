"""
Builds the ``name`` table strings, the style flags and the CFF names for a row of the fonts data.

Names are assembled from their parts (family, width, weight, slope), so shortening or removing a
style word never touches the family name.
"""

from collections.abc import Callable
from dataclasses import dataclass, field

from foundrytools_cli.lib.assistant.fonts_data import FontRow

MAX_FAMILY_NAME_LEN = 27
MAX_FULL_NAME_LEN = 31
MAX_POSTSCRIPT_NAME_LEN = 29

NAME_IDS = (1, 2, 3, 4, 5, 6, 16, 17)
SHORTEN_WIDTH_IDS = (1, 4, 6, 16, 17)
SHORTEN_WEIGHT_IDS = (1, 4, 6, 17)
SHORTEN_SLOPE_IDS = (4, 6, 17)

# Characters not allowed in PostScript names, plus separators removed for readability.
_PS_REMOVED = set("[](){}<>/%") | set(".,:;-")


@dataclass
class NamingOptions:  # pylint: disable=too-many-instance-attributes
    """Options for building names. They mirror the options of ``ftcli assistant commit``."""

    width_elidable: str = "Normal"
    weight_elidable: str = "Regular"
    keep_width_elidable: bool = False
    keep_weight_elidable: bool = False
    linked_styles: tuple[int, int] | None = None
    exclude_name_ids: set[int] = field(default_factory=set)
    shorten_width: set[int] = field(default_factory=set)
    shorten_weight: set[int] = field(default_factory=set)
    shorten_slope: set[int] = field(default_factory=set)
    super_family: bool = False
    alt_uid: bool = False
    oblique_not_italic: bool = False
    auto_shorten: bool = True
    cff: bool = False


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
    warnings: list[str] = field(default_factory=list)


def format_revision(font_revision: float) -> str:
    """Formats ``head.fontRevision`` with three decimals (``1.5`` -> ``1.500``)."""
    return f"{round(font_revision, 3):.3f}"


def postscript_safe(string: str) -> str:
    """Keeps printable ASCII characters allowed in PostScript names, dropping spaces too."""
    return "".join(c for c in string if 33 <= ord(c) <= 126 and c not in _PS_REMOVED)


def _join(*parts: str) -> str:
    return " ".join(p for p in parts if p)


class _Builder:  # pylint: disable=too-many-instance-attributes
    def __init__(self, row: FontRow, options: NamingOptions) -> None:
        self.row = row
        self.o = options
        self.width_elided = (
            not options.keep_width_elidable and row.width.lower() == options.width_elidable.lower()
        )
        self.weight_elidable = (
            not options.keep_weight_elidable
            and row.weight.lower() == options.weight_elidable.lower()
        )

    def width(self, short: bool) -> str:
        if self.width_elided:
            return ""
        return self.row.wdt if short else self.row.width

    def weight(self, short: bool) -> str:
        return self.row.wgt if short else self.row.weight

    def slope(self, short: bool) -> str:
        return self.row.slp if short else self.row.slope

    def ot_family(self, short_width: bool) -> str:
        if self.o.super_family:
            return self.row.family_name
        return _join(self.row.family_name, self.width(short_width))

    def ot_subfamily(self, short_width: bool, short_weight: bool, short_slope: bool) -> str:
        width = self.width(short_width) if self.o.super_family else ""
        weight = self.weight(short_weight)
        slope = self.slope(short_slope)
        # The elidable weight is dropped, unless it's the only word left.
        if self.weight_elidable and (width or slope):
            weight = ""
        return _join(width, weight, slope)


def _shorten(
    build: Callable[[bool, bool, bool], str],
    flags: tuple[bool, bool, bool],
    max_len: int,
    auto_shorten: bool,
) -> str:
    """
    Builds a name; if it's too long and ``auto_shorten`` is on, uses the short slope, weight and
    width words, one at a time, until it fits.
    """
    width, weight, slope = flags
    string = build(width, weight, slope)
    if not auto_shorten:
        return string
    for step in ("slope", "weight", "width"):
        if len(string) <= max_len:
            break
        slope = slope or step == "slope"
        weight = weight or step == "weight"
        width = width or step == "width"
        string = build(width, weight, slope)
    return string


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
    warnings: list[str] = []

    # Style flags. The bold flag is set only for the bold member of linked styles.
    is_oblique = row.is_oblique
    is_italic = row.is_italic
    if is_oblique:
        is_italic = not o.oblique_not_italic
    is_bold = bool(o.linked_styles) and row.us_weight_class == o.linked_styles[1]  # type: ignore[index]
    linked = bool(o.linked_styles) and row.us_weight_class in o.linked_styles  # type: ignore[operator]

    # nameID 1: Windows family name.
    def family_win(width: bool, weight: bool, _slope: bool) -> str:
        weight_word = "" if linked else b.weight(weight)
        # An oblique style that isn't italic needs the slope in the family name.
        slope_word = row.slope if (row.slope and not is_italic) else ""
        return _join(row.family_name, b.width(width), weight_word, slope_word)

    name_1 = _shorten(
        family_win,
        (1 in o.shorten_width, 1 in o.shorten_weight, False),
        MAX_FAMILY_NAME_LEN,
        o.auto_shorten,
    )

    # nameID 2: Windows subfamily name, only Regular, Italic, Bold or Bold Italic.
    name_2 = _join("Bold" if is_bold else "", "Italic" if is_italic else "") or "Regular"

    # nameID 4: full font name.
    def full_name(width: bool, weight: bool, slope: bool) -> str:
        return _join(b.ot_family(width), b.ot_subfamily(width, weight, slope))

    name_4 = _shorten(
        full_name,
        (4 in o.shorten_width, 4 in o.shorten_weight, 4 in o.shorten_slope),
        MAX_FULL_NAME_LEN,
        o.auto_shorten,
    )

    # nameID 6: PostScript name.
    def ps_name(width: bool, weight: bool, slope: bool) -> str:
        family = postscript_safe(b.ot_family(width))
        subfamily = postscript_safe(b.ot_subfamily(width, weight, slope))
        return f"{family}-{subfamily}" if subfamily else family

    name_6 = _shorten(
        ps_name,
        (6 in o.shorten_width, 6 in o.shorten_weight, 6 in o.shorten_slope),
        MAX_POSTSCRIPT_NAME_LEN,
        o.auto_shorten,
    )

    for name_id, value, max_len in (
        (1, name_1, MAX_FAMILY_NAME_LEN),
        (4, name_4, MAX_FULL_NAME_LEN),
        (6, name_6, MAX_POSTSCRIPT_NAME_LEN),
    ):
        if name_id not in o.exclude_name_ids and len(value) > max_len:
            warnings.append(
                f"nameID {name_id} is {len(value)} characters long (maximum {max_len}): {value}"
            )

    # Excluded names keep the values already in the font.
    if 4 in o.exclude_name_ids:
        name_4 = info.full_name
    if 6 in o.exclude_name_ids:
        name_6 = info.postscript_name

    # nameID 16 and 17: typographic family and subfamily names.
    name_16 = b.ot_family(16 in o.shorten_width)
    name_17 = b.ot_subfamily(17 in o.shorten_width, 17 in o.shorten_weight, 17 in o.shorten_slope)

    # nameID 3 and 5.
    revision = format_revision(info.font_revision)
    if o.alt_uid:
        manufacturer = info.manufacturer or info.vendor_id or "Unknown"
        ot_family = b.ot_family(False)
        ot_subfamily = b.ot_subfamily(False, False, False)
        name_3 = f"{manufacturer}: {ot_family}-{ot_subfamily}: {info.year_created}"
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
        cff_full_name=name_4,
        cff_family_name=b.ot_family(False),
        cff_weight=row.weight,
        cff_version=revision,
        warnings=warnings,
    )
