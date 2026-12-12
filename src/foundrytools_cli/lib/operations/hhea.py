"""The operations of the ``ftcli hhea`` commands."""

from foundrytools_cli.lib.core.font import Font
from foundrytools_cli.lib.operations import Operation, OperationResult, Param, register

# The description of each operation is the docstring of the function that runs it.

_SET_ATTRS_PARAMS = (
    Param("ascent", int, flags=("--ascent",), help="Sets the ``ascent`` value."),
    Param("descent", int, flags=("--descent",), help="Sets the ``descent`` value."),
    Param("line_gap", int, flags=("--line-gap",), help="Sets the ``lineGap`` value."),
    Param("caret_slope_rise", int, flags=("--rise",), help="Sets the ``caretSlopeRise`` value."),
    Param("caret_slope_run", int, flags=("--run",), help="Sets the ``caretSlopeRun`` value."),
    Param("caret_offset", int, flags=("--offset",), help="Sets the ``caretOffset`` value."),
)


def _set_attrs(font: Font, **values: int | None) -> OperationResult:
    """Sets miscellaneous attributes of the 'hhea' table."""
    result = OperationResult()
    for attr, value in values.items():
        if value is not None:
            try:
                setattr(font.t_hhea, attr, value)
            except (ValueError, AttributeError) as e:
                result.warning(f"Error setting {attr} to {value}: {e}")
    result.modified = font.t_hhea.is_modified
    return result


def _recalc_caret_offset(font: Font) -> OperationResult:
    """Recalculates the ``caretOffset`` field of the ``hhea`` table."""
    result = OperationResult()
    current_offset = font.t_hhea.caret_offset
    calculated_offset = font.t_hhea.calc_caret_offset()
    font.t_hhea.caret_offset = calculated_offset
    if current_offset != calculated_offset:
        result.info(f"Recalculated caret offset from {current_offset} to {calculated_offset}.")
    result.modified = font.t_hhea.is_modified
    return result


register(
    Operation(id="hhea.set-attrs", run=_set_attrs, params=_SET_ATTRS_PARAMS, requires_any=True)
)
register(Operation(id="hhea.recalc-caret-offset", run=_recalc_caret_offset))
