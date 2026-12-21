"""Permanent Studio Program Monitor (DaVinci Resolve / Premiere Pro / After Effects style).

Features:
- Real-time FFmpeg frame rendering with live filter chain (-vf) from the active tab
- Before / After interactive vertical Split-Screen Wipe comparison
- Live Scopes: Program Monitor, RGB Histogram, 3-ch Waveform Parade, Vectorscope
- Viewer Overlays: Rule-of-Thirds Grid, Action Safe (90%), Title Safe (80%), Center Crosshair
- Zoom selector: Fit, 50%, 100%, 200%
- Full Transport: Start, -5s, -1f, Play/Pause, +1f, +5s, End, Loop
- Visual IN / OUT Marker range drawn directly on the scrubber bar + signals to Trim tab
- Snapshot PNG, Full-speed ffplay with live filters, and Active FX Source pill
"""

from __future__ import annotations

import os
import subprocess
from typing import Callable

from PySide6.QtCore import QPoint, QRect, Qt, QThread, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QMouseEvent, QPainter, QPen, QPixmap
from PySide6.QtWidgets import (
    QComboBox,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSlider,
    QVBoxLayout,
    QWidget,
)

import theme
from ffmpeg_core import CREATE_NO_WINDOW, FFmpegPaths, MediaInfo, format_duration


