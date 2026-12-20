"""
The web specimen: a folder with ``index.html`` and the fonts in WOFF2, ready to publish on any web
host. The page is one file, with its CSS and JavaScript inside, and the data of
:func:`foundrytools_cli.lib.specimen.data.specimen_data` embedded as JSON.

Sections: the name of the family with its figures, a type tester (editable text, size, leading,
tracking, the axes and the named instances, the features), the styles, a waterfall, paragraphs, the
glyphs by Unicode block (and the glyphs without Unicode, drawn from their outlines), a glyph view
with the points, the components, the anchors and the metrics, the OpenType features with a sample
each, the languages and the information of the name table. Light and dark, for any width.
"""

from __future__ import annotations

import datetime as dt
import json
import re
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from importlib import resources
from pathlib import Path

from fontTools import subset
from fontTools.ttLib import TTFont

from foundrytools_cli import __version__
from foundrytools_cli.lib.core.font import Font
from foundrytools_cli.lib.specimen.data import (
    DEFAULT_SAMPLE_TEXT,
    Json,
    hyperglot_available,
    outlines,
    specimen_data,
)

LogCallback = Callable[[str, str], None]

#: The page's text, besides the sample: what ``--subset`` keeps, with the characters of the grid.
_PAGE_TEXT = (
    "Typography is the craft of endowing human language with a durable visual form. The type "
    "designer draws each letter so that the words, set together, read as one even texture; the "
    "typographer chooses the size, the measure and the space between the lines so that nothing "
    "gets in the way of the reader. 0123456789 — “quotes”, (brackets) & ampersands."
)
_DATA_MARK = "/*DATA*/null"


@dataclass
class WebSpecimenOptions:
    """
    The options of a web specimen.

    :param sample_text: The sentence of the tester, the styles and the waterfall.
    :param glyph_view: Add the outlines of every glyph, for the glyph view and the glyphs without
        Unicode (a heavier page: about four times the data).
    :param subset: Keep in the fonts only the characters that the page shows and the glyphs their
        features reach (the other glyphs and the text typed outside them fall back to the system
        font).
    :param obfuscate_names: Remove the names that identify the fonts, as ``ft2wf
        --obfuscate-names``, so that a font saved from the page cannot be installed with its name.
    :param languages: Find the languages the characters cover (needs Hyperglot, the ``specimen``
        extra; skipped when it is missing).
    :param theme: The theme the page opens with, ``"light"`` or ``"dark"``; visitors can switch.
    :param generator: Who made the page, in its footer.
    """

    sample_text: str = DEFAULT_SAMPLE_TEXT
    glyph_view: bool = True
    subset: bool = False
    obfuscate_names: bool = False
    languages: bool = True
    theme: str = "light"
    generator: str = f"foundrytools-cli {__version__}"


def _log(on_log: LogCallback | None, level: str, message: str) -> None:
    if on_log is not None:
        on_log(level, message)


def safe_name(name: str) -> str:
    """A file or folder name made of ASCII letters, digits, dots, hyphens and underscores."""
    cleaned = re.sub(r"[^A-Za-z0-9._-]+", "-", name).strip("-.")
    return cleaned or "font"


def specimen_groups(fonts: Sequence[Font], per_font: bool = False) -> list[tuple[str, list[Font]]]:
    """
    The specimens to make: one per family (typographic family name, else family name), or one per
    font. Each comes with the name of its folder.

    :param fonts: The fonts.
    :param per_font: One specimen per font instead of one per family.
    :return: ``(folder name, fonts)`` pairs, in the order of the first font of each.
    """
    if per_font:
        named = [(safe_name(f.file.stem if f.file else "font"), [f]) for f in fonts]
    else:
        families: dict[str, list[Font]] = {}
        for font in fonts:
            families.setdefault(font.t_name.get_best_family_name(), []).append(font)
        named = [(safe_name(family), members) for family, members in families.items()]
    used: dict[str, int] = {}
    out = []
    for name, members in named:
        count = used.get(name.lower(), 0)
        used[name.lower()] = count + 1
        out.append((f"{name}-{count + 1}" if count else name, members))
    return out


def _page_characters(data: Json, sample_text: str) -> set[int]:
    chars = {ord(c) for c in sample_text + _PAGE_TEXT + data.get("family", "")}
    for feature in data["features"]:
        chars |= {ord(c) for c in feature.get("sample") or ""}
    for block in data["blocks"]:
        chars |= {cp for cp, _ in block["chars"]}
    return chars


def _subset(font: TTFont, unicodes: set[int]) -> None:
    options = subset.Options()
    options.layout_features = ["*"]
    options.name_IDs = ["*"]
    options.name_languages = ["*"]
    options.name_legacy = True
    options.notdef_outline = True
    options.glyph_names = True
    options.legacy_kern = True
    options.hinting = True
    options.symbol_cmap = True
    subsetter = subset.Subsetter(options=options)
    subsetter.populate(unicodes=unicodes)
    subsetter.subset(font)


