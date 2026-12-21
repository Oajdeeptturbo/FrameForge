"""Pro Color Grading & HDR Suite (DaVinci Resolve style).

Includes:
- Embedded Live Before/After Split-Wipe Preview Monitor + RGB Histogram / Waveform / Vectorscope
- HDR10 / HLG 10-bit Preserve & HDR → SDR Tone-Mapping (zscale + tonemap)
- Lift / Gamma / Gain Color Wheels (Shadows / Midtones / Highlights R,G,B via `colorbalance`)
- Exposure / Contrast / Saturation / Gamma / Hue / Color Temperature (`eq`, `hue`, `colortemperature`)
- Film Look Curve Presets (`curves` — Cinematic, Teal & Orange, Vintage, B&W Noir, High Contrast, etc.)
- Clarity / Sharpen / Vignette / Film Grain (`unsharp`, `vignette`, `noise`)
- 3D .cube LUT Loader (`lut3d`) + ColorDetect analyzer
"""

from __future__ import annotations

import json
import os

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QFileDialog,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
    QRadioButton,
    QSlider,
    QSpinBox,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

import theme
from ffmpeg_core import FFmpegPaths, JobSpec, MediaInfo, build_output_path
from widgets import SectionCard, make_output_row, make_page_header, make_scroll_container
from worker import ColorDetectWorker


_LOOK_CURVES: dict[str, str] = {
    "None (Neutral)": "",
    "Cinematic Film": "curves=all='0/0.04 0.25/0.20 0.5/0.52 0.75/0.80 1/0.95'",
    "Teal & Orange Blockbuster": "colorbalance=rs=-0.10:gs=-0.02:bs=0.14:rh=0.14:gh=0.04:bh=-0.12",
    "High Contrast Punch": "curves=preset=strong_contrast",
    "Faded Vintage Matte": "curves=preset=vintage",
    "Bright & Airy": "curves=preset=lighter",
    "Dramatic Dark Mood": "curves=preset=darker",
    "Cross Process": "curves=preset=cross_process",
    "Black & White Noir": "hue=s=0,curves=preset=strong_contrast",
    "Sepia Warm Film": "colorchannelmixer=.393:.769:.189:0:.349:.686:.168:0:.272:.534:.131",
}


