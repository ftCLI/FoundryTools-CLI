"""
The PDF specimen: a technical document of a family, or of a font, typeset with Typst (the
``specimen`` extra).

Sections: a cover, the styles (each set in its own font), the glyph map (every glyph, in the order
of the font), the characters by Unicode block, the OpenType features (samples with the feature off
and on, and what each substitution replaces), the languages, the character sets, the technical data
of the tables and a drawing of the vertical metrics. A family specimen shows the glyphs, features,
languages and tables of its reference font (:func:`.data.reference_index`) and the main values of
every style.

The labels are set in Mona Sans (SIL Open Font License), which ships with the package, the numbers
and the tags in DejaVu Sans Mono, which ships with Typst. The fonts of the specimen are given to
Typst as copies with plain names (``FTSpec ...``), so that two fonts with the same name cannot be
mixed up, and a copy with every glyph on a code point of its own draws the glyphs without Unicode.
"""

from __future__ import annotations

import bisect
import datetime as dt
import hashlib
import json
import os
import shutil
import tempfile
from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass
from importlib import resources
from pathlib import Path
from typing import Any

from fontTools import unicodedata as ucd
from fontTools.misc.timeTools import timestampToString
from fontTools.pens.boundsPen import BoundsPen
from fontTools.ttLib import TTFont, newTable
from fontTools.ttLib.tables._c_m_a_p import CmapSubtable

from foundrytools_cli import __version__
from foundrytools_cli.lib.specimen.data import (
    DEFAULT_SAMPLE_TEXT,
    Json,
    best_name,
    gsub_pairs,
    hyperglot_available,
    languages,
    outline_format,
    reference_index,
    unicode_cmap,
)
from foundrytools_cli.lib.specimen.features import DEFAULT_ON, LANGSYS_NAMES, SAMPLES, feature_info
from foundrytools_cli.lib.specimen.web import LogCallback, _log

_PUA_START = 0xF0000  # Supplementary Private Use Area-A, then -B
_GLYPHS_FAMILY = "FTSpec Glyphs"
_STYLE_FAMILY = "FTSpec S{}"
_MAX_PAIRS = 160
_LAYOUT_TABLES = ("GSUB", "GPOS", "GDEF", "BASE", "JSTF", "MATH", "kern", "morx", "mort", "kerx")
_GPOS_KINDS = {
    1: "single",
    2: "pair",
    3: "cursive",
    4: "mark-to-base",
    5: "mark-to-ligature",
    6: "mark-to-mark",
    7: "contextual",
    8: "chained contextual",
}


@dataclass
class PdfSpecimenOptions:
    """
    The options of a PDF specimen.

    :param sample_text: The sentence of the styles.
    :param languages: Find the languages the characters cover (needs Hyperglot; skipped when it is
        missing).
    :param generator: Who made the document, in its footer.
    """

    sample_text: str = DEFAULT_SAMPLE_TEXT
    languages: bool = True
    generator: str = f"foundrytools-cli {__version__}"


def typst_available() -> bool:
    """Whether Typst, which writes the PDF specimen, is installed (the ``specimen`` extra)."""
    try:
        # pylint: disable=import-outside-toplevel,unused-import
        import typst  # noqa: F401
    except ImportError:
        return False
    return True


# --------------------------------------------------------------------------- the fonts for Typst


def _pua(gid: int) -> int:
    return _PUA_START + gid if gid < 0xFFFE else 0x100000 + gid - 0xFFFE


def _static_copy(path: Path) -> TTFont:
    """The font, or the default instance of a variable font (Typst sets the default only)."""
    font = TTFont(path, lazy=False)
    if "fvar" in font:
        # pylint: disable=import-outside-toplevel
        from fontTools.varLib import instancer

        defaults = {a.axisTag: a.defaultValue for a in font["fvar"].axes}
        font = instancer.instantiateVariableFont(font, defaults, inplace=False)
    return font


