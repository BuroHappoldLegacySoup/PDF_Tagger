"""Application entry: GUI by default, ``--cli`` for interactive console."""

from __future__ import annotations

import sys

from pdf_tagger.cli import run_cli
from pdf_tagger.ui.app import run_gui

if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "--cli":
        run_cli()
    else:
        run_gui()
