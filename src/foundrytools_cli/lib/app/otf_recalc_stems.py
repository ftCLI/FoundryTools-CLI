"""
This module provides functionality to recalculate the standard horizontal and vertical stem widths
(**StdHW** and **StdVW**) and the horizontal and vertical stem snap arrays (**StemSnapH** and
**StemSnapV**) for OpenType font files.

By default, each value is calculated from a sample of glyphs with clean, mostly straight stems,
resolved through the font's cmap. Horizontal and vertical stems, and Std and StemSnap values, have
separate samples (``STD_H_CHARS``, ``STD_V_CHARS``, ``SNAP_H_CHARS`` and ``SNAP_V_CHARS``). A
sample that resolves to fewer than ``MIN_SAMPLE_GLYPHS`` glyphs, or that contains no stems, falls
back to the whole font. Samples can be disabled or replaced through the parameters of **run**.

The stems are measured with the stem report of ``afdko.otfautohint`` (the ``stemhist`` part):

1. Italic fonts are deslanted by their italic angle first, so that their slanted stems are found and
   measured horizontally.
2. Each width of the report is grouped with its neighbors (``max_distance``); the group width is
   the mean of its widths, weighted by their count.
3. StdHW and StdVW are the widths of the most frequent groups.
4. StemSnapH and StemSnapV contain StdHW and StdVW and the next most frequent groups, at least five
   units apart (Adobe Technical Note 5049). Outliers are discarded: groups found in fewer than
   ``MIN_SNAP_GLYPHS`` glyphs, less frequent than ``MIN_SNAP_COUNT_RATIO`` times the most frequent
   one, or wider than ``MAX_SNAP_WIDTH_RATIO`` times StdHW or StdVW. When more values than
   ``DEFAULT_MAX_STEMS`` are requested and not found, widths found in a single glyph fill the
   remaining slots. StemSnapV of italic fonts contains only StdVW.

The module relies on the `afdko.otfautohint` library for font parsing and stem extraction.
"""

from __future__ import annotations

import logging
import math
from collections.abc import Collection, Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any

from fontTools.pens.t2CharStringPen import T2CharStringPen
from fontTools.pens.transformPen import TransformPen
from fontTools.ttLib import TTFont

from foundrytools_cli.lib.constants import T_CFF
from foundrytools_cli.lib.utils.path_tools import get_temp_file_path

if TYPE_CHECKING:
    # afdko is imported in the functions that use it: it is needed only when measuring stems.
    from afdko.otfautohint.__main__ import ReportOptions
    from afdko.otfautohint.report import Report

__all__ = ["StemGroup", "StemsResult", "run"]

logger = logging.getLogger(__name__)

# Minimum number of glyphs a sample must resolve to in the font. Smaller samples fall back to
# the whole font.
MIN_SAMPLE_GLYPHS = 4

# Stem snap values whose group count is below this fraction of the most frequent group are
# discarded as outliers.
MIN_SNAP_COUNT_RATIO = 0.05

# Stem snap values found in fewer glyphs than this are discarded as outliers: a single glyph with an
# unusual stem must not set a value for the whole font.
MIN_SNAP_GLYPHS = 2

# Stem snap values wider than this multiple of the StdHW/StdVW of the same direction are
# discarded: they come from pairings of distant edges, not from real stems.
MAX_SNAP_WIDTH_RATIO: float | None = 2.0

# Default maximum number of values in StemSnapH and StemSnapV. When a larger maximum is requested
# and the values found in at least ``MIN_SNAP_GLYPHS`` glyphs do not reach it, the remaining slots
# are filled with widths found in a single glyph.
DEFAULT_MAX_STEMS = 2

# Maximum number of values in StemSnapH and StemSnapV (Adobe Type 1 Font Format, 5.9).
MAX_STEM_SNAP_VALUES = 12

# Fonts whose italic angle is at least this (in degrees, absolute value) are deslanted before
# measuring.
MIN_ITALIC_ANGLE = 0.5

# Default glyph samples, as characters resolved through the cmap. They favor glyphs with clean,
# mostly straight stems: curved segments are ignored by default, so round shapes such as o, c, s
# and g add little to the report. Horizontal and vertical stems come from different shapes, so
# each direction has its own samples. Lowercase letters alone have too few horizontal stems, so
# the horizontal samples include uppercase letters.
STD_H_CHARS = "eftzEFHLTZ"
STD_V_CHARS = "bdhiklmnpqru"
SNAP_H_CHARS = STD_H_CHARS + "BDPR"
SNAP_V_CHARS = STD_V_CHARS + "EFHILT"

