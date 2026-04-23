"""Tkinter main window for tagged PDF generation."""

from __future__ import annotations

import threading
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, simpledialog, ttk

from pdf_tagger.config import (
    DEFAULT_SCALE,
    DEFAULT_CALLOUT_FONT_SIZE,
    DEFAULT_CALLOUT_DIRECTION,
    MIN_CALLOUT_FONT_SIZE,
    UI_CALLOUT_LOCATION_OPTIONS,
    UI_CALLOUT_LOCATION_TO_DIRECTION,
)
from pdf_tagger.ui.success_dialog import show_pdf_saved_dialog
from pdf_tagger.ui.validators import (
    FontSizeEntryValidator,
    FontSizeParseError,
    OutputFilenameNormalizer,
    PositiveIntegerEntryValidator,
    parse_callout_font_size,
)
from pdf_tagger.writer import write_tagged_pdf


class TaggedPdfApp:
    """Upload PDF, set scale, choose output folder and filename, then generate."""

    def __init__(self) -> None:
        self.root = tk.Tk()
        self.root.title("PDF tag generator")
        self.root.minsize(380, 260)
        self.pdf_path: Path | None = None

        pad = {"padx": 10, "pady": 6}

        frm = ttk.Frame(self.root, padding=12)
        frm.pack(fill=tk.BOTH, expand=True)

        self.btn_upload = ttk.Button(frm, text="Upload PDF", command=self._on_upload)
        self.btn_upload.pack(anchor=tk.W, **pad)

        self.lbl_pdf = ttk.Label(frm, text="No file selected", foreground="#555")
        self.lbl_pdf.pack(anchor=tk.W, padx=10, pady=(0, 4))

        scale_row = ttk.Frame(frm)
        scale_row.pack(anchor=tk.W, **pad)
        ttk.Label(scale_row, text="Scale 1 : ").pack(side=tk.LEFT)
        vcmd = (self.root.register(PositiveIntegerEntryValidator.ok_if_changed), "%P")
        self.var_scale = tk.StringVar(value=str(DEFAULT_SCALE))
        self.ent_scale = ttk.Entry(
            scale_row,
            width=8,
            textvariable=self.var_scale,
            validate="key",
            validatecommand=vcmd,
        )
        self.ent_scale.pack(side=tk.LEFT, padx=(4, 0))
        self.var_scale.trace_add("write", lambda *_: self._update_generate_state())

        font_row = ttk.Frame(frm)
        font_row.pack(anchor=tk.W, **pad)
        ttk.Label(font_row, text="Call-out font size").pack(side=tk.LEFT)
        vf = (self.root.register(FontSizeEntryValidator.ok_if_changed), "%P")
        self.var_fontsize = tk.StringVar(value=str(DEFAULT_CALLOUT_FONT_SIZE))
        self.ent_fontsize = ttk.Entry(
            font_row,
            width=8,
            textvariable=self.var_fontsize,
            validate="key",
            validatecommand=vf,
        )
        self.ent_fontsize.pack(side=tk.LEFT, padx=(8, 0))

        loc_row = ttk.Frame(frm)
        loc_row.pack(anchor=tk.W, **pad)
        ttk.Label(loc_row, text="Preferred call-out location").pack(side=tk.LEFT)
        self.var_location = tk.StringVar(value="top")
        self.cmb_location = ttk.Combobox(
            loc_row,
            textvariable=self.var_location,
            values=UI_CALLOUT_LOCATION_OPTIONS,
            state="readonly",
            width=18,
        )
        self.cmb_location.pack(side=tk.LEFT, padx=(8, 0))

        self.btn_generate = ttk.Button(
            frm,
            text="Generate output",
            command=self._on_generate,
            state=tk.DISABLED,
        )
        self.btn_generate.pack(anchor=tk.W, **pad)

        self._update_generate_state()

    def _parse_scale(self) -> int | None:
        raw = self.var_scale.get().strip()
        if not raw or not raw.isdigit():
            return None
        n = int(raw)
        return n if n > 0 else None

    def _update_generate_state(self) -> None:
        ok = self.pdf_path is not None and self._parse_scale() is not None
        self.btn_generate.config(state=tk.NORMAL if ok else tk.DISABLED)

    def _on_upload(self) -> None:
        path = filedialog.askopenfilename(
            parent=self.root,
            title="Select PDF",
            filetypes=[("PDF files", "*.pdf")],
        )
        if not path:
            return
        self.pdf_path = Path(path).resolve()
        self.lbl_pdf.config(text=str(self.pdf_path), foreground="#000")
        self._update_generate_state()

    def _on_generate(self) -> None:
        if not self.pdf_path:
            return
        scale = self._parse_scale()
        if scale is None:
            messagebox.showwarning(
                "Scale",
                "Enter a positive whole number for scale.",
                parent=self.root,
            )
            return

        try:
            font_size = parse_callout_font_size(
                self.var_fontsize.get(),
                default=DEFAULT_CALLOUT_FONT_SIZE,
                minimum=MIN_CALLOUT_FONT_SIZE,
            )
        except FontSizeParseError as e:
            messagebox.showwarning("Font size", str(e), parent=self.root)
            return

        loc_label = (self.var_location.get() or "").strip()
        direction = UI_CALLOUT_LOCATION_TO_DIRECTION.get(
            loc_label,
            DEFAULT_CALLOUT_DIRECTION,
        )

        folder = filedialog.askdirectory(parent=self.root, title="Select output folder")
        if not folder:
            return

        default_stem = self.pdf_path.stem
        default_name = f"{default_stem}_tagged.pdf"
        fname = simpledialog.askstring(
            "Output file name",
            "File name (saved in the folder you chose):",
            initialvalue=default_name,
            parent=self.root,
        )
        if fname is None:
            return

        out_name = OutputFilenameNormalizer.normalize(fname, default_stem)
        out_path = Path(folder).resolve() / out_name

        self.btn_generate.config(state=tk.DISABLED)
        self.btn_upload.config(state=tk.DISABLED)
        self.ent_scale.config(state=tk.DISABLED)
        self.ent_fontsize.config(state=tk.DISABLED)
        self.cmb_location.config(state=tk.DISABLED)

        pdf_path = self.pdf_path

        def work() -> None:
            try:
                saved = write_tagged_pdf(
                    str(pdf_path),
                    scale=scale,
                    out_path=out_path,
                    callout_fontsize=font_size,
                    preferred_callout_direction=direction,
                )
                loc = str(saved)
                self.root.after(0, lambda: self._on_done_ok(loc))
            except Exception as e:
                self.root.after(0, lambda err=e: self._on_done_err(err))

        threading.Thread(target=work, daemon=True).start()

    def _on_done_ok(self, location: str) -> None:
        self.btn_generate.config(state=tk.NORMAL)
        self.btn_upload.config(state=tk.NORMAL)
        self.ent_scale.config(state=tk.NORMAL)
        self.ent_fontsize.config(state=tk.NORMAL)
        self.cmb_location.config(state="readonly")
        self._update_generate_state()
        show_pdf_saved_dialog(self.root, location)

    def _on_done_err(self, err: BaseException) -> None:
        self.btn_generate.config(state=tk.NORMAL)
        self.btn_upload.config(state=tk.NORMAL)
        self.ent_scale.config(state=tk.NORMAL)
        self.ent_fontsize.config(state=tk.NORMAL)
        self.cmb_location.config(state="readonly")
        self._update_generate_state()
        messagebox.showerror("Error", str(err), parent=self.root)

    def run(self) -> None:
        self.root.mainloop()


def run_gui() -> None:
    TaggedPdfApp().run()
