"""Pro Upscale, VFX, Transitions & Social Studio (After Effects / CapCut / Premiere Pro style).

Includes:
- Live Before/After Split-Wipe Preview Monitor
- Multi-Stage Pro Upscaling (Lanczos/Spline + CAS Contrast Adaptive Sharpening + Deband + Denoise)
- Chroma Key / Green Screen Removal (`chromakey` + optional replacement background)
- 30+ Premiere/CapCut Transitions (`xfade`: fade, dissolve, wipe, zoomin, circleopen, smoothleft, etc.)
- CapCut Social Tools: Auto-Reframe 16:9 → 9:16 Blurred Background, Auto-Silence Cut (`silenceremove`),
  Bottom Video Progress Bar, Cinema Letterbox Bars (2.39:1), Audio Waveform/Spectrum Visualizer
- After Effects Motion & Stylize: Reverse, Fade In/Out, RGB Glitch (`chromashift`), Motion Blur (`tmix`),
  Blur Censor Box, Ken Burns Zoom-Pan, Mirror/Kaleidoscope, Glow/Bloom, Split-Screen Grids
"""

from __future__ import annotations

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
    QPushButton,
    QSlider,
    QSpinBox,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from command_builders import hdr_preserve_flags, rate_control_flags
from ffmpeg_core import FFmpegPaths, JobSpec, MediaInfo, build_output_path
from widgets import SectionCard, make_output_row, make_page_header, make_scroll_container


_XFADE_TRANSITIONS = [
    "fade", "fadeblack", "fadewhite", "dissolve", "wipeleft", "wiperight",
    "wipeup", "wipedown", "slideleft", "slideright", "slideup", "slidedown",
    "circlecrop", "rectcrop", "circleopen", "circleclose", "distance",
    "radial", "smoothleft", "smoothright", "smoothup", "smoothdown",
    "pixelize", "diagtl", "diagtr", "zoomin", "hlslice", "hrslice", "vuwind",
]


