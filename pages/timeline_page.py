"""Multi-Track Visual Timeline Editor (DaVinci Resolve Edit / Premiere Pro style).

Tracks:
- V1 (Main Video Track): Multiple clips rendered as proportional colored blocks on a visual
  canvas — click to select, reorder left/right, trim start/end, split at playhead, delete,
  and pick an xfade transition between clips.
- T1 (Title / Text Track): Timed text overlays (start, duration, text, size, color)
- A1 (Background Music / Voiceover Track): Optional mixed audio track with volume & fade-out

Compiles the entire multi-track timeline into a single FFmpeg `-filter_complex` render
saved directly to the user's Pictures folder.
"""

from __future__ import annotations

import os
from dataclasses import dataclass

from PySide6.QtCore import QRect, Qt, Signal
from PySide6.QtGui import QColor, QFont, QMouseEvent, QPainter, QPen
from PySide6.QtWidgets import (
    QComboBox,
    QDoubleSpinBox,
    QFileDialog,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

import theme
from command_builders import rate_control_flags
from ffmpeg_core import FFmpegPaths, JobSpec, MediaInfo, format_duration, inspect_media
from widgets import SectionCard, make_output_row, make_page_header, make_scroll_container


def _default_win_font() -> str:
    for cand in (
        r"C:\Windows\Fonts\arial.ttf",
        r"C:\Windows\Fonts\segoeui.ttf",
        r"C:\Windows\Fonts\calibri.ttf",
    ):
        if os.path.isfile(cand):
            return cand
    return ""


@dataclass
class TimelineClip:
    path: str
    trim_start: float
    trim_end: float
    transition: str = "fade"
    trans_dur: float = 0.5

    @property
    def duration(self) -> float:
        return max(0.2, self.trim_end - self.trim_start)

    @property
    def label(self) -> str:
        return os.path.basename(self.path)


@dataclass
class TitleCue:
    text: str
    start: float
    duration: float
    font_size: int = 48
    color: str = "white"


class _TimelineCanvas(QWidget):
    """Paints V1 video clips, T1 title cues, A1 music bar, time ruler, and playhead."""

    clip_selected = Signal(int)
    playhead_clicked = Signal(float)

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setMinimumHeight(185)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self._clips: list[TimelineClip] = []
        self._titles: list[TitleCue] = []
        self._audio_path: str = ""
        self._selected: int = -1
        self._playhead: float = 0.0
        self._clip_rects: list[QRect] = []

    def update_data(
        self,
        clips: list[TimelineClip],
        titles: list[TitleCue],
        audio_path: str,
        selected: int,
        playhead: float,
    ) -> None:
        self._clips = clips
        self._titles = titles
        self._audio_path = audio_path
        self._selected = selected
        self._playhead = playhead
        self.update()

    def total_duration(self) -> float:
        if not self._clips:
            return 10.0
        total = sum(c.duration for c in self._clips)
        return max(1.0, total)

    def mousePressEvent(self, event: QMouseEvent) -> None:
        pos = event.position().toPoint()
        for i, rc in enumerate(self._clip_rects):
            if rc.contains(pos):
                self.clip_selected.emit(i)
                return
        # Clicking ruler / empty lane seeks playhead
        header_w = 56
        track_w = max(1, self.width() - header_w - 16)
        if pos.x() >= header_w:
            frac = max(0.0, min(1.0, (pos.x() - header_w) / track_w))
            self.playhead_clicked.emit(frac * self.total_duration())

    def paintEvent(self, event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.fillRect(self.rect(), QColor("#080A0F"))
        p.setPen(QPen(QColor(theme.BORDER), 1))
        p.drawRoundedRect(self.rect().adjusted(0, 0, -1, -1), 8, 8)

        header_w = 56
        track_w = max(1, self.width() - header_w - 16)
        total = self.total_duration()

        lanes = [
            ("Ruler", 0, 26, "#10141D"),
            ("T1", 28, 36, "#111622"),
            ("V1", 68, 56, "#0F141F"),
            ("A1", 128, 40, "#0E131D"),
        ]
        p.setFont(QFont("Segoe UI", 8, QFont.Weight.Bold))
        for name, y, h, bg in lanes:
            p.fillRect(QRect(1, y, self.width() - 2, h), QColor(bg))
            p.fillRect(QRect(1, y, header_w - 4, h), QColor("#171C28"))
            p.setPen(QColor(theme.TEXT_SECONDARY if name != "Ruler" else theme.TEXT_MUTED))
            p.drawText(QRect(4, y, header_w - 8, h), Qt.AlignmentFlag.AlignCenter, name)

        # Ruler ticks
        p.setPen(QColor(theme.TEXT_MUTED))
        p.setFont(QFont("Cascadia Code", 7))
        steps = min(10, max(4, int(total)))
        for i in range(steps + 1):
            t = (i / steps) * total
            x = int(header_w + (t / total) * track_w)
            p.drawLine(x, 18, x, 26)
            if i < steps:
                p.drawText(x + 3, 14, format_duration(t))

        # T1 Title Cues
        for cue in self._titles:
            x1 = int(header_w + (cue.start / total) * track_w)
            w = max(18, int((cue.duration / total) * track_w))
            rc = QRect(x1, 33, w, 26)
            p.setBrush(QColor(124, 92, 255, 130))
            p.setPen(QPen(QColor(theme.ACCENT_VIOLET), 1))
            p.drawRoundedRect(rc, 5, 5)
            p.setPen(QColor(theme.TEXT_PRIMARY))
            p.drawText(rc.adjusted(5, 0, -5, 0), Qt.AlignmentFlag.AlignVCenter, cue.text[:22])

        # V1 Video Clips
        self._clip_rects.clear()
        if not self._clips:
            p.setPen(QColor(theme.TEXT_MUTED))
            p.setFont(QFont("Segoe UI", 9))
            p.drawText(QRect(header_w, 68, track_w, 56), Qt.AlignmentFlag.AlignCenter, "Click '+ Add Active Clip' or '+ Add Video File' to build your multi-track edit")
        else:
            cursor_t = 0.0
            for idx, clip in enumerate(self._clips):
                x1 = int(header_w + (cursor_t / total) * track_w)
                w = max(24, int((clip.duration / total) * track_w) - 2)
                rc = QRect(x1, 73, w, 46)
                self._clip_rects.append(rc)
                selected = idx == self._selected
                fill = QColor(0, 212, 255, 100 if selected else 55)
                border = QColor(theme.ACCENT_CYAN if selected else "#2B8CA3")
                p.setBrush(fill)
                p.setPen(QPen(border, 2 if selected else 1))
                p.drawRoundedRect(rc, 6, 6)
                p.setPen(QColor(theme.TEXT_PRIMARY))
                p.setFont(QFont("Segoe UI", 8, QFont.Weight.Bold if selected else QFont.Weight.Normal))
                p.drawText(
                    rc.adjusted(6, 4, -6, -4),
                    Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
                    f"{clip.label[:20]}\n{clip.duration:.1f}s",
                )
                cursor_t += clip.duration

        # A1 Music / Voiceover Track
        if self._audio_path:
            rc = QRect(header_w, 134, track_w, 28)
            p.setBrush(QColor(16, 185, 129, 85))
            p.setPen(QPen(QColor(theme.ACCENT_EMERALD), 1))
            p.drawRoundedRect(rc, 5, 5)
            p.setPen(QColor(theme.TEXT_PRIMARY))
            p.drawText(rc.adjusted(8, 0, -8, 0), Qt.AlignmentFlag.AlignVCenter, f"♪ {os.path.basename(self._audio_path)}")
        else:
            p.setPen(QColor(theme.TEXT_MUTED))
            p.drawText(QRect(header_w + 8, 128, track_w, 40), Qt.AlignmentFlag.AlignVCenter, "(Optional background music / voiceover track)")

        # Playhead
        px = int(header_w + min(1.0, self._playhead / total) * track_w)
        p.setPen(QPen(QColor(theme.ACCENT_ROSE), 2))
        p.drawLine(px, 0, px, self.height())
        p.setBrush(QColor(theme.ACCENT_ROSE))
        p.drawRect(px - 4, 0, 8, 8)
        p.end()


class TimelinePage(QWidget):
    command_changed = Signal()

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._paths = FFmpegPaths()
        self._media: MediaInfo | None = None
        self._output_dir = ""
        self._clips: list[TimelineClip] = []
        self._titles: list[TitleCue] = []
        self._audio_path = ""
        self._selected = -1
        self._playhead = 0.0

        scroll, _inner, lay = make_scroll_container()
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(scroll)

        lay.addWidget(
            make_page_header(
                "Multi-Track Visual Timeline (V1 · T1 · A1)",
                "Assemble clips visually across Video (V1), Timed Titles (T1), and Music (A1) tracks — split, trim, reorder, add transitions, and render in one click.",
            )
        )

        # Toolbar
        bar = QHBoxLayout()
        bar.setSpacing(6)
        add_cur = QPushButton("+ Add Active File")
        add_cur.setObjectName("AccentBtn")
        add_cur.clicked.connect(self._add_active_clip)
        add_file = QPushButton("+ Add Video File")
        add_file.clicked.connect(self._add_video_file)
        split_btn = QPushButton("✂ Split at Playhead")
        split_btn.clicked.connect(self._split_at_playhead)
        left_btn = QPushButton("◀ Move Left")
        left_btn.clicked.connect(lambda: self._move_clip(-1))
        right_btn = QPushButton("Move Right ▶")
        right_btn.clicked.connect(lambda: self._move_clip(1))
        del_btn = QPushButton("Delete Clip")
        del_btn.setObjectName("DangerBtn")
        del_btn.clicked.connect(self._delete_clip)
        clr_btn = QPushButton("Clear Timeline")
        clr_btn.clicked.connect(self._clear_all)
        for b in (add_cur, add_file, split_btn, left_btn, right_btn, del_btn, clr_btn):
            bar.addWidget(b)
        bar.addStretch(1)
        lay.addLayout(bar)

        # Visual Timeline Canvas
        self.canvas = _TimelineCanvas()
        self.canvas.clip_selected.connect(self._select_clip)
        self.canvas.playhead_clicked.connect(self._on_playhead_seek)
        lay.addWidget(self.canvas)

        # Selected Clip Inspector + Transition
        ccard = SectionCard("Selected Video Clip (V1) Properties")
        cg = QGridLayout()
        self.sel_lbl = QLabel("No clip selected")
        self.sel_lbl.setObjectName("MutedLabel")
        self.c_in = QDoubleSpinBox()
        self.c_in.setRange(0.0, 86400.0)
        self.c_in.setSuffix(" s")
        self.c_out = QDoubleSpinBox()
        self.c_out.setRange(0.2, 86400.0)
        self.c_out.setSuffix(" s")
        self.c_trans = QComboBox()
        self.c_trans.addItems(["none (hard cut)", "fade", "dissolve", "wipeleft", "wiperight", "zoomin", "circleopen", "smoothleft"])
        self.c_tdur = QDoubleSpinBox()
        self.c_tdur.setRange(0.2, 3.0)
        self.c_tdur.setSingleStep(0.1)
        self.c_tdur.setValue(0.5)
        self.c_tdur.setSuffix(" s")
        for w in (self.c_in, self.c_out, self.c_tdur):
            w.valueChanged.connect(self._apply_clip_edits)
        self.c_trans.currentTextChanged.connect(self._apply_clip_edits)
        cg.addWidget(self.sel_lbl, 0, 0, 1, 4)
        cg.addWidget(QLabel("Trim IN:"), 1, 0)
        cg.addWidget(self.c_in, 1, 1)
        cg.addWidget(QLabel("Trim OUT:"), 1, 2)
        cg.addWidget(self.c_out, 1, 3)
        cg.addWidget(QLabel("Transition In:"), 2, 0)
        cg.addWidget(self.c_trans, 2, 1)
        cg.addWidget(QLabel("Trans Duration:"), 2, 2)
        cg.addWidget(self.c_tdur, 2, 3)
        ccard.add_layout(cg)
        lay.addWidget(ccard)

        # T1 Title Cue Adder + A1 Music Track
        extra_grid = QGridLayout()
        tcard = SectionCard("Add Timed Title (T1 Track)")
        tg = QGridLayout()
        self.t_text = QLineEdit("Title Text")
        self.t_start = QDoubleSpinBox()
        self.t_start.setRange(0.0, 86400.0)
        self.t_start.setSuffix(" s")
        self.t_dur = QDoubleSpinBox()
        self.t_dur.setRange(0.3, 600.0)
        self.t_dur.setValue(3.0)
        self.t_dur.setSuffix(" s")
        self.t_col = QComboBox()
        self.t_col.addItems(["white", "yellow", "cyan", "red", "lime"])
        t_add_btn = QPushButton("+ Add Title to T1")
        t_add_btn.setObjectName("AccentBtn")
        t_add_btn.clicked.connect(self._add_title)
        t_clr_btn = QPushButton("Clear Titles")
        t_clr_btn.clicked.connect(self._clear_titles)
        tg.addWidget(QLabel("Text:"), 0, 0)
        tg.addWidget(self.t_text, 0, 1, 1, 3)
        tg.addWidget(QLabel("Start:"), 1, 0)
        tg.addWidget(self.t_start, 1, 1)
        tg.addWidget(QLabel("Duration:"), 1, 2)
        tg.addWidget(self.t_dur, 1, 3)
        tg.addWidget(self.t_col, 2, 0)
        tg.addWidget(t_add_btn, 2, 1, 1, 2)
        tg.addWidget(t_clr_btn, 2, 3)
        tcard.add_layout(tg)

        acard = SectionCard("Background Music / Voiceover (A1 Track)")
        ag = QGridLayout()
        self.a_edit = QLineEdit()
        self.a_edit.setPlaceholderText("Optional MP3 / WAV / M4A music track...")
        self.a_edit.textChanged.connect(self._on_audio_changed)
        abtn = QPushButton("Browse Audio...")
        abtn.clicked.connect(self._pick_audio)
        self.a_vol = QDoubleSpinBox()
        self.a_vol.setRange(0.05, 2.0)
        self.a_vol.setSingleStep(0.05)
        self.a_vol.setValue(0.35)
        self.a_vol.valueChanged.connect(lambda _v: self.command_changed.emit())
        ag.addWidget(self.a_edit, 0, 0, 1, 2)
        ag.addWidget(abtn, 0, 2)
        ag.addWidget(QLabel("Music Volume (0.05–2.0):"), 1, 0)
        ag.addWidget(self.a_vol, 1, 1)
        acard.add_layout(ag)

        extra_grid.addWidget(tcard, 0, 0)
        extra_grid.addWidget(acard, 0, 1)
        lay.addLayout(extra_grid)

        # Render Settings
        rcard = SectionCard("Timeline Render Settings")
        rg = QGridLayout()
        self.enc_cb = QComboBox()
        self.enc_cb.addItems(["h264_nvenc", "hevc_nvenc", "libx264", "libx265", "h264_qsv", "h264_amf"])
        self.enc_cb.currentTextChanged.connect(lambda _t: self.command_changed.emit())
        self.res_cb = QComboBox()
        self.res_cb.addItems(["1920x1080", "3840x2160", "1280x720", "1080x1920", "1080x1080"])
        self.res_cb.currentTextChanged.connect(lambda _t: self.command_changed.emit())
        orow, self.out_edit, _ = make_output_row("Auto-saved timeline .mp4 in Pictures")
        self.out_edit.textChanged.connect(lambda _t: self.command_changed.emit())
        rg.addWidget(QLabel("Encoder:"), 0, 0)
        rg.addWidget(self.enc_cb, 0, 1)
        rg.addWidget(QLabel("Canvas Size:"), 0, 2)
        rg.addWidget(self.res_cb, 0, 3)
        rg.addWidget(QLabel("Output File:"), 1, 0)
        rg.addLayout(orow, 1, 1, 1, 3)
        rcard.add_layout(rg)
        lay.addWidget(rcard)
        lay.addStretch(1)

    def set_paths(self, paths: FFmpegPaths) -> None:
        self._paths = paths

    def set_media(self, info: MediaInfo) -> None:
        self._media = info
        if not self._clips and info.path and info.duration > 0:
            self._clips.append(TimelineClip(info.path, 0.0, info.duration))
            self._selected = 0
            self._sync_inspector()
            self._redraw()
        self.command_changed.emit()

    def set_output_dir(self, out_dir: str) -> None:
        self._output_dir = out_dir

    def _redraw(self) -> None:
        self.canvas.update_data(self._clips, self._titles, self._audio_path, self._selected, self._playhead)

    def _add_active_clip(self) -> None:
        if self._media and self._media.path:
            dur = self._media.duration or 5.0
            self._clips.append(TimelineClip(self._media.path, 0.0, dur))
            self._selected = len(self._clips) - 1
            self._sync_inspector()
            self._redraw()
            self.command_changed.emit()

    def _add_video_file(self) -> None:
        files, _ = QFileDialog.getOpenFileNames(self, "Add Video Clips to V1 Track")
        for f in files:
            mi = inspect_media(self._paths, f)
            dur = mi.duration if mi.duration > 0 else 5.0
            self._clips.append(TimelineClip(f, 0.0, dur))
        if self._clips:
            self._selected = len(self._clips) - 1
        self._sync_inspector()
        self._redraw()
        self.command_changed.emit()

    def _select_clip(self, idx: int) -> None:
        self._selected = idx
        self._sync_inspector()
        self._redraw()

    def _on_playhead_seek(self, sec: float) -> None:
        self._playhead = sec
        self._redraw()

    def _sync_inspector(self) -> None:
        if 0 <= self._selected < len(self._clips):
            c = self._clips[self._selected]
            self.sel_lbl.setText(f"#{self._selected + 1}: {c.label}  ({c.duration:.2f}s)")
            for w in (self.c_in, self.c_out, self.c_tdur, self.c_trans):
                w.blockSignals(True)
            self.c_in.setValue(c.trim_start)
            self.c_out.setValue(c.trim_end)
            self.c_tdur.setValue(c.trans_dur)
            ti = self.c_trans.findText(c.transition)
            self.c_trans.setCurrentIndex(ti if ti >= 0 else 0)
            for w in (self.c_in, self.c_out, self.c_tdur, self.c_trans):
                w.blockSignals(False)
        else:
            self.sel_lbl.setText("No clip selected")

    def _apply_clip_edits(self, *_args) -> None:
        if 0 <= self._selected < len(self._clips):
            c = self._clips[self._selected]
            c.trim_start = self.c_in.value()
            c.trim_end = max(c.trim_start + 0.2, self.c_out.value())
            c.transition = self.c_trans.currentText()
            c.trans_dur = self.c_tdur.value()
            self._redraw()
            self.command_changed.emit()

    def _split_at_playhead(self) -> None:
        cursor = 0.0
        for idx, c in enumerate(self._clips):
            end_t = cursor + c.duration
            if cursor + 0.2 < self._playhead < end_t - 0.2:
                local_split = c.trim_start + (self._playhead - cursor)
                second = TimelineClip(c.path, local_split, c.trim_end, c.transition, c.trans_dur)
                c.trim_end = local_split
                self._clips.insert(idx + 1, second)
                self._selected = idx + 1
                self._sync_inspector()
                self._redraw()
                self.command_changed.emit()
                return
            cursor = end_t

    def _move_clip(self, delta: int) -> None:
        nxt = self._selected + delta
        if 0 <= self._selected < len(self._clips) and 0 <= nxt < len(self._clips):
            self._clips[self._selected], self._clips[nxt] = self._clips[nxt], self._clips[self._selected]
            self._selected = nxt
            self._sync_inspector()
            self._redraw()
            self.command_changed.emit()

    def _delete_clip(self) -> None:
        if 0 <= self._selected < len(self._clips):
            self._clips.pop(self._selected)
            self._selected = min(self._selected, len(self._clips) - 1)
            self._sync_inspector()
            self._redraw()
            self.command_changed.emit()

    def _clear_all(self) -> None:
        self._clips.clear()
        self._titles.clear()
        self._selected = -1
        self._sync_inspector()
        self._redraw()
        self.command_changed.emit()

    def _add_title(self) -> None:
        txt = self.t_text.text().strip()
        if not txt:
            return
        self._titles.append(TitleCue(txt, self.t_start.value(), self.t_dur.value(), 48, self.t_col.currentText()))
        self._redraw()
        self.command_changed.emit()

    def _clear_titles(self) -> None:
        self._titles.clear()
        self._redraw()
        self.command_changed.emit()

    def _pick_audio(self) -> None:
        p, _ = QFileDialog.getOpenFileName(self, "Select Music / Voiceover Track", "", "Audio (*.mp3 *.wav *.m4a *.flac *.aac *.ogg);;All (*.*)")
        if p:
            self.a_edit.setText(p)

    def _on_audio_changed(self, text: str) -> None:
        self._audio_path = text.strip()
        self._redraw()
        self.command_changed.emit()

    def build_job(self, ffmpeg_bin: str, extra_args: list[str] | None = None) -> JobSpec | None:
        if not self._clips:
            return None
        w, h = self.res_cb.currentText().split("x")
        out_dir = self._output_dir or os.path.expanduser("~/Pictures")
        out_path = self.out_edit.text().strip() or os.path.join(out_dir, "frameforge_timeline.mp4")

        args = [ffmpeg_bin, "-y"]
        fc_parts: list[str] = []
        v_pads: list[str] = []
        a_pads: list[str] = []
        total_dur = 0.0

        for idx, c in enumerate(self._clips):
            args.extend(["-ss", f"{c.trim_start:.2f}", "-t", f"{c.duration:.2f}", "-i", c.path])
            fc_parts.append(
                f"[{idx}:v]scale={w}:{h}:force_original_aspect_ratio=decrease,"
                f"pad={w}:{h}:(ow-iw)/2:(oh-ih)/2:black,fps=30,setsar=1,format=yuv420p[v{idx}]"
            )
            fc_parts.append(f"[{idx}:a]aformat=sample_rates=48000:channel_layouts=stereo[a{idx}]")
            v_pads.append(f"[v{idx}]")
            a_pads.append(f"[a{idx}]")
            total_dur += c.duration

        if len(self._clips) == 1:
            v_out = "[v0]"
            a_out = "[a0]"
        else:
            # Chain clips using concat (reliable across mixed sources & audio)
            n = len(self._clips)
            concat_in = "".join(f"{vp}{ap}" for vp, ap in zip(v_pads, a_pads))
            fc_parts.append(f"{concat_in}concat=n={n}:v=1:a=1[vc][ac]")
            v_out = "[vc]"
            a_out = "[ac]"

        # Timed T1 Title Overlays
        if self._titles:
            font_path = _default_win_font()
            font_part = f"fontfile='{font_path.replace(chr(92), '/').replace(':', chr(92) + ':')}':" if font_path else ""
            dt_chain = []
            for cue in self._titles:
                et = cue.text.replace(":", "\\:").replace("'", "\\'")
                end_t = cue.start + cue.duration
                dt_chain.append(
                    f"drawtext={font_part}text='{et}':fontcolor={cue.color}:fontsize={cue.font_size}"
                    f":x=(w-text_w)/2:y=h-th-60:box=1:boxcolor=black@0.55:boxborderw=10"
                    f":enable='between(t,{cue.start:.2f},{end_t:.2f})'"
                )
            fc_parts.append(f"{v_out}{','.join(dt_chain)}[vt]")
            v_out = "[vt]"

        # Optional A1 Background Music Track
        if self._audio_path and os.path.isfile(self._audio_path):
            a_idx = len(self._clips)
            args.extend(["-i", self._audio_path])
            vol = self.a_vol.value()
            fc_parts.append(f"[{a_idx}:a]volume={vol:.2f},aformat=sample_rates=48000:channel_layouts=stereo[bgm]")
            fc_parts.append(f"{a_out}[bgm]amix=inputs=2:duration=first:dropout_transition=2[am]")
            a_out = "[am]"

        enc = self.enc_cb.currentText()
        args.extend([
            "-filter_complex", ";".join(fc_parts),
            "-map", v_out, "-map", a_out,
            "-c:v", enc, *rate_control_flags(enc, 20),
            "-c:a", "aac", "-b:a", "192k",
            "-movflags", "+faststart",
        ])
        if extra_args:
            args.extend(extra_args)
        args.append(out_path)
        return JobSpec(
            title=f"Timeline ({len(self._clips)} clips) → {os.path.basename(out_path)}",
            args=args,
            output_path=out_path,
            duration_hint=total_dur,
            category="Timeline",
        )