def _write_font(
    source: Path, out_dir: Path, unicodes: set[int] | None, obfuscate: bool, taken: set[str]
) -> str:
    """Save one font of the page in WOFF2; return its path relative to the page."""
    with Font(source, lazy=False) as font:
        stem = source.stem
        if unicodes is not None:
            _subset(font.ttfont, unicodes)
        if obfuscate:
            _family, stem = font.obfuscate_names()
        name = safe_name(stem)
        while name.lower() in taken:
            name += "_"
        taken.add(name.lower())
        font.to_woff2()
        font.save(out_dir / f"{name}.woff2")
    return f"fonts/{name}.woff2"


def _write_outlines(
    fonts: Sequence[TTFont],
    data: Json,
    output_dir: Path,
    glyph_view: bool,
    on_log: LogCallback | None,
) -> None:
    """
    Save the outlines of each font but the reference one (whose outlines are in the page) in
    ``outlines/f<n>.js``, which the page reads when that style is chosen: the glyph view then
    shows the style, not the reference font. The files of an earlier specimen are removed.
    """
    folder = output_dir / "outlines"
    if folder.is_dir():
        for old in folder.glob("f*.js"):
            if re.fullmatch(r"f\d+\.js", old.name):
                old.unlink()
    if not glyph_view or len(fonts) < 2:
        if folder.is_dir() and not any(folder.iterdir()):
            folder.rmdir()
        return
    folder.mkdir(parents=True, exist_ok=True)
    _log(on_log, "INFO", "Reading the outlines...")
    for i, (font, entry) in enumerate(zip(fonts, data["fonts"], strict=True)):
        if i == data["reference"]:
            continue
        payload = json.dumps(outlines(font), ensure_ascii=False, separators=(",", ":"))
        payload = payload.replace("\u2028", "\\u2028").replace("\u2029", "\\u2029")
        (folder / f"f{i}.js").write_text(f'ftspecOutlines("f{i}",{payload});\n', encoding="utf-8")
        entry["outlines"] = f"outlines/f{i}.js"


def page_html(data: Json) -> str:
    """The page of a specimen, with its data embedded."""
    template = resources.files("foundrytools_cli.lib.specimen").joinpath("templates/web.html")
    page = template.read_text(encoding="utf-8")
    payload = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
    # A "</script>" in a name must not close the script that holds the data.
    payload = (
        payload.replace("</", "<\\/").replace("\u2028", "\\u2028").replace("\u2029", "\\u2029")
    )
    return page.replace(_DATA_MARK, payload, 1)


def build_web_specimen(
    files: Sequence[Path],
    output_dir: Path,
    options: WebSpecimenOptions | None = None,
    on_log: LogCallback | None = None,
) -> Path:
    """
    Make the web specimen of some fonts (a font, or the fonts of a family): ``index.html`` and
    ``fonts/*.woff2`` in ``output_dir``. The font files are not changed.

    :param files: The font files (TTF, OTF, WOFF, WOFF2).
    :param output_dir: The folder of the specimen, created if missing.
    :param options: The options; ``None`` for the defaults.
    :param on_log: Receives the steps, as ``(level, message)``.
    :return: The path of ``index.html``.
    """
    options = options or WebSpecimenOptions()
    if not files:
        raise ValueError("A specimen needs at least one font")
    fonts = [TTFont(path, lazy=False) for path in files]
    try:
        _log(on_log, "INFO", "Reading the fonts...")
        data = specimen_data(
            list(zip(fonts, files, strict=True)),
            sample_text=options.sample_text,
            glyph_view=options.glyph_view,
            with_languages=options.languages,
        )
        _write_outlines(fonts, data, output_dir, options.glyph_view, on_log)
    finally:
        for font in fonts:
            font.close()
    if options.languages and not data["languages"] and not hyperglot_available():
        _log(on_log, "INFO", "No languages: install foundrytools-cli[specimen] to list them")

    fonts_dir = output_dir / "fonts"
    fonts_dir.mkdir(parents=True, exist_ok=True)
    unicodes = _page_characters(data, options.sample_text) if options.subset else None
    taken: set[str] = set()
    for i, (path, entry) in enumerate(zip(files, data["fonts"], strict=True)):
        _log(on_log, "INFO", f"Converting {path.name} to WOFF2")
        entry["id"] = f"f{i}"
        entry["woff2"] = _write_font(path, fonts_dir, unicodes, options.obfuscate_names, taken)
        if options.obfuscate_names:
            entry["file"] = Path(entry["woff2"]).name
    data["generated"] = dt.date.today().isoformat()
    data["generator"] = options.generator
    data["settings"]["theme"] = "dark" if options.theme == "dark" else "light"

    page = output_dir / "index.html"
    page.write_text(page_html(data), encoding="utf-8")
    _log(on_log, "SUCCESS", f"Specimen saved to {page}")
    return page
