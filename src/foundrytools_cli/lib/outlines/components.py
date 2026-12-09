"""
Flatten nested components in TrueType fonts, static and variable.

A composite glyph whose components are themselves composite glyphs ("nested components") is
legal, but it has caused rendering bugs in variable fonts and printing issues in static fonts
(fontbakery/fontspector check ``nested_components``).

Flattening replaces each component that points to a composite glyph with that glyph's own
components, so every composite glyph ends up referencing simple glyphs only. Unlike
decomposition, the glyph stays a composite: the outlines are not copied and the font does not
grow. The leaf contours, and so the point numbering seen by TrueType instructions, are the same
before and after.

In variable fonts the component offsets vary through ``gvar``. The deltas of the flattened
glyph are rebuilt from those of the glyph and of the composite glyphs it referenced, so the
outlines stay the same at every location in the design space.
"""

import logging
from collections.abc import Iterable

from fontTools.misc.roundTools import otRound
from fontTools.misc.transform import Transform
from fontTools.ttLib import TTFont
from fontTools.ttLib.tables._g_l_y_f import (
    OVERLAP_COMPOUND,
    ROUND_XY_TO_GRID,
    SCALED_COMPONENT_OFFSET,
    USE_MY_METRICS,
    Glyph,
    GlyphComponent,
    table__g_l_y_f,
)
from fontTools.ttLib.tables.TupleVariation import TupleVariation

__all__ = ["find_nested_components", "flatten_nested_components"]

logger = logging.getLogger(__name__)

T_GVAR = "gvar"

# F2Dot14 range of the 2x2 component matrix.
_MIN_F2DOT14 = -2.0
_MAX_F2DOT14 = 32767 / 16384

_IDENTITY = (1, 0, 0, 1)

_Deltas = list[tuple[float, float]]
_AxesKey = tuple[tuple[str, tuple[float, float, float]], ...]


class _CannotFlattenError(Exception):
    """Raised when a glyph uses a feature that flattening cannot reproduce exactly."""


def _is_composite(glyf: table__g_l_y_f, glyph_name: str) -> bool:
    return bool(glyf[glyph_name].isComposite())


def find_nested_components(font: TTFont) -> list[str]:
    """
    Return the composite glyphs that have at least one composite glyph among their components.

    :param font: The font to check.
    :type font: TTFont
    :return: The names of the glyphs with nested components, in glyph order.
    :rtype: list[str]
    """
    if "glyf" not in font:
        return []
    glyf = font["glyf"]
    return [
        name
        for name in font.getGlyphOrder()
        if _is_composite(glyf, name)
        and any(_is_composite(glyf, c.glyphName) for c in glyf[name].components)
    ]


def _matrix(component: GlyphComponent) -> tuple[float, float, float, float]:
    if hasattr(component, "transform"):
        [[xx, xy], [yx, yy]] = component.transform
        return xx, xy, yx, yy
    return _IDENTITY


def _check_component(component: GlyphComponent) -> None:
    if hasattr(component, "firstPt"):
        raise _CannotFlattenError("component positioned by point matching")
    if component.flags & SCALED_COMPONENT_OFFSET and _matrix(component) != _IDENTITY:
        raise _CannotFlattenError("scaled component offset")


def _component_transform(component: GlyphComponent) -> Transform:
    return Transform(*_matrix(component), component.x, component.y)


def _make_component(
    outer: GlyphComponent, inner: GlyphComponent, keep_metrics: bool, first: bool
) -> GlyphComponent:
    """Build the component that replaces ``inner`` once ``outer`` is flattened."""
    combined = _component_transform(outer).transform(_component_transform(inner))
    xx, xy, yx, yy, dx, dy = combined
    new = GlyphComponent()
    new.glyphName = inner.glyphName
    new.x = otRound(dx)
    new.y = otRound(dy)
    if (xx, xy, yx, yy) != _IDENTITY:
        if not all(_MIN_F2DOT14 <= v <= _MAX_F2DOT14 for v in (xx, xy, yx, yy)):
            raise _CannotFlattenError("combined transformation out of the F2Dot14 range")
        new.transform = [[xx, xy], [yx, yy]]
    flags = outer.flags & ~(USE_MY_METRICS | OVERLAP_COMPOUND)
    flags |= inner.flags & ROUND_XY_TO_GRID
    if keep_metrics and inner.flags & USE_MY_METRICS:
        flags |= USE_MY_METRICS
    if first and outer.flags & OVERLAP_COMPOUND:
        flags |= OVERLAP_COMPOUND
    new.flags = flags
    return new


