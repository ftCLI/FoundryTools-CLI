from pathlib import Path

from fontTools.ttLib import newTable
from fontTools.ttLib.tables import otTables

from foundrytools_cli.lib import Font


def test_keep_platforms_counts_and_marks_modified(ttf_path: Path) -> None:
    with Font(ttf_path) as font:
        font.ttfont["name"].setName("Mac", 1, 1, 0, 0)
        assert font.t_name.keep_platforms([3]) >= 1
        assert {r.platformID for r in font.t_name.table.names} == {3}
        assert font.t_name.is_modified
        assert font.t_name.keep_platforms([3]) == 0


def test_gsub_feature_tags_without_feature_list(ttf_path: Path) -> None:
    with Font(ttf_path) as font:
        gsub = newTable("GSUB")
        gsub.table = otTables.GSUB()
        gsub.table.Version = 0x00010000
        gsub.table.ScriptList = None
        gsub.table.FeatureList = None
        gsub.table.LookupList = None
        font.ttfont["GSUB"] = gsub
        assert font.t_gsub.get_feature_tags() == set()


def test_cff_has_hints(otf_path: Path) -> None:
    with Font(otf_path) as font:
        assert font.t_cff_.has_hints()
        font.t_cff_.remove_hinting()
        assert not font.t_cff_.has_hints()


def test_set_monospaced_panose(ttf_path: Path) -> None:
    with Font(ttf_path) as font:
        font.t_os_2.set_monospaced_panose()
        assert font.t_os_2.table.panose.bFamilyType == 2
        assert font.t_os_2.table.panose.bProportion == 9