def _rename(font: TTFont, family: str) -> None:
    """Give a copy a plain Regular name of its own, so that Typst finds it by that name."""
    name = font["name"]
    ps = family.replace(" ", "")
    for nid in (1, 2, 3, 4, 6, 16, 17, 21, 22, 25):
        name.removeNames(nameID=nid)
    for nid, value in ((1, family), (2, "Regular"), (3, ps), (4, family), (6, ps)):
        name.setName(value, nid, 3, 1, 0x409)
        name.setName(value, nid, 1, 0, 0)
    if "CFF " in font:
        cff = font["CFF "].cff
        cff.fontNames = [ps]
        top = cff.topDictIndex[0]
        top.FullName = family
        top.FamilyName = family
    if "OS/2" in font:
        os2 = font["OS/2"]
        os2.usWeightClass = 400
        os2.usWidthClass = 5
        os2.fsSelection = (os2.fsSelection & ~0b1100001) | 0x40
    font["head"].macStyle = 0
    if "STAT" in font:
        del font["STAT"]


def _save(font: TTFont, path: Path) -> None:
    if font.flavor:
        font.flavor = None
    font.save(path)


def _write_fonts(files: Sequence[Path], ref_index: int, out_dir: Path) -> TTFont:
    """
    Write the copies of the fonts that Typst sets: one per style (``FTSpec S0``...), and the
    reference font with every glyph on a code point of its own and no layout (``FTSpec Glyphs``).

    :return: The static reference font, whose glyphs the specimen draws.
    """
    for i, path in enumerate(files):
        style = _static_copy(path)
        _rename(style, _STYLE_FAMILY.format(i))
        _save(style, out_dir / f"style-{i}.ttf")
    glyphs = _static_copy(files[ref_index])
    reference = _static_copy(files[ref_index])
    for tag in _LAYOUT_TABLES:
        if tag in glyphs:
            del glyphs[tag]
    cmap = newTable("cmap")
    cmap.tableVersion = 0
    sub = CmapSubtable.newSubtable(12)
    sub.platformID, sub.platEncID, sub.language = 3, 10, 0
    sub.cmap = {_pua(gid): name for gid, name in enumerate(glyphs.getGlyphOrder())}
    cmap.tables = [sub]
    glyphs["cmap"] = cmap
    _rename(glyphs, _GLYPHS_FAMILY)
    _save(glyphs, out_dir / "glyphs.ttf")
    return reference


# --------------------------------------------------------------------------- glyphs


def _glyph_records(font: TTFont) -> list[Json]:
    glyph_set = font.getGlyphSet()
    hmtx = font["hmtx"].metrics
    codes: dict[str, list[int]] = defaultdict(list)
    for cp, name in unicode_cmap(font).items():
        codes[name].append(cp)
    out: list[Json] = []
    for gid, name in enumerate(font.getGlyphOrder()):
        pen = BoundsPen(glyph_set)
        try:
            glyph_set[name].draw(pen)
        except Exception:  # noqa: BLE001  # pylint: disable=broad-exception-caught
            pen.bounds = None
        bounds = pen.bounds
        advance = hmtx[name][0]
        out.append(
            {
                "gid": gid,
                "name": name,
                "pua": _pua(gid),
                "xmin": round(bounds[0]) if bounds else 0,
                "xmax": round(bounds[2]) if bounds else advance,
                "uni": sorted(codes.get(name, [])),
            }
        )
    return out


def _blocks(font: TTFont, gids: dict[str, int]) -> list[Json]:
    blocks: dict[str, Json] = {}
    for cp, name in sorted(unicode_cmap(font).items()):
        block = ucd.block(cp)
        if block not in blocks:
            i = bisect.bisect_right(ucd.Blocks.RANGES, cp) - 1
            start = ucd.Blocks.RANGES[i]
            end = ucd.Blocks.RANGES[i + 1] - 1 if i + 1 < len(ucd.Blocks.RANGES) else 0x10FFFF
            blocks[block] = {"name": block, "start": start, "end": end, "chars": []}
        if name in gids:
            blocks[block]["chars"].append({"cp": cp, "gid": gids[name]})
    return list(blocks.values())


# --------------------------------------------------------------------------- features


def _script_name(tag: str) -> str:
    if tag == "DFLT":
        return "Default"
    code = ucd.ot_tag_to_script(tag)
    return ucd.script_name(code, default=tag) if code else tag


