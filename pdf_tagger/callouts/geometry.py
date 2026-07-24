"""Coordinate conversion and call-out box sizing for PyMuPDF."""

from __future__ import annotations

from collections.abc import Sequence
import math
from typing import Any

import fitz


def cm_to_pdf_points(cm: float) -> float:
    """Convert centimetres to PDF points (1 in = 72 pt, 1 in = 2.54 cm)."""
    return float(cm) * 72.0 / 2.54


def pdf_rect_to_fitz_rect(
    llx: float,
    lly: float,
    urx: float,
    ury: float,
    page_height: float,
) -> fitz.Rect:
    """Convert PDF /Rect (bottom-left origin) to PyMuPDF rect (top-left, y down)."""
    return fitz.Rect(llx, page_height - ury, urx, page_height - lly)


def inflate_rect(r: fitz.Rect, outward_pt: float) -> fitz.Rect:
    """Expand ``r`` by ``outward_pt`` on each side (uniform parallel offset for a rectangle)."""
    if outward_pt == 0.0:
        return r
    return fitz.Rect(
        r.x0 - outward_pt,
        r.y0 - outward_pt,
        r.x1 + outward_pt,
        r.y1 + outward_pt,
    )


def hatch_axis_arrow_points(
    hr: fitz.Rect, *, vertical_hatch: bool
) -> tuple[fitz.Point, fitz.Point]:
    """Endpoints for an axis through the hatch center (PyMuPDF page coords).

    * Horizontal hatch: vertical segment, top to bottom.
    * Vertical hatch: horizontal segment, right to left.
    """
    cx = (hr.x0 + hr.x1) / 2.0
    cy = (hr.y0 + hr.y1) / 2.0
    if vertical_hatch:
        return fitz.Point(hr.x1, cy), fitz.Point(hr.x0, cy)
    return fitz.Point(cx, hr.y0), fitz.Point(cx, hr.y1)


_COMPASS_OPPOSITE: dict[str, str] = {
    "N": "S",
    "S": "N",
    "E": "W",
    "W": "E",
    "NE": "SW",
    "SW": "NE",
    "NW": "SE",
    "SE": "NW",
}

_COMPASS_UNIT: dict[str, tuple[float, float]] = {
    "N": (0.0, -1.0),
    "S": (0.0, 1.0),
    "E": (1.0, 0.0),
    "W": (-1.0, 0.0),
    "NE": (1.0, -1.0),
    "NW": (-1.0, -1.0),
    "SE": (1.0, 1.0),
    "SW": (-1.0, 1.0),
}


def opposite_compass_direction(direction: str) -> str:
    """Return the compass direction opposite ``direction`` (e.g. ``N`` → ``S``)."""
    d = direction if direction in _COMPASS_OPPOSITE else "N"
    return _COMPASS_OPPOSITE[d]


def compass_unit_vector(direction: str) -> tuple[float, float]:
    """Unit vector for a compass direction in PyMuPDF page coordinates (y down)."""
    dx, dy = _COMPASS_UNIT.get(direction, (0.0, 1.0))
    n = math.hypot(dx, dy)
    if n < 1e-12:
        return (0.0, 1.0)
    return dx / n, dy / n


def hatch_document_dimensions_cm(row: dict[str, Any]) -> tuple[float, float]:
    """Bluebeam Layout Document Width/Height (cm) from a hatch row."""
    if row.get("document_width_cm") is not None and row.get("document_height_cm") is not None:
        return float(row["document_width_cm"]), float(row["document_height_cm"])
    return float(row["width_cm"]), float(row["height_cm"])


def hatch_rotation_deg(row: dict[str, Any]) -> float:
    """Rotation from a hatch row (pymkup ``rotation_deg`` or equivalent keys)."""
    for key in ("rotation_deg", "rotation", "rotate", "Rotation", "Rotate"):
        v = row.get(key)
        if v is not None:
            try:
                return float(v) % 360.0
            except (TypeError, ValueError):
                pass
    return 0.0


