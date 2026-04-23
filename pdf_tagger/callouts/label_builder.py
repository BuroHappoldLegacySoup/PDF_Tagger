"""Build call-out label text from hatch rows and page text boxes."""

from __future__ import annotations

import math
from typing import Any

import fitz

from pdf_tagger.callouts.d_slash import DSlashParser


def _dist2(ax: float, ay: float, bx: float, by: float) -> float:
    dx = ax - bx
    dy = ay - by
    return dx * dx + dy * dy


class CalloutLabelBuilder:
    """Build call-out body from hatch pattern, dimensions (cm), scale, and dXX/YY text."""

    @staticmethod
    def build(
        row: dict[str, Any],
        scale: int,
        page_entries: list[dict[str, Any]],
        used_text_box_xrefs: set[int],
        deleted_text_box_xrefs: set[int],
        hatch_cx: float,
        hatch_cy: float,
        *,
        search_rect: fitz.Rect | None = None,
    ) -> tuple[str, str | None, str, bool, int | None]:
        """Pick a Text Box and return ``(label, nm, text, should_delete, source_xref)``.

        ``source_xref`` is ``None`` when no qualifying Text Box exists on the page; the label
        is then a fallback message for the PDF call-out.

        Only Text Boxes whose body contains a valid ``dXX/YY`` token are considered.
        If ``search_rect`` is set, only Text Boxes whose center lies inside that rectangle
        (the bounds of the hatch plus a fixed outward offset) are considered.

        Candidates are sorted by distance to the hatch center (same coordinate system as
        ``cx``/``cy``). The closest annotation whose ``xref`` is not in ``used_text_box_xrefs``
        and not in ``deleted_text_box_xrefs`` supplies the label and is eligible for deletion.
        If every remaining ``dXX/YY`` box is already used, the closest such box still defines
        the label but ``should_delete`` is ``False`` (one text box is only consumed once).
        """
        alive = [
            e
            for e in page_entries
            if int(e.get("xref", 0)) not in deleted_text_box_xrefs
        ]
        d_slash: list[dict[str, Any]] = []
        for e in alive:
            text = (e.get("text") or "").strip()
            prs = DSlashParser.parse(text)
            if prs is None:
                continue
            _xx, yy0 = prs
            if yy0 <= 0:
                continue
            cx = float(e.get("cx", 0.0))
            cy = float(e.get("cy", 0.0))
            if search_rect is not None and not search_rect.contains(
                fitz.Point(cx, cy)
            ):
                continue
            d_slash.append(
                {
                    **e,
                    "_parsed": prs,
                    "_d2": _dist2(hatch_cx, hatch_cy, cx, cy),
                }
            )
        if not d_slash:
            return "closest text not found", None, "", False, None
        d_slash.sort(key=lambda e: e["_d2"])

        chosen: dict[str, Any] | None = None
        should_delete = False
        for e in d_slash:
            xr = int(e["xref"])
            if xr not in used_text_box_xrefs:
                chosen = e
                should_delete = True
                break
        if chosen is None:
            chosen = d_slash[0]
            should_delete = False

        pr_chosen = chosen["_parsed"]
        xx, yy = pr_chosen
        source_nm = ((chosen.get("nm") or "") or "").strip() or None
        source_text = (chosen.get("text") or "").strip()
        source_xref = int(chosen["xref"])

        w_cm = float(row["width_cm"])
        h_cm = float(row["height_cm"])
        pat = (row.get("hatch_pattern") or "").strip().lower()
        is_horizontal = pat == "horizontal"
        is_vertical = pat == "vertical"
        if not is_horizontal and not is_vertical:
            is_horizontal = True

        if is_horizontal:
            bars = math.ceil((h_cm * scale) / yy)
            l_m = round((w_cm * scale) / 100.0, 1)
        else:
            bars = math.ceil((w_cm * scale) / yy)
            l_m = round((h_cm * scale) / 100.0, 1)

        d_token = f"d{xx}/{yy:g}"
        label = f"{bars} {d_token} \n L = {l_m} m"
        return label, source_nm, source_text, should_delete, source_xref