def _axes_key(variation: TupleVariation) -> _AxesKey:
    return tuple(sorted(variation.axes.items()))


def _variation_deltas(variation: TupleVariation) -> _Deltas:
    return [(0, 0) if c is None else (c[0], c[1]) for c in variation.coordinates]


def _flatten_glyph(  # pylint: disable=too-many-locals
    font: TTFont, glyph_name: str, gvar_variations: dict[str, list[TupleVariation]] | None
) -> None:
    """
    Flatten one composite glyph whose composite components are already flat.

    Builds the new glyph and, for variable fonts, its new deltas before touching the font, so a
    :class:`_CannotFlattenError` leaves the glyph unchanged.
    """
    glyf = font["glyf"]
    glyph = glyf[glyph_name]
    old_components = glyph.components

    # Each new component remembers the outer component it comes from and, if it comes from a
    # composite glyph, its index there, so the deltas can be rebuilt.
    new_components: list[GlyphComponent] = []
    origins: list[tuple[int, int | None]] = []
    for index, component in enumerate(old_components):
        _check_component(component)
        if not _is_composite(glyf, component.glyphName):
            new_components.append(component)
            origins.append((index, None))
            continue
        base = glyf[component.glyphName]
        if hasattr(base, "program") and base.program.getBytecode():
            logger.warning(
                "%s: the instructions of the composite glyph %s are not carried over",
                glyph_name,
                component.glyphName,
            )
        keep_metrics = bool(component.flags & USE_MY_METRICS)
        for sub_index, sub in enumerate(base.components):
            _check_component(sub)
            new_components.append(
                _make_component(component, sub, keep_metrics, first=not new_components)
            )
            origins.append((index, sub_index))

    new_variations = None
    if gvar_variations is not None:
        new_variations = _flatten_deltas(glyph_name, old_components, origins, gvar_variations)

    new_glyph = Glyph()
    new_glyph.numberOfContours = -1
    new_glyph.components = new_components
    if hasattr(glyph, "program"):
        new_glyph.program = glyph.program
    glyf[glyph_name] = new_glyph
    if gvar_variations is not None and new_variations is not None:
        if new_variations:
            gvar_variations[glyph_name] = new_variations
        else:
            gvar_variations.pop(glyph_name, None)


class _DeltaSum:
    """Sums per-region deltas for the points of a flattened glyph."""

    def __init__(self, point_count: int) -> None:
        self.point_count = point_count
        self.regions: dict[_AxesKey, tuple[TupleVariation, list[list[float]]]] = {}

    def add(self, variation: TupleVariation, deltas: list[list[float]]) -> None:
        key = _axes_key(variation)
        if key not in self.regions:
            self.regions[key] = (variation, [[0.0, 0.0] for _ in range(self.point_count)])
        total = self.regions[key][1]
        for i, (dx, dy) in enumerate(deltas):
            total[i][0] += dx
            total[i][1] += dy

    def variations(self) -> list[TupleVariation]:
        result = []
        for variation, total in self.regions.values():
            coordinates = [(otRound(dx), otRound(dy)) for dx, dy in total]
            if any(dx or dy for dx, dy in coordinates):
                result.append(TupleVariation(dict(variation.axes), coordinates))
        return result


def _inner_deltas(
    component: GlyphComponent,
    positions: list[tuple[int, int]],
    variation: TupleVariation,
    point_count: int,
) -> list[list[float]]:
    """Deltas of a composite component's own components, moved into the outer glyph."""
    xx, xy, yx, yy = _matrix(component)
    inner = _variation_deltas(variation)
    deltas = [[0.0, 0.0] for _ in range(point_count)]
    for pos, sub_index in positions:
        if sub_index >= len(inner) - 4:
            raise _CannotFlattenError("gvar point count does not match the glyph")
        dx, dy = inner[sub_index]
        deltas[pos] = [xx * dx + yx * dy, xy * dx + yy * dy]
    return deltas


