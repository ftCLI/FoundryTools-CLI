"""Conversion behaviour ported from Fontvertx."""

from pathlib import Path

import pytest
from fontTools.ttLib import TTFont

from foundrytools_cli.lib import Font
from foundrytools_cli.lib.app import ttf_autohint, var2static
from foundrytools_cli.lib.core.font import FontConversionError
from foundrytools_cli.lib.outlines.otf_builder import _build_font_info_dict


def test_postscript_name_is_created_only_when_missing(ttf_path: Path) -> None:
    with Font(ttf_path) as font:
        font.ttfont["name"].removeNames(nameID=6)
        font.ensure_postscript_name()
        assert font.ttfont["name"].getDebugName(6) == "IBMPlexSans-Regular"

        font.ttfont["name"].setName("Custom-PS", 6, 3, 1, 0x409)
        font.ensure_postscript_name()
        assert font.ttfont["name"].getDebugName(6) == "Custom-PS"


def test_scale_upm_validates_bounds(ttf_path: Path) -> None:
    with Font(ttf_path) as font:
        for value in (15, 16385):
            with pytest.raises(ValueError, match="range 16 to 16384"):
                font.scale_upm(value)


def test_to_otf_renames_first_glyph_to_notdef(ttf_path: Path) -> None:
    with Font(ttf_path) as font:
        ttfont = font.ttfont
        order = ttfont.getGlyphOrder()
        old = order[0]
        glyf = ttfont["glyf"]
        glyf.glyphs["uniE000"] = glyf.glyphs.pop(old)
        ttfont["hmtx"].metrics["uniE000"] = ttfont["hmtx"].metrics.pop(old)
        ttfont.setGlyphOrder(["uniE000", *order[1:]])
        glyf.glyphOrder = ttfont.getGlyphOrder()

        font.to_otf()

        assert font.ttfont.getGlyphOrder()[0] == ".notdef"


def test_to_otf_builds_missing_postscript_name(ttf_path: Path) -> None:
    with Font(ttf_path) as font:
        font.ttfont["name"].removeNames(nameID=6)
        font.to_otf()
        assert font.ttfont["CFF "].cff.fontNames == ["IBMPlexSans-Regular"]


@pytest.mark.parametrize("simplify", [0, 2])
def test_to_otf_and_back_to_ttf(ttf_path: Path, tmp_path: Path, simplify: int) -> None:
    with Font(ttf_path) as font:
        glyph_count = len(font.ttfont.getGlyphOrder())
        font.to_otf(simplify=simplify)

        assert font.is_ps
        assert font.get_file_ext() == ".otf"
        with pytest.raises(FontConversionError, match="already a PostScript"):
            font.to_otf()

        out = tmp_path / "out.otf"
        font.save(out)
        with TTFont(out) as reloaded:
            assert len(reloaded.getGlyphOrder()) == glyph_count
            reloaded["CFF "].cff.topDictIndex[0].CharStrings["A"].decompile()

        font.to_ttf()
        assert font.is_tt
        assert font.get_file_ext() == ".ttf"


def test_simplify_reduces_or_keeps_the_number_of_nodes(fonts_dir: Path) -> None:
    def total_ops(simplify: int) -> int:
        with Font(fonts_dir / "IBMPlexSans-Regular.ttf") as font:
            font.to_otf(simplify=simplify)
            charstrings = font.ttfont["CFF "].cff.topDictIndex[0].CharStrings
            total = 0
            for name in font.ttfont.getGlyphOrder():
                charstring = charstrings[name]
                charstring.decompile()
                total += len(charstring.program)
            return total

    assert total_ops(2) <= total_ops(0)


def test_cff_version_keeps_three_decimals(ttf_path: Path) -> None:
    with Font(ttf_path) as font:
        font.ttfont["head"].fontRevision = 1.010
        assert _build_font_info_dict(font.ttfont)["version"] == "1.010"


def test_obfuscate_names_updates_cff_names(otf_path: Path) -> None:
    with Font(otf_path) as font:
        family, ps_name = font.obfuscate_names()
        cff = font.ttfont["CFF "].cff
        assert cff.fontNames == [ps_name]
        assert cff.topDictIndex[0].FamilyName == family
        assert "IBM" not in ps_name


def test_obfuscate_names_removes_identifying_names(otf_path: Path) -> None:
    with Font(otf_path) as font:
        legal = {r.nameID for r in font.ttfont["name"].names} - {*range(1, 7), *range(16, 26)}
        font.obfuscate_names()
        ids = {r.nameID for r in font.ttfont["name"].names}
        assert not ids & {*range(1, 7), *range(16, 26)}
        assert ids == legal  # copyright, license... are kept


def test_obfuscate_names_marks_font_modified(otf_path: Path) -> None:
    with Font(otf_path) as font:
        font.obfuscate_names()
        assert font.t_name.is_modified
        assert font.t_cff_.is_modified
        assert font.is_modified


def test_keep_windows_names_and_features(ttf_path: Path) -> None:
    with Font(ttf_path) as font:
        font.ttfont["name"].setName("Mac", 1, 1, 0, 0)
        assert font.t_name.keep_platforms([3]) >= 1
        assert all(r.platformID == 3 for r in font.ttfont["name"].names)
        assert "kern" in font.get_features()
        del font.ttfont["GSUB"]
        del font.ttfont["GPOS"]
        assert font.get_features() == ()


def test_autohint_failure_restores_flavor(ttf_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def boom(**kwargs: object) -> bytes:
        raise RuntimeError("no hinter")

    monkeypatch.setattr(ttf_autohint, "ttfautohint", boom)
    with Font(ttf_path) as font:
        font.to_woff()
        with pytest.raises(ttf_autohint.TTFAutohintError):
            ttf_autohint.run(font)
        assert font.is_woff


def test_var2static_falls_back_to_rebuilt_names(vf_path: Path) -> None:
    with Font(vf_path) as var_font:
        instance = var_font.t_fvar.table.instances[0]
        static_font, file_name = var2static.run(var_font, instance, update_font_names=True)
        assert static_font.is_static
        assert file_name.endswith(".ttf")
        assert static_font.t_name.get_debug_name(6)
