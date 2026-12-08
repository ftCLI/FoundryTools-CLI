"""Exceptions raised by :class:`~foundrytools_cli.lib.core.font.Font`."""

__all__ = ["FontConversionError", "FontError"]


class FontError(Exception):
    """The ``FontError`` class is a custom exception class for font-related errors."""


class FontConversionError(Exception):
    """The ``FontConversionError`` class is a custom exception class for font conversion errors."""
