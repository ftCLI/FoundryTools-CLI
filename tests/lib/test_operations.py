import copy
import shutil
from pathlib import Path

import pytest
from fontTools.ttLib.tables._g_l_y_f import flagOverlapSimple

from foundrytools_cli.lib import Font
from foundrytools_cli.lib.operations import (
    Level,
    Message,
    Operation,
    OperationError,
    OperationResult,
    Param,
    all_operations,
    get_operation,
    register,
)


def test_param_check() -> None:
    assert Param("n", int, min=0, max=3).check(2) == 2
    assert Param("x", float).check(2) == 2.0
    assert isinstance(Param("x", float).check(2), float)
    assert Param("x", int).check(None) is None
    with pytest.raises(OperationError, match="required"):
        Param("x", int, required=True).check(None)
    with pytest.raises(OperationError, match="expected int"):
        Param("x", int).check(True)
    with pytest.raises(OperationError, match="expected bool"):
        Param("x", bool).check(1)
    with pytest.raises(OperationError, match="expected str"):
        Param("x", str).check(1)
    with pytest.raises(OperationError, match="less than"):
        Param("n", int, min=0).check(-1)
    with pytest.raises(OperationError, match="greater than"):
        Param("n", float, max=1).check(1.5)
    with pytest.raises(OperationError, match="not one of a, b"):
        Param("s", str, choices=("a", "b")).check("c")


def test_param_cli_flags() -> None:
    assert Param("min_slant", float).cli_flags == ("--min-slant",)
    assert Param("mode", str, flags=("-m", "--mode")).cli_flags == ("-m", "--mode")


def _echo(font: Font, size: int, name: str) -> OperationResult:
    result = OperationResult(modified=size > 0)
    result.info(f"{name} {size}")
    return result


ECHO = Operation(
    id="test.echo",
    run=_echo,
    description="Echo the parameters.",
    params=(Param("size", int, default=1, min=0), Param("name", str, default="x")),
)


def test_bind_and_call(fonts_dir: Path) -> None:
    assert ECHO.bind() == {"size": 1, "name": "x"}
    assert ECHO.bind(size=3) == {"size": 3, "name": "x"}
    with pytest.raises(OperationError, match="test.echo: unknown parameter"):
        ECHO.bind(colour="red")
    with pytest.raises(OperationError, match="test.echo: size"):
        ECHO.bind(size=-1)
    with Font(fonts_dir / "IBMPlexSans-Regular.ttf") as font:
        result = ECHO(font, size=0, name="y")
    assert not result.modified
    assert result.messages == [Message(Level.INFO, "y 0")]
    assert ECHO.group == "test" and ECHO.name == "echo"


def test_result_messages() -> None:
    result = OperationResult()
    result.warning("Glyphs", ["a", "b"])
    assert str(result.messages[0]) == "Glyphs: a, b"
    assert not result.failed
    result.error("Broken")
    assert result.failed


def test_applicability(fonts_dir: Path) -> None:
    tt_only = Operation(id="t.tt", run=_echo, truetype_only=True)
    static_only = Operation(id="t.st", run=_echo, static_only=True)
    assert tt_only.finder_filter().filter_out_ps
    assert static_only.finder_filter().filter_out_variable
    with Font(fonts_dir / "IBMPlexSans-Regular.otf") as font:
        assert tt_only.not_applicable_reason(font) == "TrueType fonts only"
        assert static_only.not_applicable_reason(font) is None
    with Font(fonts_dir / "TestVF.ttf") as font:
        assert tt_only.not_applicable_reason(font) is None
        assert static_only.not_applicable_reason(font) == "static fonts only"


def test_registry() -> None:
    ids = [op.id for op in all_operations("fix")]
    assert "fix.duplicate-components" in ids and "fix.overlaps-bit" in ids
    assert ids == sorted(ids)
    overlaps_bit = get_operation("fix.overlaps-bit")
    assert overlaps_bit.params[0].name == "mode"
    assert overlaps_bit.description.strip().startswith("Set the overlap flag")  # the docstring
    with pytest.raises(OperationError, match="Unknown operation"):
        get_operation("fix.nothing")
    with pytest.raises(OperationError, match="already registered"):
        register(get_operation("fix.overlaps-bit"))


