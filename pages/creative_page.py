"""Creative Utilities page: Watermark/PiP Overlay, Side-by-Side Comparison (hstack/vstack),
Burn-In Text (drawtext with all 140 FFmpeg named colors), High-Quality GIF/WebP Maker,
Frame/Thumbnail Extractor, Image+Audio → Video, and Metadata/Tag Editor.
"""

from __future__ import annotations

import os

from PySide6.QtCore import Signal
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
    QRadioButton,
    QSpinBox,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from ffmpeg_core import CapabilityRegistry, JobSpec, MediaInfo, build_output_path
from widgets import SectionCard, make_output_row, make_page_header, make_scroll_container


class CreativePage(QWidget):
    command_changed = Signal()

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._media: MediaInfo | None = None
        self._output_dir = ""

        scroll, _inner, lay = make_scroll_container()
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(scroll)

        lay.addWidget(
            make_page_header(
                "Overlays, GIF, Frames & Metadata",
                "Add watermarks/PiP, compare clips side-by-side, burn text with 140 named colors, make crisp GIFs/WebPs, extract frames, combine image+audio, and edit tags.",
            )
        )

        self.tabs = QTabWidget()
        self.tabs.currentChanged.connect(lambda _i: self.command_changed.emit())

        # --- Tab 1: Overlay / Watermark / Compare ---
        otab = QWidget()
        ol = QVBoxLayout(otab)
        ol.setContentsMargins(14, 14, 14, 14)
        ocard = SectionCard("Watermark, Picture-in-Picture & Side-by-Side Compare")
        og = QGridLayout()
        self.ov_mode = QComboBox()
        self.ov_mode.addItems(["Watermark / PiP Overlay", "Horizontal Stack (hstack)", "Vertical Stack (vstack)"])
        self.ov_mode.currentIndexChanged.connect(lambda _i: self.command_changed.emit())
        self.ov_file = QLineEdit()
        self.ov_file.setPlaceholderText("Second image or video file...")
        self.ov_file.textChanged.connect(lambda _t: self.command_changed.emit())
        obtn = QPushButton("Browse...")
        obtn.clicked.connect(lambda: self._pick_into(self.ov_file))
        self.ov_pos = QComboBox()
        self.ov_pos.addItem("Top-Left (20:20)", "20:20")
        self.ov_pos.addItem("Top-Right", "W-w-20:20")
        self.ov_pos.addItem("Bottom-Left", "20:H-h-20")
        self.ov_pos.addItem("Bottom-Right", "W-w-20:H-h-20")
        self.ov_pos.addItem("Center", "(W-w)/2:(H-h)/2")
        self.ov_pos.currentIndexChanged.connect(lambda _i: self.command_changed.emit())
        self.ov_scale = QSpinBox()
        self.ov_scale.setRange(0, 4096)
        self.ov_scale.setValue(0)
        self.ov_scale.setSpecialValueText("Original size")
        self.ov_scale.setSuffix(" px wide")
        self.ov_scale.valueChanged.connect(lambda _v: self.command_changed.emit())
        og.addWidget(QLabel("Mode:"), 0, 0)
        og.addWidget(self.ov_mode, 0, 1, 1, 2)
        og.addWidget(QLabel("Overlay / 2nd Clip:"), 1, 0)
        og.addWidget(self.ov_file, 1, 1)
        og.addWidget(obtn, 1, 2)
        og.addWidget(QLabel("Position (PiP):"), 2, 0)
        og.addWidget(self.ov_pos, 2, 1)
        og.addWidget(self.ov_scale, 2, 2)
        ocard.add_layout(og)
        ol.addWidget(ocard)
        ol.addStretch(1)
        self.tabs.addTab(otab, "Overlay & Compare")

        # --- Tab 2: Burn-In Text (drawtext) ---
        ttab = QWidget()
        tl = QVBoxLayout(ttab)
        tl.setContentsMargins(14, 14, 14, 14)
        tcard = SectionCard("Burn-In Text / Title (drawtext)")
        tg = QGridLayout()
        self.txt_edit = QLineEdit("FFmpeg Studio")
        self.txt_edit.textChanged.connect(lambda _t: self.command_changed.emit())
        self.txt_size = QSpinBox()
        self.txt_size.setRange(8, 300)
        self.txt_size.setValue(48)
        self.txt_size.valueChanged.connect(lambda _v: self.command_changed.emit())
        self.txt_color = QComboBox()
        self.txt_color.setEditable(True)
        self.txt_color.addItems(["white", "yellow", "cyan", "black", "red", "lime"])
        self.txt_color.currentTextChanged.connect(lambda _t: self.command_changed.emit())
        self.txt_box = QCheckBox("Draw dark background box")
        self.txt_box.setChecked(True)
        self.txt_box.toggled.connect(lambda _v: self.command_changed.emit())
        self.txt_font = QLineEdit()
        for cand in (
            r"C:\Windows\Fonts\arial.ttf",
            r"C:\Windows\Fonts\segoeui.ttf",
            r"C:\Windows\Fonts\calibri.ttf",
        ):
            if os.path.isfile(cand):
                self.txt_font.setText(cand)
                break
        self.txt_font.setPlaceholderText("Optional .ttf / .otf font file path (auto-detected on Windows)")
        self.txt_font.textChanged.connect(lambda _t: self.command_changed.emit())
        font_btn = QPushButton("Browse Font...")
        font_btn.clicked.connect(lambda: self._pick_into(self.txt_font))
        tg.addWidget(QLabel("Text:"), 0, 0)
        tg.addWidget(self.txt_edit, 0, 1, 1, 3)
        tg.addWidget(QLabel("Font Size:"), 1, 0)
        tg.addWidget(self.txt_size, 1, 1)
        tg.addWidget(QLabel("Color (140 names):"), 1, 2)
        tg.addWidget(self.txt_color, 1, 3)
        tg.addWidget(QLabel("Font (.ttf):"), 2, 0)
        tg.addWidget(self.txt_font, 2, 1, 1, 2)
        tg.addWidget(font_btn, 2, 3)
        tg.addWidget(self.txt_box, 3, 0, 1, 4)
        tcard.add_layout(tg)
        tl.addWidget(tcard)
        tl.addStretch(1)
        self.tabs.addTab(ttab, "DrawText")

        # --- Tab 3: High-Quality GIF / WebP ---
        gtab = QWidget()
        gl = QVBoxLayout(gtab)
        gl.setContentsMargins(14, 14, 14, 14)
        gcard = SectionCard("High-Quality GIF / Animated WebP (palettegen + paletteuse)")
        gg = QGridLayout()
        self.gif_fmt = QComboBox()
        self.gif_fmt.addItems(["GIF (.gif — custom 256-color palette)", "Animated WebP (.webp)"])
        self.gif_fmt.currentIndexChanged.connect(lambda _i: self.command_changed.emit())
        self.gif_fps = QSpinBox()
        self.gif_fps.setRange(1, 60)
        self.gif_fps.setValue(15)
        self.gif_fps.setSuffix(" fps")
        self.gif_fps.valueChanged.connect(lambda _v: self.command_changed.emit())
        self.gif_w = QSpinBox()
        self.gif_w.setRange(64, 2160)
        self.gif_w.setValue(640)
        self.gif_w.setSuffix(" px wide")
        self.gif_w.valueChanged.connect(lambda _v: self.command_changed.emit())
        self.gif_start = QLineEdit("00:00:00")
        self.gif_dur = QDoubleSpinBox()
        self.gif_dur.setRange(0.5, 120.0)
        self.gif_dur.setValue(6.0)
        self.gif_dur.setSuffix(" sec")
        self.gif_start.textChanged.connect(lambda _t: self.command_changed.emit())
        self.gif_dur.valueChanged.connect(lambda _v: self.command_changed.emit())
        gg.addWidget(QLabel("Format:"), 0, 0)
        gg.addWidget(self.gif_fmt, 0, 1, 1, 3)
        gg.addWidget(QLabel("Start:"), 1, 0)
        gg.addWidget(self.gif_start, 1, 1)
        gg.addWidget(QLabel("Duration:"), 1, 2)
        gg.addWidget(self.gif_dur, 1, 3)
        gg.addWidget(QLabel("FPS:"), 2, 0)
        gg.addWidget(self.gif_fps, 2, 1)
        gg.addWidget(QLabel("Width:"), 2, 2)
        gg.addWidget(self.gif_w, 2, 3)
        gcard.add_layout(gg)
        gl.addWidget(gcard)
        gl.addStretch(1)
        self.tabs.addTab(gtab, "GIF / WebP")

        # --- Tab 4: Frame Grab & Image+Audio → Video ---
        ftab = QWidget()
        fl = QVBoxLayout(ftab)
        fl.setContentsMargins(14, 14, 14, 14)
        fcard = SectionCard("Frame / Thumbnail Extraction & Audio-to-Video")
        self.f_single_rb = QRadioButton("Grab Single High-Res Frame")
        self.f_single_rb.setChecked(True)
        self.f_seq_rb = QRadioButton("Extract Image Sequence (every N seconds)")
        self.f_a2v_rb = QRadioButton("Combine Static Cover Image + Audio → YouTube MP4")
        for rb in (self.f_single_rb, self.f_seq_rb, self.f_a2v_rb):
            rb.toggled.connect(lambda _v: self.command_changed.emit())
        fcard.add_widget(self.f_single_rb)
        fcard.add_widget(self.f_seq_rb)
        fcard.add_widget(self.f_a2v_rb)

        fg = QGridLayout()
        self.f_ts = QLineEdit("00:00:05")
        self.f_ts.textChanged.connect(lambda _t: self.command_changed.emit())
        self.f_ext = QComboBox()
        self.f_ext.addItems([".png", ".jpg", ".webp", ".avif"])
        self.f_ext.currentTextChanged.connect(lambda _t: self.command_changed.emit())
        self.f_interval = QDoubleSpinBox()
        self.f_interval.setRange(0.1, 3600.0)
        self.f_interval.setValue(2.0)
        self.f_interval.setSuffix(" sec")
        self.f_interval.valueChanged.connect(lambda _v: self.command_changed.emit())
        self.a2v_img = QLineEdit()
        self.a2v_img.setPlaceholderText("Cover image for Audio → Video...")
        self.a2v_img.textChanged.connect(lambda _t: self.command_changed.emit())
        img_btn = QPushButton("Browse Image...")
        img_btn.clicked.connect(lambda: self._pick_into(self.a2v_img))
        fg.addWidget(QLabel("Frame Timestamp:"), 0, 0)
        fg.addWidget(self.f_ts, 0, 1)
        fg.addWidget(QLabel("Image Format:"), 0, 2)
        fg.addWidget(self.f_ext, 0, 3)
        fg.addWidget(QLabel("Sequence Interval:"), 1, 0)
        fg.addWidget(self.f_interval, 1, 1)
        fg.addWidget(QLabel("Cover Image:"), 2, 0)
        fg.addWidget(self.a2v_img, 2, 1, 1, 2)
        fg.addWidget(img_btn, 2, 3)
        fcard.add_layout(fg)
        fl.addWidget(fcard)
        fl.addStretch(1)
        self.tabs.addTab(ftab, "Frames & Cover Video")

        # --- Tab 5: Metadata ---
        mtab = QWidget()
        ml = QVBoxLayout(mtab)
        ml.setContentsMargins(14, 14, 14, 14)
        mcard = SectionCard("Metadata / Tags Editor (Instant Lossless Copy)")
        mg = QGridLayout()
        self.m_strip = QCheckBox("Strip ALL existing metadata (-map_metadata -1)")
        self.m_strip.toggled.connect(lambda _v: self.command_changed.emit())
        self.m_title = QLineEdit()
        self.m_artist = QLineEdit()
        self.m_album = QLineEdit()
        self.m_comment = QLineEdit()
        for e in (self.m_title, self.m_artist, self.m_album, self.m_comment):
            e.textChanged.connect(lambda _t: self.command_changed.emit())
        mg.addWidget(self.m_strip, 0, 0, 1, 2)
        mg.addWidget(QLabel("Title:"), 1, 0)
        mg.addWidget(self.m_title, 1, 1)
        mg.addWidget(QLabel("Artist / Author:"), 2, 0)
        mg.addWidget(self.m_artist, 2, 1)
        mg.addWidget(QLabel("Album:"), 3, 0)
        mg.addWidget(self.m_album, 3, 1)
        mg.addWidget(QLabel("Comment:"), 4, 0)
        mg.addWidget(self.m_comment, 4, 1)
        mcard.add_layout(mg)
        ml.addWidget(mcard)
        ml.addStretch(1)
        self.tabs.addTab(mtab, "Metadata")

        lay.addWidget(self.tabs, 1)

    def set_registry(self, reg: CapabilityRegistry) -> None:
        self.txt_color.blockSignals(True)
        self.txt_color.clear()
        for c in reg.colors:
            self.txt_color.addItem(f"{c.name} ({c.extra})", c.name)
        idx = self.txt_color.findData("white")
        if idx >= 0:
            self.txt_color.setCurrentIndex(idx)
        self.txt_color.blockSignals(False)

    def set_media(self, info: MediaInfo) -> None:
        self._media = info
        self.command_changed.emit()

    def set_output_dir(self, out_dir: str) -> None:
        self._output_dir = out_dir

    def _pick_into(self, edit: QLineEdit) -> None:
        p, _ = QFileDialog.getOpenFileName(self, "Select File")
        if p:
            edit.setText(p)

    def build_job(self, ffmpeg_bin: str, extra_args: list[str] | None = None) -> JobSpec | None:
        if not self._media or not self._media.path:
            return None
        inp = self._media.path
        tab = self.tabs.currentIndex()

        if tab == 0:
            ov = self.ov_file.text().strip()
            if not ov:
                return None
            mode = self.ov_mode.currentIndex()
            out_path = build_output_path(inp, "_composite", ".mp4", self._output_dir)
            if mode == 0:
                pos = self.ov_pos.currentData()
                sw = self.ov_scale.value()
                if sw > 0:
                    fc = f"[1:v]scale={sw}:-1[ov];[0:v][ov]overlay={pos}"
                else:
                    fc = f"[0:v][1:v]overlay={pos}"
            elif mode == 1:
                fc = "[0:v][1:v]hstack=inputs=2"
            else:
                fc = "[0:v][1:v]vstack=inputs=2"
            args = [ffmpeg_bin, "-y", "-i", inp, "-i", ov, "-filter_complex", fc, "-c:v", "libx264", "-crf", "19", "-c:a", "copy", out_path]
            return JobSpec(f"Composite → {os.path.basename(out_path)}", args, out_path, self._media.duration, "Overlay")

        if tab == 1:
            out_path = build_output_path(inp, "_text", ".mp4", self._output_dir)
            esc_txt = self.txt_edit.text().replace(":", "\\:").replace("'", "\\'")
            col = self.txt_color.currentData() or self.txt_color.currentText().split()[0] or "white"
            box = ":box=1:boxcolor=black@0.55:boxborderw=10" if self.txt_box.isChecked() else ""
            font_part = ""
            fp = self.txt_font.text().strip()
            if fp and os.path.isfile(fp):
                esc_f = fp.replace("\\", "/").replace(":", "\\:")
                font_part = f"fontfile='{esc_f}':"
            vf = f"drawtext={font_part}text='{esc_txt}':fontcolor={col}:fontsize={self.txt_size.value()}:x=(w-text_w)/2:y=h-th-40{box}"
            args = [ffmpeg_bin, "-y", "-i", inp, "-vf", vf, "-c:v", "libx264", "-crf", "19", "-c:a", "copy", out_path]
            return JobSpec(f"DrawText → {os.path.basename(out_path)}", args, out_path, self._media.duration, "DrawText")

        if tab == 2:
            is_gif = self.gif_fmt.currentIndex() == 0
            fps = self.gif_fps.value()
            w = self.gif_w.value()
            st = self.gif_start.text().strip() or "0"
            dur = self.gif_dur.value()
            if is_gif:
                out_path = build_output_path(inp, "_clip", ".gif", self._output_dir)
                vf = f"fps={fps},scale={w}:-1:flags=lanczos,split[s0][s1];[s0]palettegen=stats_mode=diff[p];[s1][p]paletteuse=dither=bayer"
                args = [ffmpeg_bin, "-y", "-ss", st, "-t", f"{dur:g}", "-i", inp, "-vf", vf, "-loop", "0", out_path]
            else:
                out_path = build_output_path(inp, "_clip", ".webp", self._output_dir)
                vf = f"fps={fps},scale={w}:-1:flags=lanczos"
                args = [ffmpeg_bin, "-y", "-ss", st, "-t", f"{dur:g}", "-i", inp, "-vf", vf, "-c:v", "libwebp", "-loop", "0", "-q:v", "80", out_path]
            return JobSpec(f"Animate → {os.path.basename(out_path)}", args, out_path, dur, "GIF/WebP")

        if tab == 3:
            ext = self.f_ext.currentText()
            if self.f_single_rb.isChecked():
                out_path = build_output_path(inp, "_frame", ext, self._output_dir)
                args = [ffmpeg_bin, "-y", "-ss", self.f_ts.text().strip() or "0", "-i", inp, "-frames:v", "1", out_path]
                return JobSpec(f"Grab Frame → {os.path.basename(out_path)}", args, out_path, 0.1, "Frame")
            if self.f_seq_rb.isChecked():
                out_path = build_output_path(inp, "_f%04d", ext, self._output_dir)
                rate = 1.0 / max(0.1, self.f_interval.value())
                args = [ffmpeg_bin, "-y", "-i", inp, "-vf", f"fps={rate:.4f}", out_path]
                return JobSpec(f"Extract Sequence → {os.path.basename(out_path)}", args, os.path.dirname(out_path), self._media.duration, "Frames")
            img = self.a2v_img.text().strip()
            if not img:
                return None
            out_path = build_output_path(inp, "_video", ".mp4", self._output_dir)
            args = [
                ffmpeg_bin, "-y", "-loop", "1", "-i", img, "-i", inp,
                "-c:v", "libx264", "-tune", "stillimage", "-c:a", "aac", "-b:a", "192k",
                "-pix_fmt", "yuv420p", "-shortest", out_path,
            ]
            return JobSpec(f"Cover Video → {os.path.basename(out_path)}", args, out_path, self._media.duration, "Audio→Video")

        # Metadata
        ext = os.path.splitext(inp)[1] or ".mp4"
        out_path = build_output_path(inp, "_tagged", ext, self._output_dir)
        args = [ffmpeg_bin, "-y", "-i", inp, "-c", "copy"]
        if self.m_strip.isChecked():
            args.extend(["-map_metadata", "-1"])
        for tag, val in [
            ("title", self.m_title.text().strip()),
            ("artist", self.m_artist.text().strip()),
            ("album", self.m_album.text().strip()),
            ("comment", self.m_comment.text().strip()),
        ]:
            if val:
                args.extend(["-metadata", f"{tag}={val}"])
        if extra_args:
            args.extend(extra_args)
        args.append(out_path)
        return JobSpec(f"Metadata → {os.path.basename(out_path)}", args, out_path, self._media.duration, "Metadata")
