"""Collect plain text from Text Box FreeText annotations."""

from __future__ import annotations

from typing import Any

import fitz


class TextBoxExtractor:
    """Plain text from Text Box FreeText annotations on a PyMuPDF page."""

    @staticmethod
    def entries_from_page(page: fitz.Page) -> list[dict[str, Any]]:
        """Each entry has ``text``, ``nm`` (may be empty), ``xref``, and center ``cx``/``cy`` (PyMuPDF space)."""
        found: list[dict[str, Any]] = []
        for annot in page.annots() or []:
            if annot.type[0] != fitz.PDF_ANNOT_FREE_TEXT:
                continue
            if (annot.info.get("subject") or "") != "Text Box":
                continue
            t = (annot.info.get("content") or "").strip()
            if not t:
                continue
            nm = (annot.info.get("id") or "").strip()
            r = annot.rect
            cx = (r.x0 + r.x1) / 2.0
            cy = (r.y0 + r.y1) / 2.0
            found.append(
                {
                    "text": t,
                    "nm": nm,
                    "xref": int(annot.xref),
                    "cx": cx,
                    "cy": cy,
                    "rect": fitz.Rect(r),
                }
            )
        return found
