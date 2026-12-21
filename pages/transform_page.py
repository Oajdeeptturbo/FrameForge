"""Crop, Auto-Crop (cropdetect), Resize/Upscale, Aspect Ratio, Speed, FPS/Interpolation,
Deinterlace, Stabilize, Denoise & Rotate/Flip page.
"""

from __future__ import annotations

import os

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

import theme
from command_builders import hdr_preserve_flags, rate_control_flags
from ffmpeg_core import FFmpegPaths, JobSpec, MediaInfo, build_output_path
from widgets import SectionCard, make_output_row, make_page_header, make_scroll_container
from worker import CropDetectWorker, FramePreviewWorker


class TransformPage(QWidget):
    command_changed = Signal()

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._paths = FFmpegPaths()
        self._media: MediaInfo | None = None
        self._output_dir = ""
        self._crop_worker: CropDetectWorker | None = None
        self._prev_worker: FramePreviewWorker | None = None

        scroll, _inner, lay = make_scroll_container()
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(scroll)

        lay.addWidget(
            make_page_header(
                "Crop, Resize, Upscale & Cleanup",
                "Auto-detect black bars with live frame preview, upscale with Lanczos/Spline, adjust speed & FPS, stabilize, denoise, deinterlace, and rotate/flip.",
            )
        )

        # Auto-Crop & Preview Card
        crop_card = SectionCard("Crop & Auto-Detect Black Bars (cropdetect)")
        cg = QGridLayout()
        cg.setSpacing(10)
        self.crop_chk = QCheckBox("Enable Crop")
        self.crop_chk.toggled.connect(lambda _v: self.command_changed.emit())
        self.crop_edit = QLineEdit()
        self.crop_edit.setPlaceholderText("W:H:X:Y  (e.g. 1920:800:0:140)")
        self.crop_edit.textChanged.connect(lambda _t: self.command_changed.emit())
        self.detect_btn = QPushButton("✨ Auto-Detect Black Bars")
        self.detect_btn.setObjectName("AccentBtn")
        self.detect_btn.clicked.connect(self._run_cropdetect)
        self.preview_btn = QPushButton("Preview Frame")
        self.preview_btn.clicked.connect(self._run_preview)
        self.detect_status = QLabel("")
        self.detect_status.setObjectName("TinyLabel")
        self.preview_lbl = QLabel("Frame preview appears here")
        self.preview_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.preview_lbl.setMinimumHeight(140)
        self.preview_lbl.setStyleSheet(f"background:#07090D; border:1px solid {theme.BORDER}; border-radius:8px; color:{theme.TEXT_MUTED};")

        cg.addWidget(self.crop_chk, 0, 0)
        cg.addWidget(self.crop_edit, 0, 1)
        cg.addWidget(self.detect_btn, 0, 2)
        cg.addWidget(self.preview_btn, 0, 3)
        cg.addWidget(self.detect_status, 1, 0, 1, 4)
        cg.addWidget(self.preview_lbl, 2, 0, 1, 4)
        crop_card.add_layout(cg)
        lay.addWidget(crop_card)

        # Resize / Upscale Card
        scale_card = SectionCard("Resize, Upscale & Aspect Ratio")
        sg = QGridLayout()
        sg.setSpacing(10)
        self.scale_chk = QCheckBox("Enable Scaling")
        self.scale_chk.toggled.connect(lambda _v: self.command_changed.emit())
        self.scale_preset_cb = QComboBox()
        self.scale_preset_cb.addItems([
            "Custom", "4K UHD (3840x2160)", "1440p QHD (2560x1440)",
            "1080p FHD (1920x1080)", "720p HD (1280x720)",
            "YouTube Shorts / Vertical 9:16 (1080x1920)", "Square 1:1 (1080x1080)",
        ])
        self.scale_preset_cb.currentIndexChanged.connect(self._apply_scale_preset)
        self.w_spin = QSpinBox()
        self.w_spin.setRange(-2, 16384)
        self.w_spin.setValue(3840)
        self.w_spin.valueChanged.connect(lambda _v: self.command_changed.emit())
        self.h_spin = QSpinBox()
        self.h_spin.setRange(-2, 16384)
        self.h_spin.setValue(-2)
        self.h_spin.valueChanged.connect(lambda _v: self.command_changed.emit())
        self.algo_cb = QComboBox()
        self.algo_cb.addItems(["lanczos", "spline", "bicubic", "bilinear", "neighbor", "area", "gauss"])
        self.algo_cb.currentTextChanged.connect(lambda _t: self.command_changed.emit())
        self.pad_chk = QCheckBox("Pad to exact target aspect ratio (black bars)")
        self.pad_chk.toggled.connect(lambda _v: self.command_changed.emit())

        sg.addWidget(self.scale_chk, 0, 0)
        sg.addWidget(self.scale_preset_cb, 0, 1, 1, 2)
        sg.addWidget(QLabel("Algorithm:"), 0, 3)
        sg.addWidget(self.algo_cb, 0, 4)
        sg.addWidget(QLabel("Width (-2 auto):"), 1, 0)
        sg.addWidget(self.w_spin, 1, 1)
        sg.addWidget(QLabel("Height (-2 auto):"), 1, 2)
        sg.addWidget(self.h_spin, 1, 3)
        sg.addWidget(self.pad_chk, 2, 0, 1, 5)
        scale_card.add_layout(sg)
        lay.addWidget(scale_card)

        # Speed, FPS & Cleanup Card
        cl_card = SectionCard("Speed, Frame Rate, Rotate & Cleanup")
        clg = QGridLayout()
        clg.setSpacing(10)

        self.speed_chk = QCheckBox("Speed Multiplier (0.25x–4x):")
        self.speed_chk.toggled.connect(lambda _v: self.command_changed.emit())
        self.speed_spin = QDoubleSpinBox()
        self.speed_spin.setRange(0.25, 4.0)
        self.speed_spin.setSingleStep(0.25)
        self.speed_spin.setValue(2.0)
        self.speed_spin.setSuffix("x")
        self.speed_spin.valueChanged.connect(lambda _v: self.command_changed.emit())

        self.fps_chk = QCheckBox("Convert Frame Rate:")
        self.fps_chk.toggled.connect(lambda _v: self.command_changed.emit())
        self.fps_spin = QDoubleSpinBox()
        self.fps_spin.setRange(1.0, 240.0)
        self.fps_spin.setValue(60.0)
        self.fps_spin.setSuffix(" fps")
        self.fps_spin.valueChanged.connect(lambda _v: self.command_changed.emit())
        self.interp_chk = QCheckBox("Smooth motion interpolation (minterpolate)")
        self.interp_chk.toggled.connect(lambda _v: self.command_changed.emit())

        self.rotate_cb = QComboBox()
        self.rotate_cb.addItem("None", "")
        self.rotate_cb.addItem("Rotate 90° Clockwise", "transpose=1")
        self.rotate_cb.addItem("Rotate 90° Counter-Clockwise", "transpose=2")
        self.rotate_cb.addItem("Rotate 180°", "transpose=1,transpose=1")
        self.rotate_cb.addItem("Flip Horizontal (Mirror)", "hflip")
        self.rotate_cb.addItem("Flip Vertical", "vflip")
        self.rotate_cb.currentIndexChanged.connect(lambda _i: self.command_changed.emit())

        self.deint_cb = QComboBox()
        self.deint_cb.addItem("None", "")
        self.deint_cb.addItem("YADIF (Classic)", "yadif")
        self.deint_cb.addItem("BWDIF (Higher Quality)", "bwdif")
        self.deint_cb.currentIndexChanged.connect(lambda _i: self.command_changed.emit())

        self.denoise_chk = QCheckBox("Denoise Video (hqdn3d)")
        self.denoise_chk.toggled.connect(lambda _v: self.command_changed.emit())
        self.sharpen_chk = QCheckBox("Sharpen (unsharp)")
        self.sharpen_chk.toggled.connect(lambda _v: self.command_changed.emit())

        self.enc_cb = QComboBox()
        self.enc_cb.addItems(["libx264", "h264_nvenc", "hevc_nvenc", "libx265", "h264_qsv", "h264_amf"])
        self.enc_cb.currentTextChanged.connect(lambda _t: self.command_changed.emit())

        clg.addWidget(self.speed_chk, 0, 0)
        clg.addWidget(self.speed_spin, 0, 1)
        clg.addWidget(self.fps_chk, 0, 2)
        clg.addWidget(self.fps_spin, 0, 3)
        clg.addWidget(self.interp_chk, 1, 2, 1, 2)

        clg.addWidget(QLabel("Rotate / Flip:"), 2, 0)
        clg.addWidget(self.rotate_cb, 2, 1)
        clg.addWidget(QLabel("Deinterlace:"), 2, 2)
        clg.addWidget(self.deint_cb, 2, 3)

        clg.addWidget(self.denoise_chk, 3, 0, 1, 2)
        clg.addWidget(self.sharpen_chk, 3, 2, 1, 2)
        clg.addWidget(QLabel("Output Encoder:"), 4, 0)
        clg.addWidget(self.enc_cb, 4, 1)
        cl_card.add_layout(clg)
        lay.addWidget(cl_card)

        out_card = SectionCard("Output File")
        orow, self.out_edit, _ = make_output_row("Auto-generated _transformed file")
        self.out_edit.textChanged.connect(lambda _t: self.command_changed.emit())
        out_card.add_layout(orow)
        lay.addWidget(out_card)
        lay.addStretch(1)

    def set_paths(self, paths: FFmpegPaths) -> None:
        self._paths = paths

    def set_media(self, info: MediaInfo) -> None:
        self._media = info
        self.command_changed.emit()

    def set_output_dir(self, out_dir: str) -> None:
        self._output_dir = out_dir

    def _apply_scale_preset(self) -> None:
        mapping = {
            1: (3840, 2160),
            2: (2560, 1440),
            3: (1920, 1080),
            4: (1280, 720),
            5: (1080, 1920),
            6: (1080, 1080),
        }
        wh = mapping.get(self.scale_preset_cb.currentIndex())
        if wh:
            self.scale_chk.setChecked(True)
            self.w_spin.setValue(wh[0])
            self.h_spin.setValue(wh[1])

    def _run_cropdetect(self) -> None:
        if not self._media or not self._media.path:
            self.detect_status.setText("Load a media file first.")
            return
        self.detect_status.setText("Scanning frames with cropdetect...")
        self.detect_btn.setEnabled(False)
        self._crop_worker = CropDetectWorker(self._paths, self._media.path, min(5.0, self._media.duration * 0.25))
        self._crop_worker.detected.connect(self._on_crop_detected)
        self._crop_worker.start()

    def _on_crop_detected(self, crop_expr: str, msg: str) -> None:
        self.detect_btn.setEnabled(True)
        self.detect_status.setText(msg)
        if crop_expr:
            self.crop_edit.setText(crop_expr)
            self.crop_chk.setChecked(True)
            self._run_preview()

    def _run_preview(self) -> None:
        if not self._media or not self._media.path:
            return
        crop = self.crop_edit.text().strip() if self.crop_chk.isChecked() else ""
        self._prev_worker = FramePreviewWorker(self._paths, self._media.path, min(5.0, self._media.duration * 0.25), crop)
        self._prev_worker.ready.connect(self._on_preview_ready)
        self._prev_worker.start()

    def _on_preview_ready(self, data: bytes) -> None:
        if not data:
            self.preview_lbl.setText("Could not extract preview frame.")
            return
        pm = QPixmap()
        if pm.loadFromData(data):
            self.preview_lbl.setPixmap(pm.scaled(520, 260, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation))

    def build_preview_vf(self) -> str:
        vf: list[str] = []
        if self.deint_cb.currentData():
            vf.append(self.deint_cb.currentData())
        if self.crop_chk.isChecked() and self.crop_edit.text().strip():
            vf.append(f"crop={self.crop_edit.text().strip()}")
        if self.rotate_cb.currentData():
            vf.append(self.rotate_cb.currentData())
        if self.denoise_chk.isChecked():
            vf.append("hqdn3d")
        if self.sharpen_chk.isChecked():
            vf.append("unsharp=5:5:0.8:5:5:0.0")
        return ",".join(vf)

    def build_job(self, ffmpeg_bin: str, extra_args: list[str] | None = None) -> JobSpec | None:
        if not self._media or not self._media.path:
            return None
        inp = self._media.path
        out_path = self.out_edit.text().strip() or build_output_path(inp, "_transformed", ".mp4", self._output_dir)

        vf: list[str] = []
        af: list[str] = []

        if self.deint_cb.currentData():
            vf.append(self.deint_cb.currentData())
        if self.crop_chk.isChecked() and self.crop_edit.text().strip():
            vf.append(f"crop={self.crop_edit.text().strip()}")
        if self.scale_chk.isChecked():
            w, h = self.w_spin.value(), self.h_spin.value()
            algo = self.algo_cb.currentText()
            if self.pad_chk.isChecked() and w > 0 and h > 0:
                vf.append(f"scale={w}:{h}:force_original_aspect_ratio=decrease:flags={algo}")
                vf.append(f"pad={w}:{h}:(ow-iw)/2:(oh-ih)/2:black")
            else:
                vf.append(f"scale={w}:{h}:flags={algo}")
        if self.rotate_cb.currentData():
            vf.append(self.rotate_cb.currentData())
        if self.denoise_chk.isChecked():
            vf.append("hqdn3d")
        if self.sharpen_chk.isChecked():
            vf.append("unsharp=5:5:0.8:5:5:0.0")
        if self.speed_chk.isChecked():
            sp = self.speed_spin.value()
            vf.append(f"setpts=PTS/{sp:.3f}")
            # Chain atempo filters since each handles 0.5..2.0
            rem = sp
            while rem > 2.0:
                af.append("atempo=2.0")
                rem /= 2.0
            while rem < 0.5:
                af.append("atempo=0.5")
                rem /= 0.5
            af.append(f"atempo={rem:.3f}")
        if self.fps_chk.isChecked():
            fps = self.fps_spin.value()
            if self.interp_chk.isChecked():
                vf.append(f"minterpolate=fps={fps:g}:mi_mode=mci")
            else:
                vf.append(f"fps={fps:g}")

        args = [ffmpeg_bin, "-y", "-i", inp]
        if vf:
            args.extend(["-vf", ",".join(vf)])
        if af:
            args.extend(["-af", ",".join(af)])
        enc = self.enc_cb.currentText()
        args.extend(["-c:v", enc, *rate_control_flags(enc, 20)])
        if self._media.is_hdr:
            args.extend(hdr_preserve_flags(self._media, enc, force_preserve=True))
        args.extend(["-c:a", "aac" if af else "copy"])
        if extra_args:
            args.extend(extra_args)
        args.append(out_path)

        dur = self._media.duration / self.speed_spin.value() if self.speed_chk.isChecked() and self.speed_spin.value() > 0 else self._media.duration
        return JobSpec(
            title=f"Transform → {os.path.basename(out_path)}",
            args=args,
            output_path=out_path,
            duration_hint=dur,
            category="Transform",
        )
