"""Trim, Cut, Split & Merge page — lossless stream-copy trim, frame-accurate cut,
segment splitting, and multi-clip concatenation.
"""

from __future__ import annotations

import os
import tempfile

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFileDialog,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QPushButton,
    QRadioButton,
    QSlider,
    QSpinBox,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from command_builders import build_merge_command, build_split_command, build_trim_command
from ffmpeg_core import FFmpegPaths, JobSpec, MediaInfo, format_duration
from widgets import SectionCard, make_output_row, make_page_header, make_scroll_container


class TrimPage(QWidget):
    command_changed = Signal()

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._media: MediaInfo | None = None
        self._paths = FFmpegPaths()
        self._output_dir = ""

        scroll, _inner, lay = make_scroll_container()
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(scroll)

        lay.addWidget(
            make_page_header(
                "Trim, Cut, Split & Merge",
                "Instant lossless cuts (-c copy), frame-accurate trims, equal-length splitting, and multi-clip concatenation.",
            )
        )

        self.tabs = QTabWidget()
        self.tabs.currentChanged.connect(lambda _i: self.command_changed.emit())

        # --- Tab 1: Trim / Cut ---
        trim_tab = QWidget()
        tl = QVBoxLayout(trim_tab)
        tl.setContentsMargins(14, 14, 14, 14)
        tl.setSpacing(12)

        tcard = SectionCard("Clip Range", "Press I / O (or use [ IN / OUT ] on the Program Monitor above) to mark range visually, drag sliders, or type exact timestamps.")
        grid = QGridLayout()
        grid.setSpacing(10)

        self.start_edit = QLineEdit("00:00:00")
        self.start_edit.textChanged.connect(lambda _t: self.command_changed.emit())
        self.start_slider = QSlider(Qt.Orientation.Horizontal)
        self.start_slider.setRange(0, 1000)
        self.start_slider.valueChanged.connect(self._on_start_slider)

        self.end_edit = QLineEdit("00:01:00")
        self.end_edit.textChanged.connect(lambda _t: self.command_changed.emit())
        self.end_slider = QSlider(Qt.Orientation.Horizontal)
        self.end_slider.setRange(0, 1000)
        self.end_slider.setValue(1000)
        self.end_slider.valueChanged.connect(self._on_end_slider)

        grid.addWidget(QLabel("Start Time:"), 0, 0)
        grid.addWidget(self.start_edit, 0, 1)
        grid.addWidget(self.start_slider, 0, 2)
        grid.addWidget(QLabel("End Time:"), 1, 0)
        grid.addWidget(self.end_edit, 1, 1)
        grid.addWidget(self.end_slider, 1, 2)
        grid.setColumnStretch(2, 1)
        tcard.add_layout(grid)
        tl.addWidget(tcard)

        mode_card = SectionCard("Cut Accuracy Mode")
        self.lossless_rb = QRadioButton("Instant Lossless Trim (-c copy — super fast, snaps to nearest keyframe)")
        self.lossless_rb.setChecked(True)
        self.lossless_rb.toggled.connect(lambda _v: self.command_changed.emit())
        self.accurate_rb = QRadioButton("Frame-Accurate Cut (re-encodes video for exact frame cut)")
        self.accurate_rb.toggled.connect(lambda _v: self.command_changed.emit())

        acc_row = QHBoxLayout()
        acc_row.addWidget(QLabel("Re-encode Encoder:"))
        self.acc_enc_cb = QComboBox()
        self.acc_enc_cb.addItems(["libx264", "h264_nvenc", "hevc_nvenc", "libx265", "h264_qsv", "h264_amf"])
        self.acc_enc_cb.currentTextChanged.connect(lambda _t: self.command_changed.emit())
        acc_row.addWidget(self.acc_enc_cb)
        acc_row.addWidget(QLabel("CRF / CQ:"))
        self.acc_crf = QSpinBox()
        self.acc_crf.setRange(0, 51)
        self.acc_crf.setValue(18)
        self.acc_crf.valueChanged.connect(lambda _v: self.command_changed.emit())
        acc_row.addWidget(self.acc_crf)
        acc_row.addStretch(1)

        mode_card.add_widget(self.lossless_rb)
        mode_card.add_widget(self.accurate_rb)
        mode_card.add_layout(acc_row)
        tl.addWidget(mode_card)

        out_card = SectionCard("Output File")
        orow, self.trim_out_edit, _ = make_output_row("Auto-generated _trimmed file")
        self.trim_out_edit.textChanged.connect(lambda _t: self.command_changed.emit())
        out_card.add_layout(orow)
        tl.addWidget(out_card)
        tl.addStretch(1)
        self.tabs.addTab(trim_tab, "Trim & Cut")

        # --- Tab 2: Split ---
        split_tab = QWidget()
        sl = QVBoxLayout(split_tab)
        sl.setContentsMargins(14, 14, 14, 14)
        sl.setSpacing(12)
        scard = SectionCard("Split Video Into Equal Chunks", "Uses FFmpeg's segment muxer for instant lossless splitting.")
        sgrid = QGridLayout()
        self.seg_sec = QSpinBox()
        self.seg_sec.setRange(5, 86400)
        self.seg_sec.setValue(600)
        self.seg_sec.setSuffix(" seconds")
        self.seg_sec.valueChanged.connect(lambda _v: self.command_changed.emit())
        self.seg_reset = QCheckBox("Reset timestamps on each part (-reset_timestamps 1)")
        self.seg_reset.setChecked(True)
        self.seg_reset.toggled.connect(lambda _v: self.command_changed.emit())
        sgrid.addWidget(QLabel("Chunk Length:"), 0, 0)
        sgrid.addWidget(self.seg_sec, 0, 1)
        sgrid.addWidget(self.seg_reset, 1, 0, 1, 2)
        scard.add_layout(sgrid)
        sl.addWidget(scard)
        sl.addStretch(1)
        self.tabs.addTab(split_tab, "Split into Parts")

        # --- Tab 3: Merge / Concat ---
        merge_tab = QWidget()
        ml = QVBoxLayout(merge_tab)
        ml.setContentsMargins(14, 14, 14, 14)
        ml.setSpacing(12)
        mcard = SectionCard("Concatenate / Merge Clips", "Add multiple clips of matching codec/resolution for instant lossless merge.")
        self.merge_list = QListWidget()
        self.merge_list.setMinimumHeight(180)
        mbtns = QHBoxLayout()
        add_btn = QPushButton("+ Add Clips")
        add_btn.setObjectName("AccentBtn")
        add_btn.clicked.connect(self._add_merge_clips)
        up_btn = QPushButton("Move Up")
        up_btn.clicked.connect(lambda: self._move_item(-1))
        dn_btn = QPushButton("Move Down")
        dn_btn.clicked.connect(lambda: self._move_item(1))
        rm_btn = QPushButton("Remove")
        rm_btn.clicked.connect(self._remove_item)
        clr_btn = QPushButton("Clear")
        clr_btn.clicked.connect(lambda: (self.merge_list.clear(), self.command_changed.emit()))
        for b in (add_btn, up_btn, dn_btn, rm_btn, clr_btn):
            mbtns.addWidget(b)
        mbtns.addStretch(1)
        mcard.add_widget(self.merge_list)
        mcard.add_layout(mbtns)

        mrow, self.merge_out_edit, _ = make_output_row("Auto-generated _merged.mp4")
        self.merge_out_edit.textChanged.connect(lambda _t: self.command_changed.emit())
        mcard.add_layout(mrow)
        ml.addWidget(mcard)
        ml.addStretch(1)
        self.tabs.addTab(merge_tab, "Merge Clips")

        lay.addWidget(self.tabs, 1)

    def set_paths(self, paths: FFmpegPaths) -> None:
        self._paths = paths

    def set_media(self, info: MediaInfo) -> None:
        self._media = info
        if info.duration > 0:
            self.start_edit.setText("00:00:00")
            self.end_edit.setText(format_duration(info.duration))
            self.start_slider.blockSignals(True)
            self.end_slider.blockSignals(True)
            self.start_slider.setValue(0)
            self.end_slider.setValue(1000)
            self.start_slider.blockSignals(False)
            self.end_slider.blockSignals(False)
        self.command_changed.emit()

    def set_output_dir(self, out_dir: str) -> None:
        self._output_dir = out_dir

    def _on_start_slider(self, val: int) -> None:
        if self._media and self._media.duration > 0:
            sec = (val / 1000.0) * self._media.duration
            self.start_edit.setText(format_duration(sec))

    def _on_end_slider(self, val: int) -> None:
        if self._media and self._media.duration > 0:
            sec = (val / 1000.0) * self._media.duration
            self.end_edit.setText(format_duration(sec))

    def _add_merge_clips(self) -> None:
        files, _ = QFileDialog.getOpenFileNames(self, "Select Clips to Merge")
        for f in files:
            self.merge_list.addItem(f)
        self.command_changed.emit()

    def _move_item(self, delta: int) -> None:
        row = self.merge_list.currentRow()
        new_row = row + delta
        if row >= 0 and 0 <= new_row < self.merge_list.count():
            item = self.merge_list.takeItem(row)
            self.merge_list.insertItem(new_row, item)
            self.merge_list.setCurrentRow(new_row)
            self.command_changed.emit()

    def _remove_item(self) -> None:
        row = self.merge_list.currentRow()
        if row >= 0:
            self.merge_list.takeItem(row)
            self.command_changed.emit()

    def set_in_time(self, sec: float) -> None:
        self.start_edit.setText(format_duration(sec))

    def set_out_time(self, sec: float) -> None:
        self.end_edit.setText(format_duration(sec))

    def build_job(self, ffmpeg_bin: str, extra_args: list[str] | None = None) -> JobSpec | None:
        tab = self.tabs.currentIndex()
        if tab == 0:
            if not self._media or not self._media.path:
                return None
            return build_trim_command(
                ffmpeg_bin=ffmpeg_bin,
                media=self._media,
                start=self.start_edit.text(),
                end=self.end_edit.text(),
                lossless=self.lossless_rb.isChecked(),
                encoder=self.acc_enc_cb.currentText(),
                quality=self.acc_crf.value(),
                output_path=self.trim_out_edit.text().strip(),
                output_dir=self._output_dir,
                preserve_hdr=True,
                extra_args=extra_args,
            )

        if tab == 1:
            if not self._media or not self._media.path:
                return None
            return build_split_command(
                ffmpeg_bin=ffmpeg_bin,
                media=self._media,
                segment_seconds=self.seg_sec.value(),
                reset_timestamps=self.seg_reset.isChecked(),
                output_dir=self._output_dir,
                extra_args=extra_args,
            )

        clips = [self.merge_list.item(i).text() for i in range(self.merge_list.count())]
        if len(clips) < 2:
            return None
        return build_merge_command(
            ffmpeg_bin=ffmpeg_bin,
            clips=clips,
            output_path=self.merge_out_edit.text().strip(),
            output_dir=self._output_dir,
            extra_args=extra_args,
        )
