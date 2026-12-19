"""The operations of the ``ftcli post`` commands."""

from typing import Any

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

    In a font with a ``CFF`` table, the values of the ``CFF`` table that say the same follow:
    ``ItalicAngle``, ``UnderlineThickness``, ``isFixedPitch`` and ``UnderlinePosition``, which is
    the middle of the underline where the one of ``post`` is its top.
    """
    result = OperationResult()
    for attr, value in values.items():
        if value is not None:
            result.info(attr, old=str(getattr(font.t_post, attr)), new=str(value))
            setattr(font.t_post, attr, value)
    result.modified = font.t_post.is_modified

    if font.is_cff and any(value is not None for value in values.values()):
        given: dict[str, Any] = {k: v for k, v in values.items() if v is not None}
        if "underline_position" in given or "underline_thickness" in given:
            # The middle of the underline moves with either of the two.
            given["underline_position"] = font.t_post.underline_position
            given["underline_thickness"] = font.t_post.underline_thickness
        for attr, (old, new) in font.t_cff_.set_post_values(**given).items():
            result.info(f"CFF {attr}", old=str(old), new=str(new))
            result.modified = True
    return result


register(
    Operation(id="post.set-attrs", run=_set_attrs, params=_SET_ATTRS_PARAMS, requires_any=True)
)
