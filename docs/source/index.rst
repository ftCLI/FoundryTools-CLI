.. FoundryTools-CLI documentation master file, created by
   sphinx-quickstart on Tue Apr 22 13:26:19 2025.
   You can adapt this file completely to your liking, but it should at least
   contain the root `toctree` directive.

FoundryTools-CLI documentation
=================================
FoundryTools-CLI is a command line interface and a Python library
(``foundrytools_cli.lib``, formerly the standalone FoundryTools package) that
provide a set of tools for working with font files. It is designed to be used
from the command line, allowing users to perform various operations on font
files without the need for a graphical user interface.

The CLI provides a range of commands for manipulating font files, including
converting between different font formats, extracting and modifying font
metadata, and performing various font-related operations. It is built on top of
``foundrytools_cli.lib``, which provides a comprehensive set of tools for
working with font files in Python.

The CLI is designed to be easy to use and provides a consistent interface for
working with different font formats. It is suitable for both developers and
font designers who need to perform various operations on font files from the
command line. The CLI is also extensible, allowing users to add their own
commands and functionality as needed.

.. toctree::
   commands/assistant
   commands/cff
   commands/cmap
   commands/converter
   commands/fix
   commands/font
   commands/gsub
   commands/hhea
   commands/name
   commands/os2
   commands/otf
   commands/post
   commands/print
   commands/ttf
   commands/utils
   :maxdepth: 2
   :caption: Contents:

.. toctree::
   :maxdepth: 2
   :caption: Library API:

   api/foundrytools_cli.lib
