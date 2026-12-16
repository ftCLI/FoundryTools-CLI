from pathlib import Path

from fontTools.pens.recordingPen import DecomposingRecordingPen

from foundrytools_cli.lib import Font
from foundrytools_cli.lib.app.otf_fix_hintmasks import fix_charstring_program, run
from foundrytools_cli.lib.operations import get_operation

# A slightly tapered stem (100-180 at the bottom, 100-186 at the top) with two overlapping stem
# hints and a hintmask that switches between them in the middle of the contour.
TAPERED = [
    100, 80, -80, 86, "vstemhm",
    "hintmask", b"\x80",
    100, 0, "rmoveto",
    80, 0, "rlineto",
    "hintmask", b"\x40",
    6, 700, "rlineto",
    -86, 0, "rlineto",
    "endchar",
]  # fmt: skip

# The start point (100, 0) is on the left edge of the first stem (100-180), but the last segment,
# which ends on it, is under the second stem (150-260), that conflicts with the first one.
CLOSING = [
    100, 80, -30, 110, "vstemhm",
    "hintmask", b"\x80",
    100, 0, "rmoveto",
    160, 0, "rlineto",
    "hintmask", b"\x40",
    0, 700, "rlineto",
    -160, -700, "rlineto",
    "endchar",
]  # fmt: skip


def _ops(program: list) -> list:
    return [token for token in program if isinstance(token, (str, bytes))]


def test_tapered_stems_are_merged() -> None:
    program, merged, closed = fix_charstring_program(TAPERED, tolerance=10)
    assert program is not None
    assert merged and not closed
    # One stem covering both, no hint replacement left: plain stem hints, no hintmask.
    assert program[: program.index("vstem") + 1] == [100, 86, "vstem"]
    assert "hintmask" not in program


def test_tapered_stems_not_merged_below_tolerance() -> None:
    assert fix_charstring_program(TAPERED, tolerance=5) == (None, False, False)
    assert fix_charstring_program(TAPERED, tolerance=0) == (None, False, False)


def test_start_mask_restored_before_closing_segment() -> None:
    program, merged, closed = fix_charstring_program(CLOSING, tolerance=10)
    assert program is not None
    assert closed and not merged
    ops = _ops(program)
    # The first stem is active again before the last segment.
    assert ops[-4:] == ["hintmask", b"\x80", "rlineto", "endchar"]
    assert ops.count("hintmask") == 3


def test_merge_skipped_when_it_conflicts() -> None:
    # Stems 100-180 and 100-186 would merge, but the merged stem would overlap 183-250, which is
    # active in the same hintmask as 100-180.
    program = [
        100, 80, -80, 86, -3, 67, "vstemhm",
        "hintmask", b"\xa0",
        100, 0, "rmoveto",
        150, 0, "rlineto",
        "hintmask", b"\x40",
        -64, 700, "rlineto",
        -86, 0, "rlineto",
        "endchar",
    ]  # fmt: skip
    fixed, merged, _ = fix_charstring_program(program, tolerance=10)
    assert not merged
    assert fixed is None or "vstemhm" in fixed


def test_program_without_hintmasks_is_unchanged() -> None:
    program = [100, 80, "vstem", 100, 0, "rmoveto", 80, 0, 0, 700, -80, 0, "rlineto", "endchar"]
    assert fix_charstring_program(program) == (None, False, False)


def _outlines(font: Font) -> dict:
    glyph_set = font.ttfont.getGlyphSet()
    outlines = {}
    for name in glyph_set:
        pen = DecomposingRecordingPen(glyph_set)
        glyph_set[name].draw(pen)
        outlines[name] = (pen.value, glyph_set[name].width)
    return outlines


def test_run_on_autohinted_font(fonts_dir: Path) -> None:
    font = Font(fonts_dir / "SourceSans3-Regular.otf")
    before = _outlines(font)
    operation = get_operation("otf.autohint")
    result = operation.run(
        font,
        allow_changes=False,
        allow_no_blues=False,
        decimal=False,
        no_flex=False,
        no_hint_sub=False,
        fix_hintmasks=True,
        subroutinize=False,
    )
    assert result.modified
    font.reload()
    assert _outlines(font) == before
    # A second run finds nothing to fix.
    assert not run(font).modified


def test_run_on_unhinted_font_is_noop(otf_path: Path) -> None:
    font = Font(otf_path)
    font.t_cff_.remove_hinting()
    assert not run(font).modified