def _lookups_and_scripts(table: Any) -> tuple[dict[str, list[int]], dict[str, set[str]]]:
    """Feature tag -> its lookups, and feature tag -> the scripts that use it."""
    records = table.FeatureList.FeatureRecord
    lookups: dict[str, list[int]] = defaultdict(list)
    scripts: dict[str, set[str]] = defaultdict(set)
    for record in records:
        for index in record.Feature.LookupListIndex:
            if index not in lookups[record.FeatureTag]:
                lookups[record.FeatureTag].append(index)
    for script in table.ScriptList.ScriptRecord if table.ScriptList else []:
        systems = [script.Script.DefaultLangSys] if script.Script.DefaultLangSys else []
        systems += [lsr.LangSys for lsr in script.Script.LangSysRecord]
        for system in systems:
            for fi in system.FeatureIndex:
                scripts[records[fi].FeatureTag].add(_script_name(script.ScriptTag))
    return lookups, scripts


def _ui_name(font: TTFont, table: Any, tag: str) -> str | None:
    for record in table.FeatureList.FeatureRecord:
        params = record.Feature.FeatureParams
        if record.FeatureTag != tag or not params:
            continue
        nid = getattr(params, "UINameID", None) or getattr(params, "FeatUILabelNameID", None)
        if nid:
            return best_name(font, nid)
    return None


def _sample(tag: str, pairs: list[Any], rev: dict[str, int]) -> str | None:
    if tag in SAMPLES:
        return SAMPLES[tag]
    if tag in ("aalt", "ccmp", "locl", "rvrn", "mark", "mkmk", "nalt"):
        return None
    parts: list[str] = []
    for inputs, _ in pairs:
        if all(g in rev for g in inputs):
            text = "".join(chr(rev[g]) for g in inputs)
            if text.strip() and text not in parts:
                parts.append(text)
        if len(parts) >= 24:  # noqa: PLR2004
            break
    return " ".join(parts) if parts else None


def _locl(table: Any, gids: Any) -> list[Json]:
    """The ``locl`` substitutions of each language system."""
    out: list[Json] = []
    if not table.ScriptList:
        return out
    records = table.FeatureList.FeatureRecord
    seen: set[tuple[str, str]] = set()
    for script in table.ScriptList.ScriptRecord:
        for lsr in script.Script.LangSysRecord:
            key = (script.ScriptTag, lsr.LangSysTag)
            pairs = [
                pair
                for fi in lsr.LangSys.FeatureIndex
                if records[fi].FeatureTag == "locl"
                for index in records[fi].Feature.LookupListIndex
                for pair in gsub_pairs(table, index)
            ]
            if pairs and key not in seen:
                seen.add(key)
                out.append(
                    {
                        "script": _script_name(script.ScriptTag),
                        "lang": LANGSYS_NAMES.get(lsr.LangSysTag, lsr.LangSysTag.strip()),
                        "tag": lsr.LangSysTag.strip(),
                        "pairs": [{"in": gids(i), "out": gids(o)} for i, o in pairs[:40]],
                    }
                )
    return out


