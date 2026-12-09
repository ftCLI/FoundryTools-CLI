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


def test_remap_name_ids_keeps_languages_together(ttf_path: Path) -> None:
    with Font(ttf_path) as font:
        name = font.t_name.table
        name.names = [n for n in name.names if n.nameID < 256]
        for name_id, text in ((300, "Alt A"), (301, "Alt B")):
            name.setName(text, name_id, 3, 1, 0x409)
            name.setName(f"{text} de", name_id, 3, 1, 0x407)
        assert font.t_name.remap_name_ids() == {300: 256, 301: 257}
        records = sorted((n.nameID, n.langID, n.toUnicode()) for n in name.names if n.nameID >= 256)
        assert records == [
            (256, 0x407, "Alt A de"),
            (256, 0x409, "Alt A"),
            (257, 0x407, "Alt B de"),
            (257, 0x409, "Alt B"),
        ]


def test_gsub_ui_name_ids_of_character_variants(ttf_path: Path) -> None:
    from fontTools.ttLib.tables import otTables

    with Font(ttf_path) as font:
        params = otTables.FeatureParamsCharacterVariants()
        params.Format = 0
        params.FeatUILabelNameID = 300
        params.FeatUITooltipTextNameID = 0
        params.SampleTextNameID = 0
        params.NumNamedParameters = 2
        params.FirstParamUILabelNameID = 302
        params.CharCount = 0
        params.Character = []
        font.t_gsub.table.table.FeatureList.FeatureRecord[0].Feature.FeatureParams = params
        assert {300, 302, 303} <= font.t_gsub.get_ui_name_ids()
        font.t_gsub.remap_ui_name_ids({300: 256, 302: 257, 303: 258})
        assert (params.FeatUILabelNameID, params.FirstParamUILabelNameID) == (256, 257)
