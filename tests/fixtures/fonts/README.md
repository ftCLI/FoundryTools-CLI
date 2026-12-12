# Test fonts

| File | What it covers | Source |
| --- | --- | --- |
| `IBMPlexSans-Regular.otf`, `.ttf` | Static CFF and TrueType fonts with Macintosh names | IBM Plex Sans 3.005 |
| `IBMPlexSans.ttc` | TrueType collection (Regular, Italic) | IBM Plex Sans 3.005 |
| `IBMPlexSans-Regular.woff`, `.woff2` | Web fonts (CFF in WOFF, TrueType in WOFF2) | generated from the files above |
| `IBMPlexSans-Bold.ttf` | Bold style flags, hinted TrueType | IBM Plex Sans 3.005, reduced |
| `IBMPlexMono-Regular.ttf` | Monospaced font, `DSIG` table | IBM Plex Mono 2.005, reduced |
| `SourceSans3-Regular.otf` | Static CFF font without Macintosh names | Source Sans 3 3.052, reduced |
| `SourceSans3-It.otf` | Italic CFF font (italic angle -11°) | Source Sans 3 3.052, reduced |
| `SourceSans3.otc` | OpenType collection of CFF fonts, with shared tables | generated from the two files above |
| `SourceSans3VF-Upright.otf` | Variable CFF2 font | Source Sans 3 3.052, reduced |
| `SourceSans3VF-Upright.ttf` | Variable TrueType font (`fvar`, `gvar`, `STAT`, `avar`, `HVAR`) | Source Sans 3 3.052, reduced |
| `TestSymbol.ttf` | Symbol font: only a (3, 0) `cmap` subtable | generated |
| `TestVF.ttf` | Minimal variable TrueType font | hand-made |

"Reduced" fonts keep only the Windows-1252 characters (with their layout features, hinting, glyph
names and all names), so that the repository stays small. `tools/build_test_fixtures.py` builds
every file except the IBM Plex Sans Regular fonts and `TestVF.ttf`; its docstring says where to
download the sources.

The IBM Plex and Source Sans fonts are licensed under the SIL Open Font License 1.1: see
`license-IBM-Plex.txt` and `license-Source-Sans.txt`.
