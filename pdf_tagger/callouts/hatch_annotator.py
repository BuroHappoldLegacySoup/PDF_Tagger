"""Place FreeText call-out annotations beside hatch rectangles."""

from __future__ import annotations

import logging
import os
from typing import Any

import fitz

from pdf_tagger.callouts.callout_style import finalize_callout_appearance
from pdf_tagger.callouts.bluebeam_layout import (
    is_area_measurement_hatch,
    layout_for_hatch,
    shear_real_area_m2,
)
from pdf_tagger.callouts.geometry import (
    COMPASS_DIRECTION_ORDER,
    callout_leader_points_for_placement,
    choose_callout_rect_avoiding_obstacles,
    cm_to_pdf_points,
    hatch_axis_arrow_points,
    hatch_width_arrow_points,
    inflate_rect,
    rotate_vector_screen_ccw,
    shear_x_label_point,
    measure_callout_box,
    pad_label_for_callout_vertical_center,
    pdf_rect_to_fitz_rect,
)
from pdf_tagger.callouts.label_builder import CalloutLabelBuilder, ShearCalloutLabelBuilder
from pdf_tagger.config import (
    ANNOTATION_MODE_REGULAR,
    ANNOTATION_MODE_SHEAR,
    CALLOUT_HATCH_OFFSET_HORIZONTAL_CM,
    CALLOUT_HATCH_OFFSET_VERTICAL_CM,
    CALLOUT_PAGE_EDGE_INSET_CM,
    DEFAULT_CALLOUT_DIRECTION,
    DEFAULT_CALLOUT_FONT_SIZE,
    D_SLASH_TEXT_BOX_SEARCH_OFFSET_CM,
)

logger = logging.getLogger(__name__)

# Set PDF_TAGGER_DEBUG_TEXT_BOX_DELETE=1 to print Text Box deletion diagnostics to stderr
# (otherwise use: logging.getLogger("pdf_tagger.callouts.hatch_annotator").setLevel(logging.DEBUG)).
_TEXT_BOX_DELETE_DEBUG_ENV = os.environ.get(
    "PDF_TAGGER_DEBUG_TEXT_BOX_DELETE", ""
).strip().lower() in ("1", "true", "yes")
_stderr_debug_handler_added = False


def _ensure_text_box_delete_debug_logging() -> None:
    """If env opt-in is set, attach a stderr handler once so DEBUG lines are visible."""
    global _stderr_debug_handler_added
    if not _TEXT_BOX_DELETE_DEBUG_ENV or _stderr_debug_handler_added:
        return
    _stderr_debug_handler_added = True
    h = logging.StreamHandler()
    h.setFormatter(
        logging.Formatter("[pdf_tagger text_box_delete] %(levelname)s: %(message)s")
    )
    logger.addHandler(h)
    logger.setLevel(logging.DEBUG)
    logger.propagate = False


def _callout_obstacle_rects(
    page_index: int,
    page_hatch_rects: dict[int, list[fitz.Rect]],
    page_text_boxes: dict[int, list[dict[str, Any]]],
    deleted_text_box_xrefs: set[int],
    placed_callout_rects: dict[int, list[fitz.Rect]],
) -> list[fitz.Rect]:
    """Rects the call-out FreeText box must not overlap (hatches, Text Boxes, prior call-outs)."""
    obs: list[fitz.Rect] = []
    obs.extend(page_hatch_rects.get(page_index, []))
    for e in page_text_boxes.get(page_index, []):
        xr = int(e.get("xref", 0))
        if xr in deleted_text_box_xrefs:
            continue
        r = e.get("rect")
        if isinstance(r, fitz.Rect):
            obs.append(r)
    obs.extend(placed_callout_rects.get(page_index, []))
    return obs


def _freetext_nm_on_page(page: fitz.Page) -> list[str]:
    """Non-empty /NM values PyMuPDF exposes for annotations on this page (for mismatch hints)."""
    out: list[str] = []
    for ann in page.annots() or []:
        nid = (ann.info.get("id") or "").strip()
        if nid:
            out.append(nid)
    return out


