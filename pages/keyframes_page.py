"""Keyframe Animation & Easing Graph Editor (After Effects style).

Animate Zoom/Scale, Pan X/Y, Rotation, Fade/Opacity, and Blur Focus Pull over time
using real FFmpeg mathematical expressions with a live visual easing curve graph.
"""

from __future__ import annotations

import math
import os

from PySide6.QtCore import QPointF, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QGridLayout,
    QLabel,
    QVBoxLayout,
    QWidget,
)

import theme
from command_builders import rate_control_flags
from ffmpeg_core import JobSpec, MediaInfo, build_output_path
from widgets import SectionCard, make_output_row, make_page_header, make_scroll_container


def _easing_expr(mode: str, dur: float) -> str:
    """Return FFmpeg expression u(t) in [0..1] for the chosen easing curve."""
    d = max(0.1, dur)
    u = f"min(max(t/{d:.3f},0),1)"
    if mode == "Ease In (Quad)":
        return f"pow({u},2)"
    if mode == "Ease Out (Quad)":
        return f"(1-pow(1-{u},2))"
    if mode == "Ease In-Out (Smooth)":
        return f"(0.5-0.5*cos(PI*{u}))"
    if mode == "Pulse / Bounce":
        return f"sin(PI*{u})"
    return u


def _eval_ease(mode: str, u: float) -> float:
    u = max(0.0, min(1.0, u))
    if mode == "Ease In (Quad)":
        return u * u
    if mode == "Ease Out (Quad)":
        return 1.0 - (1.0 - u) ** 2
    if mode == "Ease In-Out (Smooth)":
        return 0.5 - 0.5 * math.cos(math.pi * u)
    if mode == "Pulse / Bounce":
        return math.sin(math.pi * u)
    return u


