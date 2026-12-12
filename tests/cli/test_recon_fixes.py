"""Fixes found by the bug reconnaissance on real fonts (December 2026)."""

import logging
from io import BytesIO
from pathlib import Path

import pytest
from click.testing import CliRunner, Result
from fontTools.fontBuilder import FontBuilder
from fontTools.pens.t2CharStringPen import T2CharStringPen
from fontTools.ttLib import TTFont

from foundrytools_cli.__main__ import cli
from foundrytools_cli.cli.utils.operations import help_text
from foundrytools_cli.lib import Font


def _invoke(*args: object) -> Result:
    return CliRunner().invoke(cli, [str(a) for a in args])


def _cff2_font(path: Path, empty_notdef: bool = False) -> Path:
    """A small variable font with CFF2 outlines."""
    order = [".notdef", "H", "space"]
    fb = FontBuilder(1000, isTTF=False)
    fb.setupGlyphOrder(order)
    fb.setupCharacterMap({0x48: "H", 0x20: "space"})
    charstrings = {}
    for name in order:
        pen = T2CharStringPen(None, None, CFF2=True)
        if name != "space" and not (empty_notdef and name == ".notdef"):
            pen.moveTo((100, 0))
            pen.lineTo((100, 700))
            pen.lineTo((500, 700))
            pen.lineTo((500, 0))
            pen.closePath()
        charstrings[name] = pen.getCharString()
    fb.setupCFF2(charstrings)
    fb.setupHorizontalMetrics(dict.fromkeys(order, (600, 100)))
    fb.setupHorizontalHeader(ascent=800, descent=-200)
    fb.setupNameTable({"familyName": "Test CFF2", "styleName": "Regular"})
    fb.setupOS2()
    fb.setupPost()
    fb.setupFvar([("wght", 100, 400, 900, "Weight")], [])
    buf = BytesIO()
    fb.font.save(buf)
    path.write_bytes(buf.getvalue())
    return path


@pytest.fixture
def cff2_path(tmp_path: Path) -> Path:
    return _cff2_font(tmp_path / "TestCFF2.otf")


# R1: CFF2 fonts.


def test_font_is_cff(cff2_path: Path, otf_path: Path, ttf_path: Path) -> None:
    with Font(cff2_path) as cff2, Font(otf_path) as otf, Font(ttf_path) as ttf:
        assert cff2.is_ps and not cff2.is_cff
        assert otf.is_ps and otf.is_cff
        assert not ttf.is_cff


@pytest.mark.parametrize(
    "args",
    [
        ("cff", "set-names", "--weight", "Bold"),
        ("cff", "del-names", "--notice"),
        ("cff", "find-replace", "-os", "Test", "-ns", "Best"),
        ("otf", "dehint"),
    ],
)
def test_cff_commands_skip_cff2(cff2_path: Path, tmp_path: Path, args: tuple, log: list) -> None:
    result = _invoke(*args, cff2_path, "-out", tmp_path / "out")
    assert result.exit_code == 0, result.output
    assert any("does not apply" in m for m in log)
    assert not (tmp_path / "out" / cff2_path.name).exists()


def test_cff2_italic_angle_and_font_names(cff2_path: Path, tmp_path: Path) -> None:
    result = _invoke("fix", "italic-angle", cff2_path, "-out", tmp_path / "out")
    assert result.exit_code == 0, result.output
    result = _invoke("print", "font-names", cff2_path)
    assert result.exit_code == 0, result.output


def test_cff2_empty_notdef_is_not_drawn(tmp_path: Path) -> None:
    from foundrytools_cli.lib.app import fix_empty_notdef

    path = _cff2_font(tmp_path / "TestCFF2.otf", empty_notdef=True)
    with Font(path) as font, pytest.raises(NotImplementedError, match="CFF2"):
        fix_empty_notdef.run(font)


# R2: os2 fsselection keeps fsSelection and head.macStyle consistent.


def _style_bits(path: Path) -> tuple[int, int]:
    with TTFont(path) as font:
        return font["OS/2"].fsSelection, font["head"].macStyle


def test_fsselection_italic_bold_regular(otf_path: Path, tmp_path: Path) -> None:
    out = tmp_path / "out"
    assert _invoke("os2", "fsselection", otf_path, "-it", "-out", out).exit_code == 0
    fs_selection, mac_style = _style_bits(out / otf_path.name)
    assert fs_selection & 1 and not fs_selection & (1 << 6)
    assert mac_style & 2
    assert _invoke("os2", "fsselection", out / otf_path.name, "-bd").exit_code == 0
    fs_selection, mac_style = _style_bits(out / otf_path.name)
    assert fs_selection & 1 and fs_selection & (1 << 5) and not fs_selection & (1 << 6)
    assert mac_style == 3
    assert _invoke("os2", "fsselection", out / otf_path.name, "-rg").exit_code == 0
    fs_selection, mac_style = _style_bits(out / otf_path.name)
    assert fs_selection & (1 << 6) and not fs_selection & 0b100001
    assert mac_style == 0


def test_fsselection_outline(otf_path: Path) -> None:
    assert _invoke("os2", "fsselection", otf_path, "-ol").exit_code == 0
    assert _style_bits(otf_path)[0] & (1 << 3)


# R3: Macintosh names are written only if the font has them.