@pytest.fixture
def damaged_font(tmp_path: Path, fonts_dir: Path) -> Path:
    """A TrueType font with three duplicate components and the overlap flag on every contour."""
    file = tmp_path / "Damaged.ttf"
    shutil.copy(fonts_dir / "IBMPlexSans-Regular.ttf", file)
    with Font(file) as font:
        glyf = font.ttfont["glyf"]
        added = 0
        for name in font.ttfont.getGlyphOrder():
            glyph = glyf[name]
            if glyph.isComposite() and added < 3:
                glyph.components.append(copy.deepcopy(glyph.components[0]))
                added += 1
            elif glyph.numberOfContours > 0:
                glyph.flags[0] |= flagOverlapSimple
        font.save(file)
    return file


def test_fix_operations(damaged_font: Path) -> None:
    with Font(damaged_font) as font:
        result = get_operation("fix.duplicate-components")(font)
        assert result.modified
        (message,) = result.messages
        assert message.text == "Removed duplicate components from" and len(message.items) == 3

        # The duplicates were the only overlaps: now nothing to set, and every flag to clear.
        assert not get_operation("fix.overlaps-bit")(font, mode="set").modified
        result = get_operation("fix.overlaps-bit")(font, mode="clear")
        assert result.modified
        (message,) = result.messages
        assert message.text.startswith("Overlap flag cleared on ")

        with pytest.raises(OperationError):
            get_operation("fix.overlaps-bit")(font, mode="toggle")


def test_checked_value_messages() -> None:
    result = OperationResult()
    result.info("italic_angle", old="-12.0", new="0.0")
    result.info("is_italic", old="False")
    assert [str(m) for m in result.messages] == [
        "italic_angle: -12.0 -> 0.0",
        "is_italic: False -> OK",
    ]


FIX_IDS = [
    "fix.control-chars",
    "fix.duplicate-components",
    "fix.empty-notdef",
    "fix.fs-selection",
    "fix.integer-ppem-if-hinted",
    "fix.italic-angle",
    "fix.kern-table",
    "fix.legacy-accents",
    "fix.monospace",
    "fix.nbsp-missing",
    "fix.nbsp-width",
    "fix.nested-components",
    "fix.overlaps-bit",
    "fix.transformed-components",
    "fix.unhinted-gasp",
    "fix.unreachable-glyphs",
    "fix.unwanted-tables",
    "fix.weight-class",
]


def test_fix_catalog(fonts_dir: Path) -> None:
    # vertical-metrics works on whole families: it is not a single-font operation.
    assert [op.id for op in all_operations("fix")] == FIX_IDS
    for file in ("IBMPlexSans-Regular.ttf", "IBMPlexSans-Regular.otf", "TestVF.ttf"):
        for operation in all_operations("fix"):
            with Font(fonts_dir / file) as font:
                # TestVF has no "H" to measure the italic angle on: the operation raises.
                skip = file == "TestVF.ttf" and operation.name == "italic-angle"
                if operation.not_applicable_reason(font) is None and not skip:
                    result = operation(font)
                    assert isinstance(result, OperationResult)
                    assert not result.failed, (file, operation.id, result.messages)


def test_fix_warnings(fonts_dir: Path) -> None:
    with Font(fonts_dir / "IBMPlexSans-Regular.otf") as font:
        result = get_operation("fix.empty-notdef")(font)
        assert not result.modified
        assert [str(m) for m in result.messages] == ["The '.notdef' glyph is not empty"]
        result = get_operation("fix.italic-angle")(font, mode=3, min_slant=2)
        assert {m.text for m in result.messages} >= {"is_italic", "italic_angle"}
