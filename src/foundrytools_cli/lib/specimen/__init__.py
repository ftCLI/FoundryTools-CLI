"""
Font specimens: what a specimen shows of a family or a font (:mod:`.data`), and the web page that
shows it (:mod:`.web`).
"""

from foundrytools_cli.lib.specimen.data import (
    DEFAULT_SAMPLE_TEXT,
    hyperglot_available,
    specimen_data,
)
from foundrytools_cli.lib.specimen.web import (
    WebSpecimenOptions,
    build_web_specimen,
    specimen_groups,
)

__all__ = [
    "DEFAULT_SAMPLE_TEXT",
    "WebSpecimenOptions",
    "build_web_specimen",
    "hyperglot_available",
    "specimen_data",
    "specimen_groups",
]