class ColorPage(QWidget):
    command_changed = Signal()

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._paths = FFmpegPaths()
        self._media: MediaInfo | None = None
        self._output_dir = ""
        self._cd_worker: ColorDetectWorker | None = None

        scroll, _inner, lay = make_scroll_container()
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(scroll)

        lay.addWidget(
            make_page_header(
                "Color Grading & HDR Studio (DaVinci Style)",
                "Grade with Lift/Gamma/Gain wheels, vibrance, auto-balance, curves, LUTs, vignette, and PowerGrades — live in the permanent Program Monitor above.",
            )
        )

        # One-click Film Looks
        looks_card = SectionCard("One-Click Cinematic Looks")
        lgrid = QGridLayout()
        lgrid.setSpacing(6)
        self.look_cb = QComboBox()
        self.look_cb.addItems(list(_LOOK_CURVES.keys()))
        self.look_cb.currentIndexChanged.connect(self._on_grade_changed)
        reset_btn = QPushButton("Reset All Grade Controls")
        reset_btn.clicked.connect(self._reset_grade)
        save_p_btn = QPushButton("Save PowerGrade")
        save_p_btn.setObjectName("AccentBtn")
        save_p_btn.clicked.connect(self._save_powergrade)
        load_p_btn = QPushButton("Load PowerGrade")
        load_p_btn.clicked.connect(self._load_powergrade)
        lgrid.addWidget(QLabel("Look / Film Preset:"), 0, 0)
        lgrid.addWidget(self.look_cb, 0, 1)
        lgrid.addWidget(save_p_btn, 0, 2)
        lgrid.addWidget(load_p_btn, 0, 3)
        lgrid.addWidget(reset_btn, 0, 4)
        looks_card.add_layout(lgrid)
        lay.addWidget(looks_card)

        # Grading Tabs
        self.tabs = QTabWidget()

        # --- Tab 1: Primary (Exposure, Temp, Sat, Hue) ---
        ptab = QWidget()
        pl = QGridLayout(ptab)
        pl.setContentsMargins(14, 14, 14, 14)
        pl.setSpacing(10)

        self.bri_sl, self.bri_val = self._make_slider(-100, 100, 0, lambda v: f"{v/100:+.2f}")
        self.con_sl, self.con_val = self._make_slider(0, 250, 100, lambda v: f"{v/100:.2f}")
        self.sat_sl, self.sat_val = self._make_slider(0, 300, 100, lambda v: f"{v/100:.2f}")
        self.gam_sl, self.gam_val = self._make_slider(20, 300, 100, lambda v: f"{v/100:.2f}")
        self.temp_sl, self.temp_val = self._make_slider(2000, 12000, 6500, lambda v: f"{v} K")
        self.hue_sl, self.hue_val = self._make_slider(-180, 180, 0, lambda v: f"{v}°")

        rows = [
            ("Brightness / Exposure", self.bri_sl, self.bri_val),
            ("Contrast", self.con_sl, self.con_val),
            ("Saturation", self.sat_sl, self.sat_val),
            ("Gamma", self.gam_sl, self.gam_val),
            ("Color Temperature (Warm ↔ Cool)", self.temp_sl, self.temp_val),
            ("Hue Shift", self.hue_sl, self.hue_val),
        ]
        for r, (label, sl, vl) in enumerate(rows):
            pl.addWidget(QLabel(label), r, 0)
            pl.addWidget(sl, r, 1)
            pl.addWidget(vl, r, 2)
        pl.setColumnStretch(1, 1)
        self.tabs.addTab(ptab, "Primary Wheels")

        # --- Tab 2: Lift / Gamma / Gain (Color Balance) ---
        btab = QWidget()
        bl = QGridLayout(btab)
        bl.setContentsMargins(14, 14, 14, 14)
        bl.setSpacing(8)
        self._cb_sliders: dict[str, tuple[QSlider, QLabel]] = {}
        groups = [
            ("SHADOWS (Lift)", [("rs", "Red"), ("gs", "Green"), ("bs", "Blue")], 0),
            ("MIDTONES (Gamma)", [("rm", "Red"), ("gm", "Green"), ("bm", "Blue")], 1),
            ("HIGHLIGHTS (Gain)", [("rh", "Red"), ("gh", "Green"), ("bh", "Blue")], 2),
        ]
        for gtitle, chans, col_idx in groups:
            gl = QLabel(gtitle)
            gl.setStyleSheet(f"font-weight:700; color:{theme.ACCENT_CYAN};")
            bl.addWidget(gl, 0, col_idx * 2, 1, 2)
            for r_off, (key, cname) in enumerate(chans, start=1):
                sl, vl = self._make_slider(-100, 100, 0, lambda v: f"{v/100:+.2f}")
                self._cb_sliders[key] = (sl, vl)
                bl.addWidget(QLabel(f"{cname}:"), r_off, col_idx * 2)
                h = QHBoxLayout()
                h.addWidget(sl, 1)
                h.addWidget(vl)
                wrap = QWidget()
                wrap.setLayout(h)
                bl.addWidget(wrap, r_off, col_idx * 2 + 1)
        self.tabs.addTab(btab, "Lift / Gamma / Gain")

        # --- Tab 3: Details, Vignette, Grain & LUT ---
        dtab = QWidget()
        dl = QGridLayout(dtab)
        dl.setContentsMargins(14, 14, 14, 14)
        dl.setSpacing(10)
        self.sharp_sl, self.sharp_val = self._make_slider(0, 200, 0, lambda v: f"{v/100:.2f}")
        self.vig_chk = QCheckBox("Cinematic Vignette (darken corners)")
        self.vig_chk.toggled.connect(self._on_grade_changed)
        self.autobal_chk = QCheckBox("DaVinci Auto-Balance / Auto-Levels (normalize)")
        self.autobal_chk.toggled.connect(self._on_grade_changed)
        self.skin_chk = QCheckBox("Soft Skin / Edge-Safe Denoise (bilateral)")
        self.skin_chk.toggled.connect(self._on_grade_changed)
        self.vib_sl, self.vib_val = self._make_slider(-200, 200, 0, lambda v: f"{v/100:+.2f}")
        self.grain_sl, self.grain_val = self._make_slider(0, 40, 0, lambda v: f"{v}")
        self.lut_edit = QLineEdit()
        self.lut_edit.setPlaceholderText("Optional path to .cube or .3dl 3D LUT file...")
        self.lut_edit.textChanged.connect(self._on_grade_changed)
        lut_btn = QPushButton("Browse LUT...")
        lut_btn.clicked.connect(self._pick_lut)
        dl.addWidget(QLabel("Vibrance (skin-safe sat):"), 0, 0)
        dl.addWidget(self.vib_sl, 0, 1)
        dl.addWidget(self.vib_val, 0, 2)
        dl.addWidget(QLabel("Sharpen / Clarity (unsharp):"), 1, 0)
        dl.addWidget(self.sharp_sl, 1, 1)
        dl.addWidget(self.sharp_val, 1, 2)
        dl.addWidget(QLabel("Film Grain (noise):"), 2, 0)
        dl.addWidget(self.grain_sl, 2, 1)
        dl.addWidget(self.grain_val, 2, 2)
        dl.addWidget(self.vig_chk, 3, 0, 1, 1)
        dl.addWidget(self.autobal_chk, 3, 1, 1, 1)
        dl.addWidget(self.skin_chk, 3, 2, 1, 1)
        dl.addWidget(QLabel("3D LUT (.cube / .3dl):"), 4, 0)
        dl.addWidget(self.lut_edit, 4, 1)
        dl.addWidget(lut_btn, 4, 2)
        dl.setColumnStretch(1, 1)
        self.tabs.addTab(dtab, "LUT / Grain / Vignette")

        # --- Tab 4: HDR Pipeline & ColorDetect ---
        htab = QWidget()
        hl = QVBoxLayout(htab)
        hl.setContentsMargins(14, 14, 14, 14)
        self.hdr_none_rb = QRadioButton("Leave Color Pipeline As-Is")
        self.hdr_preserve_rb = QRadioButton("Preserve HDR10 / HLG 10-bit (bt2020 + smpte2084/HLG)")
        self.hdr_preserve_rb.setChecked(True)
        self.hdr_tonemap_rb = QRadioButton("Tone-Map HDR → SDR (zscale + tonemap → BT.709 8-bit)")
        for rb in (self.hdr_none_rb, self.hdr_preserve_rb, self.hdr_tonemap_rb):
            rb.toggled.connect(self._on_grade_changed)
        tm_row = QHBoxLayout()
        tm_row.addWidget(QLabel("Tone-Map Curve:"))
        self.tm_algo_cb = QComboBox()
        self.tm_algo_cb.addItems(["hable", "reinhard", "mobius", "clip", "linear", "gamma"])
        self.tm_algo_cb.currentTextChanged.connect(self._on_grade_changed)
        tm_row.addWidget(self.tm_algo_cb)
        tm_row.addWidget(QLabel("Peak Nits:"))
        self.npl_spin = QDoubleSpinBox()
        self.npl_spin.setRange(50.0, 1000.0)
        self.npl_spin.setValue(100.0)
        self.npl_spin.valueChanged.connect(self._on_grade_changed)
        tm_row.addWidget(self.npl_spin)
        cd_btn = QPushButton("Analyze with ColorDetect")
        cd_btn.setObjectName("AccentBtn")
        cd_btn.clicked.connect(self._run_colordetect)
        tm_row.addWidget(cd_btn)
        tm_row.addStretch(1)
        self.cd_out = QPlainTextEdit()
        self.cd_out.setObjectName("CodeBox")
        self.cd_out.setReadOnly(True)
        self.cd_out.setMaximumHeight(90)
        hl.addWidget(self.hdr_none_rb)
        hl.addWidget(self.hdr_preserve_rb)
        hl.addWidget(self.hdr_tonemap_rb)
        hl.addLayout(tm_row)
        hl.addWidget(self.cd_out)
        self.tabs.addTab(htab, "HDR & Tone-Map")

        lay.addWidget(self.tabs)

        # Output Encoder + Path
        out_card = SectionCard("Export Settings")
        eg = QGridLayout()
        self.enc_cb = QComboBox()
        self.enc_cb.addItems(["libx265", "hevc_nvenc", "hevc_qsv", "hevc_amf", "libx264", "h264_nvenc", "av1_nvenc", "prores_ks"])
        self.enc_cb.currentTextChanged.connect(lambda _t: self.command_changed.emit())
        orow, self.out_edit, _ = make_output_row("Auto-generated _graded file")
        self.out_edit.textChanged.connect(lambda _t: self.command_changed.emit())
        eg.addWidget(QLabel("Output Encoder:"), 0, 0)
        eg.addWidget(self.enc_cb, 0, 1)
        eg.addWidget(QLabel("Output File:"), 1, 0)
        eg.addLayout(orow, 1, 1)
        out_card.add_layout(eg)
        lay.addWidget(out_card)
        lay.addStretch(1)

    def _make_slider(self, mn: int, mx: int, val: int, fmt) -> tuple[QSlider, QLabel]:
        sl = QSlider(Qt.Orientation.Horizontal)
        sl.setRange(mn, mx)
        sl.setValue(val)
        lbl = QLabel(fmt(val))
        lbl.setMinimumWidth(52)
        lbl.setStyleSheet(f"color:{theme.ACCENT_CYAN}; font-family:'Cascadia Code',Consolas,monospace; font-size:11.5px;")
        sl.valueChanged.connect(lambda v: (lbl.setText(fmt(v)), self._on_grade_changed()))
        return sl, lbl

    def _reset_grade(self) -> None:
        self.look_cb.setCurrentIndex(0)
        self.bri_sl.setValue(0)
        self.con_sl.setValue(100)
        self.sat_sl.setValue(100)
        self.gam_sl.setValue(100)
        self.temp_sl.setValue(6500)
        self.hue_sl.setValue(0)
        self.sharp_sl.setValue(0)
        self.vib_sl.setValue(0)
        self.grain_sl.setValue(0)
        self.vig_chk.setChecked(False)
        self.autobal_chk.setChecked(False)
        self.skin_chk.setChecked(False)
        self.lut_edit.clear()
        for sl, _vl in self._cb_sliders.values():
            sl.setValue(0)
        self._on_grade_changed()

    def _save_powergrade(self) -> None:
        p, _ = QFileDialog.getSaveFileName(self, "Save PowerGrade Preset", "my_grade.json", "PowerGrade JSON (*.json)")
        if not p:
            return
        data = {
            "look": self.look_cb.currentText(),
            "bri": self.bri_sl.value(), "con": self.con_sl.value(),
            "sat": self.sat_sl.value(), "gam": self.gam_sl.value(),
            "temp": self.temp_sl.value(), "hue": self.hue_sl.value(),
            "vib": self.vib_sl.value(), "sharp": self.sharp_sl.value(),
            "grain": self.grain_sl.value(), "vig": self.vig_chk.isChecked(),
            "autobal": self.autobal_chk.isChecked(), "skin": self.skin_chk.isChecked(),
            "lut": self.lut_edit.text().strip(),
            "cb": {k: sl.value() for k, (sl, _vl) in self._cb_sliders.items()},
        }
        with open(p, "w", encoding="utf-8") as fh:
            json.dump(data, fh, indent=2)

    def _load_powergrade(self) -> None:
        p, _ = QFileDialog.getOpenFileName(self, "Load PowerGrade Preset", "", "PowerGrade JSON (*.json)")
        if not p or not os.path.isfile(p):
            return
        try:
            with open(p, "r", encoding="utf-8") as fh:
                data = json.load(fh)
            if data.get("look"):
                self.look_cb.setCurrentText(data["look"])
            self.bri_sl.setValue(int(data.get("bri", 0)))
            self.con_sl.setValue(int(data.get("con", 100)))
            self.sat_sl.setValue(int(data.get("sat", 100)))
            self.gam_sl.setValue(int(data.get("gam", 100)))
            self.temp_sl.setValue(int(data.get("temp", 6500)))
            self.hue_sl.setValue(int(data.get("hue", 0)))
            self.vib_sl.setValue(int(data.get("vib", 0)))
            self.sharp_sl.setValue(int(data.get("sharp", 0)))
            self.grain_sl.setValue(int(data.get("grain", 0)))
            self.vig_chk.setChecked(bool(data.get("vig", False)))
            self.autobal_chk.setChecked(bool(data.get("autobal", False)))
            self.skin_chk.setChecked(bool(data.get("skin", False)))
            self.lut_edit.setText(str(data.get("lut", "")))
            for k, v in (data.get("cb") or {}).items():
                if k in self._cb_sliders:
                    self._cb_sliders[k][0].setValue(int(v))
            self._on_grade_changed()
        except Exception:
            pass

    def _on_grade_changed(self, *_args) -> None:
        self.command_changed.emit()

    def set_paths(self, paths: FFmpegPaths) -> None:
        self._paths = paths

    def set_media(self, info: MediaInfo) -> None:
        self._media = info
        self.command_changed.emit()

    def set_output_dir(self, out_dir: str) -> None:
        self._output_dir = out_dir

    def _pick_lut(self) -> None:
        p, _ = QFileDialog.getOpenFileName(self, "Select 3D LUT", "", "LUT Files (*.cube *.3dl *.dat *.m3d);;All (*.*)")
        if p:
            self.lut_edit.setText(p)

    def _run_colordetect(self) -> None:
        if not self._media or not self._media.path:
            self.cd_out.setPlainText("Load a media file first.")
            return
        self.cd_out.setPlainText("Running colordetect on sample frames...")
        self._cd_worker = ColorDetectWorker(self._paths, self._media.path)
        self._cd_worker.detected.connect(self.cd_out.setPlainText)
        self._cd_worker.start()

    def build_preview_vf(self) -> str:
        vf = self._collect_vf()
        return ",".join(vf)

    def _collect_vf(self) -> list[str]:
        vf: list[str] = []
        if self.hdr_tonemap_rb.isChecked():
            algo = self.tm_algo_cb.currentText()
            npl = self.npl_spin.value()
            vf.extend([
                f"zscale=t=linear:npl={npl:g}",
                "format=gbrpf32le",
                "zscale=p=bt709",
                f"tonemap=tonemap={algo}:desat=0",
                "zscale=t=bt709:m=bt709:r=tv",
                "format=yuv420p",
            ])

        bri = self.bri_sl.value() / 100.0
        con = self.con_sl.value() / 100.0
        sat = self.sat_sl.value() / 100.0
        gam = self.gam_sl.value() / 100.0
        if abs(bri) > 0.005 or abs(con - 1.0) > 0.005 or abs(sat - 1.0) > 0.005 or abs(gam - 1.0) > 0.005:
            vf.append(f"eq=brightness={bri:.2f}:contrast={con:.2f}:saturation={sat:.2f}:gamma={gam:.2f}")

        if self.hue_sl.value() != 0:
            vf.append(f"hue=h={self.hue_sl.value()}")

        if abs(self.temp_sl.value() - 6500) >= 100:
            vf.append(f"colortemperature=temperature={self.temp_sl.value()}")

        cb_parts = []
        for k, (sl, _vl) in self._cb_sliders.items():
            if sl.value() != 0:
                cb_parts.append(f"{k}={sl.value()/100:.2f}")
        if cb_parts:
            vf.append("colorbalance=" + ":".join(cb_parts))

        look_expr = _LOOK_CURVES.get(self.look_cb.currentText(), "")
        if look_expr:
            vf.append(look_expr)

        lut = self.lut_edit.text().strip()
        if lut:
            esc = lut.replace("\\", "/").replace(":", "\\:")
            vf.append(f"lut3d=file='{esc}'")

        if self.autobal_chk.isChecked():
            vf.append("normalize=strength=0.6")

        if self.skin_chk.isChecked():
            vf.append("bilateral=sigmaS=4:sigmaR=0.06")

        if self.vib_sl.value() != 0:
            vf.append(f"vibrance=intensity={self.vib_sl.value()/100:.2f}")

        if self.sharp_sl.value() > 0:
            amt = self.sharp_sl.value() / 100.0
            vf.append(f"unsharp=5:5:{amt:.2f}:5:5:0.0")

        if self.grain_sl.value() > 0:
            vf.append(f"noise=alls={self.grain_sl.value()}:allf=t+u")

        if self.vig_chk.isChecked():
            vf.append("vignette=PI/4")

        return vf

    def build_job(self, ffmpeg_bin: str, extra_args: list[str] | None = None) -> JobSpec | None:
        if not self._media or not self._media.path:
            return None
        inp = self._media.path
        out_path = self.out_edit.text().strip() or build_output_path(inp, "_graded", ".mp4", self._output_dir)
        vf = self._collect_vf()
        args = [ffmpeg_bin, "-y", "-i", inp]
        if vf:
            args.extend(["-vf", ",".join(vf)])
        enc = self.enc_cb.currentText()
        args.extend(["-c:v", enc])
        if "nvenc" in enc:
            args.extend(["-cq", "18"])
        elif "prores" not in enc:
            args.extend(["-crf", "18"])

        if self.hdr_preserve_rb.isChecked():
            vs = self._media.video_stream
            args.extend([
                "-pix_fmt", "p010le" if ("nvenc" in enc or "qsv" in enc) else "yuv420p10le",
                "-color_primaries", vs.color_primaries if vs and vs.color_primaries else "bt2020",
                "-color_trc", vs.color_transfer if vs and vs.color_transfer else "smpte2084",
                "-colorspace", vs.color_space if vs and vs.color_space else "bt2020nc",
            ])
        elif self.hdr_tonemap_rb.isChecked():
            args.extend(["-color_primaries", "bt709", "-color_trc", "bt709", "-colorspace", "bt709"])

        args.extend(["-c:a", "copy"])
        if extra_args:
            args.extend(extra_args)
        args.append(out_path)
        return JobSpec(
            title=f"Color Grade → {os.path.basename(out_path)}",
            args=args,
            output_path=out_path,
            duration_hint=self._media.duration,
            category="Color Grade",
        )