def rotate_point_screen_cw(
    cx: float, cy: float, px: float, py: float, deg: float
) -> tuple[float, float]:
    """Rotate ``(px, py)`` about ``(cx, cy)`` clockwise (PyMuPDF page space, y down)."""
    if abs(deg) < 1e-9:
        return px, py
    rad = math.radians(deg)
    cos_a = math.cos(rad)
    sin_a = math.sin(rad)
    dx = px - cx
    dy = py - cy
    return (
        cx + dx * cos_a + dy * sin_a,
        cy - dx * sin_a + dy * cos_a,
    )


def rotate_vector_screen_cw(ux: float, uy: float, deg: float) -> tuple[float, float]:
    """Rotate a vector clockwise (PyMuPDF page space, y down)."""
    if abs(deg) < 1e-9:
        return ux, uy
    rad = math.radians(deg)
    cos_a = math.cos(rad)
    sin_a = math.sin(rad)
    return (
        ux * cos_a + uy * sin_a,
        -ux * sin_a + uy * cos_a,
    )


def rotate_vector_screen_ccw(ux: float, uy: float, deg: float) -> tuple[float, float]:
    """Rotate a vector counter-clockwise (PDF ``/Rotate``, PyMuPDF page space, y down)."""
    if abs(deg) < 1e-9:
        return ux, uy
    rad = math.radians(deg)
    cos_a = math.cos(rad)
    sin_a = math.sin(rad)
    return (
        ux * cos_a - uy * sin_a,
        ux * sin_a + uy * cos_a,
    )


def _unit_vector(ux: float, uy: float) -> tuple[float, float]:
    n = math.hypot(ux, uy)
    if n < 1e-12:
        return 0.0, 1.0
    return ux / n, uy / n


def hatch_width_axis_unit_vector(rotation_deg: float) -> tuple[float, float]:
    """Unit vector for Bluebeam document width (local +x) in PyMuPDF page space.

    PDF ``/Rotate`` on rectangle annotations is counter-clockwise; using clockwise
    math flips tilted hatches (e.g. 15° becomes -15° on screen).
    """
    return _unit_vector(
        *rotate_vector_screen_ccw(1.0, 0.0, float(rotation_deg) % 360.0)
    )


def hatch_width_arrow_points(
    hr: fitz.Rect,
    *,
    width_cm: float | None = None,
    height_cm: float | None = None,
    rotation_deg: float = 0.0,
    endpoint_inset_pt: float = 0.0,
) -> tuple[fitz.Point, fitz.Point]:
    """Endpoints on the hatch width axis (document width), edge to edge.

    The width axis follows the rectangle ``/Rotate`` angle (local +x, CCW in PDF).
    ``endpoint_inset_pt`` shortens each end (total length reduced by twice that).
    """
    cx = (hr.x0 + hr.x1) / 2.0
    cy = (hr.y0 + hr.y1) / 2.0
    rot = float(rotation_deg) % 360.0
    ux, uy = hatch_width_axis_unit_vector(rot)

    w_doc = float(width_cm) if width_cm is not None else 0.0
    h_doc = float(height_cm) if height_cm is not None else 0.0
    if w_doc > 0.0 and h_doc > 0.0:
        hw = cm_to_pdf_points(w_doc) / 2.0
        hh = cm_to_pdf_points(h_doc) / 2.0
        ux_l, uy_l = rotate_vector_screen_ccw(ux, uy, -rot)
        hits: list[float] = []
        if abs(ux_l) > 1e-12:
            hits.append(hw / abs(ux_l))
        if abs(uy_l) > 1e-12:
            hits.append(hh / abs(uy_l))
        half_len = min(hits) if hits else hw
    elif w_doc > 0.0:
        half_len = cm_to_pdf_points(w_doc) / 2.0
    else:
        half_len = hr.width / 2.0

    inset = max(0.0, float(endpoint_inset_pt))
    half_len = max(0.0, half_len - inset)

    return (
        fitz.Point(cx - ux * half_len, cy - uy * half_len),
        fitz.Point(cx + ux * half_len, cy + uy * half_len),
    )


# Backwards-compatible alias
hatch_short_side_arrow_points = hatch_width_arrow_points


