"""
What a specimen shows of a family or a font, read with fontTools: the names, the styles, the axes
and the named instances, the characters by Unicode block, the OpenType features with a sample, the
outlines with their points, components and anchors, and the languages the characters cover.

The data is plain JSON (dicts, lists, strings and numbers), so that any template can use it: the
web page of :mod:`foundrytools_cli.lib.specimen.web` embeds it as it is.
"""

from __future__ import annotations

import math
import os
import shutil
import tempfile
from collections import defaultdict
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from fontTools import unicodedata as ucd
from fontTools.pens.recordingPen import RecordingPointPen
from fontTools.ttLib import TTFont

from foundrytools_cli.lib.specimen.features import DEFAULT_ON, SAMPLES, feature_info

Json = dict[str, Any]

#: The sentence of the tester, the styles and the waterfall when none is given.
DEFAULT_SAMPLE_TEXT = "Sphinx of black quartz, judge my vow"

# Features that only make the text right (marks, composition, required forms): they have no sample.
_INTERNAL_FEATURES = {"aalt", "ccmp", "mark", "mkmk", "rvrn", "locl", "size", "abvm", "blwm"}
_MAX_SAMPLE_PARTS = 24


def best_name(font: TTFont, name_id: int) -> str | None:
    """The best record of a name ID (Windows English first), or ``None``."""
    if "name" not in font:
        return None
    name = font["name"].getDebugName(name_id)
    return str(name) if name else None


def unicode_cmap(font: TTFont) -> dict[int, str]:
    """The best Unicode cmap, or the merged subtables of a font that has no Unicode one (symbol)."""
    best = font.getBestCmap()
    if best:
        return dict(best)
    merged: dict[int, str] = {}
    for subtable in font["cmap"].tables if "cmap" in font else []:
        merged.update(subtable.cmap)
    return merged


def outline_format(font: TTFont) -> str:
    """``TrueType``, ``PostScript (CFF)`` or ``PostScript (CFF2)``, with ``, variable``."""
    if "CFF2" in font:
        kind = "PostScript (CFF2)"
    elif "CFF " in font:
        kind = "PostScript (CFF)"
    elif "glyf" in font:
        kind = "TrueType"
    else:
        kind = "Other"
    return kind + (", variable" if "fvar" in font else "")


def font_entry(font: TTFont, file_name: str) -> Json:
    """The style of a font: its name, weight, slope, axes and instances."""
    os2 = font.get("OS/2")
    style = best_name(font, 17) or best_name(font, 2) or "Regular"
    axes: list[Json] = []
    instances: list[Json] = []
    if "fvar" in font:
        fvar = font["fvar"]
        axes = [
            {
                "tag": a.axisTag,
                "name": best_name(font, a.axisNameID) or a.axisTag,
                "min": a.minValue,
                "def": a.defaultValue,
                "max": a.maxValue,
            }
            for a in fvar.axes
        ]
        instances = [
            {"name": best_name(font, i.subfamilyNameID) or "", "coords": dict(i.coordinates)}
            for i in fvar.instances
        ]
        style = "Variable" if style == "Regular" else f"{style} Variable"
    return {
        "file": file_name,
        "style": style,
        "weight": os2.usWeightClass if os2 else 400,
        "italic": bool(os2.fsSelection & 1) if os2 else False,
        "axes": axes,
        "instances": instances,
        "glyphs": font["maxp"].numGlyphs,
        "format": outline_format(font),
        "version": best_name(font, 5),
    }


def reference_index(fonts: Sequence[TTFont]) -> int:
    """
    The font whose characters, features and outlines a family specimen shows: the upright variable
    font, else the upright font whose weight is closest to 400, else the first.
    """

    def italic(font: TTFont) -> bool:
        return "OS/2" in font and bool(font["OS/2"].fsSelection & 1)

    def weight(font: TTFont) -> int:
        return int(font["OS/2"].usWeightClass) if "OS/2" in font else 400

    for i, font in enumerate(fonts):
        if "fvar" in font and not italic(font):
            return i
    uprights = [i for i, font in enumerate(fonts) if not italic(font)]
    if not uprights:
        return 0
    return min(uprights, key=lambda i: (abs(weight(fonts[i]) - 400), i))


