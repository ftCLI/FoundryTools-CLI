"""
Recalculates the alignment zones (**BlueValues** and **OtherBlues**) of OpenType-PS fonts.

Each zone is measured on two glyph samples, resolved through the font's cmap:

* the **flat** sample gives the flat edge of the zone (the baseline, the x-height, the cap
  height...): it is the most common bottom (or top) of the glyphs with flat edges;
* the **round** sample gives the overshoot: it is the median bottom (or top) of the glyphs with
  round edges.

The zone height is limited by **BlueScale**: the product of BlueScale and the height of the tallest
zone must be less than 1 (Adobe Type 1 Font Format, 5.6), otherwise overshoot suppression does not
work as expected. Fonts without BlueScale and BlueShift, such as fonts converted from TrueType,
get the Type 1 defaults scaled to their units per em.

Zones are then combined with the zones already in the font: an existing zone is kept if it is not
near any recalculated zone (for example, small caps or superior zones, which are not measured),
unless ``keep_existing`` is ``False``. An existing zone closer than half the maximum zone height to
a recalculated zone is taken as an old value of that zone and dropped.

The result follows the rules of the Type 1 specification: the first pair of BlueValues is the
baseline zone, BlueValues has at most 7 pairs and OtherBlues at most 5, and zones are at least
``2 * BlueFuzz + 1`` units apart.

CID-keyed fonts have one Private dict per Font DICT: the zones are written to the Private dict used
by most of the sample glyphs.
"""

import logging
import math
import statistics
from collections import Counter
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Literal

from fontTools.pens.boundsPen import BoundsPen

from foundrytools_cli.lib import Font
from foundrytools_cli.lib.core.glyphs import measure_flat_edge

__all__ = [
    "DEFAULT_ZONE_SPECS",
    "FamilyZones",
    "ZoneSpec",
    "Zone",
    "ZonesResult",
    "get_default_blue_values",
    "get_family_blues",
    "get_max_zone_height",
    "measure_zones",
    "run",
    "standard_face_rank",
]

logger = logging.getLogger(__name__)

#: Maximum number of pairs in BlueValues and OtherBlues (Adobe Type 1 Font Format, 5.3 and 5.4).
MAX_BLUE_VALUES_PAIRS = 7
MAX_OTHER_BLUES_PAIRS = 5

#: Default BlueScale and BlueFuzz values, used when the Private dict has none.
DEFAULT_BLUE_SCALE = 0.039625
DEFAULT_BLUE_SHIFT = 7
DEFAULT_BLUE_FUZZ = 1

BASELINE = "baseline"


@dataclass(frozen=True)
class ZoneSpec:
    """
    The glyph samples used to measure a zone.

    :param name: The zone name.
    :param position: ``"top"`` for zones measured on the top of the glyphs (they go in
        BlueValues), ``"bottom"`` for zones measured on the bottom (the baseline zone goes in
        BlueValues, the others in OtherBlues).
    :param flat_chars: Characters with a flat edge at the zone.
    :param round_chars: Characters with a round edge (an overshoot) at the zone.
    """

    name: str
    position: Literal["top", "bottom"]
    flat_chars: str
    round_chars: str


#: The default zones. Each sample favors glyphs whose edge at the zone is the same in most designs.
DEFAULT_ZONE_SPECS: tuple[ZoneSpec, ...] = (
    ZoneSpec("descender", "bottom", flat_chars="pq", round_chars="gy"),
    ZoneSpec(BASELINE, "bottom", flat_chars="HILTEFxzkmn", round_chars="OCGQSoces"),
    ZoneSpec("x-height", "top", flat_chars="xzvwy", round_chars="oecs"),
    ZoneSpec("figures", "top", flat_chars="157", round_chars="023689"),
    ZoneSpec("cap-height", "top", flat_chars="HIEFTZ", round_chars="OCGQS"),
    ZoneSpec("ascender", "top", flat_chars="bdhkl", round_chars="f"),
)

ZONE_NAMES = tuple(spec.name for spec in DEFAULT_ZONE_SPECS)


@dataclass(frozen=True)
class Zone:
    """
    An alignment zone.

    :param name: The zone name.
    :param position: ``"top"`` or ``"bottom"``.
    :param flat: The flat edge of the zone.
    :param overshoot: The overshoot edge of the zone. It is usually above ``flat`` for top zones
        and below it for bottom zones, and equal to ``flat`` if no overshoot was found.
    """

    name: str
    position: Literal["top", "bottom"]
    flat: int
    overshoot: int

    @property
    def bounds(self) -> tuple[int, int]:
        """The bottom and the top of the zone."""
        return min(self.flat, self.overshoot), max(self.flat, self.overshoot)

    @property
    def height(self) -> int:
        """The height of the zone."""
        low, high = self.bounds
        return high - low