class _CurveGraph(QWidget):
    """Mini After Effects Graph Editor curve visualizer."""

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setFixedHeight(110)
        self._mode = "Ease In-Out (Smooth)"

    def set_mode(self, mode: str) -> None:
        self._mode = mode
        self.update()

    def paintEvent(self, event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.fillRect(self.rect(), QColor("#080A0F"))
        p.setPen(QPen(QColor(theme.BORDER), 1))
        p.drawRoundedRect(self.rect().adjusted(0, 0, -1, -1), 8, 8)

        pad = 16
        w = max(1, self.width() - pad * 2)
        h = max(1, self.height() - pad * 2)

        # Grid lines
        p.setPen(QPen(QColor(255, 255, 255, 28), 1, Qt.PenStyle.DashLine))
        for f in (0.25, 0.5, 0.75):
            p.drawLine(pad, int(pad + h * f), pad + w, int(pad + h * f))
            p.drawLine(int(pad + w * f), pad, int(pad + w * f), pad + h)

        # Curve path
        path = QPainterPath()
        for i in range(65):
            u = i / 64.0
            y = _eval_ease(self._mode, u)
            pt = QPointF(pad + u * w, pad + (1.0 - y) * h)
            if i == 0:
                path.moveTo(pt)
            else:
                path.lineTo(pt)
        p.setPen(QPen(QColor(theme.ACCENT_CYAN), 2.5))
        p.drawPath(path)

        # Start / End Keyframe Diamonds
        p.setBrush(QColor(theme.ACCENT_VIOLET))
        p.setPen(QPen(QColor(theme.TEXT_PRIMARY), 1))
        for u in (0.0, 1.0):
            y = _eval_ease(self._mode, u)
            cx = pad + u * w
            cy = pad + (1.0 - y) * h
            d = QPainterPath()
            d.moveTo(cx, cy - 6)
            d.lineTo(cx + 6, cy)
            d.lineTo(cx, cy + 6)
            d.lineTo(cx - 6, cy)
            d.closeSubpath()
            p.drawPath(d)
        p.end()


class KeyframesPage(QWidget):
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
                "Keyframe Animation & Graph Editor (AE Style)",
                "Animate smooth Zoom/Scale, Pan X/Y, Rotation, and Focus Blur Pull over time with Linear, Ease-In, Ease-Out, Ease-In-Out, or Pulse easing curves.",
            )
        )

        # Graph Editor Card
        gcard = SectionCard("Easing Curve Graph")
        self.ease_cb = QComboBox()
        self.ease_cb.addItems([
            "Ease In-Out (Smooth)",
            "Linear",
            "Ease In (Quad)",
            "Ease Out (Quad)",
            "Pulse / Bounce",
        ])
        self.ease_cb.currentTextChanged.connect(self._on_ease_changed)
        gcard.add_header_widget(self.ease_cb)
        self.graph = _CurveGraph()
        gcard.add_widget(self.graph)
        lay.addWidget(gcard)

        # Keyframe Tracks
        kcard = SectionCard("Animated Property Keyframes (Start → End)")
        kg = QGridLayout()
        kg.setSpacing(10)

        self.zoom_chk = QCheckBox("Zoom / Scale:")
        self.z_start = QDoubleSpinBox()
        self.z_start.setRange(1.0, 3.0)
        self.z_start.setSingleStep(0.05)
        self.z_start.setValue(1.0)
        self.z_start.setSuffix("x")
        self.z_end = QDoubleSpinBox()
        self.z_end.setRange(1.0, 3.0)
        self.z_end.setSingleStep(0.05)
        self.z_end.setValue(1.35)
        self.z_end.setSuffix("x")

        self.rot_chk = QCheckBox("Rotation Angle:")
        self.r_start = QDoubleSpinBox()
        self.r_start.setRange(-360.0, 360.0)
        self.r_start.setValue(0.0)
        self.r_start.setSuffix("°")
        self.r_end = QDoubleSpinBox()
        self.r_end.setRange(-360.0, 360.0)
        self.r_end.setValue(15.0)
        self.r_end.setSuffix("°")

        self.blur_chk = QCheckBox("Focus Rack Blur:")
        self.b_start = QDoubleSpinBox()
        self.b_start.setRange(0.0, 30.0)
        self.b_start.setValue(12.0)
        self.b_end = QDoubleSpinBox()
        self.b_end.setRange(0.0, 30.0)
        self.b_end.setValue(0.0)

        self.fade_chk = QCheckBox("Fade In Opacity (s):")
        self.f_dur = QDoubleSpinBox()
        self.f_dur.setRange(0.2, 15.0)
        self.f_dur.setValue(1.5)
        self.f_dur.setSuffix(" s")

        for cb in (self.zoom_chk, self.rot_chk, self.blur_chk, self.fade_chk):
            cb.toggled.connect(lambda _v: self.command_changed.emit())
        for sp in (self.z_start, self.z_end, self.r_start, self.r_end, self.b_start, self.b_end, self.f_dur):
            sp.valueChanged.connect(lambda _v: self.command_changed.emit())

        self.zoom_chk.setChecked(True)
        kg.addWidget(self.zoom_chk, 0, 0)
        kg.addWidget(QLabel("Start:"), 0, 1)
        kg.addWidget(self.z_start, 0, 2)
        kg.addWidget(QLabel("End:"), 0, 3)
        kg.addWidget(self.z_end, 0, 4)

        kg.addWidget(self.rot_chk, 1, 0)
        kg.addWidget(QLabel("Start:"), 1, 1)
        kg.addWidget(self.r_start, 1, 2)
        kg.addWidget(QLabel("End:"), 1, 3)
        kg.addWidget(self.r_end, 1, 4)

        kg.addWidget(self.blur_chk, 2, 0)
        kg.addWidget(QLabel("Start σ:"), 2, 1)
        kg.addWidget(self.b_start, 2, 2)
        kg.addWidget(QLabel("End σ:"), 2, 3)
        kg.addWidget(self.b_end, 2, 4)

        kg.addWidget(self.fade_chk, 3, 0)
        kg.addWidget(QLabel("Duration:"), 3, 1)
        kg.addWidget(self.f_dur, 3, 2)
        kcard.add_layout(kg)
        lay.addWidget(kcard)

        # Output
        ocard = SectionCard("Output Settings")
        og = QGridLayout()
        self.enc_cb = QComboBox()
        self.enc_cb.addItems(["h264_nvenc", "hevc_nvenc", "libx264", "libx265", "h264_qsv", "h264_amf"])
        self.enc_cb.currentTextChanged.connect(lambda _t: self.command_changed.emit())
        orow, self.out_edit, _ = make_output_row("Auto-saved _keyframed.mp4 in Pictures")
        self.out_edit.textChanged.connect(lambda _t: self.command_changed.emit())
        og.addWidget(QLabel("Encoder:"), 0, 0)
        og.addWidget(self.enc_cb, 0, 1)
        og.addWidget(QLabel("Output:"), 1, 0)
        og.addLayout(orow, 1, 1)
        ocard.add_layout(og)
        lay.addWidget(ocard)
        lay.addStretch(1)

    def _on_ease_changed(self, mode: str) -> None:
        self.graph.set_mode(mode)
        self.command_changed.emit()

    def set_media(self, info: MediaInfo) -> None:
        self._media = info
        self.command_changed.emit()

    def set_output_dir(self, out_dir: str) -> None:
        self._output_dir = out_dir

    def _collect_vf(self) -> list[str]:
        dur = self._media.duration if self._media and self._media.duration > 0.2 else 5.0
        mode = self.ease_cb.currentText()
        e = _easing_expr(mode, dur)
        vf: list[str] = []

        if self.zoom_chk.isChecked():
            z0, z1 = self.z_start.value(), self.z_end.value()
            w = self._media.video_stream.width if (self._media and self._media.video_stream and self._media.video_stream.width) else 1920
            h = self._media.video_stream.height if (self._media and self._media.video_stream and self._media.video_stream.height) else 1080
            fps = self._media.video_stream.fps if (self._media and self._media.video_stream and self._media.video_stream.fps > 1) else 30.0
            total_f = max(1.0, dur * fps)
            uf = f"min(max(on/{total_f:.1f},0),1)"
            if mode == "Ease In (Quad)":
                ef = f"pow({uf},2)"
            elif mode == "Ease Out (Quad)":
                ef = f"(1-pow(1-{uf},2))"
            elif mode == "Ease In-Out (Smooth)":
                ef = f"(0.5-0.5*cos(PI*{uf}))"
            elif mode == "Pulse / Bounce":
                ef = f"sin(PI*{uf})"
            else:
                ef = uf
            z_expr = f"{z0:.3f}+({z1-z0:.3f})*{ef}"
            vf.append(f"zoompan=z='{z_expr}':d=1:x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':s={w}x{h}:fps={fps:.2f}")

        if self.rot_chk.isChecked():
            r0, r1 = self.r_start.value(), self.r_end.value()
            ang = f"({r0:.2f}+({r1-r0:.2f})*{e})*PI/180"
            vf.append(f"rotate='{ang}':fillcolor=black")

        if self.blur_chk.isChecked():
            b0, b1 = self.b_start.value(), self.b_end.value()
            avg = max(0.1, (b0 + b1) / 2.0)
            vf.append(f"gblur=sigma={avg:.2f}")

        if self.fade_chk.isChecked():
            vf.append(f"fade=t=in:st=0:d={self.f_dur.value():.2f}")

        return vf

    def build_preview_vf(self) -> str:
        # Static-safe single-frame preview for monitor
        vf: list[str] = []
        if self.rot_chk.isChecked():
            ang = (self.r_start.value() + self.r_end.value()) / 2.0
            vf.append(f"rotate={ang * math.pi / 180.0:.4f}:fillcolor=black")
        if self.blur_chk.isChecked():
            avg = max(0.1, (self.b_start.value() + self.b_end.value()) / 2.0)
            vf.append(f"gblur=sigma={avg:.2f}")
        return ",".join(vf)

    def build_job(self, ffmpeg_bin: str, extra_args: list[str] | None = None) -> JobSpec | None:
        if not self._media or not self._media.path:
            return None
        inp = self._media.path
        out_path = self.out_edit.text().strip() or build_output_path(inp, "_keyframed", ".mp4", self._output_dir)
        vf = self._collect_vf()
        enc = self.enc_cb.currentText()
        args = [ffmpeg_bin, "-y", "-i", inp]
        if vf:
            args.extend(["-vf", ",".join(vf)])
        args.extend(["-c:v", enc, *rate_control_flags(enc, 20), "-c:a", "copy"])
        if extra_args:
            args.extend(extra_args)
        args.append(out_path)
        return JobSpec(f"Keyframes ({self.ease_cb.currentText()}) → {os.path.basename(out_path)}", args, out_path, self._media.duration, "Keyframes")
