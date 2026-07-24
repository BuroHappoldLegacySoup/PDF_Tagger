"""Tkinter main window for tagged PDF generation."""

from __future__ import annotations

import threading
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, simpledialog, ttk

from pdf_tagger.callouts.label_builder import ShearCalloutLabelBuilder
from pdf_tagger.config import (
    ANNOTATION_MODE_REGULAR,
    ANNOTATION_MODE_SHEAR,
    DEFAULT_SCALE,
    DEFAULT_CALLOUT_FONT_SIZE,
    DEFAULT_CALLOUT_DIRECTION,
    DEFAULT_SHEAR_DIAMETER_MM,
    DEFAULT_SHEAR_X_SPACING_CM,
    DEFAULT_SHEAR_Y_SPACING_CM,
    MIN_CALLOUT_FONT_SIZE,
    UI_CALLOUT_LOCATION_OPTIONS,
    UI_CALLOUT_LOCATION_TO_DIRECTION,
)
from pdf_tagger.ui.success_dialog import show_pdf_saved_dialog
from pdf_tagger.ui.validators import (
    FontSizeEntryValidator,
    FontSizeParseError,
    OutputFilenameNormalizer,
    ParseError,
    PositiveIntegerEntryValidator,
    SpacingEntryValidator,
    parse_callout_font_size,
    parse_positive_integer,
    parse_spacing_cm,
)
from pdf_tagger.writer import write_tagged_pdf