class _MonitorRenderWorker(QThread):
    rendered = Signal(bytes, bytes, int)

    def __init__(
        self,
        paths: FFmpegPaths,
        file_path: str,
        timestamp: float,
        vf_chain: str,
        scope_mode: str,
        req_id: int,
        need_orig: bool = True,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self.paths = paths
        self.file_path = file_path
        self.timestamp = max(0.0, timestamp)
        self.vf_chain = vf_chain.strip()
        self.scope_mode = scope_mode
        self.req_id = req_id
        self.need_orig = need_orig

    def _grab_png(self, vf: str) -> bytes:
        cmd = [
            self.paths.ffmpeg,
            "-hide_banner", "-loglevel", "error",
            "-ss", f"{self.timestamp:.3f}",
            "-i", self.file_path,
            "-frames:v", "1",
        ]
        if vf:
            cmd.extend(["-vf", vf])
        cmd.extend(["-f", "image2pipe", "-vcodec", "png", "-"])
        kw = {"creationflags": CREATE_NO_WINDOW} if os.name == "nt" else {}
        try:
            res = subprocess.run(cmd, capture_output=True, timeout=15.0, **kw)
            return res.stdout or b""
        except Exception:
            return b""

    def run(self) -> None:
        if not self.paths.is_valid or not os.path.isfile(self.file_path):
            self.rendered.emit(b"", b"", self.req_id)
            return

        fit_vf = "scale=960:540:force_original_aspect_ratio=decrease"
        orig_bytes = self._grab_png(fit_vf) if (self.need_orig and self.scope_mode == "program") else b""

        if self.scope_mode == "histogram":
            proc_vf = f"{self.vf_chain},histogram=display_mode=stack:level_height=180" if self.vf_chain else "histogram=display_mode=stack:level_height=180"
        elif self.scope_mode == "waveform":
            proc_vf = f"{self.vf_chain},waveform=mode=column:components=7:display=parade:filter=lowpass" if self.vf_chain else "waveform=mode=column:components=7:display=parade:filter=lowpass"
        elif self.scope_mode == "vectorscope":
            proc_vf = f"{self.vf_chain},vectorscope=mode=color2:graticule=green" if self.vf_chain else "vectorscope=mode=color2:graticule=green"
        else:
            proc_vf = f"{self.vf_chain},{fit_vf}" if self.vf_chain else fit_vf

        proc_bytes = self._grab_png(proc_vf)
        if not proc_bytes and orig_bytes:
            proc_bytes = orig_bytes
        self.rendered.emit(orig_bytes, proc_bytes, self.req_id)


class _SplitCanvas(QWidget):
    """Paints Before/After split-wipe comparison, Safe-Area/Thirds guides, and zoom."""

    split_changed = Signal(float)

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setMinimumHeight(210)
        self.setCursor(Qt.CursorShape.SplitHCursor)
        self._orig: QPixmap | None = None
        self._proc: QPixmap | None = None
        self._split: float = 0.5
        self._split_enabled: bool = True
        self._guides_enabled: bool = False
        self._zoom: float = 0.0  # 0.0 = Fit, 0.5 / 1.0 / 2.0
        self._label_right: str = "PROCESSED"
        self._status_text: str = "Drop any video, audio, or image anywhere in FrameForge to preview"
        self._dragging = False

    def set_frames(self, orig: QPixmap | None, proc: QPixmap | None) -> None:
        self._orig = orig
        self._proc = proc
        self.update()

    def set_split_enabled(self, enabled: bool) -> None:
        self._split_enabled = enabled
        self.update()

    def set_guides_enabled(self, enabled: bool) -> None:
        self._guides_enabled = enabled
        self.update()

    def set_zoom(self, zoom: float) -> None:
        self._zoom = zoom
        self.update()

    def set_right_label(self, label: str) -> None:
        self._label_right = label
        self.update()

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if self._split_enabled and event.button() == Qt.MouseButton.LeftButton:
            self._dragging = True
            self._update_from_x(event.position().x())

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        if self._dragging and self._split_enabled:
            self._update_from_x(event.position().x())

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        self._dragging = False

    def _update_from_x(self, x: float) -> None:
        if self.width() > 0:
            self._split = max(0.02, min(0.98, x / self.width()))
            self.split_changed.emit(self._split)
            self.update()

    def paintEvent(self, event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setClipRect(self.rect())
        p.fillRect(self.rect(), QColor("#05070B"))

        pm_base = self._proc or self._orig
        if not pm_base or pm_base.isNull():
            p.setPen(QColor(theme.TEXT_MUTED))
            p.setFont(QFont("Segoe UI", 11))
            p.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, self._status_text)
            p.end()
            return

        if self._zoom > 0:
            tw = int(pm_base.width() * self._zoom)
            th = int(pm_base.height() * self._zoom)
            rx = (self.width() - tw) // 2
            ry = (self.height() - th) // 2
            dst = QRect(rx, ry, tw, th)
        else:
            target = pm_base.size().scaled(self.size(), Qt.AspectRatioMode.KeepAspectRatio)
            rx = (self.width() - target.width()) // 2
            ry = (self.height() - target.height()) // 2
            dst = QRect(rx, ry, target.width(), target.height())

        if self._split_enabled and self._orig and not self._orig.isNull() and self._proc and not self._proc.isNull():
            split_x = int(dst.left() + dst.width() * self._split)
            p.drawPixmap(dst, self._proc)
            p.save()
            p.setClipRect(QRect(dst.left(), dst.top(), max(0, split_x - dst.left()), dst.height()))
            p.drawPixmap(dst, self._orig)
            p.restore()

            p.setPen(QPen(QColor(theme.ACCENT_CYAN), 2))
            p.drawLine(split_x, dst.top(), split_x, dst.bottom())
            p.setBrush(QColor(theme.ACCENT_CYAN))
            p.setPen(QPen(QColor("#070A10"), 2))
            p.drawEllipse(QPoint(split_x, dst.center().y()), 8, 8)

            f = QFont("Segoe UI", 8, QFont.Weight.Bold)
            p.setFont(f)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(0, 0, 0, 180))
            p.drawRoundedRect(dst.left() + 8, dst.top() + 8, 72, 20, 5, 5)
            p.drawRoundedRect(dst.right() - 128, dst.top() + 8, 120, 20, 5, 5)
            p.setPen(QColor(theme.TEXT_PRIMARY))
            p.drawText(QRect(dst.left() + 8, dst.top() + 8, 72, 20), Qt.AlignmentFlag.AlignCenter, "ORIGINAL")
            p.setPen(QColor(theme.ACCENT_CYAN))
            p.drawText(QRect(dst.right() - 128, dst.top() + 8, 120, 20), Qt.AlignmentFlag.AlignCenter, self._label_right)
        else:
            p.drawPixmap(dst, pm_base)

        # Safe-Area / Rule-of-Thirds / Center Crosshair Overlay
        if self._guides_enabled:
            p.save()
            # Rule of thirds
            p.setPen(QPen(QColor(255, 255, 255, 85), 1, Qt.PenStyle.DashLine))
            for frac in (1 / 3, 2 / 3):
                gx = int(dst.left() + dst.width() * frac)
                gy = int(dst.top() + dst.height() * frac)
                p.drawLine(gx, dst.top(), gx, dst.bottom())
                p.drawLine(dst.left(), gy, dst.right(), gy)
            # Action Safe (90%)
            p.setPen(QPen(QColor(0, 212, 255, 130), 1, Qt.PenStyle.DotLine))
            mx, my = int(dst.width() * 0.05), int(dst.height() * 0.05)
            p.drawRect(dst.adjusted(mx, my, -mx, -my))
            # Title Safe (80%)
            p.setPen(QPen(QColor(245, 158, 11, 130), 1, Qt.PenStyle.DotLine))
            tx, ty = int(dst.width() * 0.10), int(dst.height() * 0.10)
            p.drawRect(dst.adjusted(tx, ty, -tx, -ty))
            # Center crosshair
            cx, cy = dst.center().x(), dst.center().y()
            p.setPen(QPen(QColor(0, 212, 255, 180), 1))
            p.drawLine(cx - 10, cy, cx + 10, cy)
            p.drawLine(cx, cy - 10, cx, cy + 10)
            p.restore()

        p.end()


