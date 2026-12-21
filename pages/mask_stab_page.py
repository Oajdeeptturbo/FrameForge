"""Power Windows Selective Region Masking (DaVinci Resolve style) &
2-Pass Optical Video Stabilization (`vidstabdetect` + `vidstabtransform`).
"""

from __future__ import annotations

import os
import subprocess
import tempfile

from PySide6.QtCore import Qt, QThread, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QProgressBar,
    QPushButton,
    QSpinBox,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from command_builders import rate_control_flags
from ffmpeg_core import CREATE_NO_WINDOW, FFmpegPaths, JobSpec, MediaInfo, build_output_path
from widgets import SectionCard, make_output_row, make_page_header, make_scroll_container


class _VidStabWorker(QThread):
    """Runs true 2-Pass vidstabdetect -> vidstabtransform stabilization."""

    progress = Signal(str)
    finished_stab = Signal(bool, str)

    def __init__(
        self,
        paths: FFmpegPaths,
        inp: str,
        out_path: str,
        smoothing: int,
        zoom: float,
        tripod: bool,
        encoder: str,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self.paths = paths
        self.inp = inp
        self.out_path = out_path
        self.smoothing = smoothing
        self.zoom = zoom
        self.tripod = tripod
        self.encoder = encoder

    def run(self) -> None:
        kw = {"creationflags": CREATE_NO_WINDOW} if os.name == "nt" else {}
        trf = os.path.join(tempfile.gettempdir(), "frameforge_vidstab.trf")
        esc_trf = trf.replace("\\", "/").replace(":", "\\:")

        self.progress.emit("Pass 1/2: Analyzing camera motion vectors (vidstabdetect)...")
        cmd1 = [
            self.paths.ffmpeg, "-y", "-hide_banner", "-loglevel", "error",
            "-i", self.inp,
            "-vf", f"vidstabdetect=shakiness=7:accuracy=15:result='{esc_trf}'",
            "-f", "null", "-",
        ]
        try:
            r1 = subprocess.run(cmd1, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=300, **kw)
            if r1.returncode != 0:
                self.finished_stab.emit(False, f"Pass 1 failed: {r1.stderr[-300:]}")
                return
        except Exception as exc:
            self.finished_stab.emit(False, str(exc))
            return

        self.progress.emit("Pass 2/2: Stabilizing video (vidstabtransform + unsharp)...")
        tripod_str = ":tripod=1" if self.tripod else ""
        vf2 = f"vidstabtransform=input='{esc_trf}':smoothing={self.smoothing}:zoom={self.zoom:g}{tripod_str},unsharp=5:5:0.8:3:3:0.4"
        cmd2 = [
            self.paths.ffmpeg, "-y", "-hide_banner", "-loglevel", "error",
            "-i", self.inp,
            "-vf", vf2,
            "-c:v", self.encoder, *rate_control_flags(self.encoder, 19),
            "-c:a", "copy",
            self.out_path,
        ]
        try:
            r2 = subprocess.run(cmd2, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=600, **kw)
            if r2.returncode != 0:
                self.finished_stab.emit(False, f"Pass 2 failed: {r2.stderr[-300:]}")
                return
        except Exception as exc:
            self.finished_stab.emit(False, str(exc))
            return
        finally:
            if os.path.exists(trf):
                try:
                    os.remove(trf)
                except Exception:
                    pass
        self.finished_stab.emit(True, self.out_path)


class MaskStabPage(QWidget):
    command_changed = Signal()
    stab_completed = Signal(str)

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._paths = FFmpegPaths()
        self._media: MediaInfo | None = None
        self._output_dir = ""
        self._stab_worker: _VidStabWorker | None = None

        scroll, _inner, lay = make_scroll_container()
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(scroll)

        lay.addWidget(
            make_page_header(
                "Power Windows & 2-Pass Stabilization",
                "DaVinci-style selective region masking (blur faces/plates, spotlight subject, boost color inside a window) and Hollywood 2-pass optical camera stabilization (vidstab).",
            )
        )

        self.tabs = QTabWidget()
        self.tabs.currentChanged.connect(lambda _i: self.command_changed.emit())

        # --- Tab 1: Power Windows Masking ---
        mtab = QWidget()
        ml = QGridLayout(mtab)
        ml.setContentsMargins(14, 14, 14, 14)
        ml.setSpacing(10)

        self.mw_mode = QComboBox()
        self.mw_mode.addItems([
            "Blur / Privacy Mask INSIDE Window",
            "Pixelate / Mosaic INSIDE Window",
            "Color Pop (Boost Sat/Bright) INSIDE Window",
            "Spotlight (Darken OUTSIDE Window)",
            "Background Blur (Blur OUTSIDE Window)",
        ])
        self.mw_mode.currentIndexChanged.connect(lambda _i: self.command_changed.emit())

        self.mw_x = QSpinBox()
        self.mw_x.setRange(0, 7680)
        self.mw_x.setValue(240)
        self.mw_y = QSpinBox()
        self.mw_y.setRange(0, 4320)
        self.mw_y.setValue(180)
        self.mw_w = QSpinBox()
        self.mw_w.setRange(20, 7680)
        self.mw_w.setValue(600)
        self.mw_h = QSpinBox()
        self.mw_h.setRange(20, 4320)
        self.mw_h.setValue(600)
        self.mw_strength = QSpinBox()
        self.mw_strength.setRange(2, 60)
        self.mw_strength.setValue(22)
        for sp in (self.mw_x, self.mw_y, self.mw_w, self.mw_h, self.mw_strength):
            sp.valueChanged.connect(lambda _v: self.command_changed.emit())

        ml.addWidget(QLabel("Window Effect:"), 0, 0)
        ml.addWidget(self.mw_mode, 0, 1, 1, 3)
        ml.addWidget(QLabel("X Position (px):"), 1, 0)
        ml.addWidget(self.mw_x, 1, 1)
        ml.addWidget(QLabel("Y Position (px):"), 1, 2)
        ml.addWidget(self.mw_y, 1, 3)
        ml.addWidget(QLabel("Width (px):"), 2, 0)
        ml.addWidget(self.mw_w, 2, 1)
        ml.addWidget(QLabel("Height (px):"), 2, 2)
        ml.addWidget(self.mw_h, 2, 3)
        ml.addWidget(QLabel("Effect Strength:"), 3, 0)
        ml.addWidget(self.mw_strength, 3, 1)
        ml.setRowStretch(4, 1)
        self.tabs.addTab(mtab, "Power Windows (Masks)")

        # --- Tab 2: 2-Pass Optical Stabilization (vidstab) ---
        stab_tab = QWidget()
        sl = QVBoxLayout(stab_tab)
        sl.setContentsMargins(14, 14, 14, 14)
        scard = SectionCard(
            "2-Pass Optical Stabilization (vidstabdetect + vidstabtransform)",
            "Pass 1 analyzes every frame's camera shake vectors. Pass 2 transforms & smooths handheld footage into gimbal-steady video.",
        )
        sg = QGridLayout()
        self.st_smooth = QSpinBox()
        self.st_smooth.setRange(1, 60)
        self.st_smooth.setValue(18)
        self.st_zoom = QDoubleSpinBox()
        self.st_zoom.setRange(0.0, 20.0)
        self.st_zoom.setValue(3.0)
        self.st_zoom.setSuffix(" %")
        self.st_tripod = QCheckBox("Tripod Mode (lock camera completely stationary)")
        self.st_run_btn = QPushButton("⚡  Run 2-Pass Stabilization Now")
        self.st_run_btn.setObjectName("PrimaryBtn")
        self.st_run_btn.clicked.connect(self._run_vidstab)
        self.st_status = QLabel("Ready to analyze and stabilize.")
        self.st_status.setObjectName("MutedLabel")
        self.st_bar = QProgressBar()
        self.st_bar.setRange(0, 0)
        self.st_bar.setVisible(False)
        sg.addWidget(QLabel("Smoothing (frames):"), 0, 0)
        sg.addWidget(self.st_smooth, 0, 1)
        sg.addWidget(QLabel("Crop Zoom (%):"), 0, 2)
        sg.addWidget(self.st_zoom, 0, 3)
        sg.addWidget(self.st_tripod, 1, 0, 1, 4)
        sg.addWidget(self.st_run_btn, 2, 0, 1, 2)
        sg.addWidget(self.st_status, 2, 2, 1, 2)
        sg.addWidget(self.st_bar, 3, 0, 1, 4)
        scard.add_layout(sg)
        sl.addWidget(scard)
        sl.addStretch(1)
        self.tabs.addTab(stab_tab, "2-Pass Stabilization")

        lay.addWidget(self.tabs)

        # Output Settings
        ocard = SectionCard("Output Settings")
        og = QGridLayout()
        self.enc_cb = QComboBox()
        self.enc_cb.addItems(["h264_nvenc", "hevc_nvenc", "libx264", "libx265", "h264_qsv", "h264_amf"])
        self.enc_cb.currentTextChanged.connect(lambda _t: self.command_changed.emit())
        orow, self.out_edit, _ = make_output_row("Auto-saved in Pictures folder")
        self.out_edit.textChanged.connect(lambda _t: self.command_changed.emit())
        og.addWidget(QLabel("Encoder:"), 0, 0)
        og.addWidget(self.enc_cb, 0, 1)
        og.addWidget(QLabel("Output:"), 1, 0)
        og.addLayout(orow, 1, 1)
        ocard.add_layout(og)
        lay.addWidget(ocard)
        lay.addStretch(1)

    def set_paths(self, paths: FFmpegPaths) -> None:
        self._paths = paths

    def set_media(self, info: MediaInfo) -> None:
        self._media = info
        vs = info.video_stream
        if vs and vs.width and vs.height:
            self.mw_w.setValue(max(40, int(vs.width * 0.5)))
            self.mw_h.setValue(max(40, int(vs.height * 0.5)))
            self.mw_x.setValue(int(vs.width * 0.25))
            self.mw_y.setValue(int(vs.height * 0.25))
        self.command_changed.emit()

    def set_output_dir(self, out_dir: str) -> None:
        self._output_dir = out_dir

    def _window_fc(self) -> str:
        x, y, w, h = self.mw_x.value(), self.mw_y.value(), self.mw_w.value(), self.mw_h.value()
        s = self.mw_strength.value()
        mode = self.mw_mode.currentIndex()
        if mode == 0:
            return f"[0:v]split[b][c];[c]crop={w}:{h}:{x}:{y},gblur=sigma={s}[fx];[b][fx]overlay={x}:{y}"
        if mode == 1:
            return f"[0:v]split[b][c];[c]crop={w}:{h}:{x}:{y},scale=iw/10:ih/10:flags=neighbor,scale={w}:{h}:flags=neighbor[fx];[b][fx]overlay={x}:{y}"
        if mode == 2:
            return f"[0:v]split[b][c];[c]crop={w}:{h}:{x}:{y},eq=saturation=1.45:brightness=0.06:contrast=1.12[fx];[b][fx]overlay={x}:{y}"
        if mode == 3:
            return f"[0:v]split[b][c];[b]eq=brightness=-0.38[dark];[c]crop={w}:{h}:{x}:{y}[fx];[dark][fx]overlay={x}:{y}"
        return f"[0:v]split[b][c];[b]gblur=sigma={s}[bg];[c]crop={w}:{h}:{x}:{y}[fx];[bg][fx]overlay={x}:{y}"

    def build_preview_vf(self) -> str:
        if self.tabs.currentIndex() == 0:
            # Show crisp cyan window box preview inside single-stream Program Monitor
            x, y, w, h = self.mw_x.value(), self.mw_y.value(), self.mw_w.value(), self.mw_h.value()
            return f"drawbox=x={x}:y={y}:w={w}:h={h}:color=cyan:t=4"
        return ""

    def build_job(self, ffmpeg_bin: str, extra_args: list[str] | None = None) -> JobSpec | None:
        if not self._media or not self._media.path or self.tabs.currentIndex() != 0:
            return None
        inp = self._media.path
        out_path = self.out_edit.text().strip() or build_output_path(inp, "_window", ".mp4", self._output_dir)
        enc = self.enc_cb.currentText()
        args = [
            ffmpeg_bin, "-y", "-i", inp,
            "-filter_complex", self._window_fc(),
            "-c:v", enc, *rate_control_flags(enc, 19),
            "-c:a", "copy",
        ]
        if extra_args:
            args.extend(extra_args)
        args.append(out_path)
        return JobSpec(f"Power Window → {os.path.basename(out_path)}", args, out_path, self._media.duration, "Mask")

    def _run_vidstab(self) -> None:
        if not self._media or not self._media.path or not self._paths.is_valid:
            self.st_status.setText("Load a media file first.")
            return
        out_path = self.out_edit.text().strip() or build_output_path(self._media.path, "_stabilized", ".mp4", self._output_dir)
        self.st_run_btn.setEnabled(False)
        self.st_bar.setVisible(True)
        w = _VidStabWorker(
            self._paths, self._media.path, out_path,
            self.st_smooth.value(), self.st_zoom.value(), self.st_tripod.isChecked(),
            self.enc_cb.currentText(),
        )
        w.progress.connect(self.st_status.setText)
        w.finished_stab.connect(self._on_stab_done)
        self._stab_worker = w
        w.start()

    def _on_stab_done(self, ok: bool, msg: str) -> None:
        self.st_run_btn.setEnabled(True)
        self.st_bar.setVisible(False)
        if ok:
            self.st_status.setText(f"✓ Stabilized saved to: {os.path.basename(msg)}")
            self.stab_completed.emit(msg)
        else:
            self.st_status.setText(f"✗ {msg}")
