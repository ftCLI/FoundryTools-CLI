"""
Fixes two hint replacement problems of autohinted OpenType-PS fonts.

Both problems show up on rasterizers that apply the hints in both directions (Windows): at some
sizes, a glyph gets a kink or a one-pixel step. They come from ``afdko.otfautohint`` and from other
autohinters (FontLab).

**Near-identical overlapping stems.** A stem that is slightly tapered (for example, the right stem
of ``n`` that is 386-454 at the bottom and 386-458 at the top) gets two or three stem hints that
overlap. Overlapping hints can't be active at the same time, so the hinter switches between them in
the middle of the contour (hint replacement), and at small sizes they round to different widths or
positions. Overlapping stems whose edges are all within a tolerance are merged into one stem that
covers all of them, and the hintmasks are remapped. A group is not merged if the merged stem would
overlap another stem in some hintmask. Hintmasks that become equal to the previous one are dropped,
and a glyph left with a single hintmask that holds all the stems gets plain stem hints.

**Closing segment under another hintmask.** When the last segment of a contour ends on the start
point of the contour, that point is placed twice: with the hintmask active at the ``moveto`` and
with the hintmask active at the last segment. If the two hintmasks control the point with different
stems (in the ``a`` of a serif font, the left side of the bowl: the start point is on the edge of
one stem, the last segment is under another stem), the two placements differ and the contour gets a
kink. The hints of the start hintmask, in the direction where they differ, are restored before the
last segment.

The outlines and the stems positions are not changed.
"""

from dataclasses import dataclass, field
from typing import Any

from fontTools.cffLib.specializer import (
    commandsToProgram,
    generalizeCommands,
    programToCommands,
    specializeCommands,
)

from foundrytools_cli.lib import Font

__all__ = ["DEFAULT_TOLERANCE", "FixHintmasksResult", "fix_charstring_program", "run"]

#: The default tolerance, in units per 1000 units per em.
DEFAULT_TOLERANCE = 10

# Ghost hints (Type 2 Charstring Format, 4.1): their width is -20 (top edge) or -21 (bottom edge).
_GHOST_WIDTHS = (-20, -21)

_Command = tuple[str, list[Any]]
_Stem = tuple[float, float]  # (position, width)


@dataclass
class FixHintmasksResult:
    """
    The result of :func:`run`.

    :param merged: The glyphs whose overlapping stems were merged.
    :param closed: The glyphs where the start hintmask was restored before the last segment of a
        contour.
    """

    merged: list[str] = field(default_factory=list)
    closed: list[str] = field(default_factory=list)

    @property
    def modified(self) -> bool:
        """``True`` if any glyph was modified."""
        return bool(self.merged or self.closed)


def _absolute_stems(args: list[Any]) -> list[_Stem]:
    stems: list[_Stem] = []
    position: float = 0
    for i in range(0, len(args) - 1, 2):
        start = position + args[i]
        stems.append((start, args[i + 1]))
        position = start + args[i + 1]
    return stems


def _relative_args(stems: list[_Stem]) -> list[Any]:
    args: list[Any] = []
    position: float = 0
    for start, width in stems:
        args += [start - position, width]
        position = start + width
    return args


def _interval(stem: _Stem) -> tuple[float, float] | None:
    start, width = stem
    if width < 0:  # ghost hints and other inverted stems are never merged
        return None
    return start, start + width


def _overlap(a: tuple[float, float] | None, b: tuple[float, float] | None) -> bool:
    return a is not None and b is not None and a[0] < b[1] and b[0] < a[1]


def _mask_bits(mask: bytes, count: int) -> list[bool]:
    return [bit == "1" for bit in "".join(f"{byte:08b}" for byte in mask)[:count]]


def _mask_bytes(bits: list[bool]) -> bytes:
    padded = bits + [False] * (-len(bits) % 8)
    return bytes(
        int("".join("1" if bit else "0" for bit in padded[i : i + 8]), 2)
        for i in range(0, len(padded), 8)
    )


