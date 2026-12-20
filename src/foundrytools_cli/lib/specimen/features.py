"""OpenType feature names, short descriptions and sample texts of the specimens.

The descriptions are short paraphrases, not the text of the OpenType registry.
"""

FEATURES: dict[str, tuple[str, str]] = {
    "aalt": ("Access All Alternates", "Gives access to every alternate form of a glyph."),
    "abvm": ("Above-base Mark Positioning", "Positions marks above base glyphs."),
    "blwm": ("Below-base Mark Positioning", "Positions marks below base glyphs."),
    "c2pc": ("Petite Capitals From Capitals", "Turns capitals into petite capitals."),
    "c2sc": ("Small Capitals From Capitals", "Turns capitals into small capitals."),
    "calt": (
        "Contextual Alternates",
        "Swaps glyphs for alternates that fit better with their neighbours.",
    ),
    "case": ("Case-Sensitive Forms", "Adjusts punctuation and figures for all-caps settings."),
    "ccmp": (
        "Glyph Composition / Decomposition",
        "Composes or decomposes characters for correct glyph processing.",
    ),
    "clig": ("Contextual Ligatures", "Ligatures that apply only in a given context."),
    "cpsp": ("Capital Spacing", "Adds tracking to all-caps text."),
    "cv01": ("Character Variant 1", "Alternate forms for a single character."),
    "dlig": ("Discretionary Ligatures", "Decorative ligatures, off by default."),
    "dnom": ("Denominators", "Figures for the denominator of a fraction."),
    "dist": ("Distances", "Adjusts distances between glyphs."),
    "expt": ("Expert Forms", "Expert glyph forms."),
    "frac": ("Fractions", "Builds diagonal fractions from figures and a slash."),
    "fwid": ("Full Widths", "Full-width forms."),
    "hist": ("Historical Forms", "Historical letterforms such as the long s."),
    "hlig": ("Historical Ligatures", "Ligatures of historical typesetting."),
    "hwid": ("Half Widths", "Half-width forms."),
    "init": ("Initial Forms", "Word-initial forms."),
    "isol": ("Isolated Forms", "Isolated forms."),
    "ital": ("Italics", "Italic forms within a roman font."),
    "jalt": ("Justification Alternates", "Wider or narrower alternates for justified text."),
    "kern": ("Kerning", "Adjusts the space between specific pairs of glyphs."),
    "liga": ("Standard Ligatures", "Ligatures recommended for normal text."),
    "lnum": ("Lining Figures", "Figures aligned to cap height."),
    "locl": ("Localized Forms", "Language-specific glyph forms."),
    "mark": ("Mark Positioning", "Attaches marks to base glyphs."),
    "medi": ("Medial Forms", "Word-medial forms."),
    "mkmk": ("Mark to Mark Positioning", "Attaches marks to other marks."),
    "nalt": ("Alternate Annotation Forms", "Circled, boxed or otherwise annotated forms."),
    "numr": ("Numerators", "Figures for the numerator of a fraction."),
    "onum": ("Oldstyle Figures", "Figures with ascenders and descenders."),
    "ordn": ("Ordinals", "Ordinal forms used after figures."),
    "ornm": ("Ornaments", "Ornamental glyphs."),
    "pcap": ("Petite Capitals", "Turns lowercase into petite capitals."),
    "pnum": ("Proportional Figures", "Figures with individual widths."),
    "rlig": ("Required Ligatures", "Ligatures required by the script."),
    "rvrn": ("Required Variation Alternates", "Glyph swaps driven by variation axes."),
    "salt": ("Stylistic Alternates", "Purely stylistic alternate glyphs."),
    "sinf": ("Scientific Inferiors", "Inferior figures for scientific notation."),
    "size": ("Optical Size", "Optical size information."),
    "smcp": ("Small Capitals", "Turns lowercase into small capitals."),
    "ss01": ("Stylistic Set 1", "A set of alternates designed to work together."),
    "subs": ("Subscript", "Subscript forms."),
    "sups": ("Superscript", "Superscript forms."),
    "swsh": ("Swash", "Swash forms."),
    "titl": ("Titling", "Forms designed for titling sizes."),
    "tnum": ("Tabular Figures", "Figures with equal widths for tables."),
    "unic": ("Unicase", "Mixes upper and lowercase forms at one height."),
    "vert": ("Vertical Writing", "Forms for vertical writing."),
    "vkrn": ("Vertical Kerning", "Kerning for vertical text."),
    "zero": ("Slashed Zero", "A zero with a slash or dot."),
}

