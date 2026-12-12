"""
Build the glyph name data of ``foundrytools_cli.lib.data`` from its sources.

The data maps glyph names to codepoints (``names_to_unicodes.json``, used to read the codepoint
of a glyph from its name) and codepoints to production names (``production_names.json``, used to
give glyphs AGL-compliant names). The sources are:

* the Adobe Glyph List for New Fonts (AGLFN) and the legacy Adobe Glyph List (AGL), from
  ``fontTools.agl``;
* the glyph data of Glyphs 3 (``GlyphData.xml`` and ``GlyphData_Ideographs.xml``), from the
  ``glyphsLib`` package (the GlyphsInfo repository on GitHub still has the Glyphs 2 names);
* the FontLab 7 name table, ``tools/glyph_names/standard.nam``.

Run it from the root of the repository with::

    uv run --with glyphsLib python tools/build_glyph_names.py

Rules for the names:

* Names with a period are left out: in the AGL specification the part after the period is a
  suffix of a variant (``a.sc``, ``c.u``), not part of the name. The exception are the suffixes
  that FontLab uses in the names of characters (``CHARACTER_SUFFIXES``): ``a.subs`` is U+2090,
  ``one.circled`` U+2460.
* ``uniXXXX`` and ``uXXXX``-``uXXXXXX`` names are left out: ``ftcli`` reads them by their form.
* Each name has one codepoint. When the sources disagree, the first one wins: the exceptions
  below, then AGLFN, Glyphs (name, production name, alternative names), the legacy AGL, FontLab
  (production, friendly, alternative names, synonyms).
* The names that the legacy AGL maps to the Private Use Area (old Expert fonts) are taken from
  the other sources, or left out.

Rules for the production names: the FontLab production name, otherwise the Glyphs production
name when it is the AGLFN name of the codepoint, otherwise ``uniXXXX``/``uXXXXX``. Only the names
that differ from ``uniXXXX``/``uXXXXX`` are stored.
"""

import argparse
import importlib.metadata
import importlib.resources
import json
import re
import xml.etree.ElementTree as ET
from collections.abc import Iterator
from pathlib import Path

import fontTools
from fontTools import agl

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "src" / "foundrytools_cli" / "lib" / "data"
STANDARD_NAM = ROOT / "tools" / "glyph_names" / "standard.nam"
FORMAT_VERSION = 1

# Names whose codepoint is chosen here, against some of the sources (see the CHANGELOG of 3.0.1).
EXCEPTIONS = {
    # Greek letters, as in Glyphs and FontLab (AGLFN: U+2206 INCREMENT, U+2126 OHM SIGN,
    # U+00B5 MICRO SIGN, U+22A5 UP TACK).
    "Delta": 0x0394,
    "Omega": 0x03A9,
    "mu": 0x03BC,
    "perpendicular": 0x27C2,
    # The Macintosh name of CR (FontLab: U+00AD).
    "nonmarkingreturn": 0x000D,
}
# Names that stand for different characters in different sources: they map to nothing.
AMBIGUOUS = frozenset({"dash", "division"})

#: Suffixes that FontLab uses in the names of characters, not of variants: superscripts and
#: subscripts (``a.subs`` U+2090, ``two.sups`` U+00B2), enclosed characters (``one.circled``
#: U+2460, ``one.paren`` U+2474), fullwidth and halfwidth forms (``exclam.full`` U+FF01), Roman
#: numerals (``one.roman`` U+2160) and the Bamum phases. Names with other suffixes (``a.sc``,
#: ``a.alt``, ``c.cyrl``, ``beh.init``, ``comma.vert``) are variants and stay out of the data.
CHARACTER_SUFFIXES = frozenset(
    {
        *("sups", "subs", "superior", "inferior"),
        *("circled", "blackCircled", "doubleCircled", "sansSerifCircled", "sansSerifBlackCircled"),
        *("circle", "circledonBlacksquare", "paren", "box", "roundBlackBox"),
        *("full", "half"),
        *("roman", "romansmall"),
        *(f"phase{phase}" for phase in "ABCDEF"),
    }
)


