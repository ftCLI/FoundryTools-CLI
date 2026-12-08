"""
Family-wide vertical metrics (``OS/2`` typo and win values, ``hhea`` ascent, descent and line gap).

The calculation runs in two passes: :func:`measure` collects the extents of every font in a family
(every instance of a variable font included), and :func:`run` writes the values computed from the
merged measures into each font.

Measures are kept as fractions of the em, so that fonts with different ``unitsPerEm`` values can be
part of the same family.
"""

import itertools
import math
from dataclasses import dataclass, field
from enum import StrEnum
from fractions import Fraction

from fontTools.misc.roundTools import otRound
from fontTools.pens.boundsPen import BoundsPen

from foundrytools_cli.lib import Font

# Abreveacute and Agrave: the reference for the ascender in the Google Fonts scheme.
ASCENDER_REFERENCE_CODEPOINTS = (0x1EAE, 0x00C0)
# The lowercase a-z: the deepest of their descenders is the reference for the descender.
DESCENDER_REFERENCE_CODEPOINTS = tuple(range(0x61, 0x7B))
# Axis corners are measured only when there are at most this many axes (2^n locations).
MAX_AXES_FOR_CORNERS = 4
# The Google Fonts guide recommends a line height 20-30% larger than the em.
RECOMMENDED_LINE_HEIGHT = (Fraction(6, 5), Fraction(13, 10))
# With the gf method, shorter line heights are enlarged to this value.
DEFAULT_MIN_LINE_HEIGHT = RECOMMENDED_LINE_HEIGHT[0]
# MVAR tags that vary the values written by this module.
MVAR_TAGS = ("hasc", "hdsc", "hlgp", "hcla", "hcld")
USE_TYPO_METRICS_MIN_OS2_VERSION = 4


class Method(StrEnum):
    """How the vertical metrics are computed."""

    GF = "gf"
    """
    Google Fonts scheme: typo and hhea from reference glyphs, line gaps 0, win from the family
    bounding box.
    """
    BBOX = "bbox"
    """Typo, hhea and win all set to the family bounding box, line gaps 0."""
    KEEP_LINE_HEIGHT = "keep-line-height"
    """
    Keep each font's current line height (the Google Fonts rules for updated families) and update
    the win values to the family bounding box.
    """


@dataclass(frozen=True)
class FamilyMeasure:
    """
    Extents of a family, as fractions of the em. ``None`` means the reference glyph is missing in
    every font measured.
    """

    y_min: Fraction = Fraction(0)
    y_max: Fraction = Fraction(0)
    ascender: Fraction | None = None
    descender: Fraction | None = None

    def merge(self, other: "FamilyMeasure") -> "FamilyMeasure":
        """Return the measure that covers both ``self`` and ``other``."""
        return FamilyMeasure(
            y_min=min(self.y_min, other.y_min),
            y_max=max(self.y_max, other.y_max),
            ascender=_max_or_none(self.ascender, other.ascender),
            descender=_min_or_none(self.descender, other.descender),
        )


@dataclass(frozen=True)
class VerticalMetrics:
    """The values written into a font, in font units."""

    typo_ascender: int
    typo_descender: int
    typo_line_gap: int
    hhea_ascender: int
    hhea_descender: int
    hhea_line_gap: int
    win_ascent: int
    win_descent: int


@dataclass
class Result:
    """What :func:`run` did to a font, besides writing the metrics."""

    metrics: VerticalMetrics
    modified: bool
    os2_upgraded_from: int | None = None
    mvar_tags: list[str] = field(default_factory=list)
    fallbacks: list[str] = field(default_factory=list)
    line_height: Fraction | None = None


def _max_or_none(a: Fraction | None, b: Fraction | None) -> Fraction | None:
    values = [v for v in (a, b) if v is not None]
    return max(values) if values else None


def _min_or_none(a: Fraction | None, b: Fraction | None) -> Fraction | None:
    values = [v for v in (a, b) if v is not None]
    return min(values) if values else None


def family_key(font: Font) -> str:
    """
    The name that groups fonts into a family: the typographic family name (name ID 16), or the
    family name (name ID 1) when it is missing.
    """
    name_table = font.ttfont["name"]
    return name_table.getDebugName(16) or name_table.getDebugName(1) or ""


