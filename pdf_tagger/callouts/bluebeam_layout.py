"""Read Bluebeam rectangle layout and Area Measurement captions from PyMuPDF."""

from __future__ import annotations

import re
from typing import Any

import fitz

from pdf_tagger.callouts.geometry import pdf_rect_to_fitz_rect

_PTS_PER_CM = 72.0 / 2.54

_XREF_SIZE_KEYS: tuple[tuple[str, str], ...] = (
    (r"/Width\s+(-?[\d.]+)", "w"),
    (r"/Height\s+(-?[\d.]+)", "h"),
    (r"/DocumentWidth\s+(-?[\d.]+)", "w"),
    (r"/DocumentHeight\s+(-?[\d.]+)", "h"),
    (r"/BBWidth\s+(-?[\d.]+)", "w"),
    (r"/BBHeight\s+(-?[\d.]+)", "h"),
)


def _pts_to_cm(pts: float) -> float:
    return float(pts) / _PTS_PER_CM


def is_area_measurement_hatch(row: dict[str, Any]) -> bool:
    """True for Bluebeam Area Measurement markups (hatched shape with area caption)."""
    for key in ("hatch_subject", "subject"):
        if (row.get(key) or "").strip().lower() == "area measurement":
            return True
    return False


def parse_caption_area_m2(caption: str) -> float | None:
    """Parse a Bluebeam measurement caption into area in m².

    Examples: ``55 sq m``, ``600 sf``, ``12.5 m²``.
    """
    text = (caption or "").strip()
    if not text:
        return None
    text = text.replace("\u00b2", "2").replace("²", "2")
    text = re.sub(r"\s+", " ", text)

    m = re.match(r"^([\d.,]+)\s*(.+)$", text, flags=re.IGNORECASE)
    if not m:
        return None
    try:
        value = float(m.group(1).replace(",", ""))
    except ValueError:
        return None
    if value <= 0.0:
        return None

    unit = m.group(2).strip().lower().rstrip(".")
    unit_compact = unit.replace(" ", "")

    if unit_compact in ("sqm", "m2", "sq.m", "squaremeter", "squaremeters"):
        return value
    if unit in ("sq m", "sq m."):
        return value
    if unit_compact in ("sf", "sqft", "ft2", "sq.ft", "squarefeet", "squarefoot"):
        return value * 0.09290304
    if unit_compact in ("sqcm", "cm2", "sq.cm"):
        return value * 1e-4
    if unit_compact in ("sqmm", "mm2", "sq.mm"):
        return value * 1e-6
    if unit_compact in ("sqin", "in2", "sq.in"):
        return value * 0.00064516
    if unit_compact in ("acre", "acres", "ac"):
        return value * 4046.8564224
    if unit_compact in ("ha", "hectare", "hectares"):
        return value * 10000.0

    return None


def _area_m2_from_area_measurement(page: fitz.Page, row: dict[str, Any]) -> float:
    stored = row.get("caption_area_m2")
    if stored is not None:
        try:
            val = float(stored)
            if val > 0.0:
                return round(val, 1)
        except (TypeError, ValueError):
            pass

    caption = (row.get("area_caption") or "").strip()
    if caption:
        parsed = parse_caption_area_m2(caption)
        if parsed is not None:
            return round(parsed, 1)

    annot = _find_markup_annot(page, row, subject="Area Measurement")
    if annot is not None:
        parsed = parse_caption_area_m2((annot.info.get("content") or "").strip())
        if parsed is not None:
            return round(parsed, 1)

    raise ValueError(
        "Could not parse Area Measurement caption for hatch area; "
        f"caption was {row.get('area_caption')!r}."
    )


def _find_markup_annot(
    page: fitz.Page, row: dict[str, Any], *, subject: str
) -> fitz.Annot | None:
    nm = (row.get("uuid") or "").strip()
    llx, lly, urx, ury = row["rect_pdf"]
    ph = page.rect.height
    hr = pdf_rect_to_fitz_rect(llx, lly, urx, ury, ph)

    if nm:
        for annot in page.annots() or []:
            if (annot.info.get("id") or "").strip() != nm:
                continue
            if (annot.info.get("subject") or "").strip() == subject:
                return annot

    best: fitz.Annot | None = None
    best_area = 0.0
    for annot in page.annots() or []:
        if (annot.info.get("subject") or "").strip() != subject:
            continue
        inter = annot.rect & hr
        if inter.is_empty:
            continue
        area = inter.get_area()
        if area > best_area:
            best_area = area
            best = annot
    return best


def _parse_sizes_from_xref_object(raw: str) -> tuple[float | None, float | None]:
    w_pt = h_pt = None
    for pattern, which in _XREF_SIZE_KEYS:
        m = re.search(pattern, raw, flags=re.IGNORECASE)
        if not m:
            continue
        val = float(m.group(1))
        if val <= 0.0:
            continue
        if which == "w" and w_pt is None:
            w_pt = val
        elif which == "h" and h_pt is None:
            h_pt = val
    return w_pt, h_pt


