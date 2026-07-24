"""Extract hatch-filled Bluebeam markups from a PDF via PyMuPDF."""

from __future__ import annotations

import math
import re
from typing import Any

import fitz

from pdf_tagger.callouts.bluebeam_layout import parse_caption_area_m2

_PTS_PER_CM = 72.0 / 2.54

_HATCH_SUBJECTS = frozenset({"Rectangle", "Area Measurement"})


def _annot_has_hatch_pattern(doc: fitz.Document, xref: int) -> bool:
    try:
        typ, _val = doc.xref_get_key(xref, "Pattern")
    except (RuntimeError, ValueError, TypeError):
        return False
    return typ == "xref"


def _rect_pdf_from_annot(annot: fitz.Annot, page_height: float) -> tuple[float, float, float, float]:
    r = annot.rect
    return (float(r.x0), float(page_height - r.y1), float(r.x1), float(page_height - r.y0))


def _bbox_dims_cm(rect_pdf: tuple[float, float, float, float]) -> tuple[float, float]:
    llx, lly, urx, ury = rect_pdf
    w_cm = (urx - llx) / _PTS_PER_CM
    h_cm = (ury - lly) / _PTS_PER_CM
    return round(w_cm, 4), round(h_cm, 4)


def _rotation_deg(doc: fitz.Document, xref: int) -> float:
    try:
        typ, val = doc.xref_get_key(xref, "Rotate")
    except (RuntimeError, ValueError, TypeError):
        return 0.0
    if typ not in ("int", "float", "number"):
        return 0.0
    try:
        return float(val) % 360.0
    except (TypeError, ValueError):
        return 0.0


def _hatch_pattern_name(doc: fitz.Document, xref: int) -> str:
    try:
        typ, val = doc.xref_get_key(xref, "PatternName")
    except (RuntimeError, ValueError, TypeError):
        return ""
    if typ != "string":
        return ""
    return str(val).strip("()").strip()


def _hatch_line_orientation(doc: fitz.Document, xref: int) -> str:
    """Return ``horizontal`` or ``vertical`` from the hatch pattern matrix, else ``horizontal``."""
    try:
        typ, pat_xref_s = doc.xref_get_key(xref, "Pattern")
    except (RuntimeError, ValueError, TypeError):
        return "horizontal"
    if typ != "xref":
        return "horizontal"
    try:
        pat_xref = int(pat_xref_s.split()[0])
        _ptyp, matrix_s = doc.xref_get_key(pat_xref, "Matrix")
    except (RuntimeError, ValueError, TypeError):
        return "horizontal"
    nums = re.findall(r"-?[\d.]+", str(matrix_s))
    if len(nums) < 4:
        return "horizontal"
    a, b, c, d = (float(nums[i]) for i in range(4))
    if abs(b) > abs(a) and abs(b) > abs(c):
        return "vertical"
    if abs(c) > abs(a) and abs(c) > abs(d):
        return "vertical"
    return "horizontal"


_LINE_WIDTH_OP_RE = re.compile(r"(?<![\d./])([\d.]+)\s+w\b")
_XREF_REF_RE = re.compile(r"(\d+)\s+0\s+R")


def _float_from_xref_key(doc: fitz.Document, xref: int, key: str) -> float | None:
    try:
        typ, val = doc.xref_get_key(xref, key)
    except (RuntimeError, ValueError, TypeError):
        return None
    if typ not in ("int", "float", "number"):
        return None
    try:
        f = float(val)
    except (TypeError, ValueError):
        return None
    return f if f > 0.0 else None


def _pattern_matrix_scale(matrix_s: str) -> float:
    nums = re.findall(r"-?[\d.]+", str(matrix_s))
    if len(nums) < 4:
        return 1.0
    a, b, c, d = (float(nums[i]) for i in range(4))
    return max(math.hypot(a, b), math.hypot(c, d), 1e-12)


def _linewidth_from_stream(stream: bytes | None) -> float | None:
    if not stream:
        return None
    text = stream.decode("latin-1", errors="ignore")
    for match in _LINE_WIDTH_OP_RE.finditer(text):
        try:
            width = float(match.group(1))
        except ValueError:
            continue
        if width > 0.0:
            return width
    return None


def _child_xrefs_from_object(doc: fitz.Document, xref: int) -> list[int]:
    try:
        raw = doc.xref_object(xref)
    except (RuntimeError, ValueError, TypeError):
        return []
    return [int(m.group(1)) for m in _XREF_REF_RE.finditer(raw)]