@dataclass(frozen=True)
class ZonesResult:
    """
    The result of :func:`run`.

    :param blue_values: The new BlueValues.
    :param other_blues: The new OtherBlues.
    :param zones: The recalculated zones, as measured (or as set by the caller).
    :param kept: The existing zones that were kept, as ``(low, high)`` pairs.
    :param fd_index: The index of the Private dict the values are meant for (always 0 for
        name-keyed fonts).
    :param blue_scale: The BlueScale to write, or ``None`` to keep the current one. It is set only
        when the Private dict has none, as in fonts converted from TrueType, and the default for the
        units per em of the font is not the Type 1 default.
    :param blue_shift: The BlueShift to write, or ``None`` to keep the current one. It is set only
        when the Private dict has none and the default for the units per em of the font is not the
        Type 1 default.
    """

    blue_values: list[int]
    other_blues: list[int]
    zones: list[Zone]
    kept: list[tuple[int, int]]
    fd_index: int
    blue_scale: float | None = None
    blue_shift: int | None = None


def get_default_blue_values(units_per_em: int) -> tuple[float, int]:
    """
    Returns BlueScale and BlueShift for a font that has none.

    The Type 1 defaults (0.039625 and 7) assume 1000 units per em. They are scaled to the units per
    em of the font, so that overshoot suppression stops at the same size and fonts with more units
    per em (such as 2048, common in fonts converted from TrueType) can have taller zones.

    :param units_per_em: The units per em of the font.
    :type units_per_em: int
    :return: BlueScale and BlueShift.
    :rtype: tuple[float, int]
    """
    blue_scale = round(DEFAULT_BLUE_SCALE * 1000 / units_per_em, 6)
    blue_shift = max(1, round(DEFAULT_BLUE_SHIFT * units_per_em / 1000))
    return blue_scale, blue_shift


def _is_set(private: Any, key: str) -> bool:
    """
    Whether a Private dict sets a key.

    fontTools returns the default value of a missing key, and stores it as an attribute once read:
    an attribute equal to the default is taken as missing.
    """
    if key in private.rawDict:
        return True
    value = vars(private).get(key)
    return value is not None and value != private.defaults.get(key)


def get_max_zone_height(blue_scale: float) -> int:
    """
    Returns the maximum zone height allowed by a BlueScale value.

    The product of BlueScale and the maximum zone height must be less than 1.

    :param blue_scale: The BlueScale value.
    :type blue_scale: float
    :return: The maximum zone height.
    :rtype: int
    """
    if blue_scale <= 0:
        raise ValueError(f"BlueScale must be greater than 0, got {blue_scale}")
    return math.ceil(1 / blue_scale) - 1


def _get_edges(font: Font, chars: str, position: Literal["top", "bottom"]) -> list[int]:
    """
    Returns the top or bottom edges of the glyphs of some characters.

    Characters that are not in the cmap and empty glyphs are ignored. Edges are rounded outwards
    (up for top edges, down for bottom edges), so that decimal coordinates do not exclude an
    overshoot from the zone.
    """
    cmap = font.ttfont.getBestCmap() or {}
    glyph_set = font.ttfont.getGlyphSet()
    edges = []
    for char in chars:
        glyph_name = cmap.get(ord(char))
        if glyph_name is None or glyph_name not in glyph_set:
            continue
        pen = BoundsPen(glyph_set)
        glyph_set[glyph_name].draw(pen)
        if pen.bounds is None:
            continue
        edge = pen.bounds[3] if position == "top" else pen.bounds[1]
        edges.append(math.ceil(edge) if position == "top" else math.floor(edge))
    return edges


def _get_flat_edge(edges: Sequence[int], position: Literal["top", "bottom"]) -> int:
    """
    Returns the most common edge. Ties go to the innermost edge (the lowest top edge or the highest
    bottom edge), which is more likely to be the flat one.
    """
    counter = Counter(edges)
    best = max(counter.values())
    candidates = [edge for edge, count in counter.items() if count == best]
    return min(candidates) if position == "top" else max(candidates)


