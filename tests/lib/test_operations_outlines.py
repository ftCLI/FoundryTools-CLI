"""The ``font`` and ``cmap`` operations used by the Outlines and glyphs tools and the recipes."""

from pathlib import Path

from fontTools.ttLib import TTFont

from foundrytools_cli.lib import Font
from foundrytools_cli.lib.operations import Level, get_operation
from foundrytools_cli.lib.operations.recipe import Recipe


def test_correct_contours(fonts_dir: Path) -> None:
    with Font(fonts_dir / "SourceSans3-Regular.otf") as font:
        result = get_operation("font.correct-contours")(font)
        assert result.modified
        modified = next(m for m in result.messages if m.items)
        assert modified.text.endswith("glyphs were modified")
        assert list(modified.items) == sorted(modified.items)
        assert "question" in modified.items


def test_correct_contours_is_static_only(fonts_dir: Path) -> None:
    operation = get_operation("font.correct-contours")
    with Font(fonts_dir / "TestVF.ttf") as font:
        assert operation.not_applicable_reason(font) == "static fonts only"


def test_set_production_names_needs_stored_names(fonts_dir: Path, tmp_path: Path) -> None:
    ttfont = TTFont(fonts_dir / "IBMPlexSans-Regular.ttf")
    ttfont["post"].formatType = 3.0
    path = tmp_path / "format3.ttf"
    ttfont.save(path)
    operation = get_operation("font.set-production-names")
    with Font(path) as font:
        result = operation(font)
        assert not result.modified
        assert result.messages[0].level is Level.WARNING
    with Font(path) as font:
        assert operation(font, store_names=True).modified


def test_sort_glyphs_twice(fonts_dir: Path) -> None:
    operation = get_operation("font.sort-glyphs")
    with Font(fonts_dir / "SourceSans3-Regular.otf") as font:
        assert operation(font, sort_by="alphabetical").modified
        assert not operation(font, sort_by="alphabetical").modified


def test_cmap_drop_mac(fonts_dir: Path) -> None:
    operation = get_operation("cmap.drop-mac")
    with Font(fonts_dir / "IBMPlexSans-Regular.otf") as font:
        result = operation(font)
        assert result.modified
        assert not any(t.platformID == 1 for t in font.ttfont["cmap"].tables)
        assert not operation(font).modified


def test_cmap_rebuild_lists_the_new_mappings(fonts_dir: Path) -> None:
    with Font(fonts_dir / "SourceSans3-Regular.otf") as font:
        result = get_operation("cmap.rebuild")(font)
        assert result.modified
        assert result.messages[0].text == "Remapped glyphs"
        assert all(" -> U+" in item for item in result.messages[0].items)


def test_recipe_with_the_new_operations(fonts_dir: Path) -> None:
    recipe = Recipe.from_dict(
        {
            "version": 1,
            "steps": [
                {"op": "cmap.rebuild"},
                {"op": "font.set-production-names"},
                {"op": "font.sort-glyphs", "params": {"sort_by": "unicode"}},
                {"op": "font.correct-contours", "params": {"min_area": 0}},
                {"op": "font.rebuild"},
            ],
        }
    )
    with Font(fonts_dir / "SourceSans3-Regular.otf") as font:
        results = recipe.run(font)
        assert all(not step.result.failed for step in results if step.result is not None)
        assert font.is_modified


def test_rebuild_keeps_the_web_font_flavor(fonts_dir: Path, tmp_path: Path) -> None:
    ttfont = TTFont(fonts_dir / "IBMPlexSans-Regular.ttf")
    ttfont.flavor = "woff2"
    ttfont.save(tmp_path / "web.woff2")
    with Font(tmp_path / "web.woff2") as font:
        assert get_operation("font.rebuild")(font).modified
        font.save(tmp_path / "rebuilt.woff2")
    assert TTFont(tmp_path / "rebuilt.woff2").flavor == "woff2"