def _layout(font: TTFont, name_to_gid: dict[str, int]) -> Json:
    rev: dict[str, int] = {}
    for cp, glyph in sorted(unicode_cmap(font).items(), reverse=True):
        rev[glyph] = cp
    out: Json = {"gsub": [], "gpos": [], "locl": []}

    def gids(names: Sequence[str]) -> list[int]:
        return [name_to_gid[n] for n in names if n in name_to_gid]

    if "GSUB" in font and font["GSUB"].table.FeatureList:
        gsub = font["GSUB"].table
        lookups, scripts = _lookups_and_scripts(gsub)
        for tag, indices in lookups.items():
            pairs: list[Any] = []
            for index in indices:
                pairs += [p for p in gsub_pairs(gsub, index) if p not in pairs]
            name, description = feature_info(tag)
            out["gsub"].append(
                {
                    "tag": tag,
                    "name": name,
                    "label": _ui_name(font, gsub, tag),
                    "desc": description,
                    "default_on": tag in DEFAULT_ON,
                    "count": len(pairs),
                    "pairs": [{"in": gids(i), "out": gids(o)} for i, o in pairs[:_MAX_PAIRS]],
                    "sample": _sample(tag, pairs, rev),
                    "scripts": sorted(scripts.get(tag, ())),
                }
            )
        out["locl"] = _locl(gsub, gids)

    if "GPOS" in font and font["GPOS"].table.FeatureList:
        gpos = font["GPOS"].table
        lookups, scripts = _lookups_and_scripts(gpos)
        for tag, indices in lookups.items():
            kinds = set()
            for index in indices:
                lookup = gpos.LookupList.Lookup[index]
                kind = lookup.LookupType
                if kind == 9 and lookup.SubTable:  # noqa: PLR2004
                    kind = lookup.SubTable[0].ExtensionLookupType
                kinds.add(_GPOS_KINDS.get(kind, str(kind)))
            name, description = feature_info(tag)
            out["gpos"].append(
                {
                    "tag": tag,
                    "name": name,
                    "desc": description,
                    "lookups": len(indices),
                    "kinds": sorted(kinds),
                    "default_on": tag in DEFAULT_ON,
                    "sample": SAMPLES.get(tag) if tag in ("kern", "cpsp", "dist") else None,
                    "scripts": sorted(scripts.get(tag, ())),
                }
            )
    return out


# --------------------------------------------------------------------------- character sets

_CODECS = [
    (
        "ISO 8859",
        [
            ("iso8859_1", "8859-1 Latin-1, Western European"),
            ("iso8859_2", "8859-2 Latin-2, Central European"),
            ("iso8859_3", "8859-3 Latin-3, South European"),
            ("iso8859_4", "8859-4 Latin-4, North European"),
            ("iso8859_5", "8859-5 Cyrillic"),
            ("iso8859_7", "8859-7 Greek"),
            ("iso8859_9", "8859-9 Latin-5, Turkish"),
            ("iso8859_10", "8859-10 Latin-6, Nordic"),
            ("iso8859_13", "8859-13 Latin-7, Baltic Rim"),
            ("iso8859_14", "8859-14 Latin-8, Celtic"),
            ("iso8859_15", "8859-15 Latin-9"),
            ("iso8859_16", "8859-16 Latin-10, South-Eastern European"),
        ],
    ),
    (
        "Windows code pages",
        [
            ("cp1250", "1250 Central European"),
            ("cp1251", "1251 Cyrillic"),
            ("cp1252", "1252 Western"),
            ("cp1253", "1253 Greek"),
            ("cp1254", "1254 Turkish"),
            ("cp1257", "1257 Baltic"),
            ("cp1258", "1258 Vietnamese"),
        ],
    ),
    (
        "Mac OS encodings",
        [
            ("mac_roman", "Mac Roman"),
            ("mac_latin2", "Mac Central European"),
            ("mac_croatian", "Mac Croatian"),
            ("mac_iceland", "Mac Icelandic"),
            ("mac_romanian", "Mac Romanian"),
            ("mac_turkish", "Mac Turkish"),
            ("mac_cyrillic", "Mac Cyrillic"),
            ("mac_greek", "Mac Greek"),
        ],
    ),
]


def _codec_chars(codec: str) -> set[int]:
    chars = set()
    for byte in range(0x20, 0x100):
        if 0x7F <= byte < 0xA0 and not codec.startswith(("cp", "mac")):  # noqa: PLR2004
            continue
        try:
            char = bytes([byte]).decode(codec)
        except UnicodeDecodeError:
            continue
        if char.isprintable() or char == " ":
            chars.add(ord(char))
    chars.discard(0xF8FF)  # the Apple logo of the Mac encodings: never expected
    return chars


def _ranges(text: str) -> set[int]:
    out: set[int] = set()
    for part in text.split():
        start, _, end = part.partition("-")
        out.update(range(int(start, 16), int(end or start, 16) + 1))
    return out


