"""Parse dXX/YY hatch spacing tokens from annotation text."""

from __future__ import annotations

import re


class DSlashParser:
    """Extract (xx, yy) from strings like ``d20/30`` or ``d12/3.5``.

    ``XX`` is an integer; ``YY`` is a float literal of 1–5 characters (e.g.
    ``5``, ``30``, ``3.5``, ``12.5``, ``100.5``).
    """

    _PATTERN = re.compile(
        r"d\s*(\d+)\s*/\s*((?:\d+\.\d*|\.\d+|\d+))",
        flags=re.IGNORECASE,
    )

    @classmethod
    def parse(cls, text: str | None) -> tuple[int, float] | None:
        if not text:
            return None
        m = cls._PATTERN.search(str(text))
        if not m:
            return None
        xx_s, yy_s = m.group(1), m.group(2).strip()
        if not (1 <= len(yy_s) <= 5):
            return None
        try:
            yy = float(yy_s)
        except ValueError:
            return None
        return int(xx_s), yy
