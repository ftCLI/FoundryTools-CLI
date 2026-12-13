"""The ``Font`` class delegates to the ``conversion`` and ``glyphs`` modules."""

import inspect
from pathlib import Path

import pytest

from foundrytools_cli.lib import Font
from foundrytools_cli.lib.core import conversion, errors, glyphs, style_flags
from foundrytools_cli.lib.core import font as font_module


def test_old_import_paths_still_work() -> None:
    assert font_module.FontError is errors.FontError
    assert font_module.FontConversionError is errors.FontConversionError
    assert font_module.StyleFlags is style_flags.StyleFlags
    assert font_module.GlyphBounds is glyphs.GlyphBounds
    assert font_module.SUBSETTER_DEFAULTS is glyphs.SUBSETTER_DEFAULTS


@pytest.mark.parametrize(
    ("method", "module"),
    [
        ("to_woff", conversion),
        ("to_woff2", conversion),
        ("to_sfnt", conversion),
        ("to_ttf", conversion),
        ("to_otf", conversion),
        ("ensure_postscript_name", conversion),
        ("calc_italic_angle", glyphs),
        ("get_glyph_bounds", glyphs),
        ("get_glyph_bounds_many", glyphs),
        ("correct_contours", glyphs),
        ("add_extremes", glyphs),
        ("simplify_contours", glyphs),
        ("remove_glyphs", glyphs),
        ("remove_unused_glyphs", glyphs),
        ("rename_glyph", glyphs),
        ("rename_glyphs", glyphs),
        ("set_production_names", glyphs),
        ("sort_glyphs", glyphs),
        ("subroutinize", glyphs),
        ("desubroutinize", glyphs),
    ],
)
def test_font_method_signature_matches_function(method: str, module: object) -> None:

    method_params = list(inspect.signature(getattr(Font, method)).parameters.values())[1:]
    func_params = list(inspect.signature(getattr(module, method)).parameters.values())[1:]
    assert [(p.name, p.default) for p in method_params] == [
        (p.name, p.default) for p in func_params
    ]


def test_functions_work_on_a_font(ttf_path: Path) -> None:
    font = Font(ttf_path)
    assert glyphs.get_glyph_bounds(font, "H") == font.get_glyph_bounds("H")
    conversion.to_woff2(font)
    assert font.is_woff2
    assert font.flags == style_flags.StyleFlags(font)