class _MarkerScrubber(QWidget):
    """Custom timeline scrubber showing live IN/OUT trim range highlight."""

    seek_requested = Signal(float)  # 0.0..1.0

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setFixedHeight(22)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self._pos = 0.0
        self._in_frac: float | None = None
        self._out_frac: float | None = None
        self._dragging = False

    def set_pos(self, frac: float) -> None:
        self._pos = max(0.0, min(1.0, frac))
        self.update()

    def set_range(self, in_frac: float | None, out_frac: float | None) -> None:
        self._in_frac = in_frac
        self._out_frac = out_frac
        self.update()

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._dragging = True
            self._emit(event.position().x())

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        if self._dragging:
            self._emit(event.position().x())

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        self._dragging = False

    def _emit(self, x: float) -> None:
        w = max(1, self.width() - 12)
        frac = max(0.0, min(1.0, (x - 6) / w))
        self._pos = frac
        self.seek_requested.emit(frac)
        self.update()

    def paintEvent(self, event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        track = QRect(6, 7, self.width() - 12, 8)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(theme.BG_ELEVATED))
        p.drawRoundedRect(track, 4, 4)

        # IN / OUT shaded range
        if self._in_frac is not None or self._out_frac is not None:
            a = self._in_frac if self._in_frac is not None else 0.0
            b = self._out_frac if self._out_frac is not None else 1.0
            if b > a:
                x1 = int(track.left() + track.width() * a)
                x2 = int(track.left() + track.width() * b)
                p.setBrush(QColor(16, 185, 129, 95))
                p.drawRoundedRect(QRect(x1, track.top(), max(2, x2 - x1), track.height()), 3, 3)
                p.setPen(QPen(QColor(theme.ACCENT_EMERALD), 2))
                p.drawLine(x1, 2, x1, 20)
                p.drawLine(x2, 2, x2, 20)

        # Playhead fill
        px = int(track.left() + track.width() * self._pos)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(0, 212, 255, 180))
        p.drawRoundedRect(QRect(track.left(), track.top(), max(0, px - track.left()), track.height()), 4, 4)

        # Playhead knob
        p.setBrush(QColor(theme.TEXT_PRIMARY))
        p.setPen(QPen(QColor(theme.ACCENT_CYAN), 2))
        p.drawEllipse(QPoint(px, 11), 7, 7)
        p.end()


