"""
What a PostScript name and the strings of the ``CFF`` table can be.

The strings of a ``CFF`` table are ASCII: a font with other characters in its names fails the
checks of the font validators, and one with characters outside Latin-1 can't be saved at all.
"""

MAX_POSTSCRIPT_NAME_LENGTH = 63

_FORBIDDEN = frozenset("[](){}<>/%")
_FIRST_PRINTABLE = 32
_LAST_PRINTABLE = 126


def postscript_name_error(value: str) -> str | None:
    """
    Says why a string can't be a PostScript name: 1 to 63 printable ASCII characters, without
    spaces and without ``[](){}<>/%``.

    :param value: The name.
    :type value: str
    :return: The reason, or ``None`` when the name is valid.
    :rtype: str | None
    """
    if (
        1 <= len(value) <= MAX_POSTSCRIPT_NAME_LENGTH
        and all(_FIRST_PRINTABLE < ord(c) <= _LAST_PRINTABLE for c in value)
        and not _FORBIDDEN.intersection(value)
    ):
        return None
    return (
        f"'{value}': a PostScript name has 1 to {MAX_POSTSCRIPT_NAME_LENGTH} printable ASCII "
        "characters, without spaces and without [](){}<>/%"
    )


def postscript_name_dropped(value: str) -> str:
    """
    The characters of a string that a PostScript name can't have, each once: those outside
    printable ASCII and ``[](){}<>/%``. White space is left out: a PostScript name is written
    without it.

    :param value: The string, for example a family name.
    :type value: str
    :return: The characters, in the order they are found.
    :rtype: str
    """
    return "".join(
        dict.fromkeys(
            c
            for c in value
            if not c.isspace()
            and (c in _FORBIDDEN or not _FIRST_PRINTABLE < ord(c) <= _LAST_PRINTABLE)
        )
    )


def cff_string_error(value: str) -> str | None:
    """
    Says why a string can't be a name of the ``CFF`` table: it is empty, or it has characters
    that are not printable ASCII.

    :param value: The string.
    :type value: str
    :return: The reason, or ``None`` when the string is valid.
    :rtype: str | None
    """
    if not value.strip():
        return "an empty name is not valid: delete the name instead (cff del-names)"
    wrong = sorted({c for c in value if not _FIRST_PRINTABLE <= ord(c) <= _LAST_PRINTABLE})
    if wrong:
        shown = " ".join(c if c.isprintable() else f"U+{ord(c):04X}" for c in wrong)
        return f"'{value}': the names of the CFF table are ASCII only (not valid: {shown})"
    return None