# --------------------------------------------------------------------------- characters


def unicode_blocks(font: TTFont) -> list[Json]:
    """The characters of the cmap by Unicode block, as ``[code point, glyph name]`` pairs."""
    blocks: dict[str, list[list[Any]]] = {}
    for cp, glyph in sorted(unicode_cmap(font).items()):
        if cp <= 0x20 or ucd.category(chr(cp)) in ("Cc", "Zs", "Cf", "Zl", "Zp"):
            continue
        blocks.setdefault(ucd.block(cp), []).append([cp, glyph])
    return [{"name": name, "chars": chars} for name, chars in blocks.items()]


# --------------------------------------------------------------------------- features


def _lookup_records(obj: Any, seen: set[int] | None = None) -> list[int]:
    """The nested lookup indices of a contextual subtable, whatever its format."""
    seen = seen if seen is not None else set()
    if id(obj) in seen or obj is None or isinstance(obj, (str, int, float, bytes)):
        return []
    seen.add(id(obj))
    if hasattr(obj, "LookupListIndex") and hasattr(obj, "SequenceIndex"):
        return [obj.LookupListIndex]
    items = obj if isinstance(obj, (list, tuple)) else getattr(obj, "__dict__", {}).values()
    found: list[int] = []
    for value in items:
        found += _lookup_records(value, seen)
    return found


def gsub_pairs(  # noqa: C901
    gsub: Any, index: int, depth: int = 0
) -> list[tuple[tuple[str, ...], tuple[str, ...]]]:
    """The substitutions (input glyphs, output glyphs) of a GSUB lookup and of the ones it calls."""
    lookup = gsub.LookupList.Lookup[index]
    pairs: list[tuple[tuple[str, ...], tuple[str, ...]]] = []
    for subtable in lookup.SubTable:
        kind, st = lookup.LookupType, subtable
        if kind == 7:
            kind, st = st.ExtensionLookupType, st.ExtSubTable
        if kind == 1:
            pairs += [((a,), (b,)) for a, b in st.mapping.items()]
        elif kind == 2:
            pairs += [((a,), tuple(b)) for a, b in st.mapping.items()]
        elif kind == 3:
            pairs += [((a,), (b,)) for a, alts in st.alternates.items() for b in alts]
        elif kind == 4:
            for first, ligatures in st.ligatures.items():
                pairs += [((first, *lig.Component), (lig.LigGlyph,)) for lig in ligatures]
        elif kind in (5, 6) and depth < 3:
            for nested in dict.fromkeys(_lookup_records(st)):
                pairs += gsub_pairs(gsub, nested, depth + 1)
        elif kind == 8:
            pairs += [((a,), (b,)) for a, b in zip(st.Coverage.glyphs, st.Substitute, strict=False)]
    return pairs


def _feature_lookups(table: Any) -> dict[str, list[int]]:
    by_tag: dict[str, list[int]] = defaultdict(list)
    for record in table.FeatureList.FeatureRecord:
        for index in record.Feature.LookupListIndex:
            if index not in by_tag[record.FeatureTag]:
                by_tag[record.FeatureTag].append(index)
    return by_tag


def _ui_name(font: TTFont, table: Any, tag: str) -> str | None:
    """The name a font gives a stylistic set or a character variant (``FeatureParams``)."""
    for record in table.FeatureList.FeatureRecord:
        params = record.Feature.FeatureParams
        if record.FeatureTag != tag or not params:
            continue
        name_id = getattr(params, "UINameID", None) or getattr(params, "FeatUILabelNameID", None)
        if name_id:
            return best_name(font, name_id)
    return None


