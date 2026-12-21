"""Capture & Live Streaming page — Windows gfxcapture (filter source), gdigrab,
DirectShow webcam/mic, lavfi test patterns, and RTMP/SRT/HLS/DASH/RTSP/UDP streaming.
"""

from __future__ import annotations

import os
from datetime import datetime

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QGridLayout,
    QLabel,
    QLineEdit,
    QSpinBox,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from ffmpeg_core import JobSpec, MediaInfo, build_output_path
from widgets import SectionCard, make_output_row, make_page_header, make_scroll_container


class CapturePage(QWidget):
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
                "Capture & Live Streaming",
                "Record Windows desktop using FFmpeg 9.1's `gfxcapture` filter or `gdigrab`, generate lavfi test patterns, or push live streams over RTMP, SRT, HLS, DASH, RTSP, or UDP.",
            )
        )

        self.tabs = QTabWidget()
        self.tabs.currentChanged.connect(lambda _i: self.command_changed.emit())

        # --- Tab 1: Screen & Device Recording ---
        rtab = QWidget()
        rl = QVBoxLayout(rtab)
        rl.setContentsMargins(14, 14, 14, 14)
        rcard = SectionCard("Screen & Pattern Recording")
        rg = QGridLayout()
        self.src_cb = QComboBox()
        self.src_cb.addItems([
            "Windows Graphics Capture (gfxcapture filter — modern, fast)",
            "Windows GDI Desktop Grab (gdigrab device)",
            "DirectShow Webcam / Device (dshow)",
            "SMPTE Test Pattern Generator (lavfi testsrc2)",
        ])
        self.src_cb.currentIndexChanged.connect(lambda _i: self.command_changed.emit())
        self.rec_fps = QSpinBox()
        self.rec_fps.setRange(5, 240)
        self.rec_fps.setValue(60)
        self.rec_fps.setSuffix(" fps")
        self.rec_dur = QSpinBox()
        self.rec_dur.setRange(0, 86400)
        self.rec_dur.setValue(30)
        self.rec_dur.setSpecialValueText("Until stopped (q)")
        self.rec_dur.setSuffix(" sec")
        self.rec_enc = QComboBox()
        self.rec_enc.addItems(["h264_nvenc", "hevc_nvenc", "libx264", "h264_qsv", "h264_amf"])
        self.dshow_name = QLineEdit()
        self.dshow_name.setPlaceholderText('e.g. video="Integrated Camera":audio="Microphone"')
        for w in (self.rec_fps, self.rec_dur):
            w.valueChanged.connect(lambda _v: self.command_changed.emit())
        self.rec_enc.currentTextChanged.connect(lambda _t: self.command_changed.emit())
        self.dshow_name.textChanged.connect(lambda _t: self.command_changed.emit())

        rg.addWidget(QLabel("Source:"), 0, 0)
        rg.addWidget(self.src_cb, 0, 1, 1, 3)
        rg.addWidget(QLabel("Frame Rate:"), 1, 0)
        rg.addWidget(self.rec_fps, 1, 1)
        rg.addWidget(QLabel("Duration:"), 1, 2)
        rg.addWidget(self.rec_dur, 1, 3)
        rg.addWidget(QLabel("Encoder:"), 2, 0)
        rg.addWidget(self.rec_enc, 2, 1)
        rg.addWidget(QLabel("DirectShow Device:"), 3, 0)
        rg.addWidget(self.dshow_name, 3, 1, 1, 3)
        rcard.add_layout(rg)
        orow, self.rec_out, _ = make_output_row("Auto-named recording .mp4")
        self.rec_out.textChanged.connect(lambda _t: self.command_changed.emit())
        rcard.add_layout(orow)
        rl.addWidget(rcard)
        rl.addStretch(1)
        self.tabs.addTab(rtab, "Screen & Capture")

        # --- Tab 2: Live Streaming Push ---
        stab = QWidget()
        sl = QVBoxLayout(stab)
        sl.setContentsMargins(14, 14, 14, 14)
        scard = SectionCard("Push Live Stream (RTMP / SRT / HLS / DASH / RTSP / UDP)")
        sg = QGridLayout()
        self.proto_cb = QComboBox()
        self.proto_cb.addItems(["RTMP (YouTube / Twitch)", "SRT", "HLS (.m3u8)", "DASH (.mpd)", "RTSP", "UDP"])
        self.proto_cb.currentIndexChanged.connect(lambda _i: self.command_changed.emit())
        self.url_edit = QLineEdit()
        self.url_edit.setPlaceholderText("rtmp://a.rtmp.youtube.com/live2/YOUR_STREAM_KEY")
        self.url_edit.textChanged.connect(lambda _t: self.command_changed.emit())
        self.re_chk = QCheckBox("Read input at native frame rate (-re)")
        self.re_chk.setChecked(True)
        self.re_chk.toggled.connect(lambda _v: self.command_changed.emit())
        self.st_br = QSpinBox()
        self.st_br.setRange(500, 50000)
        self.st_br.setValue(4500)
        self.st_br.setSuffix(" kbps")
        self.st_br.valueChanged.connect(lambda _v: self.command_changed.emit())
        sg.addWidget(QLabel("Protocol:"), 0, 0)
        sg.addWidget(self.proto_cb, 0, 1)
        sg.addWidget(QLabel("Video Bitrate:"), 0, 2)
        sg.addWidget(self.st_br, 0, 3)
        sg.addWidget(QLabel("Stream URL / Path:"), 1, 0)
        sg.addWidget(self.url_edit, 1, 1, 1, 3)
        sg.addWidget(self.re_chk, 2, 0, 1, 4)
        scard.add_layout(sg)
        sl.addWidget(scard)
        sl.addStretch(1)
        self.tabs.addTab(stab, "Live Stream Push")

        lay.addWidget(self.tabs, 1)

    def set_media(self, info: MediaInfo) -> None:
        self._media = info
        self.command_changed.emit()

    def set_output_dir(self, out_dir: str) -> None:
        self._output_dir = out_dir

    def build_job(self, ffmpeg_bin: str, extra_args: list[str] | None = None) -> JobSpec | None:
        if self.tabs.currentIndex() == 0:
            src = self.src_cb.currentIndex()
            fps = self.rec_fps.value()
            dur = self.rec_dur.value()
            enc = self.rec_enc.currentText()
            ts = datetime.now().strftime("%Y%m%d_%H%M%S")
            out_dir = self._output_dir or os.path.expanduser("~/Videos")
            out_path = self.rec_out.text().strip() or os.path.join(out_dir, f"capture_{ts}.mp4")

            args = [ffmpeg_bin, "-y"]
            if src == 0:
                args.extend(["-f", "lavfi", "-i", f"gfxcapture=framerate={fps}"])
            elif src == 1:
                args.extend(["-f", "gdigrab", "-framerate", str(fps), "-i", "desktop"])
            elif src == 2:
                dev = self.dshow_name.text().strip() or 'video="Integrated Camera"'
                args.extend(["-f", "dshow", "-i", dev])
            else:
                args.extend(["-f", "lavfi", "-i", f"testsrc2=size=1280x720:rate={fps}"])
            if dur > 0:
                args.extend(["-t", str(dur)])
            args.extend(["-c:v", enc, "-pix_fmt", "yuv420p"])
            if extra_args:
                args.extend(extra_args)
            args.append(out_path)
            return JobSpec(f"Capture → {os.path.basename(out_path)}", args, out_path, float(dur), "Capture")

        if not self._media or not self._media.path:
            return None
        url = self.url_edit.text().strip()
        if not url:
            return None
        proto = self.proto_cb.currentIndex()
        br = f"{self.st_br.value()}k"
        args = [ffmpeg_bin]
        if self.re_chk.isChecked():
            args.append("-re")
        args.extend(["-i", self._media.path, "-c:v", "libx264", "-preset", "veryfast", "-b:v", br, "-maxrate", br, "-bufsize", f"{self.st_br.value() * 2}k", "-c:a", "aac", "-b:a", "128k"])
        fmt_map = {0: "flv", 1: "mpegts", 2: "hls", 3: "dash", 4: "rtsp", 5: "mpegts"}
        args.extend(["-f", fmt_map.get(proto, "flv")])
        if extra_args:
            args.extend(extra_args)
        args.append(url)
        return JobSpec(f"Stream → {url[:38]}", args, url, self._media.duration, "Stream")
