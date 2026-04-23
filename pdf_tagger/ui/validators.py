"""Tkinter validation and output filename helpers."""

from __future__ import annotations

import re
from pathlib import Path


class PositiveIntegerEntryValidator:
    """Tk ``validatecommand``: allow empty while editing; otherwise digits only and > 0."""

    @staticmethod
    def ok_if_changed(P: str) -> bool:
        if P == "":
            return True
        if not P.isdigit():
            return False
        return int(P) > 0


_FONT_SIZE_PARTIAL = re.compile(r"^\d+$|^\d+\.$|^\d+\.\d$")


class FontSizeEntryValidator:
    """Tk ``validatecommand``: optional empty while editing; positive float, at most one decimal."""

    @staticmethod
    def ok_if_changed(P: str) -> bool:
        if P == "":
            return True
        return bool(_FONT_SIZE_PARTIAL.fullmatch(P))


class FontSizeParseError(ValueError):
    """Raised when font size input is not a usable number ≥ minimum."""


def parse_callout_font_size(
    raw: str,
    *,
    default: float,
    minimum: float,
) -> float:
    """Parse UI font size; empty uses ``default``. One decimal place; ``minimum`` enforced."""
    s = (raw or "").strip()
    if not s:
        return default
    if "." in s and len(s.split(".", 1)[1]) > 1:
        raise FontSizeParseError("Use at most one digit after the decimal point.")
    try:
        v = round(float(s), 1)
    except ValueError as e:
        raise FontSizeParseError("Enter a valid font size.") from e
    if v < minimum:
        raise FontSizeParseError(f"Font size must be at least {minimum:g}.")
    return v


class OutputFilenameNormalizer:
    """Normalize user-provided save names to a single ``.pdf`` basename."""

    @staticmethod
    def normalize(name: str, default_stem: str) -> str:
        s = (name or "").strip()
        if not s:
            s = f"{default_stem}_tagged"
        base = Path(s).name
        if not Path(base).suffix:
            base = f"{base}.pdf"
        elif Path(base).suffix.lower() != ".pdf":
            base = f"{Path(base).stem}.pdf"
        return base