def _sample(
    tag: str, pairs: list[tuple[tuple[str, ...], tuple[str, ...]]], rev: dict[str, int]
) -> str | None:
    """A text that shows a feature: a written one, else the encoded inputs of its substitutions."""
    if tag in SAMPLES:
        return SAMPLES[tag]
    parts: list[str] = []
    for glyphs, _out in pairs:
        if all(g in rev for g in glyphs):
            text = "".join(chr(rev[g]) for g in glyphs)
            if text.strip() and text not in parts:
                parts.append(text)
        if len(parts) >= _MAX_SAMPLE_PARTS:
            break
    return " ".join(parts) if parts else None


def layout_features(font: TTFont) -> list[Json]:
    """
    The OpenType features a reader can turn on or off, GSUB first: tag, name (the font's own name of
    a stylistic set, when it has one), description, whether text engines apply it by default, and a
    sample (``None`` when no text shows it).
    """
    rev: dict[str, int] = {}
    for cp, glyph in sorted(unicode_cmap(font).items(), reverse=True):
        rev[glyph] = cp
    out: list[Json] = []
    seen: set[str] = set()
    for table_tag in ("GSUB", "GPOS"):
        if table_tag not in font or not font[table_tag].table.FeatureList:
            continue
        table = font[table_tag].table
        for tag, lookups in _feature_lookups(table).items():
            if tag in seen or tag in _INTERNAL_FEATURES:
                continue
            seen.add(tag)
            pairs: list[tuple[tuple[str, ...], tuple[str, ...]]] = []
            if table_tag == "GSUB":
                for index in lookups:
                    pairs += [p for p in gsub_pairs(table, index) if p not in pairs]
                sample = _sample(tag, pairs, rev)
            else:
                sample = SAMPLES.get(tag) if tag in ("kern", "cpsp", "dist") else None
            name, description = feature_info(tag)
            out.append(
                {
                    "tag": tag,
                    "name": name,
                    "label": _ui_name(font, table, tag),
                    "desc": description,
                    "default_on": tag in DEFAULT_ON,
                    "sample": sample,
                }
            )
    return out


# --------------------------------------------------------------------------- outlines


def _round(value: float) -> float:
    return int(value) if float(value).is_integer() else round(value, 1)


def _smooth(prev: list[Any], cur: list[Any], nxt: list[Any]) -> bool:
    ax, ay = cur[0] - prev[0], cur[1] - prev[1]
    bx, by = nxt[0] - cur[0], nxt[1] - cur[1]
    la, lb = math.hypot(ax, ay), math.hypot(bx, by)
    if not la or not lb:
        return False
    return abs(ax * by - ay * bx) / (la * lb) < 0.02 and ax * bx + ay * by > 0


def _points(glyph: Any) -> tuple[list[list[list[Any]]], list[list[Any]]]:
    """
    The contours of a glyph as ``[x, y, segment type, smooth]`` points (segment type ``None`` for an
    off-curve point, smooth 1 when the point lies on a straight tangent), and its components as
    ``[glyph name, transformation]``.
    """
    pen = RecordingPointPen()
    glyph.drawPoints(pen)
    contours: list[list[list[Any]]] = []
    components: list[list[Any]] = []
    current: list[list[Any]] = []
    for operator, args, kwargs in pen.value:
        if operator == "beginPath":
            current = []
        elif operator == "addPoint":
            (x, y) = args[0]
            segment = args[1] if len(args) > 1 else kwargs.get("segmentType")
            current.append([_round(x), _round(y), segment])
        elif operator == "endPath":
            contours.append(current)
        elif operator == "addComponent":
            components.append([args[0], [_round(v) for v in args[1]]])
    for contour in contours:
        count = len(contour)
        for i, point in enumerate(contour):
            on_curve = point[2] is not None
            smooth = (
                on_curve and count > 2 and _smooth(contour[i - 1], point, contour[(i + 1) % count])
            )
            point.append(1 if smooth else 0)
    return contours, components