def _sizes_from_xref_keys(doc: fitz.Document, xref: int) -> tuple[float | None, float | None]:
    w_pt = h_pt = None
    skip = frozenset(
        {
            "BS",
            "Border",
            "Rotate",
            "F",
            "Rect",
            "P",
            "AP",
            "NM",
            "Subtype",
            "Type",
            "C",
            "IC",
            "CA",
            "Pattern",
            "PatternName",
            "Subj",
            "RD",
        }
    )
    try:
        keys = doc.xref_get_keys(xref)
    except (RuntimeError, ValueError, TypeError):
        return None, None

    for key in keys:
        bare = key.strip("/")
        if bare in skip:
            continue
        low = bare.lower()
        try:
            typ, val = doc.xref_get_key(xref, key)
        except (RuntimeError, ValueError, TypeError):
            continue
        if typ not in ("int", "float", "number"):
            continue
        try:
            f = float(val)
        except (TypeError, ValueError):
            continue
        if f <= 0.0:
            continue
        if "width" in low and w_pt is None:
            w_pt = f
        elif "height" in low and h_pt is None:
            h_pt = f
    return w_pt, h_pt


def _find_rectangle_annot(page: fitz.Page, row: dict[str, Any]) -> fitz.Annot | None:
    return _find_markup_annot(page, row, subject="Rectangle")


def shear_real_area_m2(page: fitz.Page, row: dict[str, Any], scale: int) -> float:
    """Real-world hatch area in m² (rectangle or area measurement)."""
    if is_area_measurement_hatch(row):
        return _area_m2_from_area_measurement(page, row)

    doc_w, doc_h, _ = layout_for_hatch(page, row)
    x_m = round((doc_w * scale) / 100.0, 1)
    y_m = round((doc_h * scale) / 100.0, 1)
    return round(x_m * y_m, 1)


def layout_from_page(
    page: fitz.Page, row: dict[str, Any]
) -> tuple[float, float, float] | None:
    """Return ``(document_width_cm, document_height_cm, rotation_deg)`` or ``None``."""
    annot = _find_rectangle_annot(page, row)
    if annot is None:
        return None

    doc = page.parent
    xref = annot.xref
    w_pt, h_pt = None, None
    try:
        raw = doc.xref_object(xref)
        w_pt, h_pt = _parse_sizes_from_xref_object(raw)
    except (RuntimeError, ValueError, TypeError):
        pass
    if w_pt is None or h_pt is None:
        kw, kh = _sizes_from_xref_keys(doc, xref)
        w_pt = w_pt or kw
        h_pt = h_pt or kh

    rot = float(annot.rotation) % 360.0

    if w_pt is not None and h_pt is not None:
        return round(_pts_to_cm(w_pt), 4), round(_pts_to_cm(h_pt), 4), rot

    return None


def normalize_hatch_document_dimensions(rows: list[dict[str, Any]]) -> None:
    """Fill ``document_width_cm`` / ``document_height_cm`` on tilted rows from upright partners.

    When a rectangle is rotated ~45°, its ``/Rect`` bbox is square and pymkup cannot
    recover true layout width/height. Copy from an unrotated hatch on the same page
    (same pattern) when available — e.g. the same rectangle placed twice for testing.
    """
    by_page: dict[int, list[dict[str, Any]]] = {}
    for row in rows:
        by_page.setdefault(int(row["page_index"]), []).append(row)

    for page_rows in by_page.values():
        upright = [
            r
            for r in page_rows
            if abs(float(r.get("rotation_deg", 0.0)) % 180.0) < 1.0
            and abs(float(r["width_cm"]) - float(r["height_cm"])) > 0.05
        ]
        if not upright:
            continue
        default_ref = upright[0]
        for row in page_rows:
            rot = abs(float(row.get("rotation_deg", 0.0)) % 180.0)
            w = float(row["width_cm"])
            h = float(row["height_cm"])
            if rot < 1.0 or rot > 179.0:
                row.setdefault("document_width_cm", w)
                row.setdefault("document_height_cm", h)
                continue
            if abs(w - h) > 0.05:
                row.setdefault("document_width_cm", w)
                row.setdefault("document_height_cm", h)
                continue
            pat = row.get("hatch_pattern") or ""
            ref = next(
                (r for r in upright if (r.get("hatch_pattern") or "") == pat),
                default_ref,
            )
            row["document_width_cm"] = float(ref["width_cm"])
            row["document_height_cm"] = float(ref["height_cm"])


def layout_for_hatch(
    page: fitz.Page,
    row: dict[str, Any],
) -> tuple[float, float, float]:
    """Document width/height (cm) and rotation for a hatch row."""
    from_pdf = layout_from_page(page, row)
    if from_pdf is not None:
        return from_pdf

    if row.get("document_width_cm") is not None and row.get("document_height_cm") is not None:
        w = float(row["document_width_cm"])
        h = float(row["document_height_cm"])
    else:
        w = float(row["width_cm"])
        h = float(row["height_cm"])

    rot = float(row.get("rotation_deg", 0.0)) % 360.0
    return w, h, rot