def _is_mask(commands: list[_Command], index: int) -> bool:
    return index < len(commands) and commands[index][0] in ("hintmask", "cntrmask")


class _Glyph:  # pylint: disable=too-few-public-methods
    """The generalized commands of a charstring, with its stems."""

    def __init__(self, program: list[Any]) -> None:
        self.commands: list[_Command] = generalizeCommands(programToCommands(program))
        hstems: list[Any] = []
        vstems: list[Any] = []
        for i, (op, args) in enumerate(self.commands):
            if op in ("hstem", "hstemhm"):
                hstems += args
            elif op in ("vstem", "vstemhm"):
                vstems += args
            elif op == "" and _is_mask(self.commands, i + 1) and not self._drawn_before(i):
                # The vstems before the first hintmask are implicit (no operator).
                vstems += args
        self.hstems = _absolute_stems(hstems)
        self.vstems = _absolute_stems(vstems)

    def _drawn_before(self, index: int) -> bool:
        return any(op.endswith(("moveto", "lineto", "curveto")) for op, _ in self.commands[:index])

    @property
    def count(self) -> int:
        """The number of stem hints."""
        return len(self.hstems) + len(self.vstems)

    def masks(self) -> list[tuple[int, str, list[bool]]]:
        """The index, operator and bits of each hintmask and cntrmask."""
        return [
            (i, op, _mask_bits(self.commands[i + 1][1][0], self.count))
            for i, (op, _) in enumerate(self.commands)
            if op in ("hintmask", "cntrmask")
        ]


def _merge_groups(  # noqa: C901
    stems: list[_Stem], tolerance: float
) -> tuple[list[_Stem], list[int], bool]:
    """
    Merge the overlapping stems whose edges are within ``tolerance``.

    :return: The new stems (sorted), the new index of each old stem and whether any stem was merged.
    """
    intervals = [_interval(stem) for stem in stems]
    parent = list(range(len(stems)))

    def find(i: int) -> int:
        while parent[i] != i:
            i = parent[i]
        return i

    for i, a in enumerate(intervals):
        for j in range(i + 1, len(stems)):
            b = intervals[j]
            if (
                a is not None
                and b is not None
                and _overlap(a, b)
                and abs(a[0] - b[0]) <= tolerance
                and abs(a[1] - b[1]) <= tolerance
            ):
                parent[find(j)] = find(i)

    groups: dict[int, list[int]] = {}
    for i in range(len(stems)):
        groups.setdefault(find(i), []).append(i)
    merged: list[tuple[_Stem, list[int]]] = []
    for members in groups.values():
        if len(members) == 1:
            merged.append((stems[members[0]], members))
            continue
        low = min(intervals[i][0] for i in members)  # type: ignore[index]
        high = max(intervals[i][1] for i in members)  # type: ignore[index]
        merged.append(((low, high - low), members))
    merged.sort(key=lambda item: item[0])
    mapping = [0] * len(stems)
    for new_index, (_, members) in enumerate(merged):
        for i in members:
            mapping[i] = new_index
    return [stem for stem, _ in merged], mapping, len(merged) < len(stems)


