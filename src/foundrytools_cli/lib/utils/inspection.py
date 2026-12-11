"""
Read what a font file is (format, outlines, UPM, axes, named instances, names) without keeping it
open, and tell whether a conversion applies to it. Meant for lists of fonts in user interfaces.
"""

import logging
from dataclasses import dataclass
from pathlib import Path

from fontTools.ttLib import TTFont

from foundrytools_cli.lib.constants import PS_SFNT_VERSION, T_FVAR, T_HEAD, T_NAME
from foundrytools_cli.lib.utils.font_finder import FinderOptions, FontFinder

__all__ = [
    "CONVERSIONS",
    "AxisInfo",
    "FontInfo",
    "NamedInstanceInfo",
    "clear_cache",
    "incompatibility",
    "inspect_font",
]

logger = logging.getLogger(__name__)

#: The conversions known to :func:`incompatibility`, named as the ``ftcli converter`` commands.
CONVERSIONS = ("ttf2otf", "otf2ttf", "ft2wf", "wf2ft", "var2static", "ttc2sfnt")


@dataclass(frozen=True)
class AxisInfo:
    """An axis of a variable font."""

    tag: str
    minimum: float
    default: float
    maximum: float


@dataclass(frozen=True)
class NamedInstanceInfo:
    """A named instance of a variable font."""

    name: str
    coordinates: tuple[tuple[str, float], ...]


@dataclass(frozen=True)
class FontInfo:
    """
    What a font file is.

    :param path: The file.
    :param format: ``"TTF"``, ``"OTF"``, ``"WOFF"``, ``"WOFF2"`` or ``"TTC"``.
    :param outlines: ``"TrueType"``, ``"PostScript"`` or, for a collection, ``"Mixed"``.
    :param upm: The units per em; ``None`` for a collection whose fonts differ.
    :param variable: ``True`` for a variable font (or a collection holding one).
    :param collection: ``True`` for a font collection.
    :param num_fonts: The number of fonts in the file.
    :param axes: The axes of a variable font.
    :param instances: The named instances of a variable font.
    :param family: The family name (``"Mixed"`` for a collection of several families).
    :param style: The style name (``"Mixed"`` for a collection of several styles).
    """

    path: Path
    format: str
    outlines: str
    upm: int | None
    variable: bool = False
    collection: bool = False
    num_fonts: int = 1
    axes: tuple[AxisInfo, ...] = ()
    instances: tuple[NamedInstanceInfo, ...] = ()
    family: str = ""
    style: str = ""


def _outlines_reason(info: FontInfo, outlines: str) -> str | None:
    if info.outlines != outlines:
        return f"Not a {outlines} font"
    if info.variable:
        return "Variable fonts are not supported"
    return None


def _web_reason(info: FontInfo, web_format: str | None) -> str | None:
    if info.format not in ("WOFF", "WOFF2"):
        return "Not a web font"
    if web_format is not None and info.format != web_format.upper():
        return f"Not a {web_format.upper()} font"
    return None


def incompatibility(info: FontInfo, conversion: str, web_format: str | None = None) -> str | None:
    """
    Return why a conversion does not apply to a font, or ``None`` if it does. The rules are the
    filters of the ``ftcli converter`` commands.

    :param info: The font, from :func:`inspect_font`.
    :param conversion: One of :data:`CONVERSIONS`.
    :param web_format: For ``wf2ft``, ``"woff"`` or ``"woff2"`` to convert only that format.
    :return: The reason, or ``None``.
    :raises ValueError: If the conversion is unknown.
    """
    if conversion not in CONVERSIONS:
        raise ValueError(f"Unknown conversion: {conversion}")
    if conversion == "ttc2sfnt":
        return None if info.collection else "Not a font collection"
    if info.collection:
        return "Font collections can only be extracted (ttc2sfnt)"
    if conversion == "var2static":
        return None if info.variable else "Not a variable font"
    if conversion == "ttf2otf":
        return _outlines_reason(info, "TrueType")
    if conversion == "otf2ttf":
        return _outlines_reason(info, "PostScript")
    if conversion == "ft2wf":
        return "Already a web font" if info.format in ("WOFF", "WOFF2") else None
    return _web_reason(info, web_format)