# Samples used for StdHW, StdVW, StemSnapH and StemSnapV.
STD_H_CODEPOINTS = frozenset(map(ord, STD_H_CHARS))
STD_V_CODEPOINTS = frozenset(map(ord, STD_V_CHARS))
SNAP_H_CODEPOINTS = frozenset(map(ord, SNAP_H_CHARS))
SNAP_V_CODEPOINTS = frozenset(map(ord, SNAP_V_CHARS))


def _get_report(
    file_path: Path, glyph_list: list[str] | None, report_all_stems: bool = False
) -> tuple[Report, ReportOptions]:
    from afdko.otfautohint.__main__ import (
        ReportOptions,
        _validate_path,
        get_stemhist_options,
    )
    from afdko.otfautohint.autohint import FontInstance, fontWrapper, openFont
    from afdko.otfautohint.hinter import glyphHinter
    from afdko.otfautohint.report import Report

    file_path = _validate_path(file_path)
    _, parsed_args = get_stemhist_options(args=[file_path])
    options = ReportOptions(parsed_args)
    options.report_all_stems = report_all_stems
    options.report_zones = False
    options.glyphList = glyph_list

    font = openFont(file_path, options=options)
    font_instance = FontInstance(font=font, inpath=file_path, outpath=file_path)

    fw = fontWrapper(options=options, fil=[font_instance])
    dict_record = fw.dictManager.getDictRecord()

    hinter = glyphHinter(options=options, dictRecord=dict_record)
    hinter.initialize(options=options, dictRecord=dict_record)
    gmap = map(hinter.hint, fw)

    report = Report()
    for name, r in gmap:
        report.glyphs[name] = r

    return report, options


def _get_stem_lists(
    report: Report, options: ReportOptions, glyph_names: Collection[str] | None = None
) -> tuple[list[tuple[int, int, list[str]]], list[tuple[int, int, list[str]]]]:
    """
    Builds the horizontal and vertical stem lists, optionally restricted to some glyphs.

    The counts of a report are aggregated across glyphs, so they must be rebuilt from the
    per-glyph data to restrict them to a sample.
    """
    from afdko.otfautohint.report import Report

    sub_report = Report()
    sub_report.glyphs = {
        name: glyph
        for name, glyph in report.glyphs.items()
        if glyph_names is None or name in glyph_names
    }
    h_stems, v_stems, _, _ = sub_report._get_lists(options)
    h_stems.sort(key=sub_report._sort_count)
    v_stems.sort(key=sub_report._sort_count)
    return h_stems, v_stems


def _resolve_glyph_names(file_path: Path, codepoints: Collection[int]) -> set[str]:
    with TTFont(file_path, lazy=True) as ttfont:
        cmap = ttfont.getBestCmap() or {}
    return {cmap[cp] for cp in codepoints if cp in cmap}


@dataclass(frozen=True)
class StemGroup:
    """
    A group of stems of similar width.

    :param width: The mean width of the stems of the group, weighted by their count.
    :param count: The number of stems of the group.
    :param glyphs: The glyphs that contain the stems of the group.
    """

    width: int
    count: int
    glyphs: frozenset[str]


@dataclass(frozen=True)
class StemsResult:
    """
    The result of :func:`run`.

    :param std_hw: The new StdHW.
    :param std_vw: The new StdVW.
    :param stem_snap_h: The new StemSnapH. It always contains ``std_hw``.
    :param stem_snap_v: The new StemSnapV. It always contains ``std_vw``.
    :param h_groups: The horizontal stem groups StemSnapH was chosen from, most frequent first.
    :param v_groups: The vertical stem groups StemSnapV was chosen from, most frequent first.
    :param italic_angle: The italic angle the glyphs were deslanted by before measuring.
    """

    std_hw: int
    std_vw: int
    stem_snap_h: list[int]
    stem_snap_v: list[int]
    h_groups: list[StemGroup]
    v_groups: list[StemGroup]
    italic_angle: float

    def __iter__(self) -> Iterator[Any]:
        """Unpacks as ``std_hw, std_vw, stem_snap_h, stem_snap_v``."""
        return iter((self.std_hw, self.std_vw, self.stem_snap_h, self.stem_snap_v))