def _merge_stems(glyph: _Glyph, tolerance: float) -> list[_Command] | None:  # noqa: C901
    """Return the commands with the merged stems, or ``None`` if nothing is merged."""
    masks = glyph.masks()
    if not any(op == "hintmask" for _, op, _ in masks):
        return None
    hstems, hmap, h_merged = _merge_groups(glyph.hstems, tolerance)
    vstems, vmap, v_merged = _merge_groups(glyph.vstems, tolerance)
    if not (h_merged or v_merged):
        return None
    n_h, count = len(glyph.hstems), glyph.count
    new_count = len(hstems) + len(vstems)

    def remap(bits: list[bool]) -> list[bool]:
        new = [False] * new_count
        for i in range(count):
            if bits[i]:
                new[hmap[i] if i < n_h else len(hstems) + vmap[i - n_h]] = True
        return new

    # The merged stems must not overlap the other stems of any hintmask.
    for _, op, bits in masks:
        if op != "hintmask":
            continue
        new = remap(bits)
        for stems, offset in ((hstems, 0), (vstems, len(hstems))):
            active = [_interval(s) for i, s in enumerate(stems) if new[offset + i]]
            for i, a in enumerate(active):
                if any(_overlap(a, b) for b in active[i + 1 :]):
                    return None

    new_masks = [(op, remap(bits)) for _, op, bits in masks]
    hint_masks = [bits for op, bits in new_masks if op == "hintmask"]
    hint_masks = [b for i, b in enumerate(hint_masks) if i == 0 or b != hint_masks[i - 1]]
    plain = (
        len(hint_masks) == 1
        and all(hint_masks[0])
        and not any(op == "cntrmask" for op, _ in new_masks)
    )

    commands: list[_Command] = []
    hstems_done = vstems_done = False
    previous: list[bool] | None = None
    i = 0
    source = glyph.commands
    while i < len(source):
        op, args = source[i]
        if op in ("hstem", "hstemhm"):
            if not hstems_done and hstems:
                commands.append(("hstem" if plain else "hstemhm", _relative_args(hstems)))
            hstems_done = True
        elif op in ("vstem", "vstemhm") or (
            op == "" and _is_mask(source, i + 1) and not glyph._drawn_before(i)  # noqa: SLF001
        ):
            if not vstems_done and vstems:
                commands.append(("vstem" if plain else "vstemhm", _relative_args(vstems)))
            vstems_done = True
        elif op in ("hintmask", "cntrmask"):
            bits = remap(_mask_bits(source[i + 1][1][0], count))
            i += 2
            if plain or (op == "hintmask" and bits == previous):
                continue
            if op == "hintmask":
                previous = bits
            commands += [(op, []), ("", [_mask_bytes(bits)])]
            continue
        else:
            commands.append((op, args))
        i += 1
    return commands


def _restore_closing_masks(glyph: _Glyph) -> list[_Command] | None:  # noqa: C901
    """Return the commands with the restored hintmasks, or ``None`` if nothing changes."""
    count, n_h = glyph.count, len(glyph.hstems)
    if not count:
        return None
    edges = [
        {s[0]} if s[1] == -20 else {s[0] + s[1]} if s[1] == -21 else {s[0], s[0] + s[1]}
        for s in (*glyph.hstems, *glyph.vstems)
    ]
    x = y = 0
    mask: list[bool] | None = None
    contours: list[dict[str, Any]] = []
    for i, (op, args) in enumerate(glyph.commands):
        if op == "hintmask":
            mask = _mask_bits(glyph.commands[i + 1][1][0], count)
        elif op == "rmoveto":
            x, y = x + args[-2], y + args[-1]
            contours.append({"start": (x, y), "mask": mask, "last": None})
        elif op == "rlineto" and contours:
            x, y = x + args[0], y + args[1]
            contours[-1]["last"] = (i, (x, y), mask)
        elif op == "rrcurveto" and contours:
            x, y = x + args[0] + args[2] + args[4], y + args[1] + args[3] + args[5]
            contours[-1]["last"] = (i, (x, y), mask)
        elif op.endswith("flex") or op.endswith("flex1"):
            return None  # flex endpoints are not tracked

    inserts: list[tuple[int, list[bool]]] = []
    for contour in contours:
        start_mask = contour["mask"]
        if contour["last"] is None or start_mask is None:
            continue
        index, point, last_mask = contour["last"]
        if point != contour["start"] or last_mask == start_mask:
            continue
        new = list(last_mask)
        changed = False
        # Horizontal stems hold the y of the point, vertical stems its x.
        for low, high, value in ((0, n_h, point[1]), (n_h, count, point[0])):
            on_start = {j for j in range(low, high) if start_mask[j] and value in edges[j]}
            on_last = {j for j in range(low, high) if last_mask[j] and value in edges[j]}
            if on_start and on_start != on_last:
                new[low:high] = start_mask[low:high]
                changed = True
        if changed:
            inserts.append((index, new))
    if not inserts:
        return None
    commands = list(glyph.commands)
    for index, bits in sorted(inserts, reverse=True):
        commands[index:index] = [("hintmask", []), ("", [_mask_bytes(bits)])]
    return commands