def _measure_zone(font: Font, spec: ZoneSpec, max_height: int) -> Zone | None:
    flat_edges = _get_edges(font, spec.flat_chars, spec.position)
    round_edges = _get_edges(font, spec.round_chars, spec.position)
    if not flat_edges and not round_edges:
        logger.warning("Zone '%s': no sample glyph found in the font, skipping", spec.name)
        return None

    # The straight segments first: they leave out the overshoots of glyphs whose bounding box is
    # round (the ball terminals of an italic 'x', the arches of 'u').
    segment_flat = measure_flat_edge(font, spec.flat_chars, spec.position, tolerance=max_height)
    if segment_flat is not None:
        flat = segment_flat
    elif flat_edges:
        flat = _get_flat_edge(flat_edges, spec.position)
    else:
        # No flat glyphs: the round glyphs give both edges, flat = innermost common edge.
        flat = _get_flat_edge(round_edges, spec.position)
        logger.warning("Zone '%s': no flat sample glyph found, using the round ones", spec.name)

    overshoot = flat
    if round_edges:
        overshoot = round(statistics.median_low(sorted(round_edges)))
    # The overshoot is usually outside the flat edge. When it is inside (it happens in italics,
    # where most glyphs end at slightly different heights), the zone still covers both edges.
    overshoot = min(max(overshoot, flat - max_height), flat + max_height)

    if overshoot == flat:
        logger.info("Zone '%s': no overshoot found", spec.name)
    return Zone(spec.name, spec.position, flat, overshoot)


def measure_zones(
    font: Font,
    specs: Iterable[ZoneSpec] = DEFAULT_ZONE_SPECS,
    max_height: int | None = None,
) -> list[Zone]:
    """
    Measures the alignment zones of a font.

    :param font: The Font object.
    :type font: Font
    :param specs: The zones to measure. Defaults to ``DEFAULT_ZONE_SPECS``.
    :type specs: Iterable[ZoneSpec]
    :param max_height: The maximum zone height. Defaults to the one allowed by the BlueScale of
        the font (or by the default BlueScale for its units per em, if it has none).
    :type max_height: int | None
    :return: The measured zones. Zones whose samples have no glyphs in the font are left out.
    :rtype: list[Zone]
    """
    if max_height is None:
        private = font.t_cff_.private_dict
        if _is_set(private, "BlueScale"):
            blue_scale = private.BlueScale
        else:
            blue_scale, _ = get_default_blue_values(font.t_head.units_per_em)
        max_height = get_max_zone_height(blue_scale)
    zones = []
    for spec in specs:
        zone = _measure_zone(font, spec, max_height)
        if zone is not None:
            zones.append(zone)
    return zones


def _pairs(values: Sequence[float] | None) -> list[tuple[int, int]]:
    if not values:
        return []
    ints = [round(v) for v in values]
    return [
        (min(ints[i], ints[i + 1]), max(ints[i], ints[i + 1])) for i in range(0, len(ints) - 1, 2)
    ]


def _gap(a: tuple[int, int], b: tuple[int, int]) -> int:
    """The distance between two zones; negative if they overlap."""
    return max(a[0], b[0]) - min(a[1], b[1])


def _merge_close_zones(
    zones: list[tuple[int, int, bool]], min_separation: int, max_height: int
) -> list[tuple[int, int, bool]]:
    """
    Merges zones of the same kind (top or bottom) that overlap or are closer than
    ``min_separation``, if the merged zone is not taller than ``max_height``. Otherwise the zone
    that comes later in the list is dropped. Each zone is ``(low, high, is_top)``.
    """
    result: list[tuple[int, int, bool]] = []
    for low, high, is_top in zones:
        for i, (r_low, r_high, r_top) in enumerate(result):
            if _gap((low, high), (r_low, r_high)) >= min_separation:
                continue
            merged = (min(low, r_low), max(high, r_high))
            if r_top == is_top and merged[1] - merged[0] <= max_height:
                result[i] = (merged[0], merged[1], r_top)
                logger.info("Merged zones %s and %s", [r_low, r_high], [low, high])
            else:
                logger.warning(
                    "Zone %s is too close to zone %s and was dropped", [low, high], [r_low, r_high]
                )
            break
        else:
            result.append((low, high, is_top))
    return result


