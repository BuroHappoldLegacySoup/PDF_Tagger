"""Patch pymkup: its __init__ indexes metadata['Creator'], which raises KeyError when /Creator is absent."""

from __future__ import annotations

from pathlib import Path


def apply_pymkup_missing_creator_fix() -> None:
    import pymkup.pymkup as mod

    if getattr(mod.Pymkup, "_pdf_tagger_creator_fix_applied", False):
        return

    from pdfreader import PDFDocument

    def __init__(self, file):
        self.file = file
        p = Path(file)
        self.inpfn = str(p.resolve())

        try:
            self.fd = open(self.inpfn, "rb")
        except FileNotFoundError:
            raise FileNotFoundError(f"PDF file not found: {self.inpfn}")

        try:
            self.template_pdf = PDFDocument(self.fd)
            # Upstream did: "Bluebeam" in self.template_pdf.metadata['Creator']
            # That raises KeyError when the Info dict has no /Creator (valid PDFs).
            # The expression was unused; omit the lookup.
            self.all_pages = [p for p in self.template_pdf.pages()]
        except Exception as e:
            self.fd.close()
            raise ValueError(f"Failed to parse PDF '{self.inpfn}': {e}") from e

        self.spaces_path = {}

    mod.Pymkup.__init__ = __init__
    mod.Pymkup._pdf_tagger_creator_fix_applied = True