def charsets(font: TTFont) -> list[Json]:
    """How much of the Adobe Latin sets and of the legacy encodings the font has."""
    have = set(unicode_cmap(font))

    def entry(label: str, need: set[int]) -> Json:
        missing = sorted(need - have)
        return {
            "label": label,
            "total": len(need),
            "have": len(need) - len(missing),
            "missing": [f"{cp:04X}" for cp in missing[:12]],
            "missing_more": max(0, len(missing) - 12),
        }

    source = resources.files("foundrytools_cli.lib.specimen") / "charsets.json"
    adobe = json.loads(source.read_text(encoding="utf-8"))["adobe"]
    groups = [
        {"group": "Adobe", "sets": [entry(label, _ranges(cps)) for label, cps in adobe.items()]}
    ]
    for group, codecs in _CODECS:
        groups.append(
            {"group": group, "sets": [entry(label, _codec_chars(c)) for c, label in codecs]}
        )
    return groups


# --------------------------------------------------------------------------- technical data

_WIDTHS = {
    1: "Ultra-condensed",
    2: "Extra-condensed",
    3: "Condensed",
    4: "Semi-condensed",
    5: "Medium (normal)",
    6: "Semi-expanded",
    7: "Expanded",
    8: "Extra-expanded",
    9: "Ultra-expanded",
}
_WEIGHTS = {
    100: "Thin",
    200: "Extra-light",
    300: "Light",
    400: "Regular",
    500: "Medium",
    600: "Semi-bold",
    700: "Bold",
    800: "Extra-bold",
    900: "Black",
}
_FS_SELECTION = [
    "ITALIC",
    "UNDERSCORE",
    "NEGATIVE",
    "OUTLINED",
    "STRIKEOUT",
    "BOLD",
    "REGULAR",
    "USE_TYPO_METRICS",
    "WWS",
    "OBLIQUE",
]
_MAC_STYLE = ["Bold", "Italic", "Underline", "Outline", "Shadow", "Condensed", "Extended"]
_PANOSE = [
    ("bFamilyType", "Family type"),
    ("bSerifStyle", "Serif style"),
    ("bWeight", "Weight"),
    ("bProportion", "Proportion"),
    ("bContrast", "Contrast"),
    ("bStrokeVariation", "Stroke variation"),
    ("bArmStyle", "Arm style"),
    ("bLetterForm", "Letterform"),
    ("bMidline", "Midline"),
    ("bXHeight", "X-height"),
]
_PANOSE_FAMILY = ["Any", "No fit", "Latin Text", "Latin Hand Written", "Latin Decorative"]
_PANOSE_FAMILY += ["Latin Symbol"]
_NAME_IDS = {
    0: "Copyright",
    1: "Family",
    2: "Subfamily",
    3: "Unique ID",
    4: "Full name",
    5: "Version",
    6: "PostScript name",
    7: "Trademark",
    8: "Manufacturer",
    9: "Designer",
    10: "Description",
    11: "Vendor URL",
    12: "Designer URL",
    13: "License",
    14: "License URL",
    16: "Typographic family",
    17: "Typographic subfamily",
    18: "Compatible full name",
    19: "Sample text",
    20: "PostScript CID name",
    21: "WWS family",
    22: "WWS subfamily",
    23: "Light background palette",
    24: "Dark background palette",
    25: "Variations PS prefix",
}


def _bits(value: int, labels: list[str]) -> str:
    return ", ".join(label for i, label in enumerate(labels) if value >> i & 1) or "–"


def _fs_type(value: int) -> str:
    if value == 0:
        return "0 – Installable"
    parts = [
        label
        for bit, label in (
            (2, "Restricted license"),
            (4, "Preview & print"),
            (8, "Editable"),
            (0x100, "No subsetting"),
            (0x200, "Bitmap only"),
        )
        if value & bit
    ]
    return f"{value} – " + ", ".join(parts)


def _hinting(font: TTFont) -> str:
    if "glyf" in font:
        glyf = font["glyf"]
        instructed = any(
            getattr(glyf[g], "program", None) and glyf[g].program.getBytecode()
            for g in font.getGlyphOrder()[:400]
        )
        if "fpgm" in font or instructed:
            return "TrueType instructions" + (" (ttfautohint)" if "TTFA" in font else "")
        return "none"
    if "CFF " in font:
        # pylint: disable=import-outside-toplevel
        from foundrytools_cli.lib.core.tables import CFFTable

        try:
            return "PostScript hints" if CFFTable(font).has_hints() else "none"
        except Exception:  # noqa: BLE001  # pylint: disable=broad-exception-caught
            return "unknown"
    return "none"