# Features that are on by default in most layout engines: the "before" sample turns them off.
DEFAULT_ON = {
    "liga",
    "calt",
    "clig",
    "ccmp",
    "locl",
    "rlig",
    "kern",
    "mark",
    "mkmk",
    "rvrn",
    "dist",
    "abvm",
    "blwm",
    "init",
    "medi",
    "fina",
    "isol",
}

# Hand-written samples for features whose effect needs a specific input.
SAMPLES: dict[str, str] = {
    "frac": "1/2  3/4  5/8  11/16  2025/2026",
    "case": "(HAMBURG)  [OSLO]  H-O-H  ¿QUÉ?  ¡HOLA!  «H»  H:O  1–2",
    "kern": "AVATAR  Toyota  LYTA  Wave  P.A.  F.  T,  Vy",
    "cpsp": "HAMBURGEFONSTIV",
    "ordn": "1a 2o 3a 4o  No 1",
    "zero": "0 100 2020 0x0F",
    "lnum": "0123456789 Rp 1976",
    "onum": "0123456789 Rp 1976",
    "pnum": "1111 0000 1010 4711",
    "tnum": "1111 0000 1010 4711",
    "smcp": "Small Capitals 1234",
    "c2sc": "SMALL CAPITALS",
    "pcap": "Petite Capitals",
    "c2pc": "PETITE CAPITALS",
    "liga": "fi fl ff ffi ffl fj ft",
    "dlig": "ct st sp Th",
}


def feature_info(tag: str) -> tuple[str, str]:
    """The name and the description of a feature tag (``ss03``: "Stylistic Set 3")."""
    if tag in FEATURES:
        return FEATURES[tag]
    if tag.startswith("ss") and tag[2:].isdigit():
        return (f"Stylistic Set {int(tag[2:])}", FEATURES["ss01"][1])
    if tag.startswith("cv") and tag[2:].isdigit():
        return (f"Character Variant {int(tag[2:])}", FEATURES["cv01"][1])
    return (tag, "")


#: OpenType language system tag -> its name (the common ones, for the ``locl`` samples).
LANGSYS_NAMES = {
    "dflt": "Default",
    "AZE ": "Azerbaijani",
    "CAT ": "Catalan",
    "CRT ": "Crimean Tatar",
    "KAZ ": "Kazakh",
    "MOL ": "Moldavian",
    "ROM ": "Romanian",
    "TAT ": "Tatar",
    "TRK ": "Turkish",
    "NLD ": "Dutch",
    "PLK ": "Polish",
    "VIT ": "Vietnamese",
    "SRB ": "Serbian",
    "MKD ": "Macedonian",
    "BGR ": "Bulgarian",
    "ISM ": "Inari Sami",
    "KSM ": "Kildin Sami",
    "LSM ": "Lule Sami",
    "NSM ": "Northern Sami",
    "SKS ": "Skolt Sami",
    "SSM ": "Southern Sami",
    "GAG ": "Gagauz",
    "CHU ": "Chuvash",
    "BSH ": "Bashkir",
    "NAV ": "Navajo",
    "ESP ": "Spanish",
    "DEU ": "German",
    "FRA ": "French",
    "ITA ": "Italian",
    "PTG ": "Portuguese",
    "ELL ": "Greek",
    "IPPH": "IPA",
    "APPH": "Americanist",
    "GUA ": "Guarani",
    "MAH ": "Marshallese",
}
