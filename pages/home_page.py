"""Home / Media Inspector page — ffprobe summary, HDR badges, stream table, and quick launch."""

from __future__ import annotations

import json
import os

from PySide6.QtCore import Qt, QUrl, Signal
from PySide6.QtGui import QColor, QDesktopServices
from PySide6.QtWidgets import (
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QPlainTextEdit,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

import theme
from ffmpeg_core import MediaInfo, format_bytes, format_duration
from widgets import BadgePill, DropZone, SectionCard, StatCard, make_page_header, make_scroll_container


class HomePage(QWidget):
    file_selected = Signal(str)
    navigate_to = Signal(str)
    preview_requested = Signal(str)

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        scroll, inner, lay = make_scroll_container()
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(scroll)

        preview_btn = QPushButton("▶  Preview in ffplay")
        preview_btn.setObjectName("AccentBtn")
        preview_btn.clicked.connect(lambda: self.preview_requested.emit(self._current_path))
        self.preview_btn = preview_btn
        self.preview_btn.setEnabled(False)

        lay.addWidget(
            make_page_header(
                "Studio Home & Media Inspector",
                "Drop any media file to inspect codecs, bit depth, HDR10/HLG tags, streams, and jump into any workflow.",
                preview_btn,
            )
        )

        # Solo Project BETA & Watermark Banner
        beta_card = QFrame()
        beta_card.setStyleSheet(
            "background-color: rgba(245, 158, 11, 24); "
            "border: 1px solid rgba(245, 158, 11, 110); border-radius: 10px;"
        )
        b_lay = QHBoxLayout(beta_card)
        b_lay.setContentsMargins(14, 10, 14, 10)
        b_lay.setSpacing(10)
        b_col = QVBoxLayout()
        b_col.setSpacing(2)
        b_title = QLabel(f"BETA  •  Solo Project by {theme.APP_WATERMARK}")
        b_title.setStyleSheet(f"color: {theme.ACCENT_AMBER}; font-weight: 700; font-size: 12.5px; border: none; background: transparent;")
        b_msg = QLabel(theme.APP_BETA_NOTICE)
        b_msg.setStyleSheet(f"color: {theme.TEXT_SECONDARY}; font-size: 11.5px; border: none; background: transparent;")
        b_msg.setWordWrap(True)
        b_col.addWidget(b_title)
        b_col.addWidget(b_msg)
        git_btn = QPushButton("Report Bug on GitHub")
        git_btn.setObjectName("AccentBtn")
        git_btn.clicked.connect(lambda: QDesktopServices.openUrl(QUrl(theme.APP_GITHUB_URL)))
        b_lay.addLayout(b_col, 1)
        b_lay.addWidget(git_btn)
        lay.addWidget(beta_card)

        self._current_path = ""
        self.drop_zone = DropZone()
        self.drop_zone.file_dropped.connect(self.file_selected.emit)
        lay.addWidget(self.drop_zone)

        # File Banner + Badges
        self.banner = SectionCard("Active Media", "No file loaded yet")
        self.banner_title = QLabel("—")
        self.banner_title.setStyleSheet(f"font-size: 14px; font-weight: 700; color: {theme.TEXT_PRIMARY};")
        self.banner_title.setWordWrap(True)
        self.badges_row = QHBoxLayout()
        self.badges_row.setSpacing(6)
        self.badges_row.addStretch(1)
        self.banner.add_widget(self.banner_title)
        self.banner.add_layout(self.badges_row)
        lay.addWidget(self.banner)

        # Stat Cards Grid
        stats_grid = QGridLayout()
        stats_grid.setSpacing(10)
        self.stat_res = StatCard("Resolution", "—", theme.ACCENT_CYAN)
        self.stat_fps = StatCard("Frame Rate", "—", theme.ACCENT_VIOLET)
        self.stat_codec = StatCard("Video Codec", "—", theme.ACCENT_EMERALD)
        self.stat_dur = StatCard("Duration", "—", theme.TEXT_PRIMARY)
        self.stat_size = StatCard("File Size", "—", theme.ACCENT_AMBER)
        self.stat_br = StatCard("Total Bitrate", "—", theme.ACCENT_CYAN)
        for i, card in enumerate([
            self.stat_res, self.stat_fps, self.stat_codec,
            self.stat_dur, self.stat_size, self.stat_br,
        ]):
            stats_grid.addWidget(card, 0 if i < 3 else 1, i % 3)
        lay.addLayout(stats_grid)

        # Quick Action Jump Buttons
        qa_card = SectionCard("Quick Launch Workflows", "Jump straight to the tool you need with your loaded file.")
        qa_grid = QGridLayout()
        qa_grid.setSpacing(8)
        actions = [
            ("Export & GPU Encode", "export", theme.ACCENT_CYAN),
            ("Trim / Cut / Merge", "trim", theme.ACCENT_VIOLET),
            ("Auto-Crop & Upscale", "transform", theme.ACCENT_EMERALD),
            ("Color Grading & Scopes", "color", theme.ACCENT_AMBER),
            ("Upscale, VFX & CapCut", "vfx", theme.ACCENT_CYAN),
            ("Audio, Subs & Whisper", "audio", theme.ACCENT_VIOLET),
            ("GIF, Watermark & Utils", "creative", theme.ACCENT_EMERALD),
            ("Capture & Live Stream", "capture", theme.ACCENT_ROSE),
            ("All 2,440+ Features", "explorer", theme.ACCENT_EMERALD),
        ]
        for idx, (label, key, accent) in enumerate(actions):
            b = QPushButton(label)
            qc = QColor(accent)
            b.setStyleSheet(
                f"background-color: {theme.BG_SURFACE}; border: 1px solid rgba({qc.red()}, {qc.green()}, {qc.blue()}, 115); "
                f"color: {theme.TEXT_PRIMARY}; border-radius: 8px; padding: 10px 12px; font-weight: 600;"
            )
            b.clicked.connect(lambda _c=False, k=key: self.navigate_to.emit(k))
            qa_grid.addWidget(b, idx // 3, idx % 3)
        qa_card.add_layout(qa_grid)
        lay.addWidget(qa_card)

        # Stream Inspector Tabs
        self.tabs = QTabWidget()
        self.stream_table = QTableWidget(0, 7)
        self.stream_table.setHorizontalHeaderLabels([
            "#", "Type", "Codec", "Details", "Format / Color", "Bitrate", "Lang / Title"
        ])
        self.stream_table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.stream_table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        self.stream_table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        self.stream_table.setAlternatingRowColors(True)
        self.stream_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.stream_table.setMinimumHeight(200)
        self.tabs.addTab(self.stream_table, "Streams")

        self.tags_box = QPlainTextEdit()
        self.tags_box.setObjectName("CodeBox")
        self.tags_box.setReadOnly(True)
        self.tabs.addTab(self.tags_box, "Metadata & Chapters")

        self.json_box = QPlainTextEdit()
        self.json_box.setObjectName("CodeBox")
        self.json_box.setReadOnly(True)
        self.tabs.addTab(self.json_box, "Raw ffprobe JSON")

        lay.addWidget(self.tabs, 1)

        # Capability Footer Strip
        self.cap_card = QFrame()
        self.cap_card.setObjectName("SubCard")
        cap_lay = QHBoxLayout(self.cap_card)
        cap_lay.setContentsMargins(14, 10, 14, 10)
        self.cap_lbl = QLabel("Scanning installed FFmpeg capabilities...")
        self.cap_lbl.setObjectName("MutedLabel")
        cap_lay.addWidget(self.cap_lbl, 1)
        exp_btn = QPushButton("Open All-Features Explorer →")
        exp_btn.setObjectName("AccentBtn")
        exp_btn.clicked.connect(lambda: self.navigate_to.emit("explorer"))
        cap_lay.addWidget(exp_btn)
        lay.addWidget(self.cap_card)

    def update_capabilities_summary(self, text: str) -> None:
        self.cap_lbl.setText(text)

    def set_media_info(self, info: MediaInfo) -> None:
        self._current_path = info.path
        self.preview_btn.setEnabled(bool(info.path and os.path.isfile(info.path)))
        self.banner_title.setText(info.path or "—")

        # Clear old badges
        while self.badges_row.count() > 1:
            item = self.badges_row.takeAt(0)
            if item.widget():
                item.widget().deleteLater()

        def _add_badge(text: str, color: str) -> None:
            self.badges_row.insertWidget(self.badges_row.count() - 1, BadgePill(text, color))

        if info.format_name:
            _add_badge(info.format_name.upper(), theme.ACCENT_CYAN)
        vs = info.video_stream
        if vs:
            if vs.bit_depth:
                _add_badge(f"{vs.bit_depth}-bit", theme.ACCENT_VIOLET if vs.bit_depth >= 10 else theme.TEXT_SECONDARY)
            if vs.is_hdr:
                _add_badge(vs.hdr_format or "HDR", theme.ACCENT_AMBER)
            else:
                _add_badge("SDR", theme.TEXT_MUTED)
        if info.audio_streams:
            _add_badge(f"{len(info.audio_streams)} Audio", theme.ACCENT_EMERALD)
        if info.subtitle_streams:
            _add_badge(f"{len(info.subtitle_streams)} Subtitles", theme.ACCENT_CYAN)
        if info.chapters:
            _add_badge(f"{len(info.chapters)} Chapters", theme.ACCENT_VIOLET)

        # Stats
        self.stat_res.set_value(f"{vs.width}×{vs.height}" if vs and vs.width else "—")
        self.stat_fps.set_value(f"{vs.fps:.3f} fps" if vs and vs.fps else "—")
        self.stat_codec.set_value(vs.codec_name.upper() if vs else (info.audio_streams[0].codec_name.upper() if info.audio_streams else "—"))
        self.stat_dur.set_value(format_duration(info.duration))
        self.stat_size.set_value(format_bytes(info.size_bytes) if info.size_bytes else "—")
        self.stat_br.set_value(f"{info.bit_rate / 1_000_000:.2f} Mbps" if info.bit_rate else "—")

        # Streams table
        self.stream_table.setRowCount(len(info.streams))
        for row, s in enumerate(info.streams):
            if s.codec_type == "video":
                details = f"{s.width}×{s.height} @ {s.fps:.2f} fps"
                fmt_col = f"{s.pix_fmt} ({s.bit_depth}-bit) {s.color_primaries}/{s.color_transfer}".strip()
            elif s.codec_type == "audio":
                details = f"{s.channels} ch ({s.channel_layout or '—'}), {s.sample_rate} Hz"
                fmt_col = s.sample_fmt
            else:
                details = s.codec_long_name or s.codec_type
                fmt_col = s.profile or "—"

            br = f"{s.bitrate / 1000:.0f} kbps" if s.bitrate else "—"
            lt = " / ".join([x for x in [s.language, s.title] if x]) or "—"

            vals = [str(s.index), s.codec_type.title(), s.codec_name, details, fmt_col, br, lt]
            for c, v in enumerate(vals):
                item = QTableWidgetItem(v)
                self.stream_table.setItem(row, c, item)

        # Metadata & chapters
        meta_lines = ["=== Container Tags ==="]
        if info.tags:
            for k, v in info.tags.items():
                meta_lines.append(f"{k}: {v}")
        else:
            meta_lines.append("(none)")
        meta_lines.append("\n=== Chapters ===")
        if info.chapters:
            for ch in info.chapters:
                ctitle = (ch.get("tags") or {}).get("title", "Chapter")
                meta_lines.append(f"{ch.get('start_time', '?')}s → {ch.get('end_time', '?')}s : {ctitle}")
        else:
            meta_lines.append("(none)")
        self.tags_box.setPlainText("\n".join(meta_lines))

        self.json_box.setPlainText(json.dumps(info.raw_json, indent=2) if info.raw_json else "")
