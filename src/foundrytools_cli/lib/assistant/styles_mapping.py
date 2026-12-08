"""
The styles mapping used by ``ftcli assistant``: the style words paired with each ``usWeightClass``
and ``usWidthClass`` value, with the italic and oblique slopes, and the optical size words.

The mapping is stored as JSON, in the same format used by FoundryTools-CLI 1.x, so that existing
``styles_mapping.json`` files keep working::

    {
        "weights": {"400": ["Rg", "Regular"], ...},
        "widths": {"5": ["Nor", "Normal"], ...},
        "italics": ["It", "Italic"],
        "obliques": ["Obl", "Oblique"],
        "optical_sizes": [["Capt", "Caption"], ["Txt", "Text"], ...]
    }

``optical_sizes`` was added in FoundryTools-CLI 3.0; files without it get the defaults.

Each value is a pair of words: the short one first, the long one second.
"""

import json
from dataclasses import dataclass, field
from pathlib import Path

StyleWords = tuple[str, str]

# Values below 250 are avoided on purpose: old Windows GDI versions synthesize bold for fonts with
# usWeightClass < 250.
DEFAULT_WEIGHTS: dict[int, StyleWords] = {
    250: ("Th", "Thin"),
    275: ("XLt", "ExtraLight"),
    300: ("Lt", "Light"),
    350: ("Bk", "Book"),
    400: ("Rg", "Regular"),
    500: ("Md", "Medium"),
    600: ("SBd", "SemiBold"),
    700: ("Bd", "Bold"),
    800: ("XBd", "ExtraBold"),
    850: ("Hvy", "Heavy"),
    900: ("Blk", "Black"),
    950: ("Ult", "Ultra"),
}

# usWidthClass names as defined by the OpenType specification.
DEFAULT_WIDTHS: dict[int, StyleWords] = {
    1: ("UltCn", "UltraCondensed"),
    2: ("XCn", "ExtraCondensed"),
    3: ("Cn", "Condensed"),
    4: ("SCn", "SemiCondensed"),
    5: ("Nor", "Normal"),
    6: ("SExp", "SemiExpanded"),
    7: ("Exp", "Expanded"),
    8: ("XExp", "ExtraExpanded"),
    9: ("UltExp", "UltraExpanded"),
}

DEFAULT_ITALIC: StyleWords = ("It", "Italic")
DEFAULT_OBLIQUE: StyleWords = ("Obl", "Oblique")

# Optical size words, from the smallest size to the largest. OS/2 has no class for optical sizes,
# so they are plain word pairs.
DEFAULT_OPTICAL_SIZES: list[StyleWords] = [
    ("Capt", "Caption"),
    ("Sm", "Small"),
    ("Txt", "Text"),
    ("Subh", "Subhead"),
    ("Disp", "Display"),
    ("Hdln", "Headline"),
    ("Pstr", "Poster"),
]


class StylesMappingError(Exception):
    """Raised when a styles mapping file cannot be read."""


def _sorted_words(words: list[str] | tuple[str, ...]) -> StyleWords:
    if len(words) != 2:
        raise StylesMappingError(f"Expected a short and a long word, got {list(words)}")
    short, long = sorted((str(words[0]), str(words[1])), key=len)
    return short, long


@dataclass
class StylesMapping:
    """The style words paired with weight classes, width classes and slopes."""

    weights: dict[int, StyleWords] = field(default_factory=lambda: dict(DEFAULT_WEIGHTS))
    widths: dict[int, StyleWords] = field(default_factory=lambda: dict(DEFAULT_WIDTHS))
    italic: StyleWords = DEFAULT_ITALIC
    oblique: StyleWords = DEFAULT_OBLIQUE
    optical_sizes: list[StyleWords] = field(default_factory=lambda: list(DEFAULT_OPTICAL_SIZES))

    @classmethod
    def load(cls, file: Path) -> "StylesMapping":
        """
        Reads a styles mapping from a JSON file.

        :param file: The path of the ``styles_mapping.json`` file.
        :return: The styles mapping.
        """
        try:
            data = json.loads(Path(file).read_text(encoding="utf-8"))
            return cls(
                weights={int(k): _sorted_words(v) for k, v in data["weights"].items()},
                widths={int(k): _sorted_words(v) for k, v in data["widths"].items()},
                italic=_sorted_words(data["italics"]),
                oblique=_sorted_words(data["obliques"]),
                optical_sizes=[
                    _sorted_words(v)
                    for v in data.get("optical_sizes", [list(w) for w in DEFAULT_OPTICAL_SIZES])
                ],
            )
        except (OSError, ValueError, KeyError, TypeError) as e:
            raise StylesMappingError(f"Invalid styles mapping file {file}: {e}") from e

    def save(self, file: Path) -> None:
        """
        Writes the styles mapping to a JSON file, creating the parent directory if needed.

        :param file: The path of the ``styles_mapping.json`` file.
        """
        data = {
            "weights": {str(k): list(v) for k, v in sorted(self.weights.items())},
            "widths": {str(k): list(v) for k, v in sorted(self.widths.items())},
            "italics": list(self.italic),
            "obliques": list(self.oblique),
            "optical_sizes": [list(v) for v in self.optical_sizes],
        }
        file = Path(file)
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(json.dumps(data, indent=4) + "\n", encoding="utf-8")

    def reset_weights(self) -> None:
        """Restores the default weights."""
        self.weights = dict(DEFAULT_WEIGHTS)

    def reset_widths(self) -> None:
        """Restores the default widths."""
        self.widths = dict(DEFAULT_WIDTHS)

    def reset_optical_sizes(self) -> None:
        """Restores the default optical size words."""
        self.optical_sizes = list(DEFAULT_OPTICAL_SIZES)

    def optical_words(self, word: str) -> StyleWords:
        """
        Returns the optical size words matching a short or long word, ignoring case and spaces.
        Unmapped words are used as both words; an empty word gives empty words.
        """
        key = word.replace(" ", "").lower()
        if not key:
            return "", ""
        for words in self.optical_sizes:
            if key in (w.replace(" ", "").lower() for w in words):
                return words
        return word, word

    def weight_words(self, weight_class: int) -> StyleWords:
        """
        Returns the words for a weight class. Unmapped values use the number as both words.
        """
        return self.weights.get(weight_class, (str(weight_class), str(weight_class)))

    def width_words(self, width_class: int) -> StyleWords:
        """
        Returns the words for a width class. Unmapped values use the number as both words.
        """
        return self.widths.get(width_class, (str(width_class), str(width_class)))
