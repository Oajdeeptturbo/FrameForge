"""Batch Render Queue page with live progress, FPS, speed multiplier, bitrate, ETA,
graceful `q` cancel, retry, open folder, and ffplay preview.
"""

from __future__ import annotations

import os
import subprocess

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QProgressBar,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

import theme
from ffmpeg_core import JobSpec, open_with_default_app, reveal_in_explorer
from widgets import BadgePill, SectionCard, make_page_header


class QueuePage(QWidget):
    start_queue = Signal()
    cancel_current = Signal()
    preview_file = Signal(str)

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._jobs: list[JobSpec] = []

        lay = QVBoxLayout(self)
        lay.setContentsMargins(24, 20, 24, 20)
        lay.setSpacing(12)

        self.status_badge = BadgePill("Idle", theme.TEXT_MUTED)
        lay.addWidget(
            make_page_header(
                "Render Queue & Live Progress",
                "Queue multiple edits across any workflow and run them sequentially with real-time telemetry and graceful cancellation.",
                self.status_badge,
            )
        )

        # Controls Bar
        ctrl = QHBoxLayout()
        self.start_btn = QPushButton("▶  Start Queue")
        self.start_btn.setObjectName("PrimaryBtn")
        self.start_btn.clicked.connect(self.start_queue.emit)
        self.cancel_btn = QPushButton("■  Stop Gracefully (q)")
        self.cancel_btn.setObjectName("DangerBtn")
        self.cancel_btn.setEnabled(False)
        self.cancel_btn.clicked.connect(self.cancel_current.emit)
        self.open_file_btn = QPushButton("▶ Open File")
        self.open_file_btn.setObjectName("SuccessBtn")
        self.open_file_btn.clicked.connect(self._open_selected_file)
        self.open_btn = QPushButton("Show in Folder")
        self.open_btn.clicked.connect(self._open_selected_folder)
        self.play_btn = QPushButton("Play in ffplay")
        self.play_btn.clicked.connect(self._play_selected)
        self.retry_btn = QPushButton("Retry Selected")
        self.retry_btn.clicked.connect(self._retry_selected)
        self.clear_btn = QPushButton("Clear Completed")
        self.clear_btn.clicked.connect(self._clear_done)
        for b in (self.start_btn, self.cancel_btn, self.open_file_btn, self.open_btn, self.play_btn, self.retry_btn, self.clear_btn):
            ctrl.addWidget(b)
        ctrl.addStretch(1)
        lay.addLayout(ctrl)

        # Queue Table
        self.table = QTableWidget(0, 7)
        self.table.setHorizontalHeaderLabels([
            "Task", "Category", "Status", "Progress", "Speed", "FPS / Bitrate", "ETA"
        ])
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.table.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeMode.Fixed)
        self.table.setColumnWidth(3, 180)
        self.table.setAlternatingRowColors(True)
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table.cellDoubleClicked.connect(lambda _r, _c: self._open_selected_file())
        lay.addWidget(self.table, 1)

        # Active Telemetry Summary
        self.tel_card = SectionCard("Active Job Telemetry")
        self.tel_lbl = QLabel("No active render.")
        self.tel_lbl.setObjectName("MutedLabel")
        self.tel_card.add_widget(self.tel_lbl)
        lay.addWidget(self.tel_card)

    def jobs(self) -> list[JobSpec]:
        return self._jobs

    def add_job(self, job: JobSpec) -> None:
        self._jobs.append(job)
        self._refresh_table()

    def set_running(self, running: bool, title: str = "") -> None:
        self.cancel_btn.setEnabled(running)
        if running:
            self.status_badge.set_tone(f"Rendering: {title[:28]}", theme.ACCENT_CYAN)
        else:
            self.status_badge.set_tone("Idle", theme.TEXT_MUTED)

    def update_job_progress(self, job_id: int, pct: float, speed: str, fps: str, bitrate: str, eta: str) -> None:
        for r, j in enumerate(self._jobs):
            if j.job_id == job_id:
                j.progress = pct
                j.speed = speed
                j.fps = fps
                j.bitrate = bitrate
                j.eta = eta
                pb = self.table.cellWidget(r, 3)
                if isinstance(pb, QProgressBar):
                    pb.setValue(int(pct))
                self.table.setItem(r, 4, QTableWidgetItem(speed))
                self.table.setItem(r, 5, QTableWidgetItem(f"{fps} fps · {bitrate}".strip(" ·")))
                self.table.setItem(r, 6, QTableWidgetItem(eta))
                self.tel_lbl.setText(f"[{j.title}]  {pct:.1f}%  |  Speed: {speed or '—'}  |  FPS: {fps or '—'}  |  Bitrate: {bitrate or '—'}  |  ETA: {eta or '—'}")
                break

    def mark_job_status(self, job_id: int, status: str, err: str = "") -> None:
        for r, j in enumerate(self._jobs):
            if j.job_id == job_id:
                j.status = status
                if status == "Done":
                    j.progress = 100.0
                if err:
                    j.error_log = err
                self.table.setItem(r, 2, QTableWidgetItem(status))
                pb = self.table.cellWidget(r, 3)
                if isinstance(pb, QProgressBar):
                    pb.setValue(int(j.progress))
                break

    def next_pending(self) -> JobSpec | None:
        return next((j for j in self._jobs if j.status == "Pending"), None)

    def _refresh_table(self) -> None:
        self.table.setRowCount(len(self._jobs))
        for r, j in enumerate(self._jobs):
            self.table.setItem(r, 0, QTableWidgetItem(j.title))
            self.table.setItem(r, 1, QTableWidgetItem(j.category))
            self.table.setItem(r, 2, QTableWidgetItem(j.status))
            pb = QProgressBar()
            pb.setRange(0, 100)
            pb.setValue(int(j.progress))
            self.table.setCellWidget(r, 3, pb)
            self.table.setItem(r, 4, QTableWidgetItem(j.speed))
            self.table.setItem(r, 5, QTableWidgetItem(f"{j.fps} {j.bitrate}".strip()))
            self.table.setItem(r, 6, QTableWidgetItem(j.eta))

    def _selected_job(self) -> JobSpec | None:
        row = self.table.currentRow()
        if 0 <= row < len(self._jobs):
            return self._jobs[row]
        return None

    def _open_selected_file(self) -> None:
        j = self._selected_job()
        if j and j.output_path:
            open_with_default_app(j.output_path)

    def _open_selected_folder(self) -> None:
        j = self._selected_job()
        if j and j.output_path:
            reveal_in_explorer(j.output_path)

    def _play_selected(self) -> None:
        j = self._selected_job()
        if j and j.output_path and os.path.isfile(j.output_path):
            self.preview_file.emit(j.output_path)

    def _retry_selected(self) -> None:
        j = self._selected_job()
        if j and j.status in ("Failed", "Cancelled"):
            j.status = "Pending"
            j.progress = 0.0
            self._refresh_table()

    def _clear_done(self) -> None:
        self._jobs = [j for j in self._jobs if j.status != "Done"]
        self._refresh_table()
