"""Interactive command-line entry."""

from __future__ import annotations

import sys

from pdf_tagger.config import DEFAULT_SCALE
from pdf_tagger.writer import write_tagged_pdf


def run_cli() -> None:
    raw = input(f"Enter scale [{DEFAULT_SCALE}]: ").strip()
    if not raw:
        scale = DEFAULT_SCALE
    else:
        try:
            scale = int(raw)
        except ValueError as e:
            raise SystemExit("Scale must be an integer.") from e
    write_tagged_pdf("TestFile.pdf", scale=scale)


def main() -> None:
    run_cli()


if __name__ == "__main__":
    main()
    sys.exit(0)