def _is_variant(name: str) -> bool:
    """``True`` if ``name`` has a suffix that makes it a variant of a character."""
    if "." not in name:
        return False
    base, _, suffix = name.partition(".")
    return not base or suffix not in CHARACTER_SUFFIXES


ALGORITHMIC_RE = re.compile(r"^(uni([0-9A-Fa-f]{4})+|u[0-9A-F]{4,6})$")


def algorithmic_name(codepoint: int) -> str:
    """The ``uniXXXX`` or ``uXXXXX`` name of a codepoint."""
    return f"uni{codepoint:04X}" if codepoint <= 0xFFFF else f"u{codepoint:04X}"


def read_glyphs_data(glyphs_dir: Path) -> list[dict[str, str]]:
    """The entries of the Glyphs data that have a codepoint."""
    entries = []
    for file_name in ("GlyphData.xml", "GlyphData_Ideographs.xml"):
        for element in ET.parse(glyphs_dir / file_name).getroot():  # noqa: S314 (trusted file)
            if element.get("unicode"):
                entries.append(dict(element.attrib))
    return entries


def read_standard_nam(path: Path) -> list[tuple[int, str, str]]:
    """The entries of a FontLab name table: (codepoint, kind, name)."""
    kinds = {">": "friendly", "<": "alternative", "!": "synonym"}
    entries = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip() or line.startswith("%"):
            continue
        codepoint, name = line.split()[:2]
        kind = kinds.get(name[0], "production")
        entries.append((int(codepoint, 16), kind, name.lstrip("<>!")))
    return entries


def _glyphs_sources(glyphs: list[dict[str, str]]) -> Iterator[tuple[str, str, int]]:
    """Glyphs names: ``name``, then ``production``, then ``altNames``."""
    for key in ("name", "production"):
        for entry in glyphs:
            if entry.get(key):
                yield "Glyphs", entry[key], int(entry["unicode"], 16)
    for entry in glyphs:
        for name in entry.get("altNames", "").split(","):
            if name.strip():
                yield "Glyphs", name.strip(), int(entry["unicode"], 16)


def _legacy_agl_sources() -> Iterator[tuple[str, str, int]]:
    """Legacy AGL names with a single codepoint outside the Private Use Area."""
    for name, codepoints in agl.LEGACY_AGL2UV.items():
        # The Private Use Area codepoints of the legacy AGL are Adobe conventions of the old
        # Expert fonts (small caps, superiors): Glyphs and FontLab map those names to real
        # characters (``Asmall`` U+1D00, ``asuperior`` U+1D43), or not at all.
        if len(codepoints) == 1 and not 0xE000 <= codepoints[0] <= 0xF8FF:
            yield "AGL", name, codepoints[0]


def _fontlab_sources(fontlab: list[tuple[int, str, str]]) -> Iterator[tuple[str, str, int]]:
    """FontLab names: production, friendly, alternative, then synonyms."""
    for kind in ("production", "friendly", "alternative", "synonym"):
        for codepoint, entry_kind, name in fontlab:
            if entry_kind == kind:
                yield "FontLab", name, codepoint


def name_sources(
    glyphs: list[dict[str, str]], fontlab: list[tuple[int, str, str]]
) -> Iterator[tuple[str, str, int]]:
    """(source, name, codepoint) for every name of every source, in order of precedence."""
    for name, codepoint in EXCEPTIONS.items():
        yield "exception", name, codepoint
    for name, codepoint in agl.AGL2UV.items():
        yield "AGLFN", name, codepoint
    yield from _glyphs_sources(glyphs)
    yield from _legacy_agl_sources()
    yield from _fontlab_sources(fontlab)


