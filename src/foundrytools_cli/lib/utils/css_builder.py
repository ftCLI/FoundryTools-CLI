"""Generate the CSS (``@font-face`` rules and feature classes) for converted web fonts."""

import re
from collections import defaultdict
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import quote as url_quote

CSS_FILE_NAME = "fonts.css"
_FORMAT_ORDER = {"woff2": 0, "woff": 1}

# Features that browsers already apply by default, or that shaping engines apply where needed:
# a class to turn them on would do nothing.
DEFAULT_ON_FEATURES = frozenset(
    {
        # On by default (CSS Fonts 4, "Default features").
        "calt", "clig", "jalt", "kern", "liga", "rand", "vkrn",
        # Required or automatic: script shaping, localized forms, marks, vertical writing.
        "abvf", "abvm", "abvs", "akhn", "blwf", "blwm", "blws", "ccmp", "cfar", "cjct",
        "curs", "dist", "fin2", "fin3", "fina", "half", "haln", "init", "isol", "ljmo",
        "locl", "ltra", "ltrm", "mark", "med2", "medi", "mkmk", "mset", "nukt", "pref",
        "pres", "pstf", "psts", "rclt", "rkrf", "rlig", "rphf", "rtla", "rtlm", "rvrn",
        "stch", "tjmo", "valt", "vatu", "vert", "vjmo", "vrt2",
        # Carries optical size data in GPOS, but substitutes and positions nothing.
        "size",
    }
)  # fmt: skip

# Features with a ``font-variant-*`` equivalent. The class sets it too, so that browsers know
# the intent (and can synthesize the forms where the font lacks them).
FONT_VARIANTS = {
    "afrc": "font-variant-numeric: stacked-fractions",
    "dlig": "font-variant-ligatures: discretionary-ligatures",
    "frac": "font-variant-numeric: diagonal-fractions",
    "fwid": "font-variant-east-asian: full-width",
    "hist": "font-variant-alternates: historical-forms",
    "hlig": "font-variant-ligatures: historical-ligatures",
    "jp04": "font-variant-east-asian: jis04",
    "jp78": "font-variant-east-asian: jis78",
    "jp83": "font-variant-east-asian: jis83",
    "jp90": "font-variant-east-asian: jis90",
    "lnum": "font-variant-numeric: lining-nums",
    "onum": "font-variant-numeric: oldstyle-nums",
    "ordn": "font-variant-numeric: ordinal",
    "pcap": "font-variant-caps: petite-caps",
    "pnum": "font-variant-numeric: proportional-nums",
    "pwid": "font-variant-east-asian: proportional-width",
    "ruby": "font-variant-east-asian: ruby",
    "smcp": "font-variant-caps: small-caps",
    "smpl": "font-variant-east-asian: simplified",
    "subs": "font-variant-position: sub",
    "sups": "font-variant-position: super",
    "titl": "font-variant-caps: titling-caps",
    "tnum": "font-variant-numeric: tabular-nums",
    "trad": "font-variant-east-asian: traditional",
    "unic": "font-variant-caps: unicase",
    "zero": "font-variant-numeric: slashed-zero",
}

# CSS font-stretch percentages of the OS/2 usWidthClass values.
WIDTH_CLASS_STRETCH = {1: 50, 2: 62.5, 3: 75, 4: 87.5, 5: 100, 6: 112.5, 7: 125, 8: 150, 9: 200}


@dataclass(frozen=True)
class VariableAxis:
    """A variation axis of a variable font (``fvar`` values)."""

    tag: str
    minimum: float
    default: float
    maximum: float


@dataclass(frozen=True)
class VariableInstance:
    """A named instance of a variable font, with its axis coordinates."""

    name: str
    coordinates: tuple[tuple[str, float], ...]


