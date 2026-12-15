import logging
from pathlib import Path

import pytest

from foundrytools_cli.lib import Font
from foundrytools_cli.lib.constants import (
    T_CFF,
    T_CMAP,
    T_HEAD,
    T_HHEA,
    T_HMTX,
    T_NAME,
    T_OS_2,
    T_POST,
)
from foundrytools_cli.lib.core.tables.default import deep_equal

FONTS = Path(__file__).parent.parent / "fixtures" / "fonts"
OTF = FONTS / "IBMPlexSans-Regular.otf"
TTF = FONTS / "IBMPlexSans-Regular.ttf"

SNAPSHOT_TABLES = ("t_cmap", "t_head", "t_hhea", "t_hmtx", "t_name", "t_os_2", "t_post")


@pytest.mark.parametrize("path", [OTF, TTF])
def test_fresh_font_is_not_modified(path: Path) -> None:
    font = Font(path)
    for attr in SNAPSHOT_TABLES:
        assert not getattr(font, attr).is_modified, attr
    if font.is_ps:
        assert not font.t_cff_.is_modified
    else:
        assert not font.t_glyf.is_modified
    assert not font.is_modified


def test_snapshot_tables_detect_changes() -> None:
    font = Font(OTF)
    font.t_post.italic_angle = font.t_post.italic_angle - 1
    assert font.t_post.is_modified
    assert font.is_modified


def test_reverting_a_change_is_not_a_modification() -> None:
    font = Font(OTF)
    old = font.t_hhea.ascent
    font.t_hhea.ascent = old + 10
    assert font.t_hhea.is_modified
    font.t_hhea.ascent = old
    assert not font.t_hhea.is_modified
    assert not font.is_modified


def test_name_records_order_is_ignored() -> None:
    font = Font(OTF)
    font.t_name.table.names.reverse()
    assert not font.t_name.is_modified


def test_name_change_is_detected() -> None:
    font = Font(OTF)
    font.t_name.set_name(name_id=1, name_string="Changed", platform_id=3)
    assert font.t_name.is_modified


def test_cmap_change_is_detected() -> None:
    font = Font(TTF)
    for subtable in font.t_cmap.table.tables:
        subtable.cmap.pop(0x41, None)
    assert font.t_cmap.is_modified


def test_style_flags_do_not_warn(caplog: pytest.LogCaptureFixture) -> None:
    font = Font(OTF)
    with caplog.at_level(logging.WARNING, logger="fontTools"):
        font.flags.is_italic = True
        assert font.t_os_2.is_modified
        assert font.t_head.is_modified
        assert font.is_modified
    assert not [r for r in caplog.records if "macStyle" in r.getMessage()]


def test_heavy_tables_use_the_dirty_flag() -> None:
    font = Font(OTF)
    # A direct change is not seen until the table is flagged.
    font.t_cff_.top_dict.isFixedPitch = not font.t_cff_.top_dict.isFixedPitch
    assert not font.t_cff_.is_modified
    font.t_cff_.mark_modified()
    assert font.t_cff_.is_modified
    assert font.is_modified


def test_cff_names_report_real_changes() -> None:
    font = Font(OTF)
    full_name = font.t_cff_.top_dict.FullName
    assert not font.t_cff_.set_names(fontNames=None, FullName=full_name)
    assert not font.t_cff_.is_modified
    assert not font.t_cff_.find_replace("NotInTheNames", "X")
    assert not font.t_cff_.is_modified
    assert font.t_cff_.set_names(fontNames=None, FullName="Other Name")
    assert font.t_cff_.is_modified
    assert font.t_cff_.table.cff.fontNames[0] != "None"


def test_cff_del_names() -> None:
    font = Font(OTF)
    assert not font.t_cff_.del_names(UniqueID=True)
    assert font.t_cff_.del_names(Notice=True)
    assert font.t_cff_.is_modified


def test_state_survives_reload() -> None:
    font = Font(OTF)
    font.t_post.italic_angle = -12
    font.reload()
    assert not font.t_post.is_modified  # new wrapper, new snapshot
    assert font.is_modified


def test_reload_alone_is_not_a_modification() -> None:
    font = Font(OTF)
    _ = font.t_head
    font.reload()
    assert not font.is_modified


def test_replacing_ttfont_drops_stale_wrappers() -> None:
    font = Font(OTF)
    old_cff = font.t_cff_
    other = Font(OTF)
    font.ttfont = other.ttfont
    assert font.t_cff_ is not old_cff
    assert font.t_cff_.table is other.ttfont[T_CFF]
    assert font.is_modified


def test_subroutinize_marks_font() -> None:
    font = Font(OTF)
    old_cff = font.t_cff_
    font.desubroutinize()
    assert font.is_modified
    assert font.t_cff_ is not old_cff


def test_del_table_removes_loaded_table(tmp_path: Path) -> None:
    font = Font(OTF)
    _ = font.t_post.table
    assert font.del_table(T_POST)
    assert font.is_modified
    out = tmp_path / "out.otf"
    font.save(out)
    assert T_POST not in Font(out).ttfont


def test_glyf_methods_mark_table() -> None:
    font = Font(TTF)
    if font.t_glyf.decompose_all():
        assert font.t_glyf.is_modified
    else:
        assert not font.t_glyf.is_modified


@pytest.mark.parametrize("tag", [T_CMAP, T_HEAD, T_HHEA, T_HMTX, T_NAME, T_OS_2, T_POST])
def test_snapshot_is_a_copy(tag: str) -> None:
    font = Font(TTF)
    table = font.ttfont[tag]
    assert deep_equal(table, table)


def test_deep_equal() -> None:
    class Obj:
        def __init__(self, value: int) -> None:
            self.value = value

    assert deep_equal(Obj(1), Obj(1))
    assert not deep_equal(Obj(1), Obj(2))
    assert deep_equal({"a": [Obj(1)]}, {"a": [Obj(1)]})
    assert not deep_equal([1], (1,))


def test_cff_del_names_after_read(tmp_path: Path) -> None:
    font = Font(OTF)
    assert font.t_cff_.top_dict.Notice
    assert font.t_cff_.del_names(Notice=True)
    out = tmp_path / "out.otf"
    font.save(out)
    assert getattr(Font(out).t_cff_.top_dict, "Notice", None) is None


def test_reading_the_glyph_order_is_not_a_modification() -> None:
    # A format 2 ``post`` table keeps its decompiled glyph names in ``glyphOrder`` until
    # ``TTFont.getGlyphOrder()`` takes them and deletes the attribute. Reading the glyphs after the
    # wrapper took its snapshot made ``post`` look modified, so a fix run after another one (for
    # example ``fix monospace`` after ``fix italic-angle``) saved a font that had not changed.
    font = Font(TTF)
    assert font.ttfont[T_POST].formatType == 2.0
    post = font.t_post
    assert hasattr(post.table, "glyphOrder")
    font.ttfont.getGlyphSet()
    assert not hasattr(post.table, "glyphOrder")
    assert not post.is_modified
    post.fixed_pitch = True
    assert post.is_modified


@pytest.mark.parametrize("path", [OTF, TTF])
def test_italic_angle_then_monospace_changes_nothing(path: Path) -> None:
    from foundrytools_cli.lib.operations import get_operation

    font = Font(path)
    for op_id in ("fix.italic-angle", "fix.monospace"):
        op = get_operation(op_id)
        assert not op.run(font, **op.bind()).modified, op_id
