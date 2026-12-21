"""Reusable modern studio widgets: SectionCard, StatCard, BadgePill, DropZone,
DynamicOptionsWidget (auto-builds Qt forms for ANY of FFmpeg's 4,012+ AVOptions),
and the collapsible CommandDock.
"""

from __future__ import annotations

import os
from typing import Any

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor, QDragEnterEvent, QDropEvent
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QFileDialog,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

import theme
from ffmpeg_core import AVOptionDef, format_command_preview


def make_page_header(title: str, subtitle: str, right_widget: QWidget | None = None) -> QWidget:
    w = QWidget()
    lay = QHBoxLayout(w)
    lay.setContentsMargins(0, 0, 0, 6)
    col = QVBoxLayout()
    col.setSpacing(2)
    t = QLabel(title)
    t.setObjectName("PageTitle")
    s = QLabel(subtitle)
    s.setObjectName("PageSubtitle")
    s.setWordWrap(True)
    col.addWidget(t)
    col.addWidget(s)
    lay.addLayout(col, 1)
    if right_widget is not None:
        lay.addWidget(right_widget, 0, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
    return w


def make_scroll_container() -> tuple[QScrollArea, QWidget, QVBoxLayout]:
    scroll = QScrollArea()
    scroll.setWidgetResizable(True)
    scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
    inner = QWidget()
    layout = QVBoxLayout(inner)
    layout.setContentsMargins(24, 20, 24, 24)
    layout.setSpacing(14)
    scroll.setWidget(inner)
    return scroll, inner, layout


class SectionCard(QFrame):
    """Elevated dark card panel with optional title, subtitle, and right header slot."""

    def __init__(self, title: str = "", subtitle: str = "", parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("Card")
        self.main_layout = QVBoxLayout(self)
        self.main_layout.setContentsMargins(16, 14, 16, 14)
        self.main_layout.setSpacing(10)

        self.header_layout: QHBoxLayout | None = None
        if title or subtitle:
            self.header_layout = QHBoxLayout()
            self.header_layout.setContentsMargins(0, 0, 0, 2)
            tcol = QVBoxLayout()
            tcol.setSpacing(1)
            if title:
                lbl = QLabel(title)
                lbl.setObjectName("CardTitle")
                tcol.addWidget(lbl)
            if subtitle:
                sub = QLabel(subtitle)
                sub.setObjectName("TinyLabel")
                sub.setWordWrap(True)
                tcol.addWidget(sub)
            self.header_layout.addLayout(tcol, 1)
            self.main_layout.addLayout(self.header_layout)

    def add_header_widget(self, w: QWidget) -> None:
        if self.header_layout is not None:
            self.header_layout.addWidget(w)

    def add_widget(self, w: QWidget, stretch: int = 0) -> None:
        self.main_layout.addWidget(w, stretch)

    def add_layout(self, l, stretch: int = 0) -> None:
        self.main_layout.addLayout(l, stretch)


class StatCard(QFrame):
    def __init__(self, label: str, value: str = "0", accent: str = theme.ACCENT_CYAN, parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("SubCard")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(14, 10, 14, 10)
        lay.setSpacing(2)
        self.val_lbl = QLabel(value)
        self.val_lbl.setStyleSheet(f"font-size: 20px; font-weight: 800; color: {accent};")
        self.lbl = QLabel(label)
        self.lbl.setObjectName("TinyLabel")
        lay.addWidget(self.val_lbl)
        lay.addWidget(self.lbl)

    def set_value(self, text: str) -> None:
        self.val_lbl.setText(text)


class BadgePill(QLabel):
    def __init__(self, text: str, color: str = theme.ACCENT_CYAN, parent=None) -> None:
        super().__init__(text, parent)
        self.set_tone(text, color)

    def set_tone(self, text: str, color: str) -> None:
        self.setText(text)
        qc = QColor(color)
        r, g, b = qc.red(), qc.green(), qc.blue()
        self.setStyleSheet(
            f"background-color: rgba({r}, {g}, {b}, 36); color: {color}; "
            f"border: 1px solid rgba({r}, {g}, {b}, 115); "
            f"border-radius: 10px; padding: 3px 10px; font-size: 11px; font-weight: 600;"
        )


class DropZone(QFrame):
    """Drag-and-drop media picker."""

    file_dropped = Signal(str)

    def __init__(
        self,
        title: str = "Drop any video, audio, or image file here",
        subtitle: str = "MP4 · MKV · MOV · WebM · AVI · FLAC · MP3 · WAV · HDR10 · 400+ formats supported",
        parent=None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("DropZone")
        self.setAcceptDrops(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setMinimumHeight(112)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(20, 20, 20, 20)
        lay.setSpacing(6)
        lay.setAlignment(Qt.AlignmentFlag.AlignCenter)

        self.title_lbl = QLabel(title)
        self.title_lbl.setStyleSheet(f"font-size: 15px; font-weight: 700; color: {theme.TEXT_PRIMARY};")
        self.title_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.sub_lbl = QLabel(subtitle)
        self.sub_lbl.setObjectName("MutedLabel")
        self.sub_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)

        btn_row = QHBoxLayout()
        btn_row.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.browse_btn = QPushButton("Browse Media File")
        self.browse_btn.setObjectName("AccentBtn")
        self.browse_btn.clicked.connect(self._browse)
        btn_row.addWidget(self.browse_btn)

        lay.addWidget(self.title_lbl)
        lay.addWidget(self.sub_lbl)
        lay.addLayout(btn_row)

    def _browse(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self,
            "Open Media File",
            "",
            "All Media (*.*);;Video (*.mp4 *.mkv *.mov *.avi *.webm *.flv *.ts *.m2ts *.wmv *.mxf);;Audio (*.mp3 *.wav *.flac *.aac *.m4a *.opus *.ogg *.ac3);;Images (*.png *.jpg *.jpeg *.webp *.avif *.jxl)",
        )
        if path:
            self.file_dropped.emit(path)

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._browse()

    def dragEnterEvent(self, event: QDragEnterEvent) -> None:
        if event.mimeData().hasUrls():
            event.acceptProposedAction()
            self.setProperty("dragActive", True)
            self.style().unpolish(self)
            self.style().polish(self)

    def dragLeaveEvent(self, event) -> None:
        self.setProperty("dragActive", False)
        self.style().unpolish(self)
        self.style().polish(self)

    def dropEvent(self, event: QDropEvent) -> None:
        self.setProperty("dragActive", False)
        self.style().unpolish(self)
        self.style().polish(self)
        urls = event.mimeData().urls()
        if urls:
            local = urls[0].toLocalFile()
            if local and os.path.isfile(local):
                self.file_dropped.emit(local)


class DynamicOptionsWidget(QWidget):
    """Generates interactive Qt controls for ANY list of FFmpeg AVOptionDef entries.

    Tracks only options modified away from empty/default so generated FFmpeg flags
    and filter strings remain super clean.
    """

    options_changed = Signal()

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._outer = QVBoxLayout(self)
        self._outer.setContentsMargins(0, 0, 0, 0)
        self._outer.setSpacing(6)
        self._controls: list[tuple[AVOptionDef, QCheckBox, QWidget]] = []
        self._options: list[AVOptionDef] = []

        self._form_host = QWidget()
        self._form = QFormLayout(self._form_host)
        self._form.setContentsMargins(4, 4, 4, 4)
        self._form.setSpacing(8)
        self._form.setLabelAlignment(Qt.AlignmentFlag.AlignLeft)
        self._outer.addWidget(self._form_host)

    def set_options(self, options: list[AVOptionDef], filter_text: str = "") -> None:
        self._options = options
        self._rebuild(filter_text)

    def filter_options(self, text: str) -> None:
        ft = text.strip().lower()
        for opt, cb, widget in self._controls:
            show = not ft or ft in opt.name.lower() or ft in opt.description.lower()
            cb.setVisible(show)
            widget.setVisible(show)

    def _rebuild(self, filter_text: str = "") -> None:
        while self._form.rowCount() > 0:
            self._form.removeRow(0)
        self._controls.clear()

        if not self._options:
            lbl = QLabel("No configurable AVOptions reported for this item.")
            lbl.setObjectName("MutedLabel")
            self._form.addRow(lbl)
            return

        ft = filter_text.strip().lower()
        for opt in self._options:
            cb = QCheckBox(opt.name)
            cb.setToolTip(f"{opt.description}\nType: {opt.opt_type}" + (f" | Default: {opt.default}" if opt.default else ""))
            cb.setStyleSheet(f"font-family: 'Cascadia Code', Consolas, monospace; font-size: 12px; color: {theme.TEXT_PRIMARY};")

            widget = self._make_editor(opt)
            widget.setEnabled(False)
            cb.toggled.connect(widget.setEnabled)
            cb.toggled.connect(lambda _v: self.options_changed.emit())

            # Right side: editor + compact description
            right = QWidget()
            rlay = QVBoxLayout(right)
            rlay.setContentsMargins(0, 0, 0, 0)
            rlay.setSpacing(2)
            rlay.addWidget(widget)
            desc = opt.description
            if len(desc) > 120:
                desc = desc[:117] + "..."
            meta_bits = [opt.opt_type]
            if opt.default:
                meta_bits.append(f"default={opt.default}")
            if opt.min_val and opt.max_val:
                meta_bits.append(f"{opt.min_val}..{opt.max_val}")
            d_lbl = QLabel(f"{desc}  [{' | '.join(meta_bits)}]")
            d_lbl.setObjectName("TinyLabel")
            d_lbl.setWordWrap(True)
            rlay.addWidget(d_lbl)

            self._form.addRow(cb, right)
            self._controls.append((opt, cb, widget))
            if ft and ft not in opt.name.lower() and ft not in opt.description.lower():
                cb.setVisible(False)
                right.setVisible(False)

    def _make_editor(self, opt: AVOptionDef) -> QWidget:
        t = opt.opt_type.lower()
        if opt.choices:
            combo = QComboBox()
            for val_name, val_desc in opt.choices:
                label = f"{val_name}  —  {val_desc}" if val_desc else val_name
                combo.addItem(label, val_name)
            if opt.default:
                idx = combo.findData(opt.default)
                if idx >= 0:
                    combo.setCurrentIndex(idx)
            combo.currentIndexChanged.connect(lambda _i: self.options_changed.emit())
            return combo

        if t in ("boolean", "bool"):
            chk = QCheckBox("Enable (1)")
            if opt.default.lower() in ("true", "1"):
                chk.setChecked(True)
            chk.toggled.connect(lambda _v: self.options_changed.emit())
            return chk

        if t in ("int", "int64"):
            sp = QSpinBox()
            sp.setRange(-2_147_483_647, 2_147_483_647)
            try:
                if opt.min_val and opt.min_val not in ("I64_MIN", "INT_MIN", "FLT_MIN", "-DBL_MAX"):
                    mn = int(float(opt.min_val))
                    sp.setMinimum(max(-2_147_483_647, mn))
            except ValueError:
                pass
            try:
                if opt.max_val and opt.max_val not in ("I64_MAX", "INT_MAX", "UINT32_MAX", "FLT_MAX", "DBL_MAX"):
                    mx = int(float(opt.max_val))
                    sp.setMaximum(min(2_147_483_647, mx))
            except ValueError:
                pass
            try:
                if opt.default and re.fullmatch(r"-?\d+", opt.default):
                    sp.setValue(max(sp.minimum(), min(sp.maximum(), int(opt.default))))
            except Exception:
                pass
            sp.valueChanged.connect(lambda _v: self.options_changed.emit())
            return sp

        if t in ("float", "double"):
            dsp = QDoubleSpinBox()
            dsp.setDecimals(3)
            dsp.setRange(-1_000_000.0, 1_000_000.0)
            dsp.setSingleStep(0.1)
            try:
                if opt.default:
                    dsp.setValue(float(opt.default))
            except ValueError:
                pass
            dsp.valueChanged.connect(lambda _v: self.options_changed.emit())
            return dsp

        le = QLineEdit()
        if opt.default:
            le.setPlaceholderText(f"Default: {opt.default}")
        else:
            le.setPlaceholderText(f"Enter {opt.opt_type} value...")
        le.textChanged.connect(lambda _t: self.options_changed.emit())
        return le

    def get_values(self) -> dict[str, str]:
        """Return {option_name: value_str} for every checked option."""
        values: dict[str, str] = {}
        for opt, cb, widget in self._controls:
            if not cb.isChecked():
                continue
            if isinstance(widget, QComboBox):
                values[opt.name] = str(widget.currentData())
            elif isinstance(widget, QCheckBox):
                values[opt.name] = "1" if widget.isChecked() else "0"
            elif isinstance(widget, QSpinBox):
                values[opt.name] = str(widget.value())
            elif isinstance(widget, QDoubleSpinBox):
                values[opt.name] = f"{widget.value():.3f}".rstrip("0").rstrip(".") or "0"
            elif isinstance(widget, QLineEdit):
                txt = widget.text().strip()
                if txt:
                    values[opt.name] = txt
        return values

    def to_filter_args(self) -> str:
        vals = self.get_values()
        if not vals:
            return ""
        parts = []
        for k, v in vals.items():
            # Escape colons inside filter values
            safe_v = v.replace("\\", "\\\\").replace(":", "\\:")
            parts.append(f"{k}={safe_v}")
        return ":".join(parts)

    def to_cli_flags(self) -> list[str]:
        flags: list[str] = []
        for k, v in self.get_values().items():
            flags.extend([f"-{k}", v])
        return flags

    def clear_checks(self) -> None:
        for _opt, cb, _w in self._controls:
            cb.setChecked(False)
        self.options_changed.emit()


import re  # noqa: E402


class CommandDock(QFrame):
    """Collapsible live FFmpeg command preview + extra args + Queue/Run CTAs."""

    run_clicked = Signal()
    queue_clicked = Signal()
    extra_args_changed = Signal()

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("CommandDock")
        self._current_args: list[str] = []

        outer = QVBoxLayout(self)
        outer.setContentsMargins(16, 8, 16, 10)
        outer.setSpacing(6)

        # Top strip
        top = QHBoxLayout()
        top.setSpacing(10)

        self.toggle_btn = QPushButton("Command Preview  ▾")
        self.toggle_btn.setCheckable(True)
        self.toggle_btn.setChecked(False)
        self.toggle_btn.setStyleSheet(
            f"background: transparent; border: none; color: {theme.TEXT_SECONDARY}; font-weight: 600; padding: 4px 6px;"
        )
        self.toggle_btn.toggled.connect(self._toggle_drawer)

        self.summary_lbl = QLineEdit()
        self.summary_lbl.setObjectName("CodeLine")
        self.summary_lbl.setReadOnly(True)
        self.summary_lbl.setPlaceholderText("Live FFmpeg command will appear here...")

        self.copy_btn = QPushButton("Copy")
        self.copy_btn.clicked.connect(self._copy)

        self.queue_btn = QPushButton("+ Add to Queue")
        self.queue_btn.setObjectName("AccentBtn")
        self.queue_btn.clicked.connect(self.queue_clicked.emit)

        self.run_btn = QPushButton("▶  Run Now")
        self.run_btn.setObjectName("PrimaryBtn")
        self.run_btn.clicked.connect(self.run_clicked.emit)

        top.addWidget(self.toggle_btn)
        top.addWidget(self.summary_lbl, 1)
        top.addWidget(self.copy_btn)
        top.addWidget(self.queue_btn)
        top.addWidget(self.run_btn)
        outer.addLayout(top)

        # Collapsible expanded drawer
        self.drawer = QWidget()
        self.drawer.setVisible(False)
        dlay = QVBoxLayout(self.drawer)
        dlay.setContentsMargins(0, 2, 0, 0)
        dlay.setSpacing(6)

        self.full_cmd = QPlainTextEdit()
        self.full_cmd.setObjectName("CodeBox")
        self.full_cmd.setReadOnly(True)
        self.full_cmd.setMaximumHeight(68)
        dlay.addWidget(self.full_cmd)

        extra_row = QHBoxLayout()
        elbl = QLabel("Extra Raw FFmpeg Flags:")
        elbl.setObjectName("MutedLabel")
        self.extra_edit = QLineEdit()
        self.extra_edit.setObjectName("CodeLine")
        self.extra_edit.setPlaceholderText("e.g. -movflags +faststart -threads 8 -map_metadata 0")
        self.extra_edit.textChanged.connect(lambda _t: self.extra_args_changed.emit())
        extra_row.addWidget(elbl)
        extra_row.addWidget(self.extra_edit, 1)
        dlay.addLayout(extra_row)
        outer.addWidget(self.drawer)

    def _toggle_drawer(self, expanded: bool) -> None:
        self.drawer.setVisible(expanded)
        self.toggle_btn.setText("Command Preview  ▴" if expanded else "Command Preview  ▾")

    def set_command(self, args: list[str]) -> None:
        self._current_args = list(args)
        preview = format_command_preview(args) if args else ""
        self.summary_lbl.setText(preview)
        self.full_cmd.setPlainText(preview)

    def extra_args_text(self) -> str:
        return self.extra_edit.text().strip()

    def _copy(self) -> None:
        from PySide6.QtWidgets import QApplication
        QApplication.clipboard().setText(format_command_preview(self._current_args))
        self.copy_btn.setText("Copied ✓")
        from PySide6.QtCore import QTimer
        QTimer.singleShot(1400, lambda: self.copy_btn.setText("Copy"))


def make_output_row(default_placeholder: str = "Auto-generated next to input file") -> tuple[QHBoxLayout, QLineEdit, QPushButton]:
    row = QHBoxLayout()
    edit = QLineEdit()
    edit.setPlaceholderText(default_placeholder)
    btn = QPushButton("Save As...")
    btn.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)

    def _pick() -> None:
        path, _ = QFileDialog.getSaveFileName(btn, "Choose Output File", edit.text() or "")
        if path:
            edit.setText(path)

    btn.clicked.connect(_pick)
    row.addWidget(edit, 1)
    row.addWidget(btn)
    return row, edit, btn