def _build_blues(
    zones: Sequence[Zone],
    existing_blue_values: Sequence[float] | None,
    existing_other_blues: Sequence[float] | None,
    min_separation: int,
    max_height: int,
    keep_existing: bool,
) -> tuple[list[int], list[int], list[tuple[int, int]]]:
    baseline = next((z for z in zones if z.name == BASELINE), None)
    if baseline is None:
        raise ValueError("The baseline zone could not be calculated: it is required")

    # Recalculated zones come first, so they win when two zones are too close.
    candidates: list[tuple[int, int, bool]] = [
        (*z.bounds, z.position == "top") for z in zones if z is not baseline
    ]
    baseline_bounds = baseline.bounds

    kept: list[tuple[int, int]] = []
    if keep_existing:
        existing = [(*p, True) for p in _pairs(existing_blue_values)[1:]]
        existing += [(*p, False) for p in _pairs(existing_other_blues)]
        recalculated = [baseline_bounds] + [(c[0], c[1]) for c in candidates]
        # An existing zone near a recalculated one is an old value of the same zone.
        proximity = max(min_separation, max_height // 2)
        for low, high, is_top in existing:
            if all(_gap((low, high), r) >= proximity for r in recalculated):
                candidates.append((low, high, is_top))
                kept.append((low, high))

    for c in candidates:
        if _gap((c[0], c[1]), baseline_bounds) < min_separation:
            logger.warning("Zone %s is too close to the baseline zone and was dropped", [*c[:2]])
    candidates = [c for c in candidates if _gap((c[0], c[1]), baseline_bounds) >= min_separation]
    candidates = _merge_close_zones(candidates, min_separation, max_height)

    top = sorted((low, high) for low, high, is_top in candidates if is_top)
    bottom = sorted((low, high) for low, high, is_top in candidates if not is_top)
    if len(top) > MAX_BLUE_VALUES_PAIRS - 1:
        logger.warning("Too many top zones: keeping %d", MAX_BLUE_VALUES_PAIRS - 1)
        top = _drop_kept_first(top, kept, MAX_BLUE_VALUES_PAIRS - 1)
    if len(bottom) > MAX_OTHER_BLUES_PAIRS:
        logger.warning("Too many bottom zones: keeping %d", MAX_OTHER_BLUES_PAIRS)
        bottom = _drop_kept_first(bottom, kept, MAX_OTHER_BLUES_PAIRS)

    blue_values = [v for pair in [baseline_bounds, *top] for v in pair]
    other_blues = [v for pair in bottom for v in pair]
    kept = [k for k in kept if k in top or k in bottom]
    return blue_values, other_blues, kept


def _drop_kept_first(
    pairs: list[tuple[int, int]], kept: list[tuple[int, int]], limit: int
) -> list[tuple[int, int]]:
    """Drops existing zones first, then the last zones, until there are at most ``limit``."""
    result = list(pairs)
    for pair in reversed(kept):
        if len(result) <= limit:
            break
        if pair in result:
            result.remove(pair)
    return sorted(result[:limit])


def run(
    font: Font,
    specs: Iterable[ZoneSpec] = DEFAULT_ZONE_SPECS,
    keep_existing: bool = True,
    overrides: Mapping[str, tuple[int, int]] | None = None,
) -> ZonesResult:
    """
    Recalculates the BlueValues and OtherBlues of an OpenType-PS font.

    The font is not modified: write the result with ``font.t_cff_.set_hinting_data``, passing
    ``fd_index`` for CID-keyed fonts.

    :param font: The Font object.
    :type font: Font
    :param specs: The zones to measure. Defaults to ``DEFAULT_ZONE_SPECS``.
    :type specs: Iterable[ZoneSpec]
    :param keep_existing: Keep the existing zones that are not near any recalculated zone.
    :type keep_existing: bool
    :param overrides: Zones set by the caller instead of measured, by name, as
        ``(flat, overshoot)``. A name that is not in ``specs`` adds a zone; its position is
        ``"bottom"`` if the overshoot is below the flat edge, ``"top"`` otherwise.
    :type overrides: Mapping[str, tuple[int, int]] | None
    :return: The new values and the details of the calculation.
    :rtype: ZonesResult
    :raises ValueError: If the baseline zone cannot be calculated.
    """
    specs = list(specs)
    overrides = dict(overrides or {})
    cff = font.t_cff_
    sample_chars = "".join(s.flat_chars + s.round_chars for s in specs)
    cmap = font.ttfont.getBestCmap() or {}
    fd_index = cff.get_fd_index(cmap[ord(c)] for c in sample_chars if ord(c) in cmap)
    # A value can be None after other operations restored the Private dict: treat it as missing.
    hinting_data = {k: v for k, v in cff.get_hinting_data(fd_index).items() if v is not None}
    private = cff.private_dicts[fd_index]

    new_blue_scale: float | None = None
    new_blue_shift: int | None = None
    default_scale, default_shift = get_default_blue_values(font.t_head.units_per_em)
    # A value equal to the Type 1 default (as at 1000 UPM) is not written: a missing key already
    # means the default, and fontTools does not save it, so writing it would change the font on
    # every run.
    if not _is_set(private, "BlueScale") and default_scale != DEFAULT_BLUE_SCALE:
        new_blue_scale = default_scale
        logger.debug("No BlueScale in the font: setting it to %s", new_blue_scale)
    if not _is_set(private, "BlueShift") and default_shift != DEFAULT_BLUE_SHIFT:
        new_blue_shift = default_shift
    blue_scale = new_blue_scale or hinting_data.get("BlueScale", DEFAULT_BLUE_SCALE)
    blue_fuzz = hinting_data.get("BlueFuzz", DEFAULT_BLUE_FUZZ)
    max_height = get_max_zone_height(blue_scale)
    min_separation = 2 * round(blue_fuzz) + 1

    zones = measure_zones(
        font, [s for s in specs if s.name not in overrides], max_height=max_height
    )
    positions = {s.name: s.position for s in specs}
    for name, (flat, overshoot) in overrides.items():
        position = positions.get(name, "bottom" if overshoot < flat else "top")
        zones.append(Zone(name, position, round(flat), round(overshoot)))
    zones.sort(key=lambda z: z.bounds)

    for zone in zones:
        if zone.height > max_height:
            logger.warning(
                "Zone '%s' is %d units tall: BlueScale %s allows at most %d",
                zone.name,
                zone.height,
                blue_scale,
                max_height,
            )

    blue_values, other_blues, kept = _build_blues(
        zones,
        hinting_data.get("BlueValues"),
        hinting_data.get("OtherBlues"),
        min_separation=min_separation,
        max_height=max_height,
        keep_existing=keep_existing,
    )
    return ZonesResult(
        blue_values, other_blues, zones, kept, fd_index, new_blue_scale, new_blue_shift
    )


@dataclass(frozen=True)
class FamilyZones:
    """
    The zones of the standard face of a family, used as FamilyBlues and FamilyOtherBlues by the
    other fonts of the family.

    :param blue_values: The BlueValues of the standard face.
    :param other_blues: The OtherBlues of the standard face.
    :param units_per_em: The units per em of the standard face.
    :param name: A name of the standard face, for messages (for example, its file name).
    """

    blue_values: list[int]
    other_blues: list[int]
    units_per_em: int
    name: str = ""


def standard_face_rank(font: Font) -> tuple[int, int, int]:
    """
    Returns a sort key that puts the standard face of a family first: an upright font, with the
    weight closest to 400, with the Regular bit set.

    The Type 1 specification describes FamilyBlues as the BlueValues of the standard face of the
    family, usually the Regular (Adobe Type 1 Font Format, 5.5).

    :param font: The Font object.
    :type font: Font
    :return: The sort key; lower is better.
    :rtype: tuple[int, int, int]
    """
    italic_angle = font.ttfont["post"].italicAngle if "post" in font.ttfont else 0
    os2 = font.ttfont.get("OS/2")
    weight = os2.usWeightClass if os2 is not None else 400
    italic_bit = bool(os2.fsSelection & (1 << 0)) if os2 is not None else False
    regular_bit = bool(os2.fsSelection & (1 << 6)) if os2 is not None else False
    is_italic = italic_bit or abs(italic_angle) >= 0.5  # noqa: PLR2004
    return int(is_italic), abs(weight - 400), int(not regular_bit)


def get_family_blues(
    family: FamilyZones, result: ZonesResult, units_per_em: int
) -> tuple[list[int] | None, list[int] | None]:
    """
    Returns the FamilyBlues and FamilyOtherBlues of a font from the zones of the standard face of
    its family.

    The values are scaled to the units per em of the font. An array equal to the BlueValues (or
    OtherBlues) of the font is not needed, and is returned as ``None``: the standard face itself
    gets no FamilyBlues.

    :param family: The zones of the standard face.
    :type family: FamilyZones
    :param result: The zones of the font.
    :type result: ZonesResult
    :param units_per_em: The units per em of the font.
    :type units_per_em: int
    :return: FamilyBlues and FamilyOtherBlues, or ``None`` for an array that is not needed.
    :rtype: tuple[list[int] | None, list[int] | None]
    """

    def scale(values: list[int]) -> list[int]:
        if units_per_em == family.units_per_em:
            return list(values)
        return [round(v * units_per_em / family.units_per_em) for v in values]

    family_blues = scale(family.blue_values)
    family_other_blues = scale(family.other_blues)
    return (
        family_blues if family_blues and family_blues != result.blue_values else None,
        family_other_blues
        if family_other_blues and family_other_blues != result.other_blues
        else None,
    )
