"""The ``gasp`` (and optional ``prep``) table of TrueType fonts without hinting."""

from fontTools.ttLib import TTFont, newTable
from fontTools.ttLib.tables import ttProgram

from foundrytools_cli.lib import Font

#: One range for all sizes, with grid-fitting, grayscale and both ClearType symmetric flags:
#: the value Google Fonts and Fontspector expect.
UNHINTED_GASP_RANGES = {0xFFFF: 0x0F}

#: ``PUSHW[] 511 SCANCTRL[] PUSHB[] 4 SCANTYPE[]``: smart dropout control at all sizes, the
#: ``prep`` program gftools and Fontspector add to unhinted fonts.
DROPOUT_CONTROL_ASSEMBLY = ["PUSHW[]", "511", "SCANCTRL[]", "PUSHB[]", "4", "SCANTYPE[]"]


def has_instructions(ttfont: TTFont) -> bool:
    """
    Return ``True`` if a TrueType font has hinting: a ``fpgm`` or ``cvt`` table, or glyph
    instructions. A ``prep`` table alone does not count, as unhinted fonts can carry one for
    dropout control.
    """
    if "fpgm" in ttfont or "cvt " in ttfont:
        return True
    glyf = ttfont["glyf"]
    return any(
        getattr(glyf[name], "program", None) is not None and bool(glyf[name].program.getBytecode())
        for name in ttfont.getGlyphOrder()
    )


def set_unhinted_gasp(ttfont: TTFont) -> bool:
    """
    Write a ``gasp`` table with one 0xFFFF range set to 0x0F.

    :return: ``True`` if the table was added or changed.
    """
    if "gasp" in ttfont and ttfont["gasp"].gaspRange == UNHINTED_GASP_RANGES:
        return False
    gasp = newTable("gasp")
    gasp.version = 1
    gasp.gaspRange = dict(UNHINTED_GASP_RANGES)
    ttfont["gasp"] = gasp
    return True


def add_dropout_control(ttfont: TTFont) -> bool:
    """
    Add a ``prep`` table that turns on smart dropout control, unless the font already has a
    ``prep`` program.

    :return: ``True`` if the table was added.
    """
    if "prep" in ttfont:
        program = getattr(ttfont["prep"], "program", None)
        if program is not None and program.getBytecode():
            return False
    program = ttProgram.Program()
    program.fromAssembly(DROPOUT_CONTROL_ASSEMBLY)
    prep = newTable("prep")
    prep.program = program
    ttfont["prep"] = prep
    return True


def run(font: Font, dropout_control: bool = False) -> tuple[bool, bool]:
    """
    Set the ``gasp`` table of an unhinted TrueType font to one 0xFFFF range set to 0x0F and,
    optionally, add a ``prep`` table with smart dropout control. Hinted fonts are left as they
    are.

    :param font: The font.
    :param dropout_control: Add the ``prep`` table when the font has no ``prep`` program.
    :return: Whether ``gasp`` and ``prep`` were changed.
    :raises NotImplementedError: If the font is not a TrueType flavored font.
    """
    if not font.is_tt:
        raise NotImplementedError("Not a TrueType font.")
    if has_instructions(font.ttfont):
        return False, False
    gasp_changed = set_unhinted_gasp(font.ttfont)
    prep_changed = add_dropout_control(font.ttfont) if dropout_control else False
    if gasp_changed or prep_changed:
        font.mark_modified()
    return gasp_changed, prep_changed
