"""The operations of the ``ftcli post`` commands."""

from foundrytools_cli.lib.core.font import Font
from foundrytools_cli.lib.operations import Operation, OperationResult, Param, register

# The description of each operation is the docstring of the function that runs it.

_SET_ATTRS_PARAMS = (
    Param("italic_angle", float, flags=("--italic-angle",), help="Sets the `italicAngle` value."),
    Param(
        "underline_position",
        int,
        flags=("--ul-position",),
        help="Sets the `underlinePosition` value.",
    ),
    Param(
        "underline_thickness",
        int,
        min=0,
        flags=("--ul-thickness",),
        help="Sets the `underlineThickness` value.",
    ),
    Param(
        "fixed_pitch",
        bool,
        default=None,
        flags=("--fixed-pitch/--no-fixed-pitch",),
        help="Sets or clears the `isFixedPitch` value.",
    ),
)


def _set_attrs(font: Font, **values: float | int | bool | None) -> OperationResult:
    """
    Sets miscellaneous attributes of the ``post`` table.
    """
    result = OperationResult()
    for attr, value in values.items():
        if value is not None:
            result.info(attr, old=str(getattr(font.t_post, attr)), new=str(value))
            setattr(font.t_post, attr, value)
    result.modified = font.t_post.is_modified
    return result


register(
    Operation(id="post.set-attrs", run=_set_attrs, params=_SET_ATTRS_PARAMS, requires_any=True)
)
