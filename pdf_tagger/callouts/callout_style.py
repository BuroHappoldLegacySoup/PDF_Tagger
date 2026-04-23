"""Post-process FreeText callouts for line-end fill, box fill, and end size (Bluebeam / viewers)."""

from __future__ import annotations

import re

import fitz


def _pdf_rgb_array(rgb: tuple[float, float, float]) -> str:
    r, g, b = (float(x) for x in rgb)
    return f"[{r:g} {g:g} {b:g}]"


def _callout_ap_n_xref(doc: fitz.Document, annot_xref: int) -> int | None:
    raw = doc.xref_object(annot_xref)
    m = re.search(r"/N\s+(\d+)\s+0\s+R", raw)
    return int(m.group(1)) if m else None


def _patch_callout_ap_stream(
    stream: str,
    tip: fitz.Point,
    *,
    box_fill_rgb: tuple[float, float, float],
    line_end_fill_rgb: tuple[float, float, float],
    line_end_scale: float,
) -> str | None:
    """Scale circle line-end about ``tip`` and separate fill colors (MuPDF-style /N stream)."""
    s = stream.replace("\r\n", "\n")
    m = re.search(r"(.*?\nS\n)((?:[^\n]+\n)+?b\n)(.*)\Z", s, re.DOTALL)
    if not m:
        return None
    head, circ, tail = m.groups()
    cx, cy = float(tip.x), float(tip.y)
    sc = float(line_end_scale)
    lr, lg, lb = (float(x) for x in line_end_fill_rgb)
    inj = (
        f"q\n"
        f"1 0 0 1 {cx:g} {cy:g} cm\n"
        f"{sc:g} 0 0 {sc:g} 0 0 cm\n"
        f"1 0 0 1 {-cx:g} {-cy:g} cm\n"
        f"{lr:g} {lg:g} {lb:g} rg\n"
    )
    br, bg, bb = (float(x) for x in box_fill_rgb)
    restore = f"Q\n{br:g} {bg:g} {bb:g} rg\n"
    return head + inj + circ + restore + tail


def finalize_callout_appearance(
    annot: fitz.Annot,
    tip: fitz.Point,
    *,
    box_fill_rgb: tuple[float, float, float] = (1.0, 1.0, 0.9),
    line_end_fill_rgb: tuple[float, float, float] = (0.0, 0.0, 0.0),
    line_end_scale: float = 0.5,
) -> None:
    """After a single ``annot.update()``: keep box fill, black scaled line-end (PDF /IC + /AP).

    Do **not** call ``annot.update()`` again afterward (MuPDF would drop ``/IC``).

    ``line_end_scale`` matches Bluebeam-style ``50%`` relative to the library default (~100%).
    """
    page = annot.parent
    doc = page.parent
    ax = annot.xref

    doc.xref_set_key(ax, "C", _pdf_rgb_array(box_fill_rgb))
    doc.xref_set_key(ax, "IC", _pdf_rgb_array(line_end_fill_rgb))

    nx = _callout_ap_n_xref(doc, ax)
    if nx is None:
        return
    try:
        raw = doc.xref_stream(nx).decode("latin-1", errors="replace")
    except (RuntimeError, ValueError, TypeError):
        return
    patched = _patch_callout_ap_stream(
        raw,
        tip,
        box_fill_rgb=box_fill_rgb,
        line_end_fill_rgb=line_end_fill_rgb,
        line_end_scale=line_end_scale,
    )
    if patched is None:
        return
    try:
        doc.update_stream(nx, patched.encode("latin-1", errors="strict"), compress=True)
    except (RuntimeError, ValueError, TypeError):
        return
