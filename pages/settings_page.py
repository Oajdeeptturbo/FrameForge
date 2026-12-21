"""Logs, Build Audit & Settings page — custom FFmpeg paths, GPU re-probe,
output folder, live console logs, all 7 library versions, and buildconf flags.
"""

from __future__ import annotations

from PySide6.QtCore import QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QApplication,
    QFileDialog,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from ffmpeg_core import CapabilityRegistry, FFmpegPaths
from widgets import SectionCard, make_page_header, make_scroll_container


class SettingsPage(QWidget):
    paths_changed = Signal(str, str, str)
    output_dir_changed = Signal(str)
    reprobe_gpu_requested = Signal()
    install_ffmpeg_requested = Signal()

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        scroll, _inner, lay = make_scroll_container()
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(scroll)

        lay.addWidget(
            make_page_header(
                "Settings, Logs & FFmpeg Build Info",
                "Manage FFmpeg binary paths, default output folder, live hardware re-probing, crash-safe logs, and full build configuration.",
            )
        )

        self.tabs = QTabWidget()

        # --- Tab 1: Settings ---
        stab = QWidget()
        sl = QVBoxLayout(stab)
        sl.setContentsMargins(14, 14, 14, 14)
        sl.setSpacing(12)

        bcard = SectionCard("FFmpeg Binaries", "Leave blank to auto-detect bundled bin/ or system PATH.")
        bg = QGridLayout()
        self.ff_edit = QLineEdit()
        self.fp_edit = QLineEdit()
        self.fl_edit = QLineEdit()
        self.out_edit = QLineEdit()
        self.out_edit.setPlaceholderText("Default: Windows Pictures folder")

        for r, (label, edit, pick_mode) in enumerate([
            ("ffmpeg.exe:", self.ff_edit, "file"),
            ("ffprobe.exe:", self.fp_edit, "file"),
            ("ffplay.exe:", self.fl_edit, "file"),
            ("Default Output Dir:", self.out_edit, "dir"),
        ]):
            btn = QPushButton("Browse...")
            if pick_mode == "file":
                btn.clicked.connect(lambda _c=False, e=edit: self._pick_file(e))
            else:
                btn.clicked.connect(lambda _c=False, e=edit: self._pick_dir(e))
            bg.addWidget(QLabel(label), r, 0)
            bg.addWidget(edit, r, 1)
            bg.addWidget(btn, r, 2)
        bcard.add_layout(bg)

        btn_row = QHBoxLayout()
        apply_btn = QPushButton("Apply Paths & Rescan FFmpeg")
        apply_btn.setObjectName("PrimaryBtn")
        apply_btn.clicked.connect(self._apply)
        reprobe_btn = QPushButton("Re-Probe GPU Encoders")
        reprobe_btn.setObjectName("AccentBtn")
        reprobe_btn.clicked.connect(self.reprobe_gpu_requested.emit)
        install_btn = QPushButton("⬇  Auto-Install / Update FFmpeg")
        install_btn.setObjectName("SuccessBtn")
        install_btn.clicked.connect(self.install_ffmpeg_requested.emit)
        btn_row.addWidget(apply_btn)
        btn_row.addWidget(reprobe_btn)
        btn_row.addWidget(install_btn)
        btn_row.addStretch(1)
        bcard.add_layout(btn_row)
        sl.addWidget(bcard)
        sl.addStretch(1)
        self.tabs.addTab(stab, "Paths & Hardware")

        # --- Tab 2: Live Logs ---
        ltab = QWidget()
        ll = QVBoxLayout(ltab)
        ll.setContentsMargins(14, 14, 14, 14)
        self.log_box = QPlainTextEdit()
        self.log_box.setObjectName("CodeBox")
        self.log_box.setReadOnly(True)
        self.log_box.setMinimumHeight(340)
        lrow = QHBoxLayout()
        cp = QPushButton("Copy Log")
        cp.clicked.connect(lambda: QApplication.clipboard().setText(self.log_box.toPlainText()))
        cl = QPushButton("Clear Log")
        cl.clicked.connect(self.log_box.clear)
        lrow.addWidget(cp)
        lrow.addWidget(cl)
        lrow.addStretch(1)
        ll.addWidget(self.log_box, 1)
        ll.addLayout(lrow)
        self.tabs.addTab(ltab, "Live FFmpeg Log")

        # --- Tab 3: Build Info ---
        itap = QWidget()
        il = QVBoxLayout(itap)
        il.setContentsMargins(14, 14, 14, 14)
        il.setSpacing(10)
        import theme
        about_card = SectionCard(
            f"FrameForge {theme.APP_VERSION}  —  {theme.APP_WATERMARK}",
            theme.APP_BETA_NOTICE,
        )
        gh_btn = QPushButton("Open GitHub Page / Report Bug")
        gh_btn.setObjectName("AccentBtn")
        gh_btn.clicked.connect(lambda: QDesktopServices.openUrl(QUrl(theme.APP_GITHUB_URL)))
        about_card.add_header_widget(gh_btn)
        il.addWidget(about_card)
        self.build_box = QPlainTextEdit()
        self.build_box.setObjectName("CodeBox")
        self.build_box.setReadOnly(True)
        self.build_box.setMinimumHeight(280)
        il.addWidget(self.build_box, 1)
        self.tabs.addTab(itap, "About & Build Audit")

        lay.addWidget(self.tabs, 1)

    def _pick_file(self, edit: QLineEdit) -> None:
        p, _ = QFileDialog.getOpenFileName(self, "Select Executable")
        if p:
            edit.setText(p)

    def _pick_dir(self, edit: QLineEdit) -> None:
        p = QFileDialog.getExistingDirectory(self, "Select Default Output Folder")
        if p:
            edit.setText(p)

    def _apply(self) -> None:
        self.paths_changed.emit(self.ff_edit.text().strip(), self.fp_edit.text().strip(), self.fl_edit.text().strip())
        self.output_dir_changed.emit(self.out_edit.text().strip())

    def append_log(self, line: str) -> None:
        self.log_box.appendPlainText(line)

    def set_paths_display(self, paths: FFmpegPaths) -> None:
        self.ff_edit.setText(paths.ffmpeg)
        self.fp_edit.setText(paths.ffprobe)
        self.fl_edit.setText(paths.ffplay)

    def set_registry(self, reg: CapabilityRegistry) -> None:
        c = reg.counts()
        lines = [
            f"Version: {reg.version_line}",
            "",
            "=== 7 Core Libraries ===",
            *[f"  {n:<16} {v}" for n, v in reg.libraries],
            "",
            "=== Exact Component Counts ===",
            *[f"  {k:<16} {v}" for k, v in c.items()],
            f"  {'TOTAL (dedup)':<16} {reg.total_components()}",
            "",
            "=== Probed Hardware Encoders ===",
            *[f"  {k:<16} {'✓ WORKING' if v else '✗ unavailable'}" for k, v in reg.hw_encoder_status.items()],
            "",
            f"=== Enabled Build Flags ({len(reg.build_flags)}) ===",
            *[f"  {f}" for f in reg.build_flags],
        ]
        self.build_box.setPlainText("\n".join(lines))