def _names(font: TTFont) -> list[Json]:
    names: list[Json] = []
    seen: set[int] = set()
    records = sorted(
        font["name"].names, key=lambda r: (r.nameID, r.platformID != 3, r.langID != 0x409)
    )
    for rec in records:
        if rec.nameID in seen or (rec.nameID > 255 and rec.platformID != 3):  # noqa: PLR2004
            continue
        try:
            value = rec.toUnicode()
        except UnicodeDecodeError:
            continue
        seen.add(rec.nameID)
        names.append(
            {"id": rec.nameID, "label": _NAME_IDS.get(rec.nameID, "Font-specific"), "value": value}
        )
    return names


def _metrics(font: TTFont) -> list[list[Any]]:
    head, os2, hhea, post = font["head"], font["OS/2"], font["hhea"], font["post"]
    return [
        ["A", "head", "yMax", head.yMax],
        ["B", "head", "yMin", head.yMin],
        ["C", "OS/2", "Typo ascender", os2.sTypoAscender],
        ["D", "OS/2", "Typo descender", os2.sTypoDescender],
        ["", "OS/2", "Typo line gap", os2.sTypoLineGap],
        ["E", "hhea", "Ascender", hhea.ascent],
        ["F", "hhea", "Descender", hhea.descent],
        ["", "hhea", "Line gap", hhea.lineGap],
        ["G", "OS/2", "Win ascent", os2.usWinAscent],
        ["H", "OS/2", "Win descent", -os2.usWinDescent],
        ["I", "OS/2", "Cap height", getattr(os2, "sCapHeight", 0)],
        ["J", "OS/2", "x-height", getattr(os2, "sxHeight", 0)],
        ["K", "post", "Underline position", post.underlinePosition],
        ["", "post", "Underline thickness", post.underlineThickness],
        ["L", "OS/2", "Strikeout position", os2.yStrikeoutPosition],
        ["", "OS/2", "Strikeout size", os2.yStrikeoutSize],
    ]


def technical(font: TTFont, path: Path) -> Json:
    """The values of the tables: identification, names, classification, PANOSE, axes, metrics."""
    raw = path.read_bytes()
    head, os2, post = font["head"], font["OS/2"], font["post"]
    panose = []
    for i, (attr, label) in enumerate(_PANOSE):
        value = getattr(os2.panose, attr)
        desc = _PANOSE_FAMILY[value] if i == 0 and value < len(_PANOSE_FAMILY) else ""
        panose.append({"label": label, "value": value, "desc": desc})
    axes: list[Json] = []
    instances: list[Json] = []
    if "fvar" in font:
        for axis in font["fvar"].axes:
            axes.append(
                {
                    "tag": axis.axisTag,
                    "name": best_name(font, axis.axisNameID) or axis.axisTag,
                    "min": axis.minValue,
                    "default": axis.defaultValue,
                    "max": axis.maxValue,
                }
            )
        for inst in font["fvar"].instances:
            instances.append(
                {
                    "name": best_name(font, inst.subfamilyNameID) or "",
                    "coords": {k: round(v, 2) for k, v in inst.coordinates.items()},
                }
            )
    gasp = None
    if "gasp" in font:
        gasp = [{"ppem": k, "flags": v} for k, v in sorted(font["gasp"].gaspRange.items())]
    tables = " ".join(sorted(t.strip() for t in font.keys() if t != "GlyphOrder"))  # noqa: SIM118
    return {
        "identification": [
            ["–", "File name", path.name],
            ["–", "File size", f"{len(raw):,} bytes"],
            ["–", "SHA-256", hashlib.sha256(raw).hexdigest()[:32] + "…"],
            ["head", "Created", timestampToString(head.created)],
            ["head", "Modified", timestampToString(head.modified)],
            ["head", "Font revision", f"{head.fontRevision:.3f}"],
            ["OS/2", "Vendor ID", os2.achVendID],
            ["–", "Outline format", outline_format(font)],
            ["maxp", "Glyph count", str(font["maxp"].numGlyphs)],
            ["cmap", "Encoded characters", str(len(unicode_cmap(font)))],
            ["–", "Hinting", _hinting(font)],
            ["–", "Tables", tables],
        ],
        "names": _names(font),
        "classification": [
            [
                "OS/2",
                "Weight class",
                f"{os2.usWeightClass} – {_WEIGHTS.get(os2.usWeightClass, '')}",
            ],
            ["OS/2", "Width class", f"{os2.usWidthClass} – {_WIDTHS.get(os2.usWidthClass, '')}"],
            ["post", "Italic angle", f"{post.italicAngle}°"],
            ["post", "Fixed pitch", "yes" if post.isFixedPitch else "no"],
            ["OS/2", "fsSelection", _bits(os2.fsSelection, _FS_SELECTION)],
            ["head", "macStyle", _bits(head.macStyle, _MAC_STYLE)],
            ["OS/2", "fsType (embedding)", _fs_type(os2.fsType)],
            ["OS/2", "Version", str(os2.version)],
        ],
        "panose": panose,
        "metrics": {"upm": head.unitsPerEm, "rows": _metrics(font)},
        "gasp": gasp,
        "axes": axes,
        "instances": instances,
    }


