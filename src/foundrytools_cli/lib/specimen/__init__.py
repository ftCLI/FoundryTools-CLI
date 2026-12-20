"""
Font specimens: what a specimen shows of a family or a font (:mod:`.data`), the web page that
shows it (:mod:`.web`) and the PDF (:mod:`.pdf`, with Typst).
"""

from foundrytools_cli.lib.specimen.data import (
    DEFAULT_SAMPLE_TEXT,
    hyperglot_available,
    specimen_data,
)
from foundrytools_cli.lib.specimen.pdf import (
    PdfSpecimenOptions,
    build_pdf_specimen,
    typst_available,
)
from foundrytools_cli.lib.specimen.web import (
    WebSpecimenOptions,
    build_web_specimen,
    specimen_groups,
)

__all__ = [
    "DEFAULT_SAMPLE_TEXT",
    "PdfSpecimenOptions",
    "WebSpecimenOptions",
    "build_pdf_specimen",
    "build_web_specimen",
    "hyperglot_available",
    "specimen_data",
    "specimen_groups",
    "typst_available",
]