@dataclass(frozen=True)
class WebFontEntry:
    """
    The data of one web font file that its ``@font-face`` rule needs.

    ``weight`` and ``stretch`` are single values for static fonts and ``(min, max)`` ranges for
    variable fonts. ``stretch`` is a percentage; ``None`` leaves ``font-stretch`` out.
    """

    file: Path
    format: str
    family: str
    weight: int | tuple[int, int] = 400
    italic: bool = False
    features: tuple[str, ...] = ()
    stretch: float | tuple[float, float] | None = None
    axes: tuple[VariableAxis, ...] = ()
    instances: tuple[VariableInstance, ...] = ()


def _slug(value: str, fallback: str = "font") -> str:
    return re.sub(r"[^a-z0-9_-]+", "-", value.lower()).strip("-") or fallback


def _quote(value: str) -> str:
    return '"' + value.replace("\\", "\\\\").replace('"', '\\"') + '"'


def _url(value: str) -> str:
    # Percent-encode the file name: reserved characters such as "#" would otherwise be
    # parsed as a fragment identifier and break the font request.
    return f'"{url_quote(value, safe="")}"'


def _number(value: float) -> str:
    return f"{value:g}"


def _range(value: float | tuple[float, float], unit: str = "") -> str:
    if isinstance(value, tuple):
        low, high = value
        if low != high:
            return f"{_number(low)}{unit} {_number(high)}{unit}"
        value = low
    return f"{_number(value)}{unit}"


def _sort_value(value: float | tuple[float, float] | None) -> float:
    if value is None:
        return 100
    return value[0] if isinstance(value, tuple) else value


def toggle_features(features: Iterable[str]) -> list[str]:
    """Return the sorted features that a CSS class can usefully turn on."""
    return sorted({tag for tag in features if tag not in DEFAULT_ON_FEATURES})


def _feature_blocks(features: list[str]) -> list[str]:
    """
    Return the feature classes.

    ``font-feature-settings`` is not cumulative: two classes that set it on the same element
    would override each other. Each class therefore sets a custom property, and one rule turns
    on all the features whose property is ``on``. The properties are inherited, so classes on
    nested elements add up too.
    """
    if not features:
        return []
    props = {tag: f"--ft-{_slug(tag)}" for tag in features}
    root = "\n".join(f"  {props[tag]}: off;" for tag in features)
    blocks = [f":root {{\n{root}\n}}"]
    for tag in features:
        declarations = [f"{props[tag]}: on;"]
        if tag in FONT_VARIANTS:
            declarations.append(f"{FONT_VARIANTS[tag]};")
        blocks.append(f".ft-{_slug(tag)} {{ {' '.join(declarations)} }}")
    selectors = ",\n".join(f".ft-{_slug(tag)}" for tag in features)
    settings = ",\n    ".join(f'"{tag}" var({props[tag]})' for tag in features)
    blocks.append(f"{selectors} {{\n  font-feature-settings:\n    {settings};\n}}")
    return blocks


def _axis_value(tag: str, prop: str) -> str:
    if tag == "wght":
        return f"font-weight: var({prop});"
    if tag == "wdth":
        return f"font-stretch: calc(var({prop}) * 1%);"
    return ""


def _instance_class(prefix: str, name: str, index: int, taken: Mapping[str, str]) -> str | None:
    """
    Return the class name of an instance, or ``None`` if the family already has it.

    The same instance name in another format or file of the family is the same instance. An
    instance without a usable name is numbered.
    """
    slug = _slug(name, "")
    if slug:
        base = f"{prefix}-{slug}"
        return None if base in taken else base
    base = f"{prefix}-instance-{index}"
    candidate, counter = base, 2
    while candidate in taken:
        candidate = f"{base}-{counter}"
        counter += 1
    return candidate