def _locations(font: Font) -> list[dict[str, float] | None]:
    """
    The locations to measure: the default one, plus, for a variable font, every named instance and
    the corners of the design space (or each axis extreme alone, if there are many axes).
    """
    if not font.is_variable:
        return [None]

    fvar = font.ttfont["fvar"]
    axes = fvar.axes
    locations: list[dict[str, float] | None] = [None]
    locations.extend(dict(instance.coordinates) for instance in fvar.instances)
    if len(axes) <= MAX_AXES_FOR_CORNERS:
        for corner in itertools.product(*[(a.minValue, a.maxValue) for a in axes]):
            locations.append({a.axisTag: v for a, v in zip(axes, corner, strict=True)})
    else:
        for axis in axes:
            for value in (axis.minValue, axis.maxValue):
                locations.append({axis.axisTag: value})
    return locations


def _bounds(glyph_set, glyph_name: str) -> tuple[float, float] | None:  # type: ignore[no-untyped-def]
    pen = BoundsPen(glyphSet=glyph_set)
    glyph_set[glyph_name].draw(pen)
    if pen.bounds is None:
        return None
    return pen.bounds[1], pen.bounds[3]


def measure(font: Font) -> FamilyMeasure:
    """
    Measure a font: the bounding box of all its glyphs, the top of the ascender reference glyph
    and the deepest lowercase descender. Variable fonts are measured at several
    locations (see :func:`_locations`) and the extremes are kept.

    The glyphs are measured directly, so a stale ``head`` bounding box does not matter.

    :param font: The font to measure.
    :return: The measure, as fractions of the em.
    """
    upm = font.t_head.units_per_em
    cmap = font.ttfont.getBestCmap() or {}
    ascender_glyph = next((cmap[cp] for cp in ASCENDER_REFERENCE_CODEPOINTS if cp in cmap), None)
    descender_glyphs = {cmap[cp] for cp in DESCENDER_REFERENCE_CODEPOINTS if cp in cmap}

    result: FamilyMeasure | None = None
    for location in _locations(font):
        glyph_set = font.ttfont.getGlyphSet(location=location, normalized=False)
        y_min: float | None = None
        y_max: float | None = None
        ascender = descender = None
        for glyph_name in font.ttfont.getGlyphOrder():
            bounds = _bounds(glyph_set, glyph_name)
            if bounds is None:
                continue
            low, high = bounds
            y_min = low if y_min is None else min(y_min, low)
            y_max = high if y_max is None else max(y_max, high)
            if glyph_name == ascender_glyph:
                ascender = Fraction(otRound(high), upm)
            if glyph_name in descender_glyphs:
                value = Fraction(otRound(low), upm)
                descender = value if descender is None else min(descender, value)

        current = FamilyMeasure(
            y_min=Fraction(math.floor(y_min or 0), upm),
            y_max=Fraction(math.ceil(y_max or 0), upm),
            ascender=ascender,
            descender=descender,
        )
        result = current if result is None else result.merge(current)

    return result or FamilyMeasure()


def compute(
    font: Font,
    family: FamilyMeasure,
    method: Method = Method.GF,
    ascender: int | None = None,
    descender: int | None = None,
    line_gap: int | None = None,
    min_line_height: Fraction | None = DEFAULT_MIN_LINE_HEIGHT,
) -> tuple[VerticalMetrics, list[str]]:
    """
    Compute the vertical metrics of a font from the measure of its family.

    :param font: The font the values are for (its ``unitsPerEm`` and, for
        :attr:`Method.KEEP_LINE_HEIGHT`, its current values are used).
    :param family: The merged measure of the family.
    :param method: How the typo and hhea values are computed.
    :param ascender: If given, the typo and hhea ascender, in font units.
    :param descender: If given, the typo and hhea descender, in font units (negative below the
        baseline).
    :param line_gap: If given, the typo and hhea line gap, in font units. Defaults to 0.
    :param min_line_height: With :attr:`Method.GF`, the minimum line height as a fraction of the
        em: if the reference glyphs give less, the missing space is split between the ascender
        and the descender (half each), keeping the line gap at 0. ``None`` or 0 disables it. The
        ``ascender``, ``descender`` and ``line_gap`` values, if given, win over it.
    :return: The metrics and the names of the reference values that were missing and replaced by
        the bounding box.
    """
    upm = font.t_head.units_per_em
    fallbacks: list[str] = []

    # The win values must cover the whole family; they are rounded outward so nothing is clipped.
    bbox_top = math.ceil(family.y_max * upm)
    bbox_bottom = math.floor(family.y_min * upm)

    gap = 0
    if method is Method.BBOX:
        asc, desc = bbox_top, min(bbox_bottom, 0)
    elif method is Method.GF:
        if family.ascender is None:
            fallbacks.append("ascender")
            asc = bbox_top
        else:
            asc = otRound(family.ascender * upm)
        if family.descender is None:
            fallbacks.append("descender")
            desc = min(bbox_bottom, 0)
        else:
            desc = min(otRound(family.descender * upm), 0)
        if min_line_height:
            missing = math.ceil(min_line_height * upm) - (asc - desc)
            if missing > 0:
                above = (missing + 1) // 2
                asc, desc = asc + above, desc - (missing - above)
    else:
        asc, desc, gap = _keep_line_height(font)

    if ascender is not None:
        asc = ascender
    if descender is not None:
        desc = descender
    if line_gap is not None:
        gap = line_gap

    metrics = VerticalMetrics(
        typo_ascender=asc,
        typo_descender=desc,
        typo_line_gap=gap,
        hhea_ascender=asc,
        hhea_descender=desc,
        hhea_line_gap=gap,
        # The win values also cover the typo line, so nothing inside it is clipped.
        win_ascent=max(bbox_top, asc, 0),
        win_descent=max(-bbox_bottom, -desc, 0),
    )
    return metrics, fallbacks


