"""Deprecated: renamed :mod:`foundrytools_cli.lib.utils.css_builder`."""

import warnings

from foundrytools_cli.lib.utils.css_builder import (
    CSS_FILE_NAME,
    WebFontEntry,
    build_css,
    write_css_kits,
)

__all__ = ["CSS_FILE_NAME", "WebFontEntry", "build_css", "write_css_kits"]

warnings.warn(
    "foundrytools_cli.lib.utils.css_kit is deprecated; use foundrytools_cli.lib.utils.css_builder",
    DeprecationWarning,
    stacklevel=2,
)