def shear_x_label_point(
    hr: fitz.Rect,
    arrow_start: fitz.Point,
    arrow_end: fitz.Point,
    callout_placement: str,
    *,
    fontsize: float,
    callout_center: tuple[float, float] | None = None,
) -> fitz.Point:
    """Place ``x`` on the hatch side opposite the call-out.

    Uses the arrow perpendicular when ``callout_center`` is given (tilted hatches);
    otherwise falls back to page-compass placement for axis-aligned boxes.
    """
    mid_x = (arrow_start.x + arrow_end.x) / 2.0
    mid_y = (arrow_start.y + arrow_end.y) / 2.0
    hcx = (hr.x0 + hr.x1) / 2.0
    hcy = (hr.y0 + hr.y1) / 2.0

    ax = arrow_end.x - arrow_start.x
    ay = arrow_end.y - arrow_start.y
    alen = math.hypot(ax, ay)
    if alen < 1e-12:
        ux, uy = 1.0, 0.0
    else:
        ux, uy = ax / alen, ay / alen
    px, py = rotate_vector_screen_cw(ux, uy, 90.0)

    if callout_center is not None:
        ccx, ccy = callout_center
        toward_x = ccx - hcx
        toward_y = ccy - hcy
    else:
        toward_x, toward_y = compass_unit_vector(callout_placement)

    if px * toward_x + py * toward_y > 0.0:
        px, py = -px, -py

    offset = max(fontsize * 0.85, 2.0)
    return fitz.Point(mid_x + px * offset, mid_y + py * offset)


def rect_centered_on(anchor_x: float, anchor_y: float, tw: float, th: float) -> fitz.Rect:
    """Axis-aligned rect (tw x th) centered on ``(anchor_x, anchor_y)``."""
    return fitz.Rect(
        anchor_x - tw / 2.0,
        anchor_y - th / 2.0,
        anchor_x + tw / 2.0,
        anchor_y + th / 2.0,
    )


def rect_fits_page_inset(
    tr: fitz.Rect,
    page_rect: fitz.Rect,
    edge_pt: float,
    min_w: float = 12.0,
    min_h: float = 12.0,
) -> bool:
    """True if ``tr`` lies inside the page rect shrunk by ``edge_pt`` on all sides."""
    if tr.is_empty or tr.width < min_w or tr.height < min_h:
        return False
    inner = fitz.Rect(
        page_rect.x0 + edge_pt,
        page_rect.y0 + edge_pt,
        page_rect.x1 - edge_pt,
        page_rect.y1 - edge_pt,
    )
    if inner.is_empty or inner.x1 <= inner.x0 or inner.y1 <= inner.y0:
        return False
    return (
        tr.x0 >= inner.x0 - 1e-3
        and tr.y0 >= inner.y0 - 1e-3
        and tr.x1 <= inner.x1 + 1e-3
        and tr.y1 <= inner.y1 + 1e-3
    )


def rect_overlaps_any(tr: fitz.Rect, obstacles: Sequence[fitz.Rect]) -> bool:
    """True if ``tr`` intersects any obstacle with positive area."""
    for o in obstacles:
        inter = tr & o
        if inter.is_empty:
            continue
        if inter.get_area() > 1e-6:
            return True
    return False


COMPASS_DIRECTION_ORDER: tuple[str, ...] = ("N", "NE", "E", "SE", "S", "SW", "W", "NW")


def direction_attempt_order(preferred: str) -> tuple[str, ...]:
    """Try ``preferred`` first, then the remaining compass directions in fixed order."""
    pref = preferred if preferred in COMPASS_DIRECTION_ORDER else "N"
    rest = tuple(d for d in COMPASS_DIRECTION_ORDER if d != pref)
    return (pref,) + rest