class TaggedPdfApp:
    """Upload PDF, set scale, choose output folder and filename, then generate."""

    def __init__(self) -> None:
        self.root = tk.Tk()
        self.root.title("PDF tag generator")
        self.root.minsize(420, 480)
        self.pdf_path: Path | None = None

        pad = {"padx": 10, "pady": 6}

        frm = ttk.Frame(self.root, padding=12)
        frm.pack(fill=tk.BOTH, expand=True)

        self.btn_upload = ttk.Button(frm, text="Upload PDF", command=self._on_upload)
        self.btn_upload.pack(anchor=tk.W, **pad)

        self.mode_row = ttk.Frame(frm)
        self.mode_row.pack(anchor=tk.W, **pad)

        self.lbl_pdf = ttk.Label(frm, text="No file selected", foreground="#555")
        self.lbl_pdf.pack(anchor=tk.W, padx=10, pady=(0, 4))
        ttk.Label(self.mode_row, text="Mode").pack(side=tk.LEFT)
        self.var_mode = tk.StringVar(value=ANNOTATION_MODE_REGULAR)
        ttk.Radiobutton(
            self.mode_row,
            text="Regular",
            variable=self.var_mode,
            value=ANNOTATION_MODE_REGULAR,
            command=self._on_mode_changed,
        ).pack(side=tk.LEFT, padx=(10, 4))
        ttk.Radiobutton(
            self.mode_row,
            text="Shear",
            variable=self.var_mode,
            value=ANNOTATION_MODE_SHEAR,
            command=self._on_mode_changed,
        ).pack(side=tk.LEFT)

        self.frm_shear = ttk.LabelFrame(frm, text="Shear reinforcement", padding=8)

        diam_row = ttk.Frame(self.frm_shear)
        diam_row.pack(anchor=tk.W, pady=2)
        ttk.Label(diam_row, text="Diameter (mm)", width=18).pack(side=tk.LEFT)
        vcmd_int = (self.root.register(PositiveIntegerEntryValidator.ok_if_changed), "%P")
        self.var_diameter = tk.StringVar(value=str(DEFAULT_SHEAR_DIAMETER_MM))
        self.ent_diameter = ttk.Entry(
            diam_row,
            width=8,
            textvariable=self.var_diameter,
            validate="key",
            validatecommand=vcmd_int,
        )
        self.ent_diameter.pack(side=tk.LEFT, padx=(4, 0))

        xsp_row = ttk.Frame(self.frm_shear)
        xsp_row.pack(anchor=tk.W, pady=2)
        ttk.Label(xsp_row, text="X Spacing (cm)", width=18).pack(side=tk.LEFT)
        vcmd_sp = (self.root.register(SpacingEntryValidator.ok_if_changed), "%P")
        self.var_x_spacing = tk.StringVar(value=str(int(DEFAULT_SHEAR_X_SPACING_CM)))
        self.ent_x_spacing = ttk.Entry(
            xsp_row,
            width=8,
            textvariable=self.var_x_spacing,
            validate="key",
            validatecommand=vcmd_sp,
        )
        self.ent_x_spacing.pack(side=tk.LEFT, padx=(4, 0))

        ysp_row = ttk.Frame(self.frm_shear)
        ysp_row.pack(anchor=tk.W, pady=2)
        ttk.Label(ysp_row, text="Y Spacing (cm)", width=18).pack(side=tk.LEFT)
        self.var_y_spacing = tk.StringVar(value=str(int(DEFAULT_SHEAR_Y_SPACING_CM)))
        self.ent_y_spacing = ttk.Entry(
            ysp_row,
            width=8,
            textvariable=self.var_y_spacing,
            validate="key",
            validatecommand=vcmd_sp,
        )
        self.ent_y_spacing.pack(side=tk.LEFT, padx=(4, 0))

        preview_lf = ttk.LabelFrame(
            self.frm_shear,
            text="This is what will appear on the PDF",
            padding=6,
        )
        preview_lf.pack(fill=tk.X, pady=(8, 0))
        self.txt_preview = tk.Text(
            preview_lf,
            height=6,
            width=42,
            wrap=tk.WORD,
            relief=tk.FLAT,
            borderwidth=0,
            font=("Segoe UI", 9),
        )
        self.txt_preview.pack(fill=tk.X)
        self.txt_preview.config(state=tk.DISABLED)

        for var in (self.var_diameter, self.var_x_spacing, self.var_y_spacing):
            var.trace_add("write", lambda *_: self._on_shear_inputs_changed())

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

        self._on_mode_changed()

    def _is_shear_mode(self) -> bool:
        return self.var_mode.get() == ANNOTATION_MODE_SHEAR

    def _on_mode_changed(self) -> None:
        if self._is_shear_mode():
            self.frm_shear.pack(
                anchor=tk.W,
                fill=tk.X,
                padx=10,
                pady=(0, 6),
                after=self.lbl_pdf,
            )
            self._update_shear_preview()
        else:
            self.frm_shear.pack_forget()
        self._update_generate_state()

    def _parse_shear_inputs(self) -> tuple[int, float, float] | None:
        if not self._is_shear_mode():
            return None
        try:
            diameter = parse_positive_integer(
                self.var_diameter.get(), field_name="diameter"
            )
            x_sp = parse_spacing_cm(self.var_x_spacing.get(), field_name="X spacing")
            y_sp = parse_spacing_cm(self.var_y_spacing.get(), field_name="Y spacing")
        except ParseError:
            return None
        return diameter, x_sp, y_sp

    def _on_shear_inputs_changed(self) -> None:
        if self._is_shear_mode():
            self._update_shear_preview()
        self._update_generate_state()

    def _update_shear_preview(self) -> None:
        parsed = self._parse_shear_inputs()
        if parsed is None:
            text = ShearCalloutLabelBuilder.preview_text(
                DEFAULT_SHEAR_DIAMETER_MM,
                DEFAULT_SHEAR_X_SPACING_CM,
                DEFAULT_SHEAR_Y_SPACING_CM,
            )
        else:
            d, xs, ys = parsed
            text = ShearCalloutLabelBuilder.preview_text(d, xs, ys)
        self.txt_preview.config(state=tk.NORMAL)
        self.txt_preview.delete("1.0", tk.END)
        self.txt_preview.insert("1.0", text)
        self.txt_preview.config(state=tk.DISABLED)

    def _parse_scale(self) -> int | None:
        raw = self.var_scale.get().strip()
        if not raw or not raw.isdigit():
            return None
        n = int(raw)
        return n if n > 0 else None

    def _update_generate_state(self) -> None:
        ok = self.pdf_path is not None and self._parse_scale() is not None
        if ok and self._is_shear_mode():
            ok = self._parse_shear_inputs() is not None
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

    def _set_inputs_enabled(self, enabled: bool) -> None:
        state = tk.NORMAL if enabled else tk.DISABLED
        self.btn_upload.config(state=state)
        self.ent_scale.config(state=state)
        self.ent_fontsize.config(state=state)
        self.cmb_location.config(state="readonly" if enabled else tk.DISABLED)
        self.ent_diameter.config(state=state)
        self.ent_x_spacing.config(state=state)
        self.ent_y_spacing.config(state=state)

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

        shear_diameter: int | None = None
        shear_x_spacing: float | None = None
        shear_y_spacing: float | None = None
        if self._is_shear_mode():
            try:
                shear_diameter = parse_positive_integer(
                    self.var_diameter.get(), field_name="diameter"
                )
                shear_x_spacing = parse_spacing_cm(
                    self.var_x_spacing.get(), field_name="X spacing"
                )
                shear_y_spacing = parse_spacing_cm(
                    self.var_y_spacing.get(), field_name="Y spacing"
                )
            except ParseError as e:
                messagebox.showwarning("Shear inputs", str(e), parent=self.root)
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
        self._set_inputs_enabled(False)

        pdf_path = self.pdf_path
        annotation_mode = self.var_mode.get()

        def work() -> None:
            try:
                saved = write_tagged_pdf(
                    str(pdf_path),
                    scale=scale,
                    out_path=out_path,
                    callout_fontsize=font_size,
                    preferred_callout_direction=direction,
                    annotation_mode=annotation_mode,
                    shear_diameter_mm=shear_diameter,
                    shear_x_spacing_cm=shear_x_spacing,
                    shear_y_spacing_cm=shear_y_spacing,
                )
                loc = str(saved)
                self.root.after(0, lambda: self._on_done_ok(loc))
            except Exception as e:
                self.root.after(0, lambda err=e: self._on_done_err(err))

        threading.Thread(target=work, daemon=True).start()

    def _on_done_ok(self, location: str) -> None:
        self._set_inputs_enabled(True)
        self._update_generate_state()
        show_pdf_saved_dialog(self.root, location)

    def _on_done_err(self, err: BaseException) -> None:
        self._set_inputs_enabled(True)
        self._update_generate_state()
        messagebox.showerror("Error", str(err), parent=self.root)

    def run(self) -> None:
        self.root.mainloop()


def run_gui() -> None:
    TaggedPdfApp().run()