def _group_widths_with_neighbors(
    stems: list[tuple[int, int, list[str]]], max_distance: int = 1
) -> list[StemGroup]:
    """
    Groups each stem width with its neighbors.

    For each width of the report, the group contains the widths in the range
    ``[width - max_distance, width + max_distance]``. Its width is the mean of those widths,
    weighted by their count, so that a group is not represented by a width that is frequent only
    by chance. Groups overlap: the selection keeps values at least five units apart.

    :param stems: The report entries, as ``(count, width, glyph names)``.
    :param max_distance: The maximum distance between widths of the same group.
    :return: The groups, at most one for each mean width, sorted by count (descending) and width.
    """
    by_width: dict[int, tuple[int, list[str]]] = {}
    for count, width, glyphs in stems:
        old_count, old_glyphs = by_width.get(width, (0, []))
        by_width[width] = (old_count + count, old_glyphs + list(glyphs))

    groups: dict[int, StemGroup] = {}
    for width in by_width:
        members = [
            (w, *by_width[w])
            for w in range(width - max_distance, width + max_distance + 1)
            if w in by_width
        ]
        count = sum(m[1] for m in members)
        mean = sum(m[0] * m[1] for m in members) / count
        group_glyphs = frozenset(g for m in members for g in m[2])
        group = StemGroup(round(mean), count, group_glyphs)
        # Neighboring groups can have the same mean width: keep the most frequent one.
        other = groups.get(group.width)
        if other is None or (group.count, len(group.glyphs)) > (other.count, len(other.glyphs)):
            groups[group.width] = group
    return sorted(groups.values(), key=lambda g: (-g.count, g.width, sorted(g.glyphs)))


def _get_first_n_stems(
    groups: list[StemGroup],
    number_of_stems: int,
    min_count_ratio: float = 0.0,
    max_width: float | None = None,
    min_glyphs: int = 1,
    include: int | Collection[int] | None = None,
) -> list[int]:
    """
    Extracts up to ``number_of_stems`` representative stem widths, at least five units apart.

    From: https://adobe-type-tools.github.io/font-tech-notes/pdfs/5049.StemSnap.pdf

    "It is important that only the mean value of groups of stems be entered in the array. Entering
    values that are too close together, such as [ 121, 122, ... 172, 174...] might produce
    undesirable results. Hence, it is recommended that values be a minimum of five units apart."

    :param groups: The stem groups, as returned by ``_group_widths_with_neighbors``.
    :param number_of_stems: The maximum number of widths to extract.
    :param min_count_ratio: Groups whose count is below this fraction of the highest one are
        ignored.
    :param max_width: Groups wider than this are ignored.
    :param min_glyphs: Groups found in fewer glyphs than this are ignored.
    :param include: Widths that must be in the result (StdHW or StdVW, which the Type 1
        specification requires in StemSnapH and StemSnapV, or values already chosen). Widths less
        than five units from them are left out.
    :return: The widths, sorted in increasing order.
    """
    groups = sorted(groups, key=lambda g: (-g.count, g.width, sorted(g.glyphs)))
    if include is None:
        chosen: list[int] = []
    elif isinstance(include, int):
        chosen = [include]
    else:
        chosen = list(include)
    if not groups:
        return chosen
    min_count = groups[0].count * min_count_ratio
    for group in groups:
        if len(chosen) >= number_of_stems:
            break
        if group.count < min_count:
            break
        if max_width is not None and group.width > max_width:
            continue
        if len(group.glyphs) < min_glyphs:
            continue
        if any(abs(group.width - used) < 5 for used in chosen):
            continue
        chosen.append(group.width)
    return sorted(chosen[:number_of_stems])


def _get_stem_snap(groups: list[StemGroup], number: int, std: int, name: str) -> list[int]:
    """
    Chooses up to ``number`` StemSnap values, ``std`` included, discarding the outliers.

    When ``number`` is larger than ``DEFAULT_MAX_STEMS`` and the values found in at least
    ``MIN_SNAP_GLYPHS`` glyphs do not reach it, widths found in a single glyph fill the remaining
    slots.
    """
    max_width = None if MAX_SNAP_WIDTH_RATIO is None else std * MAX_SNAP_WIDTH_RATIO
    chosen = _get_first_n_stems(
        groups,
        number,
        min_count_ratio=MIN_SNAP_COUNT_RATIO,
        max_width=max_width,
        min_glyphs=MIN_SNAP_GLYPHS,
        include=std,
    )
    if len(chosen) < number and number > DEFAULT_MAX_STEMS:
        # A larger maximum was requested: fill it with widths found in a single glyph.
        chosen = _get_first_n_stems(
            groups,
            number,
            min_count_ratio=MIN_SNAP_COUNT_RATIO,
            max_width=max_width,
            include=chosen,
        )
        if len(chosen) < number:
            logger.info(
                "%s: %d of %d values found; measure more glyphs for more values",
                name,
                len(chosen),
                number,
            )
    return chosen


