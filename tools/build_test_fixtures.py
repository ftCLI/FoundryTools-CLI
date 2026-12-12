"""
Build the test fonts of ``tests/fixtures/fonts`` that are not hand-made.

The downloaded fonts (all under the SIL Open Font License 1.1) are reduced to the Windows-1252
character set with ``fontTools.subset``, keeping the layout features, the hinting, the glyph
names and all the names, so that the repository stays small. The web fonts, the OpenType
collection and the symbol font are generated from them or from scratch.

Sources:

* Source Sans 3 3.052, from the ``source-sans`` npm package (``OTF/``, ``VF/``);
* IBM Plex Sans 3.005 and IBM Plex Mono 2.005, from the ``@ibm/plex`` and ``@ibm/plex-mono`` npm
  packages (``fonts/complete/woff/``: the WOFF files are decompressed to the original sfnt).

Run it from the root of the repository::

    python tools/build_test_fixtures.py SOURCE_SANS_DIR PLEX_SANS_WOFF_DIR PLEX_MONO_WOFF_DIR
"""

import argparse
from pathlib import Path

from fontTools import subset
from fontTools.fontBuilder import FontBuilder
from fontTools.pens.ttGlyphPen import TTGlyphPen
from fontTools.ttLib import TTCollection, TTFont

FIXTURES_DIR = Path(__file__).resolve().parent.parent / "tests" / "fixtures" / "fonts"

#: Windows-1252: Basic Latin, Latin-1 and the 27 extra characters of the code page.
WIN_1252 = [
    *range(0x20, 0x7F),
    *range(0xA0, 0x100),
    *(0x152, 0x153, 0x160, 0x161, 0x178, 0x17D, 0x17E, 0x192, 0x2C6, 0x2DC),
    *(0x2013, 0x2014, 0x2018, 0x2019, 0x201A, 0x201C, 0x201D, 0x201E),
    *(0x2020, 0x2021, 0x2022, 0x2026, 0x2030, 0x2039, 0x203A, 0x20AC, 0x2122),
]


def _subset(source: Path, target: Path, keep_dsig: bool = False) -> None:
    """Reduce ``source`` to Windows-1252 and save it as ``target`` (an uncompressed sfnt)."""
    options = subset.Options()
    options.layout_features = ["*"]
    options.name_IDs = ["*"]
    options.name_languages = ["*"]
    options.name_legacy = True
    options.glyph_names = True
    options.legacy_kern = True
    options.notdef_outline = True
    options.recalc_timestamp = False
    options.hinting = True
    if keep_dsig:
        options.drop_tables = [t for t in options.drop_tables if t != "DSIG"]
    font = TTFont(source, recalcTimestamp=False)
    font.flavor = None
    subsetter = subset.Subsetter(options)
    subsetter.populate(unicodes=WIN_1252)
    subsetter.subset(font)
    font.save(target)
    print(f"{target.name}: {len(font.getGlyphOrder())} glyphs, {target.stat().st_size:,} bytes")


def _web_fonts() -> None:
    """WOFF and WOFF2 versions of the Plex Sans fixtures."""
    for source, flavor in (
        ("IBMPlexSans-Regular.otf", "woff"),
        ("IBMPlexSans-Regular.ttf", "woff2"),
    ):
        font = TTFont(FIXTURES_DIR / source, recalcTimestamp=False)
        font.flavor = flavor
        target = FIXTURES_DIR / f"{Path(source).stem}.{flavor}"
        font.save(target)
        print(f"{target.name}: {target.stat().st_size:,} bytes")


def _collection() -> None:
    """An OpenType collection of CFF fonts, with shared tables."""
    collection = TTCollection()
    collection.fonts = [
        TTFont(FIXTURES_DIR / name, recalcTimestamp=False)
        for name in ("SourceSans3-Regular.otf", "SourceSans3-It.otf")
    ]
    target = FIXTURES_DIR / "SourceSans3.otc"
    collection.save(target, shareTables=True)
    print(f"{target.name}: {target.stat().st_size:,} bytes")


def _symbol_font() -> None:
    """A TrueType font with only a (3, 0) symbol cmap, as old pi and dingbat fonts have."""
    glyph_order = [".notdef", "space", "bullet", "square"]
    pen = TTGlyphPen(None)
    for x0, y0, x1, y1 in ((100, 0, 500, 700),):
        pen.moveTo((x0, y0))
        pen.lineTo((x0, y1))
        pen.lineTo((x1, y1))
        pen.lineTo((x1, y0))
        pen.closePath()
    box = pen.glyph()
    empty = TTGlyphPen(None).glyph()
    fb = FontBuilder(1000, isTTF=True)
    fb.setupGlyphOrder(glyph_order)
    fb.setupCharacterMap({0xF020: "space", 0xF0B7: "bullet", 0xF06E: "square"})
    fb.setupGlyf({".notdef": box, "space": empty, "bullet": box, "square": box})
    fb.setupHorizontalMetrics(
        {".notdef": (600, 100), "space": (250, 0), "bullet": (600, 100), "square": (600, 100)}
    )
    fb.setupHorizontalHeader(ascent=800, descent=-200)
    fb.setupOS2(sTypoAscender=800, sTypoDescender=-200, usWinAscent=800, usWinDescent=200)
    fb.setupPost()
    fb.setupNameTable(
        {
            "familyName": "Test Symbol",
            "styleName": "Regular",
            "fullName": "Test Symbol",
            "psName": "TestSymbol",
        }
    )
    font = fb.font
    # FontBuilder writes (0, 3) and (3, 1) subtables: make the (3, 1) one a symbol subtable and
    # drop the others.
    subtable = font["cmap"].getcmap(3, 1)
    subtable.platEncID = 0
    font["cmap"].tables = [subtable]
    font["OS/2"].ulCodePageRange1 = 1 << 31  # Symbol character set
    font["OS/2"].usFirstCharIndex = 0xF020
    font["OS/2"].usLastCharIndex = 0xF0B7
    target = FIXTURES_DIR / "TestSymbol.ttf"
    font.save(target)
    print(f"{target.name}: {target.stat().st_size:,} bytes")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("source_sans", type=Path, help="Root of the source-sans npm package")
    parser.add_argument("plex_sans", type=Path, help="Folder of the IBM Plex Sans WOFF files")
    parser.add_argument("plex_mono", type=Path, help="Folder of the IBM Plex Mono WOFF files")
    args = parser.parse_args()

    _subset(
        args.source_sans / "OTF" / "SourceSans3-Regular.otf",
        FIXTURES_DIR / "SourceSans3-Regular.otf",
    )
    _subset(args.source_sans / "OTF" / "SourceSans3-It.otf", FIXTURES_DIR / "SourceSans3-It.otf")
    _subset(
        args.source_sans / "VF" / "SourceSans3VF-Upright.otf",
        FIXTURES_DIR / "SourceSans3VF-Upright.otf",
    )
    _subset(
        args.source_sans / "VF" / "SourceSans3VF-Upright.ttf",
        FIXTURES_DIR / "SourceSans3VF-Upright.ttf",
    )
    _subset(args.plex_sans / "IBMPlexSans-Bold.woff", FIXTURES_DIR / "IBMPlexSans-Bold.ttf")
    _subset(
        args.plex_mono / "IBMPlexMono-Regular.woff",
        FIXTURES_DIR / "IBMPlexMono-Regular.ttf",
        keep_dsig=True,
    )
    _web_fonts()
    _collection()
    _symbol_font()


if __name__ == "__main__":
    main()