# --------------------------------------------------------------------------- the whole document


def _style(font: TTFont, path: Path, index: int) -> Json:
    os2 = font.get("OS/2")
    style = best_name(font, 17) or best_name(font, 2) or "Regular"
    variable = "fvar" in font
    return {
        "font": _STYLE_FAMILY.format(index),
        "style": f"{style} (variable, default instance)" if variable else style,
        "file": path.name,
        "weight": os2.usWeightClass if os2 else 400,
        "width": os2.usWidthClass if os2 else 5,
        "angle": font["post"].italicAngle if "post" in font else 0,
        "version": best_name(font, 5) or "",
        "format": outline_format(font),
        "glyphs": font["maxp"].numGlyphs,
        "latin": all(cp in unicode_cmap(font) for cp in range(0x41, 0x5B)),
        "instances": [
            best_name(font, inst.subfamilyNameID) or "" for inst in font["fvar"].instances
        ]
        if variable
        else [],
    }


def pdf_data(files: Sequence[Path], reference: TTFont, options: PdfSpecimenOptions) -> Json:
    """
    The data of the PDF specimen of some fonts, as its template reads it.

    :param files: The font files.
    :param reference: The static copy of the reference font, whose glyphs the specimen draws.
    :param options: The options.
    :return: The data, as plain JSON.
    """
    fonts = [TTFont(path, lazy=False) for path in files]
    try:
        ref_index = reference_index(fonts)
        font, path = fonts[ref_index], files[ref_index]
        gids = {g: i for i, g in enumerate(reference.getGlyphOrder())}
        cmap = unicode_cmap(font)
        family = best_name(font, 16) or best_name(font, 1) or path.stem
        style = best_name(font, 17) or best_name(font, 2) or "Regular"
        langs = languages(path) if options.languages else {}
        scripts = list(langs) or sorted(
            {ucd.script_name(ucd.script(cp)) for cp in cmap} - {"Common", "Inherited", "Unknown"}
        )
        cover = next((c for c in ("Ag", "Aa", "Hg") if all(ord(x) in cmap for x in c)), None)
        if cover is None and cmap:
            cover = chr(next((cp for cp in sorted(cmap) if cp > 0x20), min(cmap)))  # noqa: PLR2004
        os2 = font["OS/2"]
        data: Json = {
            "family": family,
            "style": style if len(files) == 1 else f"{len(files)} styles",
            "full_name": (best_name(font, 4) or f"{family} {style}") if len(files) == 1 else family,
            "reference": ref_index,
            "designer": best_name(font, 9),
            "manufacturer": best_name(font, 8),
            "version": best_name(font, 5),
            "format": outline_format(font),
            "generated": dt.date.today().isoformat(),
            "generator": options.generator,
            "sample": options.sample_text or DEFAULT_SAMPLE_TEXT,
            "upm": font["head"].unitsPerEm,
            "asc": os2.sTypoAscender,
            "desc": os2.sTypoDescender,
            "cover_glyphs": cover,
            "scripts": scripts,
            "styles": [_style(f, p, i) for i, (f, p) in enumerate(zip(fonts, files, strict=True))],
            "glyphs": _glyph_records(reference),
            "blocks": _blocks(font, gids),
            "features": _layout(font, gids),
            "languages": langs,
            "charsets": charsets(font),
            "tech": technical(font, path),
        }
    finally:
        for f in fonts:
            f.close()
    return data