def fix_charstring_program(
    program: list[Any], tolerance: float = DEFAULT_TOLERANCE
) -> tuple[list[Any] | None, bool, bool]:
    """
    Fix the hint replacement of a desubroutinized charstring program.

    :param program: The program of the charstring, without subroutine calls.
    :param tolerance: The maximum distance, in font units, between the edges of two overlapping
        stems that are merged. ``0`` disables the merge.
    :return: The new program (``None`` if unchanged), whether stems were merged and whether
        hintmasks were restored before the last segment of a contour.
    """
    glyph = _Glyph(program)
    merged = _merge_stems(glyph, tolerance) if tolerance > 0 else None
    if merged is not None:
        glyph.commands = merged
        glyph.hstems = _absolute_stems(
            [a for op, args in merged if op in ("hstem", "hstemhm") for a in args]
        )
        glyph.vstems = _absolute_stems(
            [a for op, args in merged if op in ("vstem", "vstemhm") for a in args]
        )
    closed = _restore_closing_masks(glyph)
    if closed is not None:
        glyph.commands = closed
    if merged is None and closed is None:
        return None, False, False
    program = commandsToProgram(specializeCommands(glyph.commands, generalizeFirst=False))
    return program, merged is not None, closed is not None


def run(font: Font, tolerance: float = DEFAULT_TOLERANCE) -> FixHintmasksResult:
    """
    Fix the hint replacement of a hinted CFF font.

    The CFF table is desubroutinized only if a glyph is fixed.

    :param font: The font to fix.
    :param tolerance: The maximum distance between the edges of two overlapping stems that are
        merged, in units per 1000 units per em (scaled to the font units per em). ``0`` disables
        the merge.
    :return: The glyphs that were fixed.
    """
    if not font.is_cff:
        raise NotImplementedError("Not a CFF font (CFF2 fonts are not supported).")
    units = tolerance * font.t_head.units_per_em / 1000
    cff = font.ttfont["CFF "].cff
    top_dict = cff.topDictIndex[0]
    result = FixHintmasksResult()
    fixed: dict[str, list[Any]] = {}

    # The fixes are computed on a copy of each program with the subroutines inlined.
    for name in top_dict.CharStrings.keys():  # noqa: SIM118 (CharStrings is not a dict)
        charstring = top_dict.CharStrings[name]
        charstring.decompile()
        flat = _inline(charstring)
        if not any(op in ("hintmask", "cntrmask") for op in flat if isinstance(op, str)):
            continue
        program, was_merged, was_closed = fix_charstring_program(flat, units)
        if program is None:
            continue
        fixed[name] = program
        if was_merged:
            result.merged.append(name)
        if was_closed:
            result.closed.append(name)

    if fixed:
        cff.desubroutinize()
        for name, program in fixed.items():
            top_dict.CharStrings[name].program = program
    return result


def _inline(charstring: Any) -> list[Any]:
    """Inline the local and global subroutines of a decompiled charstring."""
    private = charstring.private
    local: Any = getattr(private, "Subrs", None)
    global_subrs: Any = charstring.globalSubrs

    def bias(subrs: Any) -> int:
        n = len(subrs) if subrs is not None else 0
        return 107 if n < 1240 else 1131 if n < 33900 else 32768

    def expand(program: list[Any]) -> list[Any]:
        out: list[Any] = []
        for item in program:
            if item in ("callsubr", "callgsubr"):
                subrs = {"callsubr": local, "callgsubr": global_subrs}[item]
                index = out.pop() + bias(subrs)
                sub = subrs[index]
                sub.decompile()
                body = expand(sub.program)
                if body and body[-1] == "return":
                    body = body[:-1]
                out += body
                if body and body[-1] == "endchar":
                    return out
            else:
                out.append(item)
        return out

    return expand(charstring.program)
