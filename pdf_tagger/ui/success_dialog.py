"""Modal success dialog after a PDF is generated."""

from __future__ import annotations

import tkinter as tk
from tkinter import messagebox, ttk

from pdf_tagger.ui.system_open import open_path


def show_pdf_saved_dialog(parent: tk.Misc, saved_path: str) -> None:
    """Show success text plus **Open PDF** and **OK** (modal until dismissed)."""
    root = parent.winfo_toplevel()
    win = tk.Toplevel(root)
    win.title("Success")
    win.resizable(False, False)
    win.transient(root)

    pad = {"padx": 14, "pady": 8}
    outer = ttk.Frame(win, padding=12)
    outer.pack(fill=tk.BOTH, expand=True)

    msg = (
        "PDF successfully created and saved at:\n\n"
        f"{saved_path}"
    )
    lbl = ttk.Label(outer, text=msg, wraplength=520, justify=tk.LEFT)
    lbl.pack(anchor=tk.W, **pad)

    btn_row = ttk.Frame(outer)
    btn_row.pack(fill=tk.X, pady=(8, 0))

    def on_open_pdf() -> None:
        try:
            open_path(saved_path)
        except OSError as e:
            messagebox.showerror("Could not open PDF", str(e), parent=win)

    ttk.Button(btn_row, text="Open PDF", command=on_open_pdf).pack(
        side=tk.LEFT, padx=(0, 8)
    )
    ttk.Button(btn_row, text="OK", command=win.destroy).pack(side=tk.LEFT)

    win.protocol("WM_DELETE_WINDOW", win.destroy)
    win.grab_set()
    root.wait_window(win)
