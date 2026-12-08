"""Font operations moved from the CLI commands into the library."""

from pathlib import Path

from foundrytools_cli.lib import Font
from foundrytools_cli.lib.app import fix_legacy_accents, recalc_caret_offset


def test_recalc_caret_offset_keeps_web_flavor(otf_path: Path) -> None:
    with Font(otf_path) as font:
        font.to_woff2()
        offset = recalc_caret_offset.run(font)
        assert font.is_woff2
        assert font.t_hhea.caret_offset == offset


def test_legacy_accents_removed_from_gdef_marks(ttf_path: Path) -> None:
    with Font(ttf_path) as font:
        acute = font.ttfont.getBestCmap()[0x00B4]
        gdef = font.ttfont["GDEF"].table
        gdef.GlyphClassDef.classDefs[acute] = 3

        assert fix_legacy_accents.run(font) == {acute}
        assert acute not in gdef.GlyphClassDef.classDefs
        assert fix_legacy_accents.run(font) == set()
        assert fix_legacy_accents.zero_width_legacy_accents(font) == []
