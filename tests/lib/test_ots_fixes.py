"""Fixes of the values that the OpenType Sanitizer (OTS) silently changes."""

import shutil
from io import BytesIO
from pathlib import Path

import pytest
from fontTools.ttLib import TTFont

from foundrytools_cli.lib import Font
from foundrytools_cli.lib.operations import get_operation

FIXTURES = Path(__file__).parent.parent / "fixtures" / "fonts"


def _font(name: str, tmp_path: Path) -> Font:
    path = tmp_path / name
    shutil.copy(FIXTURES / name, path)
    return Font(path)


def _reload(font: Font) -> TTFont:
    buffer = BytesIO()
    font.ttfont.save(buffer)
    buffer.seek(0)
    return TTFont(buffer)


def test_fs_selection_copies_bold_and_italic_to_mac_style(tmp_path: Path) -> None:
    font = _font("IBMPlexSans-Bold.ttf", tmp_path)
    os2, head = font.ttfont["OS/2"], font.ttfont["head"]
    assert os2.fsSelection & (1 << 5)
    head.macStyle = 0b10  # italic, not bold: the opposite of fsSelection

    result = get_operation("fix.fs-selection")(font)

    assert result.modified
    assert _reload(font)["head"].macStyle == 0b01
    assert [m.text for m in result.messages] == ["head.macStyle"]


def test_fs_selection_copies_underscore_and_outlined_to_mac_style(tmp_path: Path) -> None:
    font = _font("IBMPlexSans-Regular.ttf", tmp_path)
    os2, head = font.ttfont["OS/2"], font.ttfont["head"]
    os2.fsSelection |= 1 << 1  # UNDERSCORE
    head.macStyle = (1 << 3) | (1 << 4)  # OUTLINE, which fsSelection lacks, and SHADOW

    result = get_operation("fix.fs-selection")(font)

    assert result.modified
    # Underline set, outline cleared; shadow has no fsSelection counterpart and is kept.
    assert _reload(font)["head"].macStyle == (1 << 2) | (1 << 4)
    assert [m.text for m in result.messages] == ["head.macStyle"]


def test_fs_selection_clears_bits_undefined_for_the_table_version(tmp_path: Path) -> None:
    font = _font("IBMPlexSans-Regular.ttf", tmp_path)
    os2, head = font.ttfont["OS/2"], font.ttfont["head"]
    os2.version = 3
    os2.fsSelection |= (1 << 7) | (1 << 8) | (1 << 9) | (1 << 12)
    head.macStyle |= 1 << 9

    assert get_operation("fix.fs-selection")(font).modified

    saved = _reload(font)
    # Bit 7 (USE_TYPO_METRICS) is kept, like the OpenType Sanitizer does.
    assert saved["OS/2"].fsSelection == (1 << 6) | (1 << 7)
    assert saved["head"].macStyle == 0


def test_fs_selection_keeps_bits_8_and_9_in_version_4(tmp_path: Path) -> None:
    font = _font("IBMPlexSans-Regular.ttf", tmp_path)
    os2 = font.ttfont["OS/2"]
    assert os2.version >= 4
    os2.fsSelection |= 1 << 8
    before = os2.fsSelection

    assert not get_operation("fix.fs-selection")(font).modified
    assert os2.fsSelection == before


def test_invalid_values_no_change_on_valid_fonts(tmp_path: Path) -> None:
    for name in ("IBMPlexSans-Regular.ttf", "SourceSans3-Regular.otf", "SourceSans3VF-Upright.ttf"):
        assert not get_operation("fix.invalid-values")(_font(name, tmp_path)).modified


def test_invalid_values_limits_and_negative_values(tmp_path: Path) -> None:
    font = _font("IBMPlexSans-Regular.ttf", tmp_path)
    os2, hhea = font.ttfont["OS/2"], font.ttfont["hhea"]
    os2.usWeightClass = 1200
    os2.usWidthClass = 0
    os2.sTypoLineGap = -20
    os2.sxHeight = -1
    os2.sCapHeight = -700
    hhea.lineGap = -5

    result = get_operation("fix.invalid-values")(font)

    assert result.modified
    saved = _reload(font)
    assert saved["OS/2"].usWeightClass == 1000
    assert saved["OS/2"].usWidthClass == 1
    assert saved["OS/2"].sTypoLineGap == 0
    assert saved["OS/2"].sxHeight == 0
    assert saved["OS/2"].sCapHeight == 0
    assert saved["hhea"].lineGap == 0
    assert len(result.messages) == 6


@pytest.mark.parametrize(
    ("fs_type", "expected"),
    [
        (0x2 | 0x4, 0x4),  # Restricted + Preview & Print: Preview & Print applies
        (0x2 | 0x8, 0x8),
        (0x4 | 0x8 | 0x100, 0x8 | 0x100),  # No subsetting (bit 8) is kept
        (0x8 | 0x1 | 0x10 | 0x8000, 0x8),  # reserved bits are cleared
        (0x0, 0x0),
        (0x2 | 0x200, 0x2 | 0x200),
    ],
)
def test_invalid_values_fs_type(tmp_path: Path, fs_type: int, expected: int) -> None:
    font = _font("IBMPlexSans-Regular.ttf", tmp_path)
    font.ttfont["OS/2"].fsType = fs_type

    result = get_operation("fix.invalid-values")(font)

    assert font.ttfont["OS/2"].fsType == expected
    assert result.modified == (fs_type != expected)
