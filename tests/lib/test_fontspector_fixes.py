"""The fixes ported from the Fontspector hotfixes: unwanted tables, control characters, weight
class of variable fonts, gasp of unhinted fonts, and no dummy DSIG from ttf2otf."""

import shutil
from io import BytesIO
from pathlib import Path

from fontTools.ttLib import TTFont, newTable
from fontTools.ttLib.tables import ttProgram

from foundrytools_cli.lib import Font
from foundrytools_cli.lib.app import ttf_dehint
from foundrytools_cli.lib.app.fix_unhinted_gasp import DROPOUT_CONTROL_ASSEMBLY
from foundrytools_cli.lib.operations import get_operation

FIXTURES = Path(__file__).parent.parent / "fixtures" / "fonts"


def _reload(font: Font) -> TTFont:
    buffer = BytesIO()
    font.ttfont.save(buffer)
    buffer.seek(0)
    return TTFont(buffer)


def _font(name: str, tmp_path: Path) -> Font:
    path = tmp_path / name
    shutil.copy(FIXTURES / name, path)
    return Font(path)


def test_unwanted_tables_removes_all_groups(tmp_path: Path) -> None:
    font = _font("IBMPlexMono-Regular.ttf", tmp_path)  # has a DSIG table
    for tag in ("FFTM", "TSI1", "morx"):
        table = newTable(tag)
        table.data = b"\0\0\0\0"
        font.ttfont[tag] = table

    result = get_operation("fix.unwanted-tables")(font)

    assert result.modified
    assert set(result.messages[0].items) == {
        "DSIG (digital signature, deprecated and invalid after any edit)",
        "FFTM (FontForge timestamps)",
        "TSI1 (VTT source data)",
        "morx (Apple AAT table)",
    }
    saved = _reload(font)
    assert not {"DSIG", "FFTM", "TSI1", "morx"} & set(saved.keys())
    assert "glyf" in saved


def test_unwanted_tables_no_change(tmp_path: Path) -> None:
    font = _font("IBMPlexSans-Bold.ttf", tmp_path)
    assert not get_operation("fix.unwanted-tables")(font).modified
    assert not font.is_modified


def test_control_chars(tmp_path: Path) -> None:
    font = _font("IBMPlexSans-Bold.ttf", tmp_path)
    for subtable in font.ttfont["cmap"].tables:
        if subtable.format != 14:
            subtable.cmap.update({0x00: "space", 0x01: "A", 0x0D: "space", 0x1F: "B"})

    result = get_operation("fix.control-chars")(font)

    assert result.modified
    assert result.messages[0].items == ("U+0001 (A)", "U+001F (B)")
    for subtable in _reload(font)["cmap"].tables:
        if subtable.format != 14:
            assert 0x01 not in subtable.cmap and 0x1F not in subtable.cmap
            assert subtable.cmap[0x0D] == "space" and subtable.cmap[0x00] == "space"
            assert subtable.cmap[0x41] == "A"


def test_weight_class_from_fvar(tmp_path: Path) -> None:
    font = _font("SourceSans3VF-Upright.ttf", tmp_path)
    operation = get_operation("fix.weight-class")
    assert operation.not_applicable_reason(font) is None
    default = next(a.defaultValue for a in font.ttfont["fvar"].axes if a.axisTag == "wght")
    assert not operation(font).modified

    font.t_os_2.weight_class = 700
    result = operation(font)
    assert result.modified
    assert _reload(font)["OS/2"].usWeightClass == round(default)


def test_weight_class_skips_static_fonts(tmp_path: Path) -> None:
    font = _font("IBMPlexSans-Bold.ttf", tmp_path)
    assert get_operation("fix.weight-class").not_applicable_reason(font) is not None


def test_unhinted_gasp(tmp_path: Path) -> None:
    font = _font("SourceSans3VF-Upright.ttf", tmp_path)  # unhinted, no gasp
    operation = get_operation("fix.unhinted-gasp")

    result = operation(font, dropout_control=False)
    assert result.modified
    saved = _reload(font)
    assert saved["gasp"].gaspRange == {0xFFFF: 0x0F}
    assert "prep" not in saved

    font = Font(BytesIO(_to_bytes(saved)))
    assert not operation(font, dropout_control=False).modified
    result = operation(font, dropout_control=True)
    assert result.modified
    program = ttProgram.Program()
    program.fromAssembly(DROPOUT_CONTROL_ASSEMBLY)
    assert _reload(font)["prep"].program.getBytecode() == program.getBytecode()
    assert not operation(font, dropout_control=True).modified


def test_unhinted_gasp_skips_hinted_fonts(tmp_path: Path) -> None:
    font = _font("IBMPlexSans-Bold.ttf", tmp_path)
    assert "fpgm" in font.ttfont
    gasp = dict(font.ttfont["gasp"].gaspRange)
    assert not get_operation("fix.unhinted-gasp")(font, dropout_control=True).modified
    assert font.ttfont["gasp"].gaspRange == gasp


def test_dehint_writes_unhinted_gasp(tmp_path: Path) -> None:
    font = _font("IBMPlexSans-Bold.ttf", tmp_path)
    assert ttf_dehint.run(font)
    saved = _reload(font)
    assert saved["gasp"].gaspRange == {0xFFFF: 0x0F}
    assert "fpgm" not in saved


def test_ttf2otf_adds_no_dsig(tmp_path: Path) -> None:
    font = _font("IBMPlexSans-Bold.ttf", tmp_path)
    assert "DSIG" not in font.ttfont
    font.to_otf()
    assert "DSIG" not in _reload(font)


def test_ttf2otf_keeps_existing_dsig(tmp_path: Path) -> None:
    font = _font("IBMPlexMono-Regular.ttf", tmp_path)
    dsig = font.ttfont["DSIG"].compile(font.ttfont)
    font.to_otf()
    saved = _reload(font)
    assert saved["DSIG"].compile(saved) == dsig


def _to_bytes(ttfont: TTFont) -> bytes:
    buffer = BytesIO()
    ttfont.save(buffer)
    return buffer.getvalue()