def eight_direction_anchor_centers(
    hr: fitz.Rect,
    *,
    off_ns_pt: float,
    off_ew_pt: float,
) -> list[tuple[str, float, float]]:
    """Eight anchor centers outside the hatch: cardinals on center axes, diagonals on corner rays.

    Order clockwise from North: N, NE, E, SE, S, SW, W, NW. Diagonals sit at distance
    ``L + max(off_ns, off_ew)`` from hatch center along the ray through each corner
    (``L`` = center-to-corner distance).
    """
    hcx = (hr.x0 + hr.x1) / 2.0
    hcy = (hr.y0 + hr.y1) / 2.0
    hw = (hr.x1 - hr.x0) / 2.0
    hh = (hr.y1 - hr.y0) / 2.0
    L = math.hypot(hw, hh)
    off_diag = max(off_ns_pt, off_ew_pt)

    def norm(dx: float, dy: float) -> tuple[float, float]:
        n = math.hypot(dx, dy)
        if n < 1e-12:
            return (0.0, 0.0)
        return (dx / n, dy / n)

    u_nw = norm(-hw, -hh)
    u_ne = norm(hw, -hh)
    u_se = norm(hw, hh)
    u_sw = norm(-hw, hh)

    return [
        ("N", hcx, hr.y0 - off_ns_pt),
        ("NE", hcx + u_ne[0] * (L + off_diag), hcy + u_ne[1] * (L + off_diag)),
        ("E", hr.x1 + off_ew_pt, hcy),
        ("SE", hcx + u_se[0] * (L + off_diag), hcy + u_se[1] * (L + off_diag)),
        ("S", hcx, hr.y1 + off_ns_pt),
        ("SW", hcx + u_sw[0] * (L + off_diag), hcy + u_sw[1] * (L + off_diag)),
        ("W", hr.x0 - off_ew_pt, hcy),
        ("NW", hcx + u_nw[0] * (L + off_diag), hcy + u_nw[1] * (L + off_diag)),
    ]


def rect_corner_nearest_to_point(tr: fitz.Rect, px: float, py: float) -> fitz.Point:
    corners = (
        (tr.x0, tr.y0),
        (tr.x1, tr.y0),
        (tr.x0, tr.y1),
        (tr.x1, tr.y1),
    )
    bx, by = min(corners, key=lambda p: (p[0] - px) ** 2 + (p[1] - py) ** 2)
    return fitz.Point(bx, by)


def callout_leader_points_for_placement(
    placement: str,
    hr: fitz.Rect,
    tr: fitz.Rect,
    *,
    arrow_cx: float,
    arrow_cy: float,
    out_gap: float,
) -> tuple[fitz.Point, fitz.Point, fitz.Point]:
    """Tip (hatch arrow center), elbow mid, join on FreeText rect for compass ``placement``."""
    tip = fitz.Point(arrow_cx, arrow_cy)
    jcx = (tr.x0 + tr.x1) / 2.0
    jcy = (tr.y0 + tr.y1) / 2.0
    if placement == "N":
        mid = fitz.Point(arrow_cx, hr.y0 - out_gap)
        join = fitz.Point(jcx, tr.y1)
    elif placement == "S":
        mid = fitz.Point(arrow_cx, hr.y1 + out_gap)
        join = fitz.Point(jcx, tr.y0)
    elif placement == "E":
        mid = fitz.Point(hr.x1 + out_gap, arrow_cy)
        join = fitz.Point(tr.x0, jcy)
    elif placement == "W":
        mid = fitz.Point(hr.x0 - out_gap, arrow_cy)
        join = fitz.Point(tr.x1, jcy)
    elif placement == "NE":
        mid = fitz.Point(hr.x1 + out_gap, hr.y0 - out_gap)
        join = rect_corner_nearest_to_point(tr, arrow_cx, arrow_cy)
    elif placement == "SE":
        mid = fitz.Point(hr.x1 + out_gap, hr.y1 + out_gap)
        join = rect_corner_nearest_to_point(tr, arrow_cx, arrow_cy)
    elif placement == "SW":
        mid = fitz.Point(hr.x0 - out_gap, hr.y1 + out_gap)
        join = rect_corner_nearest_to_point(tr, arrow_cx, arrow_cy)
    elif placement == "NW":
        mid = fitz.Point(hr.x0 - out_gap, hr.y0 - out_gap)
        join = rect_corner_nearest_to_point(tr, arrow_cx, arrow_cy)
    else:
        mid = fitz.Point((tip.x + jcx) / 2.0, (tip.y + jcy) / 2.0)
        join = rect_corner_nearest_to_point(tr, arrow_cx, arrow_cy)
    return tip, mid, join