def _variable_blocks(family: str, entries: list[WebFontEntry]) -> list[str]:
    """
    Return the custom properties and the instance classes of a variable family.

    ``:root`` holds one property per axis with its default value; each instance class sets all
    of them, and one rule maps them to ``font-weight`` (``wght``), ``font-stretch`` (``wdth``) and
    ``font-variation-settings`` (the other axes). Instances of italic fonts also set
    ``font-style: italic``.
    """
    axes: dict[str, VariableAxis] = {}
    for entry in entries:
        for axis in entry.axes:
            axes.setdefault(axis.tag, axis)
    if not axes:
        return []
    prefix = _slug(family)
    props = {tag: f"--{prefix}-{_slug(tag)}" for tag in axes}
    root = "\n".join(f"  {props[tag]}: {_number(axis.default)};" for tag, axis in axes.items())
    blocks = [f":root {{\n{root}\n}}"]

    classes: dict[str, str] = {}
    for entry in entries:
        for index, instance in enumerate(entry.instances, start=1):
            name = _instance_class(prefix, instance.name, index, classes)
            if name is None:
                continue
            coordinates = dict(instance.coordinates)
            declarations = [
                f"{props[tag]}: {_number(coordinates.get(tag, axis.default))};"
                for tag, axis in axes.items()
            ]
            if entry.italic:
                declarations.append("font-style: italic;")
            classes[name] = f".{name} {{ {' '.join(declarations)} }}"
    if not classes:
        return blocks
    blocks.extend(classes.values())

    declarations = [d for d in (_axis_value(tag, props[tag]) for tag in axes) if d]
    others = [f'"{tag}" var({props[tag]})' for tag in axes if not _axis_value(tag, props[tag])]
    if others:
        declarations.append(f"font-variation-settings: {', '.join(others)};")
    selectors = ",\n".join(f".{name}" for name in classes)
    body = "\n".join(f"  {d}" for d in declarations)
    blocks.append(f"{selectors} {{\n{body}\n}}")
    return blocks


def build_css(entries: Iterable[WebFontEntry]) -> str:
    """Return the CSS with one ``@font-face`` per font and one class per family and feature."""
    entries = sorted(
        entries,
        key=lambda e: (
            e.family,
            _sort_value(e.weight),
            _sort_value(e.stretch),
            e.italic,
            e.file.name,
        ),
    )
    # The formats of the same font share one rule, with the most efficient format first.
    faces: dict[tuple[str, str], list[WebFontEntry]] = {}
    for entry in entries:
        faces.setdefault((entry.family, entry.file.stem), []).append(entry)
    blocks: list[str] = []
    for sources in faces.values():
        first = sources[0]
        sources.sort(key=lambda e: _FORMAT_ORDER.get(e.format, len(_FORMAT_ORDER)))
        src = ",\n       ".join(
            f"url({_url(source.file.name)}) format({_quote(source.format)})" for source in sources
        )
        stretch = (
            f"  font-stretch: {_range(first.stretch, '%')};\n" if first.stretch is not None else ""
        )
        blocks.append(
            "@font-face {\n"
            f"  font-family: {_quote(first.family)};\n"
            f"  src: {src};\n"
            f"  font-weight: {_range(first.weight)};\n"
            f"{stretch}"
            f"  font-style: {'italic' if first.italic else 'normal'};\n"
            "  font-display: swap;\n"
            "}"
        )
    for family in sorted({entry.family for entry in entries}):
        # Generic fallback so text stays readable if the web font fails to load.
        blocks.append(f".family-{_slug(family)} {{ font-family: {_quote(family)}, sans-serif; }}")
    for family in sorted({entry.family for entry in entries}):
        blocks.extend(_variable_blocks(family, [e for e in entries if e.family == family]))
    blocks.extend(_feature_blocks(toggle_features(t for e in entries for t in e.features)))
    return "\n\n".join(blocks) + "\n"


def write_css_kits(entries: Iterable[WebFontEntry], overwrite: bool = True) -> list[Path]:
    """Write one CSS file in each folder that contains converted web fonts."""
    by_folder: dict[Path, list[WebFontEntry]] = defaultdict(list)
    for entry in entries:
        by_folder[entry.file.parent].append(entry)
    written: list[Path] = []
    for folder, folder_entries in by_folder.items():
        path = folder / CSS_FILE_NAME
        counter = 1
        while not overwrite and path.exists():
            path = folder / f"{Path(CSS_FILE_NAME).stem}#{counter}.css"
            counter += 1
        path.write_text(build_css(folder_entries), encoding="utf-8")
        written.append(path)
    return written