def test_name_build_does_not_add_mac_names(ttf_path: Path) -> None:
    with Font(ttf_path) as font:
        font.t_name.remove_mac_names()
        font.save(ttf_path)
    for command in ("build-full-name", "build-unique-id", "build-version-string"):
        assert _invoke("name", command, ttf_path).exit_code == 0
    assert _invoke("name", "set-name", ttf_path, "-n", 3, "-s", "Test").exit_code == 0
    with TTFont(ttf_path) as font:
        assert not [n for n in font["name"].names if n.platformID == 1]


def test_name_build_updates_existing_mac_names(ttf_path: Path) -> None:
    assert _invoke("name", "set-name", ttf_path, "-n", 4, "-s", "Plex Test").exit_code == 0
    with TTFont(ttf_path) as font:
        assert font["name"].getName(4, 1, 0, 0).toUnicode() == "Plex Test"
        assert font["name"].getName(4, 3, 1, 0x409).toUnicode() == "Plex Test"


# R4: PostScript name and CFF FontName.


def test_build_postscript_name_updates_cff(otf_path: Path) -> None:
    assert _invoke("name", "set-name", otf_path, "-n", 16, "-s", "Plex Test").exit_code == 0
    assert _invoke("name", "build-postscript-name", otf_path).exit_code == 0
    with TTFont(otf_path) as font:
        ps_name = font["name"].getDebugName(6)
        assert ps_name == "PlexTest-Regular"
        assert font["CFF "].cff.fontNames == [ps_name]


def test_find_replace_warns_on_postscript_mismatch(otf_path: Path, log: list) -> None:
    result = _invoke("name", "find-replace", otf_path, "-os", "IBMPlex", "-ns", "Flex")
    assert result.exit_code == 0, result.output
    assert any("CFF FontName" in m for m in log)


# R5: remove-glyphs and GSUB closure.


def test_remove_glyphs_reachable_by_gsub(otf_path: Path, log: list) -> None:
    with TTFont(otf_path) as font:
        assert "a" in font.getGlyphOrder()
    result = _invoke("font", "remove-glyphs", otf_path, "-gn", "a", "-gn", "nosuchglyph")
    assert result.exit_code == 0, result.output
    with TTFont(otf_path) as font:
        assert "a" not in font.getGlyphOrder()
    assert any("not found in the font" in m and "nosuchglyph" in m for m in log)


# R6: fix monospace clears the monospaced metadata of proportional fonts.


def test_fix_monospace_clears_proportional(otf_path: Path) -> None:
    with Font(otf_path) as font:
        font.t_post.fixed_pitch = True
        font.ttfont["OS/2"].panose.bProportion = 9
        font.t_cff_.top_dict.isFixedPitch = True
        font.t_cff_.mark_modified()
        font.save(otf_path)
    assert _invoke("fix", "monospace", otf_path).exit_code == 0
    with TTFont(otf_path) as font:
        assert font["post"].isFixedPitch == 0
        assert font["OS/2"].panose.bProportion == 0
        assert not font["CFF "].cff.topDictIndex[0].isFixedPitch


# R7, R8: TrueType hinting.


def test_ttf_autohint_sets_integer_ppem(ttf_path: Path) -> None:
    with Font(ttf_path) as font:
        font.ttfont["head"].flags &= ~(1 << 3)
        font.save(ttf_path)
    assert _invoke("ttf", "autohint", ttf_path).exit_code == 0
    with TTFont(ttf_path) as font:
        assert font["head"].flags & (1 << 3)


def test_ttf_dehint_max_zones(ttf_path: Path, tmp_path: Path, log: list) -> None:
    out = tmp_path / "out"
    assert _invoke("ttf", "dehint", ttf_path, "-out", out).exit_code == 0
    with TTFont(out / ttf_path.name) as font:
        assert font["maxp"].maxZones == 1
    log.clear()
    assert _invoke("ttf", "dehint", out / ttf_path.name).exit_code == 0
    assert "No changes made" in log


# R9: messages of the library through the ftcli logger.


def test_library_logging_reaches_loguru(log: list) -> None:
    import foundrytools_cli.cli.utils.logger  # noqa: F401

    logging.getLogger("foundrytools_cli.lib.test").info("library <message>")
    assert "library <message>" in log


# R10: italic angle from the glyph of U+0048.


def test_italic_angle_uses_cmap(otf_path: Path) -> None:
    with Font(otf_path) as font:
        font.rename_glyph("H", "H.renamed")
        assert font.calc_italic_angle() == 0.0


# R11: no warnings when there is nothing to fix.


@pytest.mark.parametrize("command", ["empty-notdef", "kern-table"])
def test_nothing_to_fix_is_not_a_warning(otf_path: Path, command: str) -> None:
    from loguru import logger

    levels: list[str] = []
    sink = logger.add(lambda m: levels.append(m.record["level"].name), level=0)
    try:
        assert _invoke("fix", command, otf_path).exit_code == 0
    finally:
        logger.remove(sink)
    assert "WARNING" not in levels


# K1: bullets in the help of the catalog commands.


def test_help_text_bullets() -> None:
    text = help_text(
        """
        Intro line
            continued.

        * First item
          continued.
        * Second item.

        \b
        kept
          as is
        """
    )
    assert text == (
        "Intro line continued.\n\n* First item continued.\n\n* Second item.\n\n\b\nkept\n  as is"
    )