# Windows: ERROR_SHARING_VIOLATION, ERROR_LOCK_VIOLATION.
_LOCKED = {32, 33}


def _replace(built: Path, output: Path) -> None:
    """
    Put the PDF built in the temporary folder in the place of ``output``, only once it is complete:
    if anything fails, an earlier PDF stays as it was.

    :raises PermissionError: When ``output`` is open in another program (a PDF viewer on Windows
        locks the file it shows).
    """
    output.parent.mkdir(parents=True, exist_ok=True)
    partial = output.with_name(f".{output.name}.part")
    try:
        shutil.copyfile(built, partial)
        os.replace(partial, output)
    except OSError as exc:
        partial.unlink(missing_ok=True)
        if isinstance(exc, PermissionError) or getattr(exc, "winerror", None) in _LOCKED:
            raise PermissionError(
                f"{output.name} is open in another program: close it and try again"
            ) from exc
        raise


def build_pdf_specimen(
    files: Sequence[Path],
    output: Path,
    options: PdfSpecimenOptions | None = None,
    on_log: LogCallback | None = None,
) -> Path:
    """
    Write the PDF specimen of some fonts (a font, or the fonts of a family). The font files are
    not changed. Needs Typst (the ``specimen`` extra).

    :param files: The font files (TTF, OTF, WOFF, WOFF2).
    :param output: The PDF to write; its folder is created if missing.
    :param options: The options; ``None`` for the defaults.
    :param on_log: Receives the steps, as ``(level, message)``.
    :return: The path of the PDF.
    :raises ImportError: When Typst is not installed.
    :raises PermissionError: When ``output`` is open in another program; it is left as it was.
    """
    options = options or PdfSpecimenOptions()
    if not files:
        raise ValueError("A specimen needs at least one font")
    try:
        # pylint: disable=import-outside-toplevel
        import typst
    except ImportError as exc:
        raise ImportError(
            "The PDF specimen needs Typst: install foundrytools-cli[specimen]"
        ) from exc

    package = resources.files("foundrytools_cli.lib.specimen")
    build = Path(tempfile.mkdtemp(prefix="ftcli-specimen-"))
    try:
        _log(on_log, "INFO", "Preparing the fonts...")
        fonts = [TTFont(path, lazy=False) for path in files]
        ref_index = reference_index(fonts)
        for font in fonts:
            font.close()
        reference = _write_fonts(files, ref_index, build)
        _log(on_log, "INFO", "Reading the fonts...")
        data = pdf_data(files, reference, options)
        if options.languages and not data["languages"] and not hyperglot_available():
            _log(on_log, "INFO", "No languages: install foundrytools-cli[specimen] to list them")
        (build / "data.json").write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        template = package / "templates" / "pdf.typ"
        (build / "specimen.typ").write_text(template.read_text(encoding="utf-8"), encoding="utf-8")
        for name in ("MonaSans-Regular.ttf", "MonaSans-SemiBold.ttf"):
            (build / name).write_bytes((package / "fonts" / name).read_bytes())
        _log(on_log, "INFO", "Typesetting the PDF...")
        typst.compile(
            str(build / "specimen.typ"),
            output=str(build / "specimen.pdf"),
            root=str(build),
            font_paths=[str(build)],
            ignore_system_fonts=True,
            sys_inputs={"data": "data.json"},
        )
        _replace(build / "specimen.pdf", output)
    finally:
        shutil.rmtree(build, ignore_errors=True)
    _log(on_log, "SUCCESS", f"Specimen saved to {output}")
    return output