def build_names(
    glyphs: list[dict[str, str]], fontlab: list[tuple[int, str, str]]
) -> tuple[dict[str, int], list[str]]:
    """The name -> codepoint map and the conflicts that were resolved."""
    names: dict[str, int] = {}
    winner: dict[str, str] = {}
    conflicts: list[str] = []
    for source, name, codepoint in name_sources(glyphs, fontlab):
        if _is_variant(name) or ALGORITHMIC_RE.match(name) or name in AMBIGUOUS:
            continue
        if name not in names:
            names[name] = codepoint
            winner[name] = source
        elif names[name] != codepoint and source != winner[name]:
            conflicts.append(
                f"{name}: U+{names[name]:04X} ({winner[name]}), not U+{codepoint:04X} ({source})"
            )
    _add_suffix_synonyms(names)
    return names, sorted(set(conflicts))


#: Suffixes that FontLab uses as synonyms, but not for every character: ``b.superior`` is in
#: ``standard.nam`` and ``b.sups`` is not, ``i.inferior`` is and ``i.subs`` is not.
SUFFIX_SYNONYMS = (("sups", "superior"), ("subs", "inferior"))


def _add_suffix_synonyms(names: dict[str, int]) -> None:
    """Give each superscript or subscript name its synonym (``b.superior`` -> ``b.sups``)."""
    for name, codepoint in list(names.items()):
        base, _, suffix = name.partition(".")
        for first, second in SUFFIX_SYNONYMS:
            if suffix in (first, second):
                other = second if suffix == first else first
                names.setdefault(f"{base}.{other}", codepoint)


def build_production_names(
    glyphs: list[dict[str, str]], fontlab: list[tuple[int, str, str]]
) -> dict[int, str]:
    """The codepoint -> production name map, without the ``uniXXXX``/``uXXXXX`` names."""
    production: dict[int, str] = {}
    for codepoint, kind, name in fontlab:
        if kind == "production":
            production.setdefault(codepoint, name)
    for entry in glyphs:
        codepoint = int(entry["unicode"], 16)
        name = entry.get("production") or entry["name"]
        if codepoint not in production and agl.UV2AGL.get(codepoint) == name:
            production[codepoint] = name
    return {cp: name for cp, name in production.items() if name != algorithmic_name(cp)}


def _versions() -> dict[str, str]:
    nam_version = "unknown"
    readme = DATA_DIR / "README-standardnam.md"
    match = re.search(r"^#### (\d+\.\d+\.\d+)", readme.read_text(encoding="utf-8"), re.M)
    if match:
        nam_version = match.group(1)
    return {
        "fontTools (AGL, AGLFN)": fontTools.version,
        "glyphsLib (Glyphs 3 data)": importlib.metadata.version("glyphsLib"),
        "FontLab standard.nam": nam_version,
    }


def _write(path: Path, key: str, data: dict[str, str]) -> None:
    content = {"version": FORMAT_VERSION, "sources": _versions(), key: data}
    text = json.dumps(content, indent=0, ensure_ascii=False, sort_keys=False)
    path.write_text(text + "\n", encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[1])
    parser.add_argument("--glyphs-data", type=Path, help="Folder with GlyphData.xml")
    parser.add_argument("--report", action="store_true", help="List the resolved conflicts")
    args = parser.parse_args()
    glyphs_dir = args.glyphs_data or Path(str(importlib.resources.files("glyphsLib") / "data"))

    glyphs = read_glyphs_data(glyphs_dir)
    fontlab = read_standard_nam(STANDARD_NAM)
    names, conflicts = build_names(glyphs, fontlab)
    production = build_production_names(glyphs, fontlab)

    _write(
        DATA_DIR / "names_to_unicodes.json",
        "names",
        {name: f"0x{cp:04X}" for name, cp in sorted(names.items(), key=lambda i: (i[1], i[0]))},
    )
    _write(
        DATA_DIR / "production_names.json",
        "names",
        {f"0x{cp:04X}": name for cp, name in sorted(production.items())},
    )
    print(f"{len(names)} names, {len(production)} production names, {len(conflicts)} conflicts")
    if args.report:
        print("\n".join(conflicts))


if __name__ == "__main__":
    main()