def mark_anchors(font: TTFont) -> dict[str, list[list[Any]]]:  # noqa: C901
    """
    The anchors of the mark-to-base and mark-to-mark lookups of GPOS, by glyph: ``[label, x, y]``.
    A base anchor is labelled ``top`` or ``bottom`` after the marks that attach to it, with the
    first of them (``top · acutecomb``); the anchor of a mark starts with ``_``.
    """
    out: dict[str, list[list[Any]]] = {}
    if "GPOS" not in font or not font["GPOS"].table.LookupList:
        return out
    upm = font["head"].unitsPerEm

    def add(glyph: str, label: str, anchor: Any) -> None:
        if anchor is None:
            return
        item = [label, _round(anchor.XCoordinate), _round(anchor.YCoordinate)]
        if item not in out.setdefault(glyph, []):
            out[glyph].append(item)

    for lookup in font["GPOS"].table.LookupList.Lookup:
        for subtable in lookup.SubTable:
            kind, st = lookup.LookupType, subtable
            if kind == 9:
                kind, st = st.ExtensionLookupType, st.ExtSubTable
            if kind not in (4, 6):
                continue
            marks = (st.Mark1Coverage if kind == 6 else st.MarkCoverage).glyphs
            records = (st.Mark1Array if kind == 6 else st.MarkArray).MarkRecord
            labels: dict[int, str] = {}
            for glyph, record in zip(marks, records, strict=False):
                if record.Class not in labels:
                    side = "top" if record.MarkAnchor.YCoordinate > upm * 0.2 else "bottom"
                    labels[record.Class] = f"{side} · {glyph}"
            for glyph, record in zip(marks, records, strict=False):
                add(glyph, "_" + labels[record.Class].split(" · ")[0], record.MarkAnchor)
            if kind == 4:
                bases = zip(st.BaseCoverage.glyphs, st.BaseArray.BaseRecord, strict=False)
                for glyph, record in bases:
                    for k, anchor in enumerate(record.BaseAnchor):
                        add(glyph, labels.get(k, str(k)), anchor)
            else:
                bases = zip(st.Mark2Coverage.glyphs, st.Mark2Array.Mark2Record, strict=False)
                for glyph, record in bases:
                    for k, anchor in enumerate(record.Mark2Anchor):
                        add(glyph, labels.get(k, str(k)), anchor)
    return out


def outlines(font: TTFont) -> Json:
    """
    Every glyph in glyph order with its points, components and anchors, and the vertical metrics
    to draw them against. In a variable font with one axis the points are also given at each
    named instance (``v``: ``[advance, x0, y0, x1, y1...]`` per entry of ``samples``), so that a
    page can draw any position of the axis by interpolating between the two nearest.
    """
    order = font.getGlyphOrder()
    rev: dict[str, list[int]] = {}
    for cp, glyph in sorted(unicode_cmap(font).items()):
        rev.setdefault(glyph, []).append(cp)
    anchors = mark_anchors(font)
    axis = None
    samples: list[float] = []
    if "fvar" in font and len(font["fvar"].axes) == 1:
        a = font["fvar"].axes[0]
        axis = a.axisTag
        values = {a.minValue, a.defaultValue, a.maxValue}
        values |= {i.coordinates[axis] for i in font["fvar"].instances}
        samples = sorted(values)
    glyph_sets = [font.getGlyphSet(location={axis: v}) for v in samples] if axis else []
    default_set = font.getGlyphSet()
    glyphs: list[Json] = []
    for name in order:
        contours, components = _points(default_set[name])
        entry: Json = {
            "n": name,
            "u": rev.get(name, []),
            "w": _round(default_set[name].width),
            "c": contours,
            "k": components,
            "a": anchors.get(name, []),
        }
        if glyph_sets:
            entry["v"] = []
            for glyph_set in glyph_sets:
                at, _ = _points(glyph_set[name])
                flat = [v for contour in at for point in contour for v in point[:2]]
                entry["v"].append([_round(glyph_set[name].width), flat])
        glyphs.append(entry)
    os2 = font.get("OS/2")
    return {
        "upm": font["head"].unitsPerEm,
        "asc": os2.sTypoAscender if os2 else font["hhea"].ascent,
        "desc": os2.sTypoDescender if os2 else font["hhea"].descent,
        "xh": getattr(os2, "sxHeight", 0) or 0,
        "cap": getattr(os2, "sCapHeight", 0) or 0,
        "flavor": "cff" if "CFF " in font or "CFF2" in font else "ttf",
        "axis": axis,
        "samples": samples,
        "glyphs": glyphs,
    }


