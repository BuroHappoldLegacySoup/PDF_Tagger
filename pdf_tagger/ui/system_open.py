"""Open a file with the OS default application."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path


def open_path(path: str | Path) -> None:
    """Open ``path`` in the default viewer (e.g. PDF reader)."""
    p = Path(path).resolve()
    if not p.is_file():
        raise FileNotFoundError(f"Not a file: {p}")
    if sys.platform == "win32":
        os.startfile(os.fspath(p))  # noqa: S606
    elif sys.platform == "darwin":
        subprocess.run(["open", os.fspath(p)], check=False)
    else:
        subprocess.run(["xdg-open", os.fspath(p)], check=False)
