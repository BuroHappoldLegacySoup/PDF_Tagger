"""High-level tagged PDF generation."""

from __future__ import annotations

from collections import defaultdict
from pathlib import Path

import fitz

from pdf_tagger.hatch_rows import extract_hatch_rows
from pdf_tagger.callouts.bluebeam_layout import normalize_hatch_document_dimensions
from pdf_tagger.callouts.geometry import pdf_rect_to_fitz_rect
from pdf_tagger.callouts.hatch_annotator import HatchCalloutAnnotator
from pdf_tagger.callouts.text_boxes import TextBoxExtractor
from pdf_tagger.config import (
    ANNOTATION_MODE_REGULAR,
    DEFAULT_SCALE,
    DEFAULT_CALLOUT_DIRECTION,
    DEFAULT_CALLOUT_FONT_SIZE,
)


class TaggedPdfWriter:
    """Read hatch data from a PDF, add call-outs, and save the result."""

    def __init__(self, annotator: HatchCalloutAnnotator | None = None) -> None:
        self._annotator = annotator or HatchCalloutAnnotator()

    def write(
        self,
        src_path: str | Path,
        scale: int = DEFAULT_SCALE,
        out_path: str | Path | None = None,
        *,
        callout_fontsize: float = DEFAULT_CALLOUT_FONT_SIZE,
        preferred_callout_direction: str = DEFAULT_CALLOUT_DIRECTION,
        annotation_mode: str = ANNOTATION_MODE_REGULAR,
        shear_diameter_mm: int | None = None,
        shear_x_spacing_cm: float | None = None,
        shear_y_spacing_cm: float | None = None,
    ) -> Path:
        src = Path(src_path).resolve()
        if out_path is None:
            out = src.with_name(src.stem + "_tagged" + src.suffix)
        else:
            out = Path(out_path).expanduser().resolve()
            if out.suffix.lower() != ".pdf":
                out = out.with_suffix(".pdf")
            out.parent.mkdir(parents=True, exist_ok=True)

        doc = fitz.open(str(src))
        try:
            rows = extract_hatch_rows(doc)

            if not rows:
                raise ValueError("No hatch-filled markups found; no output written.")

            normalize_hatch_document_dimensions(rows)
            page_indices = sorted({r["page_index"] for r in rows})
            page_text_boxes = {
                pidx: TextBoxExtractor.entries_from_page(doc[pidx])
                for pidx in page_indices
            }
            deleted_text_box_xrefs: set[int] = set()
            used_text_box_xrefs: dict[int, set[int]] = defaultdict(set)
            page_hatch_rects: dict[int, list[fitz.Rect]] = defaultdict(list)
            for row in rows:
                pidx = row["page_index"]
                llx, lly, urx, ury = row["rect_pdf"]
                ph = doc[pidx].rect.height
                page_hatch_rects[pidx].append(
                    pdf_rect_to_fitz_rect(llx, lly, urx, ury, ph)
                )
            placed_callout_rects: dict[int, list[fitz.Rect]] = defaultdict(list)
            for pidx in page_indices:
                for annot in doc[pidx].annots() or []:
                    if annot.type[0] != fitz.PDF_ANNOT_FREE_TEXT:
                        continue
                    if (annot.info.get("subject") or "").strip() != "Call-out":
                        continue
                    placed_callout_rects[pidx].append(fitz.Rect(annot.rect))

            per_page_stack: dict[int, int] = {}
            for row in rows:
                pidx = row["page_index"]
                per_page_stack[pidx] = per_page_stack.get(pidx, 0) + 1
                stack_i = per_page_stack[pidx] - 1
                page = doc[pidx]
                self._annotator.add_for_hatch(
                    page,
                    row,
                    stack_i,
                    scale,
                    page_text_boxes,
                    deleted_text_box_xrefs,
                    used_text_box_xrefs,
                    page_hatch_rects,
                    placed_callout_rects,
                    callout_fontsize=callout_fontsize,
                    preferred_callout_direction=preferred_callout_direction,
                    annotation_mode=annotation_mode,
                    shear_diameter_mm=shear_diameter_mm,
                    shear_x_spacing_cm=shear_x_spacing_cm,
                    shear_y_spacing_cm=shear_y_spacing_cm,
                )

            doc.save(str(out), garbage=4, deflate=True, incremental=False)
        finally:
            doc.close()

        return out


def write_tagged_pdf(
    src_path: str | Path,
    scale: int = DEFAULT_SCALE,
    out_path: str | Path | None = None,
    *,
    callout_fontsize: float = DEFAULT_CALLOUT_FONT_SIZE,
    preferred_callout_direction: str = DEFAULT_CALLOUT_DIRECTION,
    annotation_mode: str = ANNOTATION_MODE_REGULAR,
    shear_diameter_mm: int | None = None,
    shear_x_spacing_cm: float | None = None,
    shear_y_spacing_cm: float | None = None,
) -> Path:
    """Convenience wrapper around :class:`TaggedPdfWriter`."""
    return TaggedPdfWriter().write(
        src_path,
        scale=scale,
        out_path=out_path,
        callout_fontsize=callout_fontsize,
        preferred_callout_direction=preferred_callout_direction,
        annotation_mode=annotation_mode,
        shear_diameter_mm=shear_diameter_mm,
        shear_x_spacing_cm=shear_x_spacing_cm,
        shear_y_spacing_cm=shear_y_spacing_cm,
    )