# --------------------------------------------------------------------------- languages


def hyperglot_available() -> bool:
    """Whether Hyperglot (the ``specimen`` extra) is installed, which finds the languages."""
    try:
        import hyperglot  # noqa: F401  # pylint: disable=import-outside-toplevel,unused-import
    except ImportError:
        return False
    return True


def _cache_file() -> Path:
    base = os.environ.get("XDG_CACHE_HOME") or os.environ.get("LOCALAPPDATA")
    folder = Path(base) if base else Path.home() / ".cache"
    return folder / "foundrytools-cli" / "hyperglot-cache"


def languages(path: Path) -> dict[str, list[str]]:
    """
    The living languages whose base characters the font has, by script (Hyperglot, with shaping),
    or an empty dict when Hyperglot is not installed or cannot read the font.
    """
    try:
        # pylint: disable=import-outside-toplevel
        import hyperglot.language
        from hyperglot.checker import FontChecker
    except ImportError:
        return {}
    # Hyperglot keeps a cache of its data in the working folder: keep it in the user's cache.
    cache = _cache_file()
    try:
        cache.parent.mkdir(parents=True, exist_ok=True)
        hyperglot.language.LANGUAGE_CACHE_FILE = str(cache)  # type: ignore[attr-defined]
    except OSError:
        pass
    # Hyperglot keeps the file open, and HarfBuzz maps it in memory without letting it go: on
    # Windows the font could no longer be saved while the process lives. It reads a copy.
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        copy = Path(tmp) / f"font{path.suffix}"
        try:
            shutil.copyfile(path, copy)
            checker = FontChecker(str(copy))
            try:
                result = checker.get_supported_languages()
            finally:
                checker.font.close()
        except Exception:  # noqa: BLE001  # pylint: disable=broad-exception-caught
            return {}
    out: dict[str, list[str]] = {}
    for script, langs in sorted(result.items()):
        names = sorted({lang.name for lang in langs.values() if not lang.is_historical})
        if names:
            out[script] = names
    return out


# --------------------------------------------------------------------------- the whole specimen


def specimen_data(
    fonts: Sequence[tuple[TTFont, Path]],
    sample_text: str = DEFAULT_SAMPLE_TEXT,
    glyph_view: bool = True,
    with_languages: bool = True,
) -> Json:
    """
    The data of a specimen of the given fonts (one font, or the fonts of a family): the styles of
    all of them, and the characters, features, outlines and languages of the reference font
    (:func:`reference_index`).

    :param fonts: The fonts and their files.
    :param sample_text: The sentence of the tester, the styles and the waterfall.
    :param glyph_view: Add the outlines, for the glyph view and the glyphs without Unicode.
    :param with_languages: Find the languages (needs Hyperglot; skipped when it is missing).
    :return: The data, as plain JSON.
    """
    if not fonts:
        raise ValueError("A specimen needs at least one font")
    ref_index = reference_index([font for font, _ in fonts])
    ref, ref_path = fonts[ref_index]
    entries = [font_entry(font, path.name) for font, path in fonts]
    data: Json = {
        "family": best_name(ref, 16) or best_name(ref, 1) or ref_path.stem,
        "designer": best_name(ref, 9),
        "manufacturer": best_name(ref, 8),
        "vendor_url": best_name(ref, 11),
        "copyright": best_name(ref, 0),
        "license": best_name(ref, 13),
        "license_url": best_name(ref, 14),
        "upm": ref["head"].unitsPerEm,
        "reference": ref_index,
        "fonts": entries,
        "features": layout_features(ref),
        "blocks": unicode_blocks(ref),
        "languages": languages(ref_path) if with_languages else {},
        "settings": {"sample": sample_text or DEFAULT_SAMPLE_TEXT},
    }
    if glyph_view:
        data["outlines"] = outlines(ref)
    return data