def _add_shear_x_mark(
    page: fitz.Page,
    center: fitz.Point,
    *,
    rotation_deg: float,
    size: float,
) -> None:
    """Draw an ``x`` with line annotations (reliable at any hatch rotation)."""
    half = size * 0.42
    rot = float(rotation_deg) % 360.0
    for extra in (45.0, 135.0):
        ux, uy = rotate_vector_screen_ccw(1.0, 0.0, rot + extra)
        p1 = fitz.Point(center.x - ux * half, center.y - uy * half)
        p2 = fitz.Point(center.x + ux * half, center.y + uy * half)
        leg = page.add_line_annot(p1, p2)
        leg.set_colors(stroke=(0, 0, 0))
        leg.set_border(width=0.75)
        leg.set_info(subject="Shear x mark")
        leg.update()


def _add_shear_arrow_inside_hatch(
    page: fitz.Page,
    hatch_rect: fitz.Rect,
    *,
    width_cm: float,
    height_cm: float,
    rotation_deg: float,
    callout_placement: str,
    callout_rect: fitz.Rect,
    fontsize: float,
    hatch_line_thickness_pt: float = 0.0,
) -> None:
    """Arrow along document width; ``x`` opposite the call-out, rotated when tilted."""
    line_thickness = max(0.0, float(hatch_line_thickness_pt))
    p1, p2 = hatch_width_arrow_points(
        hatch_rect,
        width_cm=width_cm,
        height_cm=height_cm,
        rotation_deg=rotation_deg,
        endpoint_inset_pt=line_thickness,
    )
    axis = page.add_line_annot(p1, p2)
    axis.set_colors(stroke=(0, 0, 0))
    axis.set_border(width=0.75)
    axis.set_line_ends(
        fitz.PDF_ANNOT_LE_OPEN_ARROW,
        fitz.PDF_ANNOT_LE_OPEN_ARROW,
    )
    axis.set_info(subject="Shear hatch width")
    axis.update()

    callout_cx = (callout_rect.x0 + callout_rect.x1) / 2.0
    callout_cy = (callout_rect.y0 + callout_rect.y1) / 2.0
    label_pt = shear_x_label_point(
        hatch_rect,
        p1,
        p2,
        callout_placement,
        fontsize=fontsize,
        callout_center=(callout_cx, callout_cy),
    )
    _add_shear_x_mark(
        page,
        label_pt,
        rotation_deg=rotation_deg,
        size=fontsize + 2.0,
    )


