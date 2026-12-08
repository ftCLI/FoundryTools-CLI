from pathlib import Path
from typing import Any

import pytest
from fontTools.ttLib import TTLibError

from foundrytools_cli.lib.utils import font_finder as finder_module
from foundrytools_cli.lib.utils.font_finder import (
    FinderError,
    FinderFilter,
    FinderOptions,
    FontFinder,
    iter_files,
)


class FakeFont:
    def __init__(self, path: Path, **kwargs: Any) -> None:
        if path.suffix == ".invalid":
            raise TTLibError("invalid font")
        self.path = path
        self.closed = False
        self.is_tt = True
        self.is_ps = False
        self.is_woff = False
        self.is_woff2 = False
        self.is_sfnt = True
        self.is_static = True
        self.is_variable = False

    def __enter__(self) -> "FakeFont":
        return self

    def __exit__(self, *args: Any) -> None:
        self.close()

    def close(self) -> None:
        self.closed = True


@pytest.mark.parametrize(
    ("filter_", "message"),
    [
        (FinderFilter(filter_out_tt=True, filter_out_ps=True), "both TrueType and PostScript"),
        (
            FinderFilter(filter_out_woff=True, filter_out_woff2=True, filter_out_sfnt=True),
            "WOFF, WOFF2, TTF and OTF",
        ),
        (
            FinderFilter(filter_out_static=True, filter_out_variable=True),
            "both static and variable",
        ),
    ],
)
def test_finder_rejects_conflicting_filters(filter_: FinderFilter, message: str) -> None:
    with pytest.raises(FinderError, match=message):
        FontFinder(Path.cwd(), filter_=filter_)


def test_finder_requires_an_existing_path(tmp_path: Path) -> None:
    with pytest.raises(FinderError, match="Invalid input path"):
        FontFinder(tmp_path / "missing")


def test_finder_filters_closes_rejected_fonts_and_skips_invalid_files(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    accepted = tmp_path / "accepted.ttf"
    rejected = tmp_path / "rejected.ttf"
    invalid = tmp_path / "broken.invalid"
    for path in (accepted, rejected, invalid):
        path.touch()
    fonts: list[FakeFont] = []

    def make_font(path: Path, **kwargs: Any) -> FakeFont:
        font = FakeFont(path)
        fonts.append(font)
        if path == rejected:
            font.is_tt = False
            font.is_ps = True
        return font

    monkeypatch.setattr(finder_module, "Font", make_font)
    finder = FontFinder(tmp_path, filter_=FinderFilter(filter_out_ps=True))

    found = finder.find_fonts()

    assert [font.path for font in found] == [accepted]
    assert all(font.closed for font in fonts if font.path == rejected)
    assert all(font.path != invalid for font in fonts)


def test_finder_respects_recursive_option(tmp_path: Path) -> None:
    nested = tmp_path / "nested"
    nested.mkdir()
    (tmp_path / "root.ttf").touch()
    (nested / "nested.ttf").touch()

    shallow = list(FontFinder(tmp_path)._generate_files())
    recursive = list(FontFinder(tmp_path, options=FinderOptions(recursive=True))._generate_files())

    assert {path.name for path in shallow} == {"root.ttf"}
    assert {path.name for path in recursive} == {"root.ttf", "nested.ttf"}


def test_iter_files_expands_files_and_folders(tmp_path: Path) -> None:
    nested = tmp_path / "nested"
    nested.mkdir()
    single = tmp_path / "single.ttf"
    single.touch()
    (nested / "a.ttf").touch()
    (nested / "deep").mkdir()
    (nested / "deep" / "b.ttf").touch()

    sources = [single, nested, tmp_path / "missing"]
    shallow = list(iter_files(sources, recursive=False))
    recursive = list(iter_files(sources, recursive=True))

    assert {path.name for path in shallow} == {"single.ttf", "a.ttf"}
    assert {path.name for path in recursive} == {"single.ttf", "a.ttf", "b.ttf"}