def _flatten_deltas(
    glyph_name: str,
    old_components: list[GlyphComponent],
    origins: list[tuple[int, int | None]],
    gvar_variations: dict[str, list[TupleVariation]],
) -> list[TupleVariation]:
    """
    Rebuild the deltas of a flattened glyph.

    The offset of a new component is ``M · inner_offset + outer_offset``, where ``M`` is the
    2x2 matrix of the outer component, so its delta is ``M · inner_delta + outer_delta``. The
    tuples of the glyph and of its composite components are summed per region; the phantom
    points keep the deltas of the glyph.
    """
    point_count = len(origins) + 4
    summed = _DeltaSum(point_count)

    # Deltas of the glyph itself: each outer component's delta moves all the components it
    # was flattened into.
    for variation in gvar_variations.get(glyph_name, []):
        old = _variation_deltas(variation)
        if len(old) != len(old_components) + 4:
            raise _CannotFlattenError("gvar point count does not match the glyph")
        deltas = [list(old[outer]) for outer, _ in origins]
        deltas.extend(list(d) for d in old[len(old_components) :])
        summed.add(variation, deltas)

    # Deltas of the composite components, transformed by the outer component's matrix.
    for outer_index, component in enumerate(old_components):
        positions = [
            (i, sub) for i, (o, sub) in enumerate(origins) if o == outer_index and sub is not None
        ]
        if not positions:
            continue
        for variation in gvar_variations.get(component.glyphName, []):
            summed.add(variation, _inner_deltas(component, positions, variation, point_count))

    return summed.variations()


class _Flattener:
    """Flattens composite glyphs depth-first, so deeper nesting is resolved in one pass."""

    def __init__(self, font: TTFont) -> None:
        self.font = font
        self.glyf = font["glyf"]
        self.gvar_variations = font[T_GVAR].variations if T_GVAR in font else None
        self.flattened: set[str] = set()
        self.skipped: dict[str, str] = {}
        self.done: set[str] = set()

    def _has_nested(self, name: str) -> bool:
        return any(_is_composite(self.glyf, c.glyphName) for c in self.glyf[name].components)

    def visit(self, name: str, stack: tuple[str, ...] = ()) -> bool:
        """Make ``name`` flat; return False if it (or a component of it) could not be."""
        if name in self.done:
            return name not in self.skipped
        if name in stack:
            self.skipped[name] = "circular component reference"
            return False
        if not _is_composite(self.glyf, name):
            self.done.add(name)
            return True
        children_ok = True
        for component in self.glyf[name].components:
            if _is_composite(self.glyf, component.glyphName):
                children_ok &= self.visit(component.glyphName, (*stack, name))
        self.done.add(name)
        if not self._has_nested(name):
            return True
        if not children_ok:
            self.skipped[name] = "a component could not be flattened"
            return False
        try:
            _flatten_glyph(self.font, name, self.gvar_variations)
        except _CannotFlattenError as e:
            self.skipped[name] = str(e)
            return False
        self.flattened.add(name)
        return True


def flatten_nested_components(
    font: TTFont, glyph_names: Iterable[str] | None = None
) -> tuple[set[str], dict[str, str]]:
    """
    Flatten nested components so every composite glyph references simple glyphs only.

    Composite components are flattened first (depth-first), so deeper nesting is resolved in a
    single call. Glyphs that cannot be flattened exactly (components positioned by point
    matching, Apple scaled offsets combined with a transformation, combined matrices out of the
    F2Dot14 range) are left unchanged and reported.

    :param font: The font to modify. Must have a ``glyf`` table.
    :type font: TTFont
    :param glyph_names: The glyphs to flatten. Defaults to all glyphs with nested components.
    :type glyph_names: Iterable[str] | None
    :return: The flattened glyphs, and the glyphs that were skipped with the reason.
    :rtype: tuple[set[str], dict[str, str]]
    """
    targets = list(glyph_names) if glyph_names is not None else find_nested_components(font)
    flattener = _Flattener(font)
    for target in targets:
        flattener.visit(target)
    return flattener.flattened, flattener.skipped