def _deslant(file_path: Path, italic_angle: float) -> Path:
    """
    Saves a copy of a font with its glyphs deslanted by the italic angle, and returns its path.

    A shear that keeps the y coordinates also keeps horizontal distances, so the vertical stems of
    the deslanted glyphs have the same horizontal width as the slanted ones. Hints are dropped.
    """
    ttfont = TTFont(file_path)
    glyph_set = ttfont.getGlyphSet()
    charstrings = ttfont[T_CFF].cff.topDictIndex[0].CharStrings
    skew = math.tan(math.radians(italic_angle))
    for glyph_name in ttfont.getGlyphOrder():
        charstring = charstrings[glyph_name]
        glyph = glyph_set[glyph_name]
        private = charstring.private
        width = (
            None if glyph.width == private.defaultWidthX else glyph.width - private.nominalWidthX
        )
        pen = T2CharStringPen(width=width, glyphSet=glyph_set)
        glyph.draw(TransformPen(pen, (1, 0, skew, 1, 0, 0)))
        new_charstring = pen.getCharString(private=private)
        charstrings[glyph_name].program = new_charstring.program
        charstrings[glyph_name].bytecode = None
    temp_file = get_temp_file_path()
    ttfont.save(temp_file)
    ttfont.close()
    return temp_file


def _get_italic_angle(file_path: Path) -> float:
    with TTFont(file_path, lazy=True) as ttfont:
        return float(ttfont["post"].italicAngle) if "post" in ttfont else 0.0