def choose_callout_rect_avoiding_obstacles(
    *,
    tw: float,
    th: float,
    page_rect: fitz.Rect,
    edge_pt: float,
    hr: fitz.Rect,
    off_ns_pt: float,
    off_ew_pt: float,
    obstacles: Sequence[fitz.Rect],
    preferred_direction: str = "N",
) -> tuple[fitz.Rect, str]:
    """Pick a FreeText rectangle that fits the page inset and does not overlap obstacles.

    Tries the eight compass anchors in :func:`direction_attempt_order` (preferred first),
    each raw then inset-clamped. If none avoid obstacles, places at the preferred anchor
    anyway (inset-clamped to the page).
    """
    anchors_map = {
        name: (ax, ay)
        for name, ax, ay in eight_direction_anchor_centers(
            hr, off_ns_pt=off_ns_pt, off_ew_pt=off_ew_pt
        )
    }

    def acceptable(tr: fitz.Rect) -> fitz.Rect | None:
        tr = tr & page_rect
        if tr.is_empty:
            return None
        if not rect_fits_page_inset(tr, page_rect, edge_pt):
            return None
        if rect_overlaps_any(tr, obstacles):
            return None
        return tr

    for name in direction_attempt_order(preferred_direction):
        ax, ay = anchors_map[name]
        base = rect_centered_on(ax, ay, tw, th)
        ok = acceptable(base)
        if ok is not None:
            return ok, name
        clamped = shift_rect_into_page_inset(base, page_rect, edge_pt)
        if clamped != base:
            ok = acceptable(clamped)
            if ok is not None:
                return ok, name

    pref = (
        preferred_direction
        if preferred_direction in anchors_map
        else "N"
    )
    pax, pay = anchors_map[pref]
    fallback = shift_rect_into_page_inset(
        rect_centered_on(pax, pay, tw, th),
        page_rect,
        edge_pt,
    ) & page_rect
    return fallback, pref


def shift_rect_into_page_inset(
    tr: fitz.Rect,
    page_rect: fitz.Rect,
    edge_pt: float,
) -> fitz.Rect:
    """Translate ``tr`` as little as possible so it lies inside the inset page bounds."""
    inner = fitz.Rect(
        page_rect.x0 + edge_pt,
        page_rect.y0 + edge_pt,
        page_rect.x1 - edge_pt,
        page_rect.y1 - edge_pt,
    )
    if inner.is_empty:
        return tr & page_rect
    dx = 0.0
    dy = 0.0
    if tr.x0 < inner.x0:
        dx = inner.x0 - tr.x0
    elif tr.x1 > inner.x1:
        dx = inner.x1 - tr.x1
    if tr.y0 < inner.y0:
        dy = inner.y0 - tr.y0
    elif tr.y1 > inner.y1:
        dy = inner.y1 - tr.y1
    return fitz.Rect(tr.x0 + dx, tr.y0 + dy, tr.x1 + dx, tr.y1 + dy)


def pad_label_for_callout_vertical_center(label: str) -> str:
    """Surround body text with blank lines.

    PDF FreeText is drawn from the top of the box; ``/Q`` only affects horizontal
    alignment. One empty line above and below the content yields approximate
    vertical centering for typical call-out labels.
    """
    body = (label or "").strip("\n")
    if not body:
        return "\n\n"
    return "\n" + body + "\n"


def measure_callout_box(
    label: str,
    fontsize: float = 6,
    fontname: str = "helv",
    pad_x: float = 0.5,
    pad_y: float = 0.15,
    line_factor: float = 1.18,
) -> tuple[float, float]:
    """Tight width/height (pt) for FreeText: text metrics plus minimal padding.

    Note: Do not force width ≫ height here; a wide box with centered text looks
    like large side padding. Blank lines used for vertical centering still add
    real height between the border and the first/last text line.
    """
    lines = label.split("\n") if label else [""]
    widths = [
        fitz.get_text_length(line, fontname=fontname, fontsize=fontsize)
        for line in lines
    ]
    max_w = max(widths) if widths else 0.0
    line_h = fontsize * line_factor
    inner_h = line_h * len(lines)
    tw = max_w + 2 * pad_x
    th = inner_h + 2 * pad_y
    tw = max(tw, fontsize * 1.25)
    th = max(th, fontsize + 2 * pad_y)
    return tw, th
