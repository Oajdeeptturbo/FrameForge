"""Export, Compression & Hardware/Encoder Studio page.

Exposes:
- Live GPU/Hardware Acceleration selector (Auto, None, CUDA, QSV, AMF, D3D11VA, D3D12VA, Vulkan, VAAPI, OpenCL, DXVA2)
- All 142+ Video Encoders (with live probed Working / Unavailable tags)
- All 91+ Audio Encoders, All 189+ Muxers, All 275+ Pixel Formats
- Rate control: CRF/CQ, VBR, CBR, 2-Pass, and Target File Size (MB) calculator
- One-click pro presets (YouTube 4K HDR, Discord 25 MB, WhatsApp 16 MB, Lossless Remux, Lossless FFV1, ProRes, Small AV1)
- Collapsible dynamic AVOptions drawer for ANY selected encoder (all encoder-specific flags!)
"""

from __future__ import annotations

import os

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDoubleSpinBox,
    QFormLayout,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QSlider,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

import theme
from ffmpeg_core import (
    CapabilityRegistry,
    JobSpec,
    MediaInfo,
    build_output_path,
    calculate_target_bitrate_kbps,
)
from widgets import (
    BadgePill,
    DynamicOptionsWidget,
    SectionCard,
    make_output_row,
    make_page_header,
    make_scroll_container,
)


