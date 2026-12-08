from foundrytools_cli import __version__
from foundrytools_cli.lib.core import tables
from foundrytools_cli.lib.core.font import Font
from foundrytools_cli.lib.utils.font_finder import FontFinder

VERSION = __version__
__all__ = ["VERSION", "Font", "FontFinder", "tables"]