class PreviewMonitor(QFrame):
    """Permanent DaVinci/AE/Premiere Pro style Program Monitor."""

    time_changed = Signal(float)
    mark_in_requested = Signal(float)
    mark_out_requested = Signal(float)

    def __init__(
        self,
        title: str = "Program Monitor",
        vf_provider: Callable[[], str] | None = None,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("Card")
        self._paths = FFmpegPaths()
        self._media: MediaInfo | None = None
        self._vf_provider = vf_provider
        self._req_id = 0
        self._worker: _MonitorRenderWorker | None = None
        self._active_workers: list[_MonitorRenderWorker] = []
        self._cur_time = 0.0
        self._in_time: float | None = None
        self._out_time: float | None = None
        self._last_proc_bytes = b""
        self._playing = False
        self._loop = True

        self._play_timer = QTimer(self)
        self._play_timer.setInterval(400)
        self._play_timer.timeout.connect(self._tick_play)

        self._debounce = QTimer(self)
        self._debounce.setSingleShot(True)
        self._debounce.setInterval(260)
        self._debounce.timeout.connect(self.refresh_preview)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(10, 7, 10, 7)
        lay.setSpacing(5)

        # Header Bar
        top = QHBoxLayout()
        top.setSpacing(6)
        tl = QLabel(title)
        tl.setObjectName("CardTitle")
        self.fx_pill = QLabel("Source View")
        self.fx_pill.setStyleSheet(
            f"background: rgba(0,212,255,30); color:{theme.ACCENT_CYAN}; "
            f"border:1px solid rgba(0,212,255,100); border-radius:9px; padding:2px 8px; font-size:10.5px; font-weight:600;"
        )

        self.scope_cb = QComboBox()
        self.scope_cb.addItem("Program", "program")
        self.scope_cb.addItem("RGB Histogram", "histogram")
        self.scope_cb.addItem("Waveform Parade", "waveform")
        self.scope_cb.addItem("Vectorscope", "vectorscope")
        self.scope_cb.currentIndexChanged.connect(self._on_scope_changed)

        self.canvas = _SplitCanvas()

        self.zoom_cb = QComboBox()
        self.zoom_cb.addItem("Fit", 0.0)
        self.zoom_cb.addItem("50%", 0.5)
        self.zoom_cb.addItem("100%", 1.0)
        self.zoom_cb.addItem("200%", 2.0)
        self.zoom_cb.currentIndexChanged.connect(lambda _i: self.canvas.set_zoom(float(self.zoom_cb.currentData())))

        self.guides_btn = QPushButton("# Guides")
        self.guides_btn.setCheckable(True)
        self.guides_btn.setObjectName("PresetChip")
        self.guides_btn.toggled.connect(self.canvas.set_guides_enabled)

        self.split_btn = QPushButton("Split Wipe: ON")
        self.split_btn.setCheckable(True)
        self.split_btn.setChecked(True)
        self.split_btn.setObjectName("PresetChip")
        self.split_btn.toggled.connect(self._on_split_toggled)

        self.snap_btn = QPushButton("Snapshot")
        self.snap_btn.clicked.connect(self._save_snapshot)

        self.refresh_btn = QPushButton("⟳")
        self.refresh_btn.setToolTip("Re-render preview frame")
        self.refresh_btn.setFixedWidth(32)
        self.refresh_btn.clicked.connect(self.refresh_preview)

        top.addWidget(tl)
        top.addWidget(self.fx_pill)
        top.addStretch(1)
        top.addWidget(self.scope_cb)
        top.addWidget(self.zoom_cb)
        top.addWidget(self.guides_btn)
        top.addWidget(self.split_btn)
        top.addWidget(self.snap_btn)
        top.addWidget(self.refresh_btn)
        lay.addLayout(top)

        # Canvas
        from PySide6.QtWidgets import QSizePolicy
        self.canvas.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        lay.addWidget(self.canvas, 1)

        # Scrubber Bar with visual IN/OUT highlight
        scrub = QHBoxLayout()
        scrub.setSpacing(8)
        self.tc_lbl = QLabel("00:00:00 / 00:00:00")
        self.tc_lbl.setStyleSheet(
            f"font-family: 'Cascadia Code', Consolas, monospace; font-size: 11px; color: {theme.ACCENT_CYAN};"
        )
        self.scrubber = _MarkerScrubber()
        self.scrubber.seek_requested.connect(self._on_scrub_frac)
        scrub.addWidget(self.scrubber, 1)
        scrub.addWidget(self.tc_lbl)
        lay.addLayout(scrub)

        # Transport + Markers Bar
        trans = QHBoxLayout()
        trans.setSpacing(4)
        for text, tip, fn in [
            ("⏮", "Go to Start (Home)", lambda: self.seek_to(self._in_time if self._in_time is not None else 0.0)),
            ("◀◀", "Back 5s (Shift+Left)", lambda: self.seek_relative(-5.0)),
            ("◀", "Step -1 Frame (Left)", lambda: self.seek_relative(-self._frame_dt())),
        ]:
            b = QPushButton(text)
            b.setToolTip(tip)
            b.setFixedWidth(34)
            b.clicked.connect(fn)
            trans.addWidget(b)

        self.play_btn = QPushButton("▶")
        self.play_btn.setToolTip("Play / Pause Preview (Space)")
        self.play_btn.setObjectName("AccentBtn")
        self.play_btn.setFixedWidth(44)
        self.play_btn.clicked.connect(self._toggle_play)
        trans.addWidget(self.play_btn)

        for text, tip, fn in [
            ("▶", "Step +1 Frame (Right)", lambda: self.seek_relative(self._frame_dt())),
            ("▶▶", "Forward 5s (Shift+Right)", lambda: self.seek_relative(5.0)),
            ("⏭", "Go to End (End)", lambda: self.seek_to(self._out_time if self._out_time is not None else (self._media.duration if self._media else 0.0))),
        ]:
            b = QPushButton(text)
            b.setToolTip(tip)
            b.setFixedWidth(34)
            b.clicked.connect(fn)
            trans.addWidget(b)

        self.loop_btn = QPushButton("Loop")
        self.loop_btn.setCheckable(True)
        self.loop_btn.setChecked(True)
        self.loop_btn.setObjectName("PresetChip")
        self.loop_btn.toggled.connect(lambda v: setattr(self, "_loop", v))
        trans.addWidget(self.loop_btn)

        in_btn = QPushButton("[ IN")
        in_btn.setToolTip("Mark IN point (I)")
        in_btn.clicked.connect(self.mark_in)
        out_btn = QPushButton("OUT ]")
        out_btn.setToolTip("Mark OUT point (O)")
        out_btn.clicked.connect(self.mark_out)
        clr_btn = QPushButton("Clear I/O")
        clr_btn.clicked.connect(self.clear_markers)
        trans.addWidget(in_btn)
        trans.addWidget(out_btn)
        trans.addWidget(clr_btn)

        trans.addStretch(1)
        self.status_lbl = QLabel("Ready")
        self.status_lbl.setObjectName("TinyLabel")
        trans.addWidget(self.status_lbl)
        ffplay_btn = QPushButton("Full Play (ffplay)")
        ffplay_btn.clicked.connect(self._open_ffplay)
        trans.addWidget(ffplay_btn)
        lay.addLayout(trans)

    def set_paths(self, paths: FFmpegPaths) -> None:
        self._paths = paths

    def set_media(self, info: MediaInfo) -> None:
        self._media = info
        self._in_time = None
        self._out_time = None
        self.scrubber.set_range(None, None)
        self._cur_time = min(1.5, info.duration * 0.15) if info.duration > 0 else 0.0
        self._update_tc()
        if self.isVisible():
            self.refresh_preview()

    def set_vf_provider(self, fn: Callable[[], str] | None, label: str = "Source View") -> None:
        self._vf_provider = fn
        self.fx_pill.setText(label)
        self.schedule_refresh()

    def schedule_refresh(self) -> None:
        if self._media and self._paths.is_valid and self.isVisible():
            self._debounce.start()

    def current_time(self) -> float:
        return self._cur_time

    def mark_in(self) -> None:
        self._in_time = self._cur_time
        self._sync_marker_bar()
        self.mark_in_requested.emit(self._cur_time)

    def mark_out(self) -> None:
        self._out_time = self._cur_time
        self._sync_marker_bar()
        self.mark_out_requested.emit(self._cur_time)

    def clear_markers(self) -> None:
        self._in_time = None
        self._out_time = None
        self.scrubber.set_range(None, None)

    def _sync_marker_bar(self) -> None:
        dur = self._media.duration if self._media and self._media.duration > 0 else 0.0
        if dur <= 0:
            return
        in_f = (self._in_time / dur) if self._in_time is not None else None
        out_f = (self._out_time / dur) if self._out_time is not None else None
        self.scrubber.set_range(in_f, out_f)

    def seek_to(self, seconds: float) -> None:
        dur = self._media.duration if self._media else 0.0
        self._cur_time = max(0.0, min(dur, seconds)) if dur > 0 else max(0.0, seconds)
        self._update_tc()
        self.time_changed.emit(self._cur_time)
        self.schedule_refresh()

    def seek_relative(self, delta: float) -> None:
        self.seek_to(self._cur_time + delta)

    def _frame_dt(self) -> float:
        if self._media and self._media.video_stream and self._media.video_stream.fps > 1:
            return 1.0 / self._media.video_stream.fps
        return 1.0 / 30.0

    def _update_tc(self) -> None:
        dur = self._media.duration if self._media else 0.0
        self.tc_lbl.setText(f"{format_duration(self._cur_time)} / {format_duration(dur)}")
        self.scrubber.set_pos((self._cur_time / dur) if dur > 0 else 0.0)

    def _on_scrub_frac(self, frac: float) -> None:
        if self._media and self._media.duration > 0:
            self._cur_time = frac * self._media.duration
            self._update_tc()
            self.time_changed.emit(self._cur_time)
            self.schedule_refresh()

    def _on_split_toggled(self, checked: bool) -> None:
        self.split_btn.setText("Split Wipe: ON" if checked else "Split Wipe: OFF")
        self.canvas.set_split_enabled(checked and self.scope_cb.currentData() == "program")

    def _on_scope_changed(self) -> None:
        mode = self.scope_cb.currentData()
        self.canvas.set_split_enabled(self.split_btn.isChecked() and mode == "program")
        labels = {
            "program": "PROCESSED",
            "histogram": "RGB HISTOGRAM",
            "waveform": "PARADE (Y/U/V)",
            "vectorscope": "VECTORSCOPE",
        }
        self.canvas.set_right_label(labels.get(mode, "PROCESSED"))
        self.refresh_preview()

    def _toggle_play(self) -> None:
        if self._playing:
            self._playing = False
            self._play_timer.stop()
            self.play_btn.setText("▶")
        else:
            if not self._media or not self._media.path:
                return
            self._playing = True
            self._play_timer.start()
            self.play_btn.setText("⏸")

    def _tick_play(self) -> None:
        if not self._media or self._media.duration <= 0:
            self._toggle_play()
            return
        start_b = self._in_time if self._in_time is not None else 0.0
        end_b = self._out_time if self._out_time is not None else self._media.duration
        nxt = self._cur_time + 0.45
        if nxt >= end_b:
            if self._loop:
                nxt = start_b
            else:
                self._toggle_play()
                return
        self._cur_time = nxt
        self._update_tc()
        self.refresh_preview()

    def refresh_preview(self) -> None:
        if not self._media or not self._media.path or not self._paths.is_valid:
            return
        self._req_id += 1
        vf = ""
        if self._vf_provider:
            try:
                vf = self._vf_provider()
            except Exception:
                vf = ""
        scope = self.scope_cb.currentData() or "program"
        need_orig = scope == "program" and self.split_btn.isChecked() and bool(vf)
        self.status_lbl.setText("Rendering...")
        w = _MonitorRenderWorker(
            self._paths, self._media.path, self._cur_time, vf, scope, self._req_id, need_orig=need_orig
        )
        w.rendered.connect(self._on_rendered)
        w.finished.connect(lambda worker=w: self._cleanup_worker(worker))
        self._worker = w
        self._active_workers.append(w)
        w.start()

    def _cleanup_worker(self, worker: _MonitorRenderWorker) -> None:
        if worker in self._active_workers:
            self._active_workers.remove(worker)
        if self._worker is worker:
            self._worker = None
        worker.deleteLater()

    def shutdown(self) -> None:
        self._play_timer.stop()
        self._debounce.stop()
        for w in list(self._active_workers):
            if w.isRunning():
                w.wait(2500)
        self._active_workers.clear()

    def _on_rendered(self, orig_b: bytes, proc_b: bytes, req_id: int) -> None:
        if req_id != self._req_id:
            return
        orig_pm = QPixmap()
        proc_pm = QPixmap()
        if orig_b:
            orig_pm.loadFromData(orig_b)
        if proc_b:
            proc_pm.loadFromData(proc_b)
            self._last_proc_bytes = proc_b
        self.canvas.set_frames(orig_pm if not orig_pm.isNull() else None, proc_pm if not proc_pm.isNull() else None)
        self.status_lbl.setText("Live • Drag wipe to compare" if orig_b else "Live")

    def _save_snapshot(self) -> None:
        if not self._last_proc_bytes:
            return
        path, _ = QFileDialog.getSaveFileName(self, "Save Snapshot PNG", "frameforge_snapshot.png", "PNG Image (*.png)")
        if path:
            with open(path, "wb") as fh:
                fh.write(self._last_proc_bytes)
            self.status_lbl.setText(f"Saved {os.path.basename(path)}")

    def _open_ffplay(self) -> None:
        if not self._paths.ffplay or not self._media or not os.path.isfile(self._media.path):
            return
        cmd = [self._paths.ffplay, "-autoexit", "-ss", f"{self._cur_time:.2f}"]
        vf = self._vf_provider() if self._vf_provider else ""
        if vf:
            cmd.extend(["-vf", vf])
        cmd.append(self._media.path)
        kw = {"creationflags": CREATE_NO_WINDOW} if os.name == "nt" else {}
        subprocess.Popen(cmd, **kw)