class _EncoderOptionsDialog(QDialog):
    """Modal hosting dynamic AVOptions for the selected video/audio encoder."""

    def __init__(self, title: str, options, existing_values: dict[str, str], parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle(f"Advanced Options — {title}")
        self.resize(760, 560)
        self.setStyleSheet(theme.STUDIO_QSS)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(16, 14, 16, 14)
        lay.setSpacing(10)

        top = QHBoxLayout()
        self.search = QLineEdit()
        self.search.setPlaceholderText(f"Filter {len(options)} AVOptions for {title}...")
        clr = QPushButton("Clear All")
        top.addWidget(self.search, 1)
        top.addWidget(clr)
        lay.addLayout(top)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        self.dyn = DynamicOptionsWidget()
        self.dyn.set_options(options)
        scroll.setWidget(self.dyn)
        lay.addWidget(scroll, 1)

        # Restore previously enabled values
        if existing_values:
            for opt, cb, w in self.dyn._controls:
                if opt.name in existing_values:
                    cb.setChecked(True)
                    val = existing_values[opt.name]
                    if isinstance(w, QComboBox):
                        i = w.findData(val)
                        if i >= 0:
                            w.setCurrentIndex(i)
                    elif isinstance(w, QCheckBox):
                        w.setChecked(val == "1")
                    elif isinstance(w, QSpinBox):
                        try:
                            w.setValue(int(val))
                        except ValueError:
                            pass
                    elif isinstance(w, QDoubleSpinBox):
                        try:
                            w.setValue(float(val))
                        except ValueError:
                            pass
                    elif isinstance(w, QLineEdit):
                        w.setText(val)

        self.search.textChanged.connect(self.dyn.filter_options)
        clr.clicked.connect(self.dyn.clear_checks)

        btns = QHBoxLayout()
        btns.addStretch(1)
        cancel = QPushButton("Cancel")
        cancel.clicked.connect(self.reject)
        ok = QPushButton("Apply Options")
        ok.setObjectName("PrimaryBtn")
        ok.clicked.connect(self.accept)
        btns.addWidget(cancel)
        btns.addWidget(ok)
        lay.addLayout(btns)

    def selected_values(self) -> dict[str, str]:
        return self.dyn.get_values()


class ExportPage(QWidget):
    command_changed = Signal()

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._registry: CapabilityRegistry | None = None
        self._media: MediaInfo | None = None
        self._output_dir = ""
        self._custom_v_opts: dict[str, str] = {}
        self._custom_a_opts: dict[str, str] = {}

        scroll, _inner, lay = make_scroll_container()
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(scroll)

        self.hw_badge = BadgePill("GPU: Probing...", theme.ACCENT_AMBER)
        lay.addWidget(
            make_page_header(
                "Export, Compress & Hardware Studio",
                "Choose your GPU/hardware acceleration, pick from every compiled FFmpeg encoder, set target size or CRF, and configure every advanced encoder flag.",
                self.hw_badge,
            )
        )

        # Presets Bar (4x2 grid so buttons never overflow horizontally)
        preset_card = SectionCard("One-Click Studio Presets")
        p_grid = QGridLayout()
        p_grid.setSpacing(8)
        presets = [
            ("Instant Remux", self._preset_remux),
            ("YouTube 4K HDR", self._preset_yt_hdr),
            ("Balanced H.264", self._preset_h264),
            ("Small AV1", self._preset_av1),
            ("Discord ≤ 25 MB", lambda: self._preset_size(24.0)),
            ("WhatsApp ≤ 16 MB", lambda: self._preset_size(15.0)),
            ("Lossless FFV1", self._preset_ffv1),
            ("ProRes 422 HQ", self._preset_prores),
        ]
        for idx, (label, fn) in enumerate(presets):
            b = QPushButton(label)
            b.setObjectName("PresetChip")
            b.clicked.connect(fn)
            p_grid.addWidget(b, idx // 4, idx % 4)
        preset_card.add_layout(p_grid)
        lay.addWidget(preset_card)

        # Hardware & Encoder Card
        hw_card = SectionCard(
            "Hardware Acceleration & Video Encoder",
            "Live-probed hardware encoders show [✓ Working]. All software and hardware encoders in your build are available.",
        )
        grid = QGridLayout()
        grid.setSpacing(10)

        self.hwaccel_cb = QComboBox()
        self.hwaccel_cb.addItem("None (CPU Decode)", "")
        self.hwaccel_cb.addItem("Auto (best available)", "auto")
        self.hwaccel_cb.currentIndexChanged.connect(self._emit_changed)

        self.codec_filter_cb = QComboBox()
        self.codec_filter_cb.addItems([
            "All Encoders", "Working GPU Only", "H.264 / AVC", "H.265 / HEVC",
            "AV1", "VP9 / VP8", "ProRes / DNxHD", "Lossless (FFV1/Huff)", "MPEG / Other"
        ])
        self.codec_filter_cb.currentIndexChanged.connect(self._populate_video_encoders)

        self.venc_cb = QComboBox()
        self.venc_cb.setMinimumWidth(300)
        self.venc_cb.currentIndexChanged.connect(self._on_venc_changed)

        self.vopts_btn = QPushButton("⚙ All Encoder Options (0)")
        self.vopts_btn.setObjectName("AccentBtn")
        self.vopts_btn.clicked.connect(self._open_video_opts)

        self.preset_cb = QComboBox()
        self.preset_cb.setEditable(True)
        self.preset_cb.addItems(["", "ultrafast", "superfast", "veryfast", "faster", "fast", "medium", "slow", "slower", "veryslow", "p1", "p2", "p3", "p4", "p5", "p6", "p7"])
        self.preset_cb.setCurrentText("medium")
        self.preset_cb.currentTextChanged.connect(self._emit_changed)

        self.pix_fmt_cb = QComboBox()
        self.pix_fmt_cb.setEditable(True)
        self.pix_fmt_cb.addItem("(Auto / Keep)", "")
        self.pix_fmt_cb.currentIndexChanged.connect(self._emit_changed)
        self.pix_fmt_cb.currentTextChanged.connect(self._emit_changed)

        self.hw_upload_chk = QCheckBox("Keep frames on GPU (hwaccel_output_format when supported)")
        self.hw_upload_chk.toggled.connect(self._emit_changed)

        grid.addWidget(QLabel("Hardware Decode:"), 0, 0)
        grid.addWidget(self.hwaccel_cb, 0, 1)
        grid.addWidget(QLabel("Encoder Filter:"), 0, 2)
        grid.addWidget(self.codec_filter_cb, 0, 3)

        grid.addWidget(QLabel("Video Encoder:"), 1, 0)
        venc_row = QHBoxLayout()
        venc_row.addWidget(self.venc_cb, 1)
        venc_row.addWidget(self.vopts_btn)
        grid.addLayout(venc_row, 1, 1, 1, 3)

        grid.addWidget(QLabel("Speed Preset:"), 2, 0)
        grid.addWidget(self.preset_cb, 2, 1)
        grid.addWidget(QLabel("Pixel Format:"), 2, 2)
        grid.addWidget(self.pix_fmt_cb, 2, 3)
        grid.addWidget(self.hw_upload_chk, 3, 1, 1, 3)

        hw_card.add_layout(grid)
        lay.addWidget(hw_card)

        # Rate Control Card
        rc_card = SectionCard("Rate Control & Quality", "Pick CRF/CQ quality, bitrate, or an exact target file size in MB.")
        rc_grid = QGridLayout()
        rc_grid.setSpacing(10)

        self.rc_mode_cb = QComboBox()
        self.rc_mode_cb.addItems([
            "Constant Quality (CRF / CQ)",
            "Average Bitrate (VBR)",
            "Constant Bitrate (CBR)",
            "Target File Size (MB)",
        ])
        self.rc_mode_cb.currentIndexChanged.connect(self._on_rc_mode_changed)

        self.crf_slider = QSlider(Qt.Orientation.Horizontal)
        self.crf_slider.setRange(0, 51)
        self.crf_slider.setValue(20)
        self.crf_spin = QSpinBox()
        self.crf_spin.setRange(0, 63)
        self.crf_spin.setValue(20)
        self.crf_slider.valueChanged.connect(self.crf_spin.setValue)
        self.crf_spin.valueChanged.connect(lambda v: (self.crf_slider.setValue(min(51, v)), self._emit_changed()))

        self.bitrate_spin = QSpinBox()
        self.bitrate_spin.setRange(100, 500_000)
        self.bitrate_spin.setValue(8000)
        self.bitrate_spin.setSuffix(" kbps")
        self.bitrate_spin.valueChanged.connect(self._emit_changed)

        self.target_mb_spin = QDoubleSpinBox()
        self.target_mb_spin.setRange(1.0, 100_000.0)
        self.target_mb_spin.setValue(24.0)
        self.target_mb_spin.setSuffix(" MB")
        self.target_mb_spin.valueChanged.connect(self._emit_changed)

        self.target_info = QLabel("")
        self.target_info.setObjectName("TinyLabel")

        self.preserve_hdr_chk = QCheckBox("Preserve HDR10 / 10-bit Metadata (bt2020 + PQ/HLG)")
        self.preserve_hdr_chk.toggled.connect(self._emit_changed)

        self.faststart_chk = QCheckBox("Web Fast-Start (-movflags +faststart for MP4/MOV)")
        self.faststart_chk.setChecked(True)
        self.faststart_chk.toggled.connect(self._emit_changed)

        self.two_pass_chk = QCheckBox("2-Pass Encoding (software encoders / best size accuracy)")
        self.two_pass_chk.toggled.connect(self._emit_changed)

        rc_grid.addWidget(QLabel("Mode:"), 0, 0)
        rc_grid.addWidget(self.rc_mode_cb, 0, 1)

        qrow = QHBoxLayout()
        qrow.addWidget(self.crf_slider, 1)
        qrow.addWidget(self.crf_spin)
        rc_grid.addWidget(QLabel("Quality (CRF/CQ):"), 1, 0)
        rc_grid.addLayout(qrow, 1, 1)

        rc_grid.addWidget(QLabel("Video Bitrate:"), 0, 2)
        rc_grid.addWidget(self.bitrate_spin, 0, 3)
        rc_grid.addWidget(QLabel("Target Size:"), 1, 2)
        trow = QHBoxLayout()
        trow.addWidget(self.target_mb_spin)
        trow.addWidget(self.target_info, 1)
        rc_grid.addLayout(trow, 1, 3)

        rc_grid.addWidget(self.preserve_hdr_chk, 2, 0, 1, 2)
        rc_grid.addWidget(self.faststart_chk, 2, 2, 1, 2)
        rc_grid.addWidget(self.two_pass_chk, 3, 0, 1, 2)
        rc_card.add_layout(rc_grid)
        lay.addWidget(rc_card)

        # Container & Audio Card
        ca_card = SectionCard("Container Format & Audio Stream")
        ca_grid = QGridLayout()
        ca_grid.setSpacing(10)

        self.container_cb = QComboBox()
        self.container_cb.setEditable(True)
        for label, ext in [
            ("MP4 (.mp4)", "mp4"),
            ("Matroska (.mkv)", "mkv"),
            ("QuickTime (.mov)", "mov"),
            ("WebM (.webm)", "webm"),
            ("AVI (.avi)", "avi"),
            ("FLV (.flv)", "flv"),
            ("MPEG-TS (.ts)", "ts"),
            ("MXF (.mxf)", "mxf"),
        ]:
            self.container_cb.addItem(label, ext)
        self.container_cb.currentIndexChanged.connect(self._emit_changed)

        self.aenc_cb = QComboBox()
        self.aenc_cb.currentIndexChanged.connect(self._emit_changed)

        self.aopts_btn = QPushButton("⚙ Audio Options (0)")
        self.aopts_btn.clicked.connect(self._open_audio_opts)

        self.abitrate_cb = QComboBox()
        self.abitrate_cb.setEditable(True)
        self.abitrate_cb.addItems(["64k", "96k", "128k", "160k", "192k", "256k", "320k", "512k"])
        self.abitrate_cb.setCurrentText("192k")
        self.abitrate_cb.currentTextChanged.connect(self._emit_changed)

        self.copy_subs_chk = QCheckBox("Keep subtitle streams (-c:s copy)")
        self.copy_subs_chk.setChecked(True)
        self.copy_subs_chk.toggled.connect(self._emit_changed)

        self.map_all_chk = QCheckBox("Keep all streams & chapters (-map 0)")
        self.map_all_chk.setChecked(False)
        self.map_all_chk.toggled.connect(self._emit_changed)

        ca_grid.addWidget(QLabel("Container:"), 0, 0)
        ca_grid.addWidget(self.container_cb, 0, 1)
        ca_grid.addWidget(QLabel("Audio Bitrate:"), 0, 2)
        ca_grid.addWidget(self.abitrate_cb, 0, 3)

        ca_grid.addWidget(QLabel("Audio Encoder:"), 1, 0)
        arow = QHBoxLayout()
        arow.addWidget(self.aenc_cb, 1)
        arow.addWidget(self.aopts_btn)
        ca_grid.addLayout(arow, 1, 1, 1, 3)

        ca_grid.addWidget(self.copy_subs_chk, 2, 0, 1, 2)
        ca_grid.addWidget(self.map_all_chk, 2, 2, 1, 2)
        ca_card.add_layout(ca_grid)
        lay.addWidget(ca_card)

        # Output Path Card
        out_card = SectionCard("Output File")
        out_row, self.out_edit, _ = make_output_row("Leave blank for auto-named file next to input")
        self.out_edit.textChanged.connect(self._emit_changed)
        out_card.add_layout(out_row)
        lay.addWidget(out_card)
        lay.addStretch(1)

        self._on_rc_mode_changed()

    def set_registry(self, reg: CapabilityRegistry) -> None:
        self._registry = reg
        # Populate hwaccels
        cur_hw = self.hwaccel_cb.currentData()
        self.hwaccel_cb.blockSignals(True)
        self.hwaccel_cb.clear()
        self.hwaccel_cb.addItem("None (CPU Decode)", "")
        self.hwaccel_cb.addItem("Auto (best available)", "auto")
        for hw in reg.hwaccels:
            self.hwaccel_cb.addItem(f"{hw.name.upper()} ({hw.name})", hw.name)
        idx = self.hwaccel_cb.findData(cur_hw)
        if idx >= 0:
            self.hwaccel_cb.setCurrentIndex(idx)
        self.hwaccel_cb.blockSignals(False)

        # Populate pixel formats (all 275!)
        cur_px = self.pix_fmt_cb.currentData() or ""
        self.pix_fmt_cb.blockSignals(True)
        self.pix_fmt_cb.clear()
        self.pix_fmt_cb.addItem("(Auto / Keep)", "")
        for p in reg.pix_fmts:
            self.pix_fmt_cb.addItem(f"{p.name} ({p.extra})" if p.extra else p.name, p.name)
        if cur_px:
            pi = self.pix_fmt_cb.findData(cur_px)
            if pi >= 0:
                self.pix_fmt_cb.setCurrentIndex(pi)
        self.pix_fmt_cb.blockSignals(False)

        # Populate audio encoders (all 91!)
        self.aenc_cb.blockSignals(True)
        self.aenc_cb.clear()
        self.aenc_cb.addItem("Copy Original Audio (Lossless)", "copy")
        self.aenc_cb.addItem("Mute / Remove Audio (-an)", "none")
        for e in reg.encoders:
            if e.media_type == "Audio":
                self.aenc_cb.addItem(f"{e.name} — {e.description[:48]}", e.name)
        aac_i = self.aenc_cb.findData("aac")
        if aac_i >= 0:
            self.aenc_cb.setCurrentIndex(aac_i)
        self.aenc_cb.blockSignals(False)

        # Add extra muxers to container dropdown
        existing_exts = {self.container_cb.itemData(i) for i in range(self.container_cb.count())}
        for m in reg.muxers:
            if m.name not in existing_exts and m.media_type != "Device":
                self.container_cb.addItem(f"{m.name} — {m.description[:36]}", m.name)

        self._populate_video_encoders()
        self.update_gpu_status(reg.hw_encoder_status)

    def update_gpu_status(self, status: dict[str, bool]) -> None:
        working = [k for k, v in status.items() if v]
        if working:
            vendors = []
            if any("nvenc" in k for k in working):
                vendors.append("NVENC")
            if any("qsv" in k for k in working):
                vendors.append("QSV")
            if any("amf" in k for k in working):
                vendors.append("AMF")
            if any("_mf" in k for k in working):
                vendors.append("MF")
            self.hw_badge.set_tone(f"GPU Ready: {' · '.join(vendors)} ({len(working)} encoders)", theme.ACCENT_EMERALD)
        elif status:
            self.hw_badge.set_tone("CPU Mode (No HW encoder ready)", theme.ACCENT_AMBER)
        self._populate_video_encoders()

    def _populate_video_encoders(self) -> None:
        if not self._registry:
            return
        flt = self.codec_filter_cb.currentText()
        prev = self.venc_cb.currentData() or "libx264"
        self.venc_cb.blockSignals(True)
        self.venc_cb.clear()
        self.venc_cb.addItem("Copy Video Stream (Lossless / Instant Remux)", "copy")

        hw_status = self._registry.hw_encoder_status
        working_hw, other_hw, sw = [], [], []
        for e in self._registry.encoders:
            if e.media_type != "Video":
                continue
            n = e.name.lower()
            if flt == "Working GPU Only" and not hw_status.get(e.name, False):
                continue
            elif flt == "H.264 / AVC" and "264" not in n and "avc" not in n:
                continue
            elif flt == "H.265 / HEVC" and "265" not in n and "hevc" not in n:
                continue
            elif flt == "AV1" and "av1" not in n and "svt" not in n and "aom" not in n and "rav1e" not in n:
                continue
            elif flt == "VP9 / VP8" and "vp8" not in n and "vp9" not in n and "vpx" not in n:
                continue
            elif flt == "ProRes / DNxHD" and "prores" not in n and "dnx" not in n:
                continue
            elif flt == "Lossless (FFV1/Huff)" and not any(k in n for k in ("ffv1", "huffyuv", "utvideo", "magicyuv", "png", "rawvideo")):
                continue
            elif flt == "MPEG / Other" and any(k in n for k in ("264", "265", "hevc", "av1", "vp8", "vp9", "prores", "dnx", "ffv1")):
                continue

            if e.name in hw_status:
                if hw_status[e.name]:
                    working_hw.append(e)
                else:
                    other_hw.append(e)
            else:
                sw.append(e)

        for e in working_hw:
            self.venc_cb.addItem(f"[GPU ✓] {e.name} — {e.description[:44]}", e.name)
        for e in sw:
            self.venc_cb.addItem(f"[CPU] {e.name} — {e.description[:44]}", e.name)
        for e in other_hw:
            self.venc_cb.addItem(f"[GPU ✗] {e.name} — {e.description[:44]}", e.name)

        idx = self.venc_cb.findData(prev)
        if idx >= 0:
            self.venc_cb.setCurrentIndex(idx)
        elif working_hw:
            self.venc_cb.setCurrentIndex(1)
        self.venc_cb.blockSignals(False)
        self._emit_changed()

    def set_media(self, info: MediaInfo) -> None:
        self._media = info
        if info.is_hdr:
            self.preserve_hdr_chk.setChecked(True)
        self._emit_changed()

    def set_output_dir(self, out_dir: str) -> None:
        self._output_dir = out_dir
        self._emit_changed()

    def select_video_encoder(self, name: str) -> None:
        self.codec_filter_cb.setCurrentIndex(0)
        idx = self.venc_cb.findData(name)
        if idx >= 0:
            self.venc_cb.setCurrentIndex(idx)

    def select_audio_encoder(self, name: str) -> None:
        idx = self.aenc_cb.findData(name)
        if idx >= 0:
            self.aenc_cb.setCurrentIndex(idx)

    def select_container(self, name: str) -> None:
        idx = self.container_cb.findData(name)
        if idx >= 0:
            self.container_cb.setCurrentIndex(idx)
        else:
            self.container_cb.setEditText(name)

    def _on_venc_changed(self) -> None:
        self._custom_v_opts.clear()
        self.vopts_btn.setText("⚙ All Encoder Options (0)")
        self._emit_changed()

    def _on_rc_mode_changed(self) -> None:
        mode = self.rc_mode_cb.currentIndex()
        is_q = mode == 0
        is_br = mode in (1, 2)
        is_sz = mode == 3
        self.crf_slider.setEnabled(is_q)
        self.crf_spin.setEnabled(is_q)
        self.bitrate_spin.setEnabled(is_br)
        self.target_mb_spin.setEnabled(is_sz)
        self._emit_changed()

    def _open_video_opts(self) -> None:
        if not self._registry:
            return
        venc = self.venc_cb.currentData() or ""
        if not venc or venc == "copy":
            return
        opts = self._registry.get_component_options("encoder", venc)
        dlg = _EncoderOptionsDialog(venc, opts, self._custom_v_opts, self)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            self._custom_v_opts = dlg.selected_values()
            self.vopts_btn.setText(f"⚙ All Encoder Options ({len(self._custom_v_opts)})")
            self._emit_changed()

    def _open_audio_opts(self) -> None:
        if not self._registry:
            return
        aenc = self.aenc_cb.currentData() or ""
        if not aenc or aenc in ("copy", "none"):
            return
        opts = self._registry.get_component_options("encoder", aenc)
        dlg = _EncoderOptionsDialog(aenc, opts, self._custom_a_opts, self)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            self._custom_a_opts = dlg.selected_values()
            self.aopts_btn.setText(f"⚙ Audio Options ({len(self._custom_a_opts)})")
            self._emit_changed()

    # Presets
    def _preset_remux(self) -> None:
        self.venc_cb.setCurrentIndex(0)
        ai = self.aenc_cb.findData("copy")
        if ai >= 0:
            self.aenc_cb.setCurrentIndex(ai)
        self._emit_changed()

    def _best_encoder(self, candidates: list[str]) -> str:
        if not self._registry:
            return candidates[-1]
        names = {e.name for e in self._registry.encoders}
        for c in candidates:
            if c in self._registry.hw_encoder_status and self._registry.hw_encoder_status[c]:
                return c
        for c in candidates:
            if c in names and c not in self._registry.hw_encoder_status:
                return c
        return candidates[-1]

    def _preset_yt_hdr(self) -> None:
        enc = self._best_encoder(["hevc_nvenc", "hevc_qsv", "hevc_amf", "libx265"])
        self.select_video_encoder(enc)
        self.container_cb.setCurrentIndex(self.container_cb.findData("mp4"))
        self.rc_mode_cb.setCurrentIndex(0)
        self.crf_spin.setValue(18)
        self.preserve_hdr_chk.setChecked(True)
        pi = self.pix_fmt_cb.findData("p010le" if "nvenc" in enc or "qsv" in enc else "yuv420p10le")
        if pi >= 0:
            self.pix_fmt_cb.setCurrentIndex(pi)
        self._emit_changed()

    def _preset_h264(self) -> None:
        enc = self._best_encoder(["h264_nvenc", "h264_qsv", "h264_amf", "libx264"])
        self.select_video_encoder(enc)
        self.container_cb.setCurrentIndex(self.container_cb.findData("mp4"))
        self.rc_mode_cb.setCurrentIndex(0)
        self.crf_spin.setValue(20)
        pi = self.pix_fmt_cb.findData("yuv420p")
        if pi >= 0:
            self.pix_fmt_cb.setCurrentIndex(pi)
        self._emit_changed()

    def _preset_av1(self) -> None:
        enc = self._best_encoder(["av1_nvenc", "av1_qsv", "av1_amf", "libsvtav1", "libaom-av1"])
        self.select_video_encoder(enc)
        self.container_cb.setCurrentIndex(self.container_cb.findData("mkv"))
        self.rc_mode_cb.setCurrentIndex(0)
        self.crf_spin.setValue(28)
        self._emit_changed()

    def _preset_size(self, mb: float) -> None:
        enc = self._best_encoder(["h264_nvenc", "h264_qsv", "libx264"])
        self.select_video_encoder(enc)
        self.container_cb.setCurrentIndex(self.container_cb.findData("mp4"))
        self.rc_mode_cb.setCurrentIndex(3)
        self.target_mb_spin.setValue(mb)
        self.abitrate_cb.setCurrentText("128k")
        self._emit_changed()

    def _preset_ffv1(self) -> None:
        self.select_video_encoder("ffv1")
        self.container_cb.setCurrentIndex(self.container_cb.findData("mkv"))
        ai = self.aenc_cb.findData("flac")
        if ai >= 0:
            self.aenc_cb.setCurrentIndex(ai)
        self._emit_changed()

    def _preset_prores(self) -> None:
        self.select_video_encoder("prores_ks")
        self.container_cb.setCurrentIndex(self.container_cb.findData("mov"))
        ai = self.aenc_cb.findData("pcm_s16le")
        if ai >= 0:
            self.aenc_cb.setCurrentIndex(ai)
        self._emit_changed()

    def _emit_changed(self) -> None:
        if self.rc_mode_cb.currentIndex() == 3 and self._media and self._media.duration > 0:
            ab_str = self.abitrate_cb.currentText().strip().lower().replace("k", "")
            try:
                ab = int(float(ab_str))
            except ValueError:
                ab = 128
            vbr = calculate_target_bitrate_kbps(self.target_mb_spin.value(), self._media.duration, ab)
            self.target_info.setText(f"≈ {vbr} kbps video")
        else:
            self.target_info.setText("")
        self.command_changed.emit()

    def build_job(self, ffmpeg_bin: str, extra_args: list[str] | None = None) -> JobSpec | None:
        if not self._media or not self._media.path:
            return None
        inp = self._media.path
        ext = self.container_cb.currentData() or self.container_cb.currentText().strip() or "mp4"
        venc = self.venc_cb.currentData() or "copy"
        suffix = "_remux" if venc == "copy" else f"_{venc}"
        out_path = self.out_edit.text().strip() or build_output_path(inp, suffix, ext, self._output_dir)

        args = [ffmpeg_bin, "-y"]
        hw = self.hwaccel_cb.currentData()
        if hw:
            args.extend(["-hwaccel", hw])
            if self.hw_upload_chk.isChecked() and hw in ("cuda", "qsv", "d3d11va", "vaapi", "vulkan"):
                args.extend(["-hwaccel_output_format", hw])
        args.extend(["-i", inp])

        if self.map_all_chk.isChecked():
            args.extend(["-map", "0"])

        args.extend(["-c:v", venc])
        if venc != "copy":
            preset = self.preset_cb.currentText().strip()
            if preset:
                args.extend(["-preset", preset])

            mode = self.rc_mode_cb.currentIndex()
            q = str(self.crf_spin.value())
            if mode == 0:
                if "nvenc" in venc:
                    args.extend(["-rc", "vbr", "-cq", q, "-b:v", "0"])
                elif "qsv" in venc:
                    args.extend(["-global_quality", q])
                elif "amf" in venc:
                    args.extend(["-rc", "cqp", "-qp_i", q, "-qp_p", q])
                else:
                    args.extend(["-crf", q])
            elif mode == 1:
                args.extend(["-b:v", f"{self.bitrate_spin.value()}k"])
            elif mode == 2:
                br = f"{self.bitrate_spin.value()}k"
                args.extend(["-b:v", br, "-minrate", br, "-maxrate", br, "-bufsize", f"{self.bitrate_spin.value() * 2}k"])
            elif mode == 3:
                ab_str = self.abitrate_cb.currentText().strip().lower().replace("k", "")
                try:
                    ab = int(float(ab_str))
                except ValueError:
                    ab = 128
                vbr = calculate_target_bitrate_kbps(self.target_mb_spin.value(), self._media.duration, ab)
                args.extend(["-b:v", f"{vbr}k", "-maxrate", f"{int(vbr * 1.3)}k", "-bufsize", f"{vbr * 2}k"])

            px = self.pix_fmt_cb.currentData() or self.pix_fmt_cb.currentText().strip()
            if px and not px.startswith("("):
                args.extend(["-pix_fmt", px])

            if self.preserve_hdr_chk.isChecked():
                vs = self._media.video_stream
                prim = (vs.color_primaries if vs and vs.color_primaries else "bt2020")
                trc = (vs.color_transfer if vs and vs.color_transfer else "smpte2084")
                csp = (vs.color_space if vs and vs.color_space else "bt2020nc")
                args.extend([
                    "-color_primaries", prim,
                    "-color_trc", trc,
                    "-colorspace", csp,
                ])

            for k, v in self._custom_v_opts.items():
                args.extend([f"-{k}", v])

        aenc = self.aenc_cb.currentData() or "copy"
        if aenc == "none":
            args.append("-an")
        else:
            args.extend(["-c:a", aenc])
            if aenc != "copy":
                ab = self.abitrate_cb.currentText().strip()
                if ab:
                    args.extend(["-b:a", ab])
                for k, v in self._custom_a_opts.items():
                    args.extend([f"-{k}", v])

        if self.copy_subs_chk.isChecked():
            args.extend(["-c:s", "copy"])
        else:
            args.append("-sn")

        if self.faststart_chk.isChecked() and ext.lower() in ("mp4", "mov", "m4v"):
            args.extend(["-movflags", "+faststart"])

        if extra_args:
            args.extend(extra_args)
        args.append(out_path)

        return JobSpec(
            title=f"Export ({venc}) → {os.path.basename(out_path)}",
            args=args,
            output_path=out_path,
            duration_hint=self._media.duration,
            category="Export",
        )