class HatchCalloutAnnotator:
    """Add a FreeText call-out beside a hatch rectangle with a leader line."""

    @staticmethod
    def _delete_source_text_box(
        page: fitz.Page,
        nm: str | None,
        content: str,
        deleted_xrefs: set[int],
    ) -> None:
        """Remove the Text Box used for dXX/YY, by /NM when possible else by exact body text.

        Diagnostics: set environment variable ``PDF_TAGGER_DEBUG_TEXT_BOX_DELETE=1``, or set
        this module's logger to DEBUG. Explains recoverable ``load_annot`` failures (PyMuPDF
        raises if /NM is not on this page; older code assumed ``None`` and crashed).
        """
        _ensure_text_box_delete_debug_logging()
        page_no = page.number + 1  # 1-based for humans

        if nm:
            # PyMuPDF raises if /NM is missing on this page (e.g. already deleted, or
            # pymkup's NM string does not match MuPDF's); it does not return None.
            try:
                a = page.load_annot(nm)
            except Exception as exc:
                a = None
                nms = _freetext_nm_on_page(page) if logger.isEnabledFor(logging.DEBUG) else []
                logger.debug(
                    "page %s: page.load_annot(%r) raised %s: %s. "
                    "Uncaught, this aborted the run. Common causes: (1) this Text Box was "
                    "already deleted for an earlier hatch on the same page while /NM is still "
                    "in the cached nearest-text data; (2) /NM from pymkup does not match the "
                    "string PyMuPDF compares. Fix: catch and fall back to matching by body text. "
                    "Non-empty /NM on page right now (PyMuPDF annot.info id): %s",
                    page_no,
                    nm,
                    type(exc).__name__,
                    exc,
                    nms[:25] if nms else "(none or not scanned)",
                )
            else:
                logger.debug(
                    "page %s: page.load_annot(%r) succeeded (xref=%s).",
                    page_no,
                    nm,
                    a.xref if a is not None else None,
                )
            if a is not None and a.xref not in deleted_xrefs:
                if a.type[0] == fitz.PDF_ANNOT_FREE_TEXT and (
                    (a.info.get("subject") or "") == "Text Box"
                ):
                    xr = a.xref
                    page.delete_annot(a)
                    deleted_xrefs.add(xr)
                    logger.debug(
                        "page %s: removed source Text Box by /NM (xref=%s).",
                        page_no,
                        xr,
                    )
                    return
            if nm and a is not None and a.xref in deleted_xrefs:
                logger.debug(
                    "page %s: load_annot(%r) hit xref=%s already in deleted_xrefs; "
                    "trying body-text fallback.",
                    page_no,
                    nm,
                    a.xref,
                )
        c = content.strip()
        if not c:
            logger.debug(
                "page %s: no body text to match; done (nm=%r).",
                page_no,
                nm,
            )
            return
        for a in page.annots() or []:
            if a.type[0] != fitz.PDF_ANNOT_FREE_TEXT:
                continue
            if (a.info.get("subject") or "") != "Text Box":
                continue
            if (a.info.get("content") or "").strip() != c:
                continue
            if a.xref in deleted_xrefs:
                continue
            xr = a.xref
            page.delete_annot(a)
            deleted_xrefs.add(xr)
            logger.debug(
                "page %s: removed source Text Box by exact body text (xref=%s); "
                "used when /NM lookup failed, was skipped, or annot was already removed by /NM.",
                page_no,
                xr,
            )
            return
        logger.debug(
            "page %s: no Text Box removed (nm=%r, content snippet=%r). "
            "If load_annot failed earlier, the annot was likely already gone.",
            page_no,
            nm,
            (c[:80] + "…") if len(c) > 80 else c,
        )

    def add_for_hatch(
        self,
        page: fitz.Page,
        row: dict[str, Any],
        _stack_index: int,
        scale: int,
        page_text_boxes: dict[int, list[dict[str, Any]]],
        deleted_text_box_xrefs: set[int],
        used_text_box_xrefs: dict[int, set[int]],
        page_hatch_rects: dict[int, list[fitz.Rect]],
        placed_callout_rects: dict[int, list[fitz.Rect]],
        *,
        callout_fontsize: float | None = None,
        preferred_callout_direction: str | None = None,
        annotation_mode: str = ANNOTATION_MODE_REGULAR,
        shear_diameter_mm: int | None = None,
        shear_x_spacing_cm: float | None = None,
        shear_y_spacing_cm: float | None = None,
    ) -> None:
        llx, lly, urx, ury = row["rect_pdf"]
        pr = page.rect
        ph = pr.height

        hr = pdf_rect_to_fitz_rect(llx, lly, urx, ury, ph)
        is_shear = annotation_mode == ANNOTATION_MODE_SHEAR

        arrow_cx = (hr.x0 + hr.x1) / 2.0
        arrow_cy = (hr.y0 + hr.y1) / 2.0

        if not is_shear:
            vertical_hatch = (row.get("hatch_pattern") or "").strip().lower() == "vertical"
            p1, p2 = hatch_axis_arrow_points(hr, vertical_hatch=vertical_hatch)
            axis = page.add_line_annot(p1, p2)
            axis.set_colors(stroke=(0, 0, 0))
            axis.set_border(width=0.75)
            axis.set_line_ends(
                fitz.PDF_ANNOT_LE_OPEN_ARROW,
                fitz.PDF_ANNOT_LE_OPEN_ARROW,
            )
            axis.set_info(subject="Hatch axis")
            axis.update()

        fontsize = (
            float(callout_fontsize)
            if callout_fontsize is not None
            else DEFAULT_CALLOUT_FONT_SIZE
        )
        fontname = "helv"
        pref_dir = (preferred_callout_direction or DEFAULT_CALLOUT_DIRECTION).strip()
        if pref_dir not in COMPASS_DIRECTION_ORDER:
            pref_dir = DEFAULT_CALLOUT_DIRECTION
        pidx = row["page_index"]

        is_area_meas = False
        if is_shear:
            if (
                shear_diameter_mm is None
                or shear_x_spacing_cm is None
                or shear_y_spacing_cm is None
            ):
                raise ValueError(
                    "Shear mode requires diameter and X/Y spacing values."
                )
            is_area_meas = is_area_measurement_hatch(row)
            if is_area_meas:
                area_m2 = shear_real_area_m2(page, row, scale)
                label = ShearCalloutLabelBuilder.build_for_area_measurement_hatch(
                    area_m2,
                    diameter_mm=shear_diameter_mm,
                    x_spacing_cm=shear_x_spacing_cm,
                    y_spacing_cm=shear_y_spacing_cm,
                )
                rot_deg = 0.0
            else:
                doc_w, doc_h, rot_deg = layout_for_hatch(page, row)
                label = ShearCalloutLabelBuilder.build_for_hatch(
                    row,
                    scale,
                    diameter_mm=shear_diameter_mm,
                    x_spacing_cm=shear_x_spacing_cm,
                    y_spacing_cm=shear_y_spacing_cm,
                    document_width_cm=doc_w,
                    document_height_cm=doc_h,
                )
            source_tb_nm = None
            source_text = ""
            should_delete = False
        else:
            d_slash_search_rect = inflate_rect(
                hr, cm_to_pdf_points(D_SLASH_TEXT_BOX_SEARCH_OFFSET_CM)
            )
            entries = page_text_boxes.get(pidx, [])
            label, source_tb_nm, source_text, should_delete, source_xref = (
                CalloutLabelBuilder.build(
                    row,
                    scale,
                    entries,
                    used_text_box_xrefs[pidx],
                    deleted_text_box_xrefs,
                    arrow_cx,
                    arrow_cy,
                    search_rect=d_slash_search_rect,
                )
            )
            if source_xref is not None:
                used_text_box_xrefs[pidx].add(source_xref)

        label = pad_label_for_callout_vertical_center(label)
        text_rgb = (0, 0, 0) if is_shear else ((1, 0, 0) if source_xref is None else (0, 0, 0))
        tw, th = measure_callout_box(label, fontsize=fontsize, fontname=fontname)

        out_gap = 6.0
        edge_pt = cm_to_pdf_points(CALLOUT_PAGE_EDGE_INSET_CM)
        off_ns_pt = cm_to_pdf_points(CALLOUT_HATCH_OFFSET_VERTICAL_CM)
        off_ew_pt = cm_to_pdf_points(CALLOUT_HATCH_OFFSET_HORIZONTAL_CM)
        cx = arrow_cx
        cy = arrow_cy

        obstacles = _callout_obstacle_rects(
            pidx,
            page_hatch_rects,
            page_text_boxes,
            deleted_text_box_xrefs,
            placed_callout_rects,
        )
        tr, placement = choose_callout_rect_avoiding_obstacles(
            tw=tw,
            th=th,
            page_rect=pr,
            edge_pt=edge_pt,
            hr=hr,
            off_ns_pt=off_ns_pt,
            off_ew_pt=off_ew_pt,
            obstacles=obstacles,
            preferred_direction=pref_dir,
        )

        tip, mid, join = callout_leader_points_for_placement(
            placement,
            hr,
            tr,
            arrow_cx=cx,
            arrow_cy=cy,
            out_gap=out_gap,
        )

        annot = page.add_freetext_annot(
            tr,
            label,
            fontsize=fontsize,
            fontname=fontname,
            text_color=text_rgb,
            fill_color=(1, 1, 0.9),
            border_width=0.25,
            callout=[tip, mid, join],
            line_end=fitz.PDF_ANNOT_LE_CIRCLE,
            align=fitz.TEXT_ALIGN_CENTER,
        )
        annot.set_info(subject="Call-out")
        annot.update()
        finalize_callout_appearance(
            annot,
            tip,
            box_fill_rgb=(1.0, 1.0, 0.9),
            line_end_fill_rgb=(0.0, 0.0, 0.0),
            line_end_scale=0.5,
        )

        placed_callout_rects[pidx].append(tr)

        if is_shear and not is_area_meas:
            _add_shear_arrow_inside_hatch(
                page,
                hr,
                width_cm=doc_w,
                height_cm=doc_h,
                rotation_deg=rot_deg,
                callout_placement=placement,
                callout_rect=tr,
                fontsize=fontsize,
                hatch_line_thickness_pt=float(
                    row.get("hatch_line_thickness_pt") or 0.0
                ),
            )

        if should_delete:
            self._delete_source_text_box(
                page, source_tb_nm, source_text, deleted_text_box_xrefs
            )