_cache: dict[tuple[Path, int, int], FontInfo | None] = {}


def inspect_font(path: Path) -> FontInfo | None:
    """
    Return what a font file is, or ``None`` if it is not a readable font. The result is cached
    until the file changes (modified time or size).

    :param path: The file.
    :rtype: FontInfo | None
    """
    try:
        stat = path.stat()
    except OSError as error:
        logger.debug("Cannot stat %s: %s", path, error)
        return None
    key = (path.resolve(), stat.st_mtime_ns, stat.st_size)
    if key not in _cache:
        _cache[key] = _read_font_info(path)
    return _cache[key]


def clear_cache() -> None:
    """Forget the fonts read by :func:`inspect_font`."""
    _cache.clear()


def _font_names(ttfont: TTFont) -> tuple[str, str]:
    name_table = ttfont.get(T_NAME)
    if name_table is None:
        return "", ""
    return name_table.getBestFamilyName() or "", name_table.getBestSubFamilyName() or ""


def _read_font_info(path: Path) -> FontInfo | None:
    try:
        for font in FontFinder(path, options=FinderOptions(lazy=True)).generate_fonts():
            with font:
                if font.is_woff2:
                    format_ = "WOFF2"
                elif font.is_woff:
                    format_ = "WOFF"
                elif font.is_ps:
                    format_ = "OTF"
                else:
                    format_ = "TTF"
                family, style = _font_names(font.ttfont)
                axes: tuple[AxisInfo, ...] = ()
                instances: tuple[NamedInstanceInfo, ...] = ()
                if font.is_variable:
                    fvar = font.ttfont[T_FVAR]
                    axes = tuple(
                        AxisInfo(a.axisTag, a.minValue, a.defaultValue, a.maxValue)
                        for a in fvar.axes
                    )
                    name_table = font.ttfont.get(T_NAME)
                    instances = tuple(
                        NamedInstanceInfo(
                            (name_table and name_table.getDebugName(i.subfamilyNameID))
                            or "Unnamed",
                            tuple(i.coordinates.items()),
                        )
                        for i in fvar.instances
                    )
                return FontInfo(
                    path=path,
                    format=format_,
                    outlines="PostScript" if font.is_ps else "TrueType",
                    upm=int(font.ttfont[T_HEAD].unitsPerEm),
                    variable=font.is_variable,
                    axes=axes,
                    instances=instances,
                    family=family,
                    style=style,
                )
    except Exception as error:  # pylint: disable=broad-except
        logger.debug("Cannot read font info from %s: %s", path, error)
        return None
    return _read_collection_info(path)


def _read_collection_info(path: Path) -> FontInfo | None:
    try:
        for collection in FontFinder(path, options=FinderOptions(lazy=True)).generate_collections():
            try:
                members = collection.fonts
                if not members:
                    return None
                outlines = {
                    "PostScript" if ttfont.sfntVersion == PS_SFNT_VERSION else "TrueType"
                    for ttfont in members
                }
                upms = {int(ttfont[T_HEAD].unitsPerEm) for ttfont in members}
                names = [_font_names(ttfont) for ttfont in members]
                families = {family for family, _ in names}
                styles = {style for _, style in names}
                return FontInfo(
                    path=path,
                    format="TTC",
                    outlines=outlines.pop() if len(outlines) == 1 else "Mixed",
                    upm=upms.pop() if len(upms) == 1 else None,
                    variable=any(ttfont.get(T_FVAR) is not None for ttfont in members),
                    collection=True,
                    num_fonts=len(members),
                    family=families.pop() if len(families) == 1 else "Mixed",
                    style=styles.pop() if len(styles) == 1 else "Mixed",
                )
            finally:
                collection.close()
    except Exception as error:  # pylint: disable=broad-except
        logger.debug("Cannot read collection info from %s: %s", path, error)
        return None
    return None