def _keep_line_height(font: Font) -> tuple[int, int, int]:
    """
    The Google Fonts rules for families that are already in use, so that the line height does not
    change:

    * ``USE_TYPO_METRICS`` on: the typo line gap is split between the typo ascender and descender.
    * ``USE_TYPO_METRICS`` off: the typo ascender and descender take the old win values, which is
      the line height Windows used.
    """
    os_2 = font.t_os_2
    if os_2.version >= USE_TYPO_METRICS_MIN_OS2_VERSION and os_2.fs_selection.use_typo_metrics:
        gap = os_2.typo_line_gap
        above = gap // 2
        return os_2.typo_ascender + above, os_2.typo_descender - (gap - above), 0
    return os_2.win_ascent, -os_2.win_descent, 0


def mvar_tags(font: Font) -> list[str]:
    """The ``MVAR`` value tags that vary the metrics written by :func:`run`."""
    if "MVAR" not in font.ttfont:
        return []
    table = font.ttfont["MVAR"].table
    tags = {record.ValueTag for record in (table.ValueRecord or [])}
    return sorted(tags.intersection(MVAR_TAGS))


def run(
    font: Font,
    family: FamilyMeasure,
    method: Method = Method.GF,
    ascender: int | None = None,
    descender: int | None = None,
    line_gap: int | None = None,
    min_line_height: Fraction | None = DEFAULT_MIN_LINE_HEIGHT,
) -> Result:
    """
    Write the vertical metrics computed by :func:`compute` into a font and set ``USE_TYPO_METRICS``.

    An ``OS/2`` table older than version 4 is upgraded to version 4, because ``USE_TYPO_METRICS``
    is not defined before it. ``MVAR`` is left untouched: the tags that would make the values
    vary are reported in the result.

    :return: What was done.
    """
    metrics, fallbacks = compute(
        font, family, method, ascender, descender, line_gap, min_line_height
    )

    os_2 = font.t_os_2
    hhea = font.t_hhea
    os2_upgraded_from = None
    if os_2.version < USE_TYPO_METRICS_MIN_OS2_VERSION:
        os2_upgraded_from = os_2.version
        os_2.upgrade(USE_TYPO_METRICS_MIN_OS2_VERSION)

    os_2.typo_ascender = metrics.typo_ascender
    os_2.typo_descender = metrics.typo_descender
    os_2.typo_line_gap = metrics.typo_line_gap
    os_2.win_ascent = metrics.win_ascent
    os_2.win_descent = metrics.win_descent
    os_2.fs_selection.use_typo_metrics = True
    hhea.ascent = metrics.hhea_ascender
    hhea.descent = metrics.hhea_descender
    hhea.line_gap = metrics.hhea_line_gap

    upm = font.t_head.units_per_em
    line_height = Fraction(
        metrics.typo_ascender - metrics.typo_descender + metrics.typo_line_gap, upm
    )
    return Result(
        metrics=metrics,
        modified=os_2.is_modified or hhea.is_modified,
        os2_upgraded_from=os2_upgraded_from,
        mvar_tags=mvar_tags(font),
        fallbacks=fallbacks,
        line_height=line_height,
    )