def _linewidth_in_xref_subgraph(
    doc: fitz.Document,
    xref: int,
    *,
    seen: set[int] | None = None,
) -> float | None:
    if seen is None:
        seen = set()
    if xref in seen:
        return None
    seen.add(xref)

    for key in ("LineWidth", "HatchLineWidth", "LineThickness"):
        width = _float_from_xref_key(doc, xref, key)
        if width is not None:
            return width

    try:
        width = _linewidth_from_stream(doc.xref_stream(xref))
        if width is not None:
            return width
    except (RuntimeError, ValueError, TypeError):
        pass

    for child in _child_xrefs_from_object(doc, xref):
        width = _linewidth_in_xref_subgraph(doc, child, seen=seen)
        if width is not None:
            return width
    return None


def _markup_border_width_pt(doc: fitz.Document, xref: int) -> float | None:
    try:
        typ, bs_s = doc.xref_get_key(xref, "BS")
        if typ == "xref":
            bs_xref = int(bs_s.split()[0])
            width = _float_from_xref_key(doc, bs_xref, "W")
            if width is not None:
                return width
        elif typ == "dict":
            match = re.search(r"/W\s+([\d.]+)", str(bs_s))
            if match:
                width = float(match.group(1))
                if width > 0.0:
                    return width
    except (RuntimeError, ValueError, TypeError):
        pass

    try:
        raw = doc.xref_object(xref)
        match = re.search(r"/BS\s*<<[^>]*/W\s+([\d.]+)", raw, flags=re.DOTALL)
        if match:
            width = float(match.group(1))
            if width > 0.0:
                return width
    except (RuntimeError, ValueError, TypeError):
        pass

    try:
        typ, val = doc.xref_get_key(xref, "Border")
    except (RuntimeError, ValueError, TypeError):
        return None
    if typ != "array":
        return None
    nums = re.findall(r"-?[\d.]+", str(val))
    if len(nums) < 3:
        return None
    try:
        width = float(nums[2])
    except (TypeError, ValueError):
        return None
    return width if width > 0.0 else None


def hatch_line_thickness_pt(doc: fitz.Document, xref: int) -> float:
    """Hatch fill line width in PDF points (page space), or ``0.0`` if unknown."""
    try:
        typ, pat_xref_s = doc.xref_get_key(xref, "Pattern")
        if typ == "xref":
            pat_xref = int(pat_xref_s.split()[0])
            width = _linewidth_in_xref_subgraph(doc, pat_xref)
            if width is not None:
                try:
                    mtyp, matrix_s = doc.xref_get_key(pat_xref, "Matrix")
                    scale = (
                        _pattern_matrix_scale(matrix_s)
                        if mtyp == "array"
                        else 1.0
                    )
                except (RuntimeError, ValueError, TypeError):
                    scale = 1.0
                return width * scale
    except (RuntimeError, ValueError, TypeError):
        pass

    border = _markup_border_width_pt(doc, xref)
    return border if border is not None else 0.0


def _row_from_annot(
    doc: fitz.Document,
    page_index: int,
    annot: fitz.Annot,
    *,
    page_height: float,
) -> dict[str, Any] | None:
    subject = (annot.info.get("subject") or "").strip()
    if subject not in _HATCH_SUBJECTS:
        return None
    if not _annot_has_hatch_pattern(doc, annot.xref):
        return None

    rect_pdf = _rect_pdf_from_annot(annot, page_height)
    w_cm, h_cm = _bbox_dims_cm(rect_pdf)
    uuid = (annot.info.get("id") or "").strip()
    row: dict[str, Any] = {
        "page_index": page_index,
        "rect_pdf": rect_pdf,
        "width_cm": w_cm,
        "height_cm": h_cm,
        "subject": subject,
        "hatch_subject": subject,
        "uuid": uuid,
        "rotation_deg": _rotation_deg(doc, annot.xref),
        "hatch_pattern": _hatch_line_orientation(doc, annot.xref),
        "pattern_name": _hatch_pattern_name(doc, annot.xref),
        "hatch_line_thickness_pt": hatch_line_thickness_pt(doc, annot.xref),
    }

    if subject == "Area Measurement":
        caption = (annot.info.get("content") or "").strip()
        area_m2 = parse_caption_area_m2(caption)
        if area_m2 is not None:
            row["caption_area_m2"] = area_m2
        row["area_caption"] = caption

    return row


def extract_hatch_rows(doc: fitz.Document) -> list[dict[str, Any]]:
    """Return hatch-filled markup rows (rectangles and area measurements)."""
    rows: list[dict[str, Any]] = []
    for page_index in range(len(doc)):
        page = doc[page_index]
        ph = page.rect.height
        for annot in page.annots() or []:
            row = _row_from_annot(doc, page_index, annot, page_height=ph)
            if row is not None:
                rows.append(row)
    return rows
