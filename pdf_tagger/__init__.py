"""Tagged PDF generation: hatch call-outs and optional GUI."""

from pdf_tagger.config import DEFAULT_SCALE
from pdf_tagger.writer import TaggedPdfWriter, write_tagged_pdf

__all__ = [
    "DEFAULT_SCALE",
    "TaggedPdfWriter",
    "write_tagged_pdf",
]
