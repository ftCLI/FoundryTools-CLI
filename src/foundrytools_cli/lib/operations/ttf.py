"""The operations of the ``ftcli ttf`` commands."""

from foundrytools_cli.lib.app.ttf_autohint import run as ttf_autohint
from foundrytools_cli.lib.app.ttf_dehint import run as ttf_dehint
from foundrytools_cli.lib.core.font import Font
from foundrytools_cli.lib.operations import Operation, OperationResult, Param, register

# The description of each operation is the docstring of the function that runs it.

_SCALE_UPM_PARAMS = (
    Param(
        "target_upm",
        int,
        min=16,
        max=16384,
        required=True,
        flags=("-upm", "--target-upm"),
        help="The target UPM value to scale the fonts to.",
    ),
)


def _autohint(font: Font) -> OperationResult:
    """
    Auto-hints the given TrueType fonts using ttfautohint-py.
    """
    return OperationResult(modified=ttf_autohint(font))


def _dehint(font: Font) -> OperationResult:
    """
    Removes hinting from the given TrueType fonts.

    The ``gasp`` table is set to one range for all sizes with value 0x0F, the value for unhinted
    fonts.
    """
    return OperationResult(modified=ttf_dehint(font))


def _decompose(font: Font) -> OperationResult:
    """
    Decomposes the composite glyphs of the given TrueType fonts.

    Variable fonts are skipped: decomposing would leave the ``gvar`` deltas of the composite
    glyphs out of step with their new outlines. Use ``ftcli fix nested-components`` to remove
    nested components from a variable font instead.
    """
    result = OperationResult()
    decomposed = font.t_glyf.decompose_all()
    if decomposed:
        result.info("Decomposed glyphs", items=sorted(decomposed))
        result.modified = True
    return result


def _scale_upm(font: Font, target_upm: int) -> OperationResult:
    """
    Scales the given TrueType fonts to the specified UPM.
    """
    result = OperationResult(modified=font.scale_upm(target_upm=target_upm))
    if not result.modified:
        result.info(f"The font already has {target_upm} units per em")
    return result


register(Operation(id="ttf.autohint", run=_autohint, truetype_only=True))
register(Operation(id="ttf.dehint", run=_dehint, truetype_only=True))
register(Operation(id="ttf.decompose", run=_decompose, truetype_only=True, static_only=True))
register(
    Operation(id="ttf.scale-upm", run=_scale_upm, params=_SCALE_UPM_PARAMS, truetype_only=True)
)