def run(  # noqa: C901, PLR0912, PLR0915
    file_path: Path,
    report_all_stems: bool = False,
    max_distance: int = 1,
    max_h_stems: int = DEFAULT_MAX_STEMS,
    max_v_stems: int = DEFAULT_MAX_STEMS,
    use_samples: bool = True,
    std_h_codepoints: Collection[int] | None = None,
    std_v_codepoints: Collection[int] | None = None,
    snap_h_codepoints: Collection[int] | None = None,
    snap_v_codepoints: Collection[int] | None = None,
    italic_angle: float | None = None,
) -> StemsResult:
    """
    Recalculates the StdHW, StdVW, StemSnapH, and StemSnapV values for a font file.

    By default, each value is calculated from a sample of glyphs with clean stems. A sample that
    resolves to fewer than ``MIN_SAMPLE_GLYPHS`` glyphs, or that contains no stems, falls back to
    the whole font. To use a single sample, pass the same codepoints for the Std and Snap values.

    Italic fonts are deslanted by their italic angle before measuring, so that their slanted stems
    are found and measured horizontally. StemSnapV of italic fonts contains only StdVW.

    StemSnapH and StemSnapV always contain StdHW and StdVW. Their other values must be found in at
    least ``MIN_SNAP_GLYPHS`` glyphs, be at least ``MIN_SNAP_COUNT_RATIO`` times as frequent as
    the most frequent width and at most ``MAX_SNAP_WIDTH_RATIO`` times StdHW or StdVW. When
    ``max_h_stems`` or ``max_v_stems`` is larger than ``DEFAULT_MAX_STEMS`` and those values do
    not reach it, widths found in a single glyph fill the remaining slots.

    The result unpacks as ``std_hw, std_vw, stem_snap_h, stem_snap_v``.

    :param file_path: The path to the font file.
    :type file_path: Path
    :param report_all_stems: Include stems formed by curved line segments; by default, includes only
        stems formed by straight line segments.
    :type report_all_stems: bool
    :param max_distance: The maximum distance between widths to consider as part of the same group.
    :type max_distance: int
    :param max_h_stems: The maximum number of StemSnapH values (1 to 12).
    :type max_h_stems: int
    :param max_v_stems: The maximum number of StemSnapV values (1 to 12).
    :type max_v_stems: int
    :param use_samples: If False, all values are calculated from the whole font.
    :type use_samples: bool
    :param std_h_codepoints: Codepoints of the glyphs used for StdHW. Defaults to
        ``STD_H_CODEPOINTS``.
    :type std_h_codepoints: Collection[int] | None
    :param std_v_codepoints: Codepoints of the glyphs used for StdVW. Defaults to
        ``STD_V_CODEPOINTS``.
    :type std_v_codepoints: Collection[int] | None
    :param snap_h_codepoints: Codepoints of the glyphs used for StemSnapH. Defaults to
        ``SNAP_H_CODEPOINTS``.
    :type snap_h_codepoints: Collection[int] | None
    :param snap_v_codepoints: Codepoints of the glyphs used for StemSnapV. Defaults to
        ``SNAP_V_CODEPOINTS``.
    :type snap_v_codepoints: Collection[int] | None
    :param italic_angle: The italic angle used to deslant the glyphs. Defaults to the
        ``post.italicAngle`` of the font; 0 disables deslanting.
    :type italic_angle: float | None
    :return: The new values and the stem groups they were chosen from.
    :rtype: StemsResult
    :raises ValueError: If a parameter is out of range, or if no stems are found in one of the
        two directions.
    """
    if max_distance < 0:
        raise ValueError(f"max_distance must be >= 0, got {max_distance}")
    if not 1 <= max_h_stems <= MAX_STEM_SNAP_VALUES:
        raise ValueError(f"max_h_stems must be between 1 and 12, got {max_h_stems}")
    if not 1 <= max_v_stems <= MAX_STEM_SNAP_VALUES:
        raise ValueError(f"max_v_stems must be between 1 and 12, got {max_v_stems}")

    if italic_angle is None:
        italic_angle = _get_italic_angle(file_path)
    is_italic = abs(italic_angle) >= MIN_ITALIC_ANGLE

    samples: dict[str, set[str] | None] = {
        "std_h": None,
        "std_v": None,
        "snap_h": None,
        "snap_v": None,
    }
    if use_samples:
        codepoints = {
            "std_h": STD_H_CODEPOINTS if std_h_codepoints is None else std_h_codepoints,
            "std_v": STD_V_CODEPOINTS if std_v_codepoints is None else std_v_codepoints,
            "snap_h": SNAP_H_CODEPOINTS if snap_h_codepoints is None else snap_h_codepoints,
            "snap_v": SNAP_V_CODEPOINTS if snap_v_codepoints is None else snap_v_codepoints,
        }
        for key, cps in codepoints.items():
            names = _resolve_glyph_names(file_path, cps)
            if len(names) < MIN_SAMPLE_GLYPHS:
                logger.warning(
                    "Sample '%s' resolves to %d glyphs (minimum %d): using the whole font",
                    key,
                    len(names),
                    MIN_SAMPLE_GLYPHS,
                )
                continue
            samples[key] = names

    deslanted: Path | None = None
    if is_italic:
        logger.info("Deslanting the glyphs by %s degrees", italic_angle)
        deslanted = _deslant(file_path, italic_angle)
    report_path = deslanted or file_path

    try:
        # Hinting only the glyphs that are needed; a sample without stems triggers a full report.
        names_to_hint = (
            None if None in samples.values() else set().union(*samples.values())  # type: ignore[arg-type]
        )
        report, options = _get_report(
            report_path, sorted(names_to_hint) if names_to_hint else None, report_all_stems
        )
        full_report = report if names_to_hint is None else None

        def get_stems(key: str, direction: int) -> list[tuple[int, int, list[str]]]:
            nonlocal full_report
            names = samples[key]
            stems = _get_stem_lists(report, options, names)[direction]
            if stems:
                return stems
            if names is not None:
                logger.warning("Sample '%s' contains no stems: using the whole font", key)
                if full_report is None:
                    full_report, _ = _get_report(report_path, None, report_all_stems)
                stems = _get_stem_lists(full_report, options)[direction]
            if not stems:
                direction_name = "horizontal" if direction == 0 else "vertical"
                raise ValueError(f"No {direction_name} stems found in font: {file_path}")
            return stems

        def get_groups(key: str, direction: int) -> list[StemGroup]:
            return _group_widths_with_neighbors(get_stems(key, direction), max_distance)

        std_h_w = _get_first_n_stems(get_groups("std_h", 0), 1)[0]
        std_v_w = _get_first_n_stems(get_groups("std_v", 1), 1)[0]
        h_groups = get_groups("snap_h", 0)
        v_groups = get_groups("snap_v", 1)
    finally:
        if deslanted is not None:
            deslanted.unlink(missing_ok=True)

    stem_snap_h = _get_stem_snap(h_groups, max_h_stems, std_h_w, "StemSnapH")
    stem_snap_v = (
        [std_v_w] if is_italic else _get_stem_snap(v_groups, max_v_stems, std_v_w, "StemSnapV")
    )

    return StemsResult(
        std_hw=std_h_w,
        std_vw=std_v_w,
        stem_snap_h=stem_snap_h,
        stem_snap_v=stem_snap_v,
        h_groups=h_groups,
        v_groups=v_groups,
        italic_angle=italic_angle if is_italic else 0.0,
    )