class VFXStudioPage(QWidget):
    command_changed = Signal()

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._paths = FFmpegPaths()
        self._media: MediaInfo | None = None
        self._output_dir = ""

        scroll, _inner, lay = make_scroll_container()
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(scroll)

        lay.addWidget(
            make_page_header(
                "Upscale, VFX, Transitions & CapCut Studio",
                "Multi-stage super-sharp upscaling, green screen, 29 xfade transitions, CapCut 9:16 reframe, auto silence cut, AE VFX, and audio visualizers — live in the Program Monitor above.",
            )
        )

        self.tabs = QTabWidget()
        self.tabs.currentChanged.connect(lambda _i: self._on_change())

        # --- Tab 1: Pro Upscaling ---
        utab = QWidget()
        ug = QGridLayout(utab)
        ug.setContentsMargins(14, 14, 14, 14)
        ug.setSpacing(10)
        self.up_preset_cb = QComboBox()
        self.up_preset_cb.addItems([
            "Pro 4K (3840x2160) — Lanczos + CAS Sharpen",
            "Pro 1440p (2560x1440) — Lanczos + CAS",
            "Pro 1080p (1920x1080) — Lanczos + CAS",
            "2x Upscale (Double Resolution)",
            "Anime / Line-Art Sharp (Spline + CAS + Deband)",
            "Restored Detail (Denoise + Lanczos + Unsharp + Deband)",
        ])
        self.up_preset_cb.currentIndexChanged.connect(self._on_change)
        self.cas_spin = QDoubleSpinBox()
        self.cas_spin.setRange(0.0, 1.0)
        self.cas_spin.setSingleStep(0.05)
        self.cas_spin.setValue(0.45)
        self.cas_spin.valueChanged.connect(self._on_change)
        self.up_denoise_chk = QCheckBox("Clean compression noise before upscaling (hqdn3d)")
        self.up_denoise_chk.toggled.connect(self._on_change)
        self.up_deband_chk = QCheckBox("Remove color banding in sky/gradients (deband)")
        self.up_deband_chk.setChecked(True)
        self.up_deband_chk.toggled.connect(self._on_change)
        self.up_10bit_chk = QCheckBox("Output crisp 10-bit color (yuv420p10le)")
        self.up_10bit_chk.toggled.connect(self._on_change)
        ug.addWidget(QLabel("Upscale Profile:"), 0, 0)
        ug.addWidget(self.up_preset_cb, 0, 1, 1, 2)
        ug.addWidget(QLabel("CAS Sharpness (0–1):"), 1, 0)
        ug.addWidget(self.cas_spin, 1, 1)
        ug.addWidget(self.up_denoise_chk, 2, 0, 1, 3)
        ug.addWidget(self.up_deband_chk, 3, 0, 1, 3)
        ug.addWidget(self.up_10bit_chk, 4, 0, 1, 3)
        ug.setRowStretch(5, 1)
        self.tabs.addTab(utab, "Pro Upscaling")

        # --- Tab 2: CapCut / Social Tools ---
        stab = QWidget()
        sg = QGridLayout(stab)
        sg.setContentsMargins(14, 14, 14, 14)
        sg.setSpacing(10)
        self.social_mode = QComboBox()
        self.social_mode.addItems([
            "Auto-Reframe 16:9 → 9:16 Vertical (Blurred Background)",
            "Cinema Letterbox Bars (2.39:1 Widescreen)",
            "Auto-Cut Dead Air / Silence (silenceremove)",
            "Add Animated Bottom Progress Bar (TikTok/Reels style)",
            "Reverse Video & Audio (Playback Backwards)",
            "Smooth Ken Burns Zoom-In (zoompan)",
        ])
        self.social_mode.currentIndexChanged.connect(self._on_change)
        self.sil_thresh = QDoubleSpinBox()
        self.sil_thresh.setRange(-70.0, -10.0)
        self.sil_thresh.setValue(-40.0)
        self.sil_thresh.setSuffix(" dB")
        self.sil_thresh.valueChanged.connect(self._on_change)
        self.bar_color = QComboBox()
        self.bar_color.addItems(["cyan", "yellow", "red", "white", "lime", "magenta"])
        self.bar_color.currentTextChanged.connect(self._on_change)
        self.blur_sigma = QSpinBox()
        self.blur_sigma.setRange(5, 60)
        self.blur_sigma.setValue(24)
        self.blur_sigma.valueChanged.connect(self._on_change)
        sg.addWidget(QLabel("Social Tool:"), 0, 0)
        sg.addWidget(self.social_mode, 0, 1, 1, 2)
        sg.addWidget(QLabel("Silence Threshold:"), 1, 0)
        sg.addWidget(self.sil_thresh, 1, 1)
        sg.addWidget(QLabel("Progress Bar Color:"), 2, 0)
        sg.addWidget(self.bar_color, 2, 1)
        sg.addWidget(QLabel("BG Blur Strength:"), 3, 0)
        sg.addWidget(self.blur_sigma, 3, 1)
        sg.setRowStretch(4, 1)
        self.tabs.addTab(stab, "CapCut / Social")

        # --- Tab 3: After Effects VFX & Stylize ---
        vtab = QWidget()
        vg = QGridLayout(vtab)
        vg.setContentsMargins(14, 14, 14, 14)
        vg.setSpacing(10)
        self.fade_in = QDoubleSpinBox()
        self.fade_in.setRange(0.0, 15.0)
        self.fade_in.setSingleStep(0.5)
        self.fade_in.setSuffix(" s")
        self.fade_out = QDoubleSpinBox()
        self.fade_out.setRange(0.0, 15.0)
        self.fade_out.setSingleStep(0.5)
        self.fade_out.setSuffix(" s")
        self.glitch_chk = QCheckBox("RGB Chromatic Split / Glitch (chromashift)")
        self.mblur_chk = QCheckBox("Motion Blur / Frame Trails (tmix)")
        self.glow_chk = QCheckBox("Soft Glow / Dreamy Bloom")
        self.mirror_chk = QCheckBox("Split Mirror / Kaleidoscope Half-Flip")
        self.censor_chk = QCheckBox("Blur / Censor Region Box (boxblur)")
        self.censor_box = QLineEdit("200:150:400:250")
        self.censor_box.setPlaceholderText("W:H:X:Y")
        self.echo_chk = QCheckBox("Ghost / Echo Trails (lagfun)")
        self.neon_chk = QCheckBox("Neon Edge Sketch (edgedetect)")
        self.colorhold_chk = QCheckBox("Selective Color / Sin City (colorhold):")
        self.colorhold_hex = QLineEdit("0xFF0000")
        self.colorhold_hex.setMaximumWidth(100)
        self.pixelate_chk = QCheckBox("Retro Pixelate / Mosaic")
        self.defish_chk = QCheckBox("GoPro / Fisheye Lens Fix (lenscorrection)")
        self.shake_chk = QCheckBox("Handheld Camera Shake")
        self.vintage_chk = QCheckBox("Vintage Damaged Film (sepia+grain+vignette)")
        self.boomerang_chk = QCheckBox("Boomerang Loop (Forward + Reverse)")
        self.vr_flat_chk = QCheckBox("360° VR → Flat 16:9 (v360)")
        for w in (self.fade_in, self.fade_out):
            w.valueChanged.connect(self._on_change)
        for cb in (
            self.glitch_chk, self.mblur_chk, self.glow_chk, self.mirror_chk, self.censor_chk,
            self.echo_chk, self.neon_chk, self.colorhold_chk, self.pixelate_chk,
            self.defish_chk, self.shake_chk, self.vintage_chk, self.boomerang_chk, self.vr_flat_chk,
        ):
            cb.toggled.connect(self._on_change)
        self.censor_box.textChanged.connect(self._on_change)
        self.colorhold_hex.textChanged.connect(self._on_change)
        vg.addWidget(QLabel("Fade In Duration:"), 0, 0)
        vg.addWidget(self.fade_in, 0, 1)
        vg.addWidget(QLabel("Fade Out Duration:"), 0, 2)
        vg.addWidget(self.fade_out, 0, 3)
        vg.addWidget(self.glitch_chk, 1, 0, 1, 2)
        vg.addWidget(self.mblur_chk, 1, 2, 1, 2)
        vg.addWidget(self.glow_chk, 2, 0, 1, 2)
        vg.addWidget(self.mirror_chk, 2, 2, 1, 2)
        vg.addWidget(self.censor_chk, 3, 0, 1, 2)
        vg.addWidget(self.censor_box, 3, 2, 1, 2)
        vg.addWidget(self.echo_chk, 4, 0, 1, 2)
        vg.addWidget(self.neon_chk, 4, 2, 1, 2)
        vg.addWidget(self.colorhold_chk, 5, 0, 1, 1)
        vg.addWidget(self.colorhold_hex, 5, 1, 1, 1)
        vg.addWidget(self.pixelate_chk, 5, 2, 1, 2)
        vg.addWidget(self.defish_chk, 6, 0, 1, 2)
        vg.addWidget(self.shake_chk, 6, 2, 1, 2)
        vg.addWidget(self.vintage_chk, 7, 0, 1, 2)
        vg.addWidget(self.boomerang_chk, 7, 2, 1, 1)
        vg.addWidget(self.vr_flat_chk, 7, 3, 1, 1)
        vg.setRowStretch(8, 1)
        self.tabs.addTab(vtab, "AE VFX & Stylize")

        # --- Tab 4: Green Screen (Chroma Key) ---
        ktab = QWidget()
        kg = QGridLayout(ktab)
        kg.setContentsMargins(14, 14, 14, 14)
        kg.setSpacing(10)
        self.ck_color = QComboBox()
        self.ck_color.setEditable(True)
        self.ck_color.addItems(["0x00FF00", "0x00B140", "0x0000FF", "0xFF00FF"])
        self.ck_sim = QDoubleSpinBox()
        self.ck_sim.setRange(0.01, 0.99)
        self.ck_sim.setSingleStep(0.02)
        self.ck_sim.setValue(0.22)
        self.ck_blend = QDoubleSpinBox()
        self.ck_blend.setRange(0.0, 1.0)
        self.ck_blend.setSingleStep(0.02)
        self.ck_blend.setValue(0.08)
        self.ck_bg = QLineEdit()
        self.ck_bg.setPlaceholderText("Optional background image/video (leave blank for transparent .mov/.webm)")
        ck_btn = QPushButton("Browse BG...")
        ck_btn.clicked.connect(lambda: self._pick_into(self.ck_bg))
        for w in (self.ck_color,):
            w.currentTextChanged.connect(self._on_change)
        for w in (self.ck_sim, self.ck_blend):
            w.valueChanged.connect(self._on_change)
        self.ck_bg.textChanged.connect(self._on_change)
        kg.addWidget(QLabel("Key Color (Hex):"), 0, 0)
        kg.addWidget(self.ck_color, 0, 1)
        kg.addWidget(QLabel("Similarity:"), 1, 0)
        kg.addWidget(self.ck_sim, 1, 1)
        kg.addWidget(QLabel("Edge Blend:"), 1, 2)
        kg.addWidget(self.ck_blend, 1, 3)
        kg.addWidget(QLabel("Background File:"), 2, 0)
        kg.addWidget(self.ck_bg, 2, 1, 1, 2)
        kg.addWidget(ck_btn, 2, 3)
        kg.setRowStretch(3, 1)
        self.tabs.addTab(ktab, "Green Screen")

        # --- Tab 5: Premiere Transitions (xfade) ---
        xtab = QWidget()
        xg = QGridLayout(xtab)
        xg.setContentsMargins(14, 14, 14, 14)
        xg.setSpacing(10)
        self.xf_clip2 = QLineEdit()
        self.xf_clip2.setPlaceholderText("Second clip to transition into...")
        xf_btn = QPushButton("Browse Clip B...")
        xf_btn.clicked.connect(lambda: self._pick_into(self.xf_clip2))
        self.xf_type = QComboBox()
        self.xf_type.addItems(_XFADE_TRANSITIONS)
        self.xf_dur = QDoubleSpinBox()
        self.xf_dur.setRange(0.2, 5.0)
        self.xf_dur.setSingleStep(0.1)
        self.xf_dur.setValue(1.0)
        self.xf_dur.setSuffix(" s")
        self.xf_offset = QDoubleSpinBox()
        self.xf_offset.setRange(0.0, 36000.0)
        self.xf_offset.setValue(4.0)
        self.xf_offset.setSuffix(" s")
        for w in (self.xf_clip2,):
            w.textChanged.connect(self._on_change)
        self.xf_type.currentTextChanged.connect(self._on_change)
        self.xf_dur.valueChanged.connect(self._on_change)
        self.xf_offset.valueChanged.connect(self._on_change)
        xg.addWidget(QLabel("Clip B (Incoming):"), 0, 0)
        xg.addWidget(self.xf_clip2, 0, 1, 1, 2)
        xg.addWidget(xf_btn, 0, 3)
        xg.addWidget(QLabel("Transition (29 xfade):"), 1, 0)
        xg.addWidget(self.xf_type, 1, 1)
        xg.addWidget(QLabel("Duration:"), 1, 2)
        xg.addWidget(self.xf_dur, 1, 3)
        xg.addWidget(QLabel("Start Offset on Clip A:"), 2, 0)
        xg.addWidget(self.xf_offset, 2, 1)
        xg.setRowStretch(3, 1)
        self.tabs.addTab(xtab, "Transitions (xfade)")

        # --- Tab 6: Audio Visualizer ---
        atab = QWidget()
        ag = QGridLayout(atab)
        ag.setContentsMargins(14, 14, 14, 14)
        ag.setSpacing(10)
        self.viz_mode = QComboBox()
        self.viz_mode.addItems([
            "Waveform Line (showwaves)",
            "Spectrum Bars (showfreqs)",
            "Musical Spectrogram (showspectrum)",
            "CQT Piano Equalizer (showcqt)",
        ])
        self.viz_color = QComboBox()
        self.viz_color.addItems(["cyan", "white", "magenta", "lime", "yellow", "orange"])
        self.viz_mode.currentIndexChanged.connect(self._on_change)
        self.viz_color.currentTextChanged.connect(self._on_change)
        ag.addWidget(QLabel("Visualizer Style:"), 0, 0)
        ag.addWidget(self.viz_mode, 0, 1)
        ag.addWidget(QLabel("Accent Color:"), 1, 0)
        ag.addWidget(self.viz_color, 1, 1)
        ag.setRowStretch(2, 1)
        self.tabs.addTab(atab, "Audio Visualizer")

        lay.addWidget(self.tabs)

        # Output Row
        out_card = SectionCard("Output Settings")
        eg = QGridLayout()
        self.enc_cb = QComboBox()
        self.enc_cb.addItems(["libx264", "h264_nvenc", "hevc_nvenc", "libx265", "av1_nvenc", "h264_qsv", "h264_amf"])
        self.enc_cb.currentTextChanged.connect(lambda _t: self.command_changed.emit())
        orow, self.out_edit, _ = make_output_row("Auto-generated _vfx file")
        self.out_edit.textChanged.connect(lambda _t: self.command_changed.emit())
        eg.addWidget(QLabel("Output Encoder:"), 0, 0)
        eg.addWidget(self.enc_cb, 0, 1)
        eg.addWidget(QLabel("Output File:"), 1, 0)
        eg.addLayout(orow, 1, 1)
        out_card.add_layout(eg)
        lay.addWidget(out_card)
        lay.addStretch(1)

    def _on_change(self, *_args) -> None:
        self.command_changed.emit()

    def set_paths(self, paths: FFmpegPaths) -> None:
        self._paths = paths

    def set_media(self, info: MediaInfo) -> None:
        self._media = info
        if info.duration > 2:
            self.xf_offset.setValue(max(0.5, info.duration - self.xf_dur.value()))
        self.command_changed.emit()

    def set_output_dir(self, out_dir: str) -> None:
        self._output_dir = out_dir

    def _pick_into(self, edit: QLineEdit) -> None:
        p, _ = QFileDialog.getOpenFileName(self, "Select Media File")
        if p:
            edit.setText(p)

    def _upscale_vf(self) -> list[str]:
        idx = self.up_preset_cb.currentIndex()
        vf: list[str] = []
        if self.up_denoise_chk.isChecked() or idx == 5:
            vf.append("hqdn3d=1.5:1.5:6:6")
        if idx == 0:
            vf.append("scale=3840:2160:flags=lanczos+accurate_rnd")
        elif idx == 1:
            vf.append("scale=2560:1440:flags=lanczos+accurate_rnd")
        elif idx == 2:
            vf.append("scale=1920:1080:flags=lanczos+accurate_rnd")
        elif idx == 3:
            vf.append("scale=iw*2:ih*2:flags=lanczos+accurate_rnd")
        elif idx == 4:
            vf.append("scale=iw*2:ih*2:flags=spline+accurate_rnd")
        else:
            vf.append("scale=3840:2160:flags=lanczos+accurate_rnd")
            vf.append("unsharp=5:5:0.75:5:5:0.0")
        if self.cas_spin.value() > 0.01:
            vf.append(f"cas={self.cas_spin.value():.2f}")
        if self.up_deband_chk.isChecked():
            vf.append("deband")
        return vf

    def _ae_vf(self) -> list[str]:
        vf: list[str] = []
        if self.fade_in.value() > 0:
            vf.append(f"fade=t=in:st=0:d={self.fade_in.value():g}")
        if self.fade_out.value() > 0 and self._media and self._media.duration > self.fade_out.value():
            st = max(0.0, self._media.duration - self.fade_out.value())
            vf.append(f"fade=t=out:st={st:.2f}:d={self.fade_out.value():g}")
        if self.glitch_chk.isChecked():
            vf.append("chromashift=cbh=6:crh=-6")
        if self.mblur_chk.isChecked():
            vf.append("tmix=frames=4:weights='1 1 1 1'")
        if self.echo_chk.isChecked():
            vf.append("lagfun=decay=0.92")
        if self.neon_chk.isChecked():
            vf.append("edgedetect=low=0.1:high=0.4:mode=colormix")
        if self.colorhold_chk.isChecked():
            hx = self.colorhold_hex.text().strip() or "0xFF0000"
            vf.append(f"colorhold=color={hx}:similarity=0.25:blend=0.05")
        if self.pixelate_chk.isChecked():
            vf.append("scale=iw/12:ih/12:flags=neighbor,scale=iw*12:ih*12:flags=neighbor")
        if self.defish_chk.isChecked():
            vf.append("lenscorrection=cx=0.5:cy=0.5:k1=-0.22:k2=-0.02")
        if self.shake_chk.isChecked():
            vf.append("crop=iw*0.92:ih*0.92:'(iw-ow)/2+12*sin(t*25)':'(ih-oh)/2+10*cos(t*21)'")
        if self.vintage_chk.isChecked():
            vf.append("colorchannelmixer=.393:.769:.189:0:.349:.686:.168:0:.272:.534:.131,noise=alls=14:allf=t+u,vignette=PI/3.5")
        if self.vr_flat_chk.isChecked():
            vf.append("v360=input=e:output=flat:h_fov=95:v_fov=65")
        if self.boomerang_chk.isChecked():
            vf.append("split[b0][b1];[b1]reverse[br];[b0][br]concat=n=2:v=1:a=0")
        if self.glow_chk.isChecked():
            vf.append("split[g0][g1];[g1]gblur=sigma=18,eq=brightness=0.12[gb];[g0][gb]blend=all_mode=screen:all_opacity=0.35")
        if self.mirror_chk.isChecked():
            vf.append("crop=iw/2:ih:0:0,split[m0][m1];[m1]hflip[mr];[m0][mr]hstack")
        if self.censor_chk.isChecked():
            parts = self.censor_box.text().strip().split(":")
            if len(parts) == 4:
                w, h, x, y = parts
                vf.append(f"split[c0][c1];[c1]crop={w}:{h}:{x}:{y},boxblur=16:2[cb];[c0][cb]overlay={x}:{y}")
        return vf

    def build_preview_vf(self) -> str:
        tab = self.tabs.currentIndex()
        if tab == 0:
            return ",".join(self._upscale_vf())
        if tab == 1:
            mode = self.social_mode.currentIndex()
            if mode == 1:
                return "drawbox=x=0:y=0:w=iw:h=ih*0.12:color=black:t=fill,drawbox=x=0:y=ih*0.88:w=iw:h=ih*0.12:color=black:t=fill"
            if mode == 3:
                return f"drawbox=x=0:y=ih-10:w=iw*0.5:h=10:color={self.bar_color.currentText()}:t=fill"
        if tab == 2:
            if not (self.glow_chk.isChecked() or self.mirror_chk.isChecked() or self.censor_chk.isChecked() or self.boomerang_chk.isChecked()):
                return ",".join(self._ae_vf())
        if tab == 3:
            return f"chromakey={self.ck_color.currentText()}:{self.ck_sim.value():.2f}:{self.ck_blend.value():.2f}"
        return ""

    def build_job(self, ffmpeg_bin: str, extra_args: list[str] | None = None) -> JobSpec | None:
        if not self._media or not self._media.path:
            return None
        inp = self._media.path
        tab = self.tabs.currentIndex()
        enc = self.enc_cb.currentText()
        qflag = ["-cq", "18"] if "nvenc" in enc else ["-crf", "18"]

        # Tab 0: Pro Upscaling
        if tab == 0:
            out_path = self.out_edit.text().strip() or build_output_path(inp, "_upscaled", ".mp4", self._output_dir)
            vf = self._upscale_vf()
            args = [ffmpeg_bin, "-y", "-i", inp, "-vf", ",".join(vf), "-c:v", enc, *qflag]
            if self.up_10bit_chk.isChecked() or self._media.is_hdr:
                args.extend(hdr_preserve_flags(self._media, enc, force_preserve=True))
            args.extend(["-c:a", "copy"])
            if extra_args:
                args.extend(extra_args)
            args.append(out_path)
            return JobSpec(f"Pro Upscale → {os.path.basename(out_path)}", args, out_path, self._media.duration, "Upscale")

        # Tab 1: CapCut / Social
        if tab == 1:
            mode = self.social_mode.currentIndex()
            out_path = self.out_edit.text().strip() or build_output_path(inp, "_social", ".mp4", self._output_dir)
            args = [ffmpeg_bin, "-y", "-i", inp]
            if mode == 0:
                b = self.blur_sigma.value()
                fc = (
                    f"[0:v]split[bg][fg];"
                    f"[bg]scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,gblur=sigma={b}[bg2];"
                    f"[fg]scale=1080:1920:force_original_aspect_ratio=decrease[fg2];"
                    f"[bg2][fg2]overlay=(W-w)/2:(H-h)/2"
                )
                args.extend(["-filter_complex", fc, "-c:v", enc, *qflag, "-c:a", "copy"])
            elif mode == 1:
                vf = "drawbox=x=0:y=0:w=iw:h=ih*0.12:color=black:t=fill,drawbox=x=0:y=ih*0.88:w=iw:h=ih*0.12:color=black:t=fill"
                args.extend(["-vf", vf, "-c:v", enc, *qflag, "-c:a", "copy"])
            elif mode == 2:
                th = self.sil_thresh.value()
                args.extend(["-af", f"silenceremove=stop_periods=-1:stop_duration=0.6:stop_threshold={th:g}dB", "-c:v", "copy", "-c:a", "aac", "-b:a", "192k"])
            elif mode == 3:
                dur = max(1.0, self._media.duration)
                col = self.bar_color.currentText()
                fc = (
                    f"[0:v]split[base][src];"
                    f"[src]crop=iw:10:0:ih-10,drawbox=x=0:y=0:w=iw:h=10:color={col}:t=fill[bar];"
                    f"[base][bar]overlay=x='-w+(w*min(t/{dur:.2f},1))':y=H-10"
                )
                args.extend(["-filter_complex", fc, "-c:v", enc, *qflag, "-c:a", "copy"])
            elif mode == 4:
                args.extend(["-vf", "reverse", "-af", "areverse", "-c:v", enc, *qflag, "-c:a", "aac", "-b:a", "192k"])
            else:
                dur_frames = int(max(30, min(600, (self._media.duration or 5) * 30)))
                vf = f"zoompan=z='min(zoom+0.0015,1.35)':d={dur_frames}:x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':s=1920x1080"
                args.extend(["-vf", vf, "-c:v", enc, *qflag, "-c:a", "copy"])
            if extra_args:
                args.extend(extra_args)
            args.append(out_path)
            return JobSpec(f"Social VFX → {os.path.basename(out_path)}", args, out_path, self._media.duration, "CapCut/Social")

        # Tab 2: AE VFX
        if tab == 2:
            out_path = self.out_edit.text().strip() or build_output_path(inp, "_vfx", ".mp4", self._output_dir)
            vf = self._ae_vf()
            af: list[str] = []
            if self.fade_in.value() > 0:
                af.append(f"afade=t=in:st=0:d={self.fade_in.value():g}")
            if self.fade_out.value() > 0 and self._media.duration > self.fade_out.value():
                st = max(0.0, self._media.duration - self.fade_out.value())
                af.append(f"afade=t=out:st={st:.2f}:d={self.fade_out.value():g}")
            args = [ffmpeg_bin, "-y", "-i", inp]
            if vf:
                key = "-filter_complex" if any(";" in f for f in vf) else "-vf"
                args.extend([key, ",".join(vf)])
            if af:
                args.extend(["-af", ",".join(af)])
            args.extend(["-c:v", enc, *qflag, "-c:a", "aac" if af else "copy"])
            if extra_args:
                args.extend(extra_args)
            args.append(out_path)
            return JobSpec(f"VFX → {os.path.basename(out_path)}", args, out_path, self._media.duration, "VFX")

        # Tab 3: Green Screen Chroma Key
        if tab == 3:
            col = self.ck_color.currentText().strip() or "0x00FF00"
            sim = self.ck_sim.value()
            bld = self.ck_blend.value()
            bg = self.ck_bg.text().strip()
            if bg:
                out_path = self.out_edit.text().strip() or build_output_path(inp, "_keyed", ".mp4", self._output_dir)
                fc = f"[1:v]chromakey={col}:{sim:.2f}:{bld:.2f}[fg];[0:v][fg]overlay=(W-w)/2:(H-h)/2:shortest=1"
                args = [ffmpeg_bin, "-y", "-i", bg, "-i", inp, "-filter_complex", fc, "-c:v", enc, *qflag, "-c:a", "copy", out_path]
            else:
                out_path = self.out_edit.text().strip() or build_output_path(inp, "_alpha", ".webm", self._output_dir)
                vf = f"chromakey={col}:{sim:.2f}:{bld:.2f},format=yuva420p"
                args = [ffmpeg_bin, "-y", "-i", inp, "-vf", vf, "-c:v", "libvpx-vp9", "-auto-alt-ref", "0", "-c:a", "libopus", out_path]
            return JobSpec(f"Chroma Key → {os.path.basename(out_path)}", args, out_path, self._media.duration, "ChromaKey")

        # Tab 4: xfade Transitions
        if tab == 4:
            clip2 = self.xf_clip2.text().strip()
            if not clip2:
                return None
            out_path = self.out_edit.text().strip() or build_output_path(inp, "_xfade", ".mp4", self._output_dir)
            tr = self.xf_type.currentText()
            dur = self.xf_dur.value()
            off = self.xf_offset.value()
            fc = f"[0:v][1:v]xfade=transition={tr}:duration={dur:g}:offset={off:g}[v];[0:a][1:a]acrossfade=d={dur:g}[a]"
            args = [ffmpeg_bin, "-y", "-i", inp, "-i", clip2, "-filter_complex", fc, "-map", "[v]", "-map", "[a]", "-c:v", enc, *qflag, "-c:a", "aac", out_path]
            return JobSpec(f"Transition ({tr}) → {os.path.basename(out_path)}", args, out_path, off + dur + 10.0, "Transition")

        # Tab 5: Audio Visualizer
        out_path = self.out_edit.text().strip() or build_output_path(inp, "_visualizer", ".mp4", self._output_dir)
        col = self.viz_color.currentText()
        idx = self.viz_mode.currentIndex()
        if idx == 0:
            fc = f"[0:a]showwaves=s=1280x720:mode=cline:colors={col}:rate=30[v]"
        elif idx == 1:
            fc = f"[0:a]showfreqs=s=1280x720:mode=bar:colors={col}[v]"
        elif idx == 2:
            fc = "[0:a]showspectrum=s=1280x720:mode=combined:color=plasma[v]"
        else:
            fc = "[0:a]showcqt=s=1280x720[v]"
        args = [ffmpeg_bin, "-y", "-i", inp, "-filter_complex", fc, "-map", "[v]", "-map", "0:a", "-c:v", enc, *qflag, "-c:a", "aac", "-shortest", out_path]
        return JobSpec(f"Visualizer → {os.path.basename(out_path)}", args, out_path, self._media.duration, "Visualizer")
