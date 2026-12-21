"""Automatic FFmpeg downloader & installer for standalone FrameForge builds.

When FFmpeg is not found locally (no bin/, no %LOCALAPPDATA%\\FrameForge\\bin,
no PATH entry), FrameForge offers one-click automatic installation using Python's
standard library (`urllib.request` + `zipfile`) — zero extra dependencies required.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
import urllib.request
import zipfile
from pathlib import Path

from PySide6.QtCore import Qt, QThread, Signal
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QProgressBar,
    QPushButton,
    QVBoxLayout,
)

import theme
from ffmpeg_core import AV_BLOCKED_MSG, CREATE_NO_WINDOW, format_bytes, is_antivirus_error, managed_bin_dir

# Official Windows FFmpeg ZIP builds (stdlib zipfile compatible)
FFMPEG_SOURCES: dict[str, list[tuple[str, str]]] = {
    "full": [
        (
            "BtbN Full GPL (Recommended — x264/x265/vidstab/zscale)",
            "https://github.com/BtbN/FFmpeg-Builds/releases/download/latest/ffmpeg-master-latest-win64-gpl.zip",
        ),
        (
            "Gyan.dev Essentials Fallback",
            "https://www.gyan.dev/ffmpeg/builds/ffmpeg-release-essentials.zip",
        ),
    ],
    "essentials": [
        (
            "Gyan.dev Release Essentials (Smaller Download)",
            "https://www.gyan.dev/ffmpeg/builds/ffmpeg-release-essentials.zip",
        ),
    ],
}

_REQUIRED_EXES = ("ffmpeg.exe", "ffprobe.exe", "ffplay.exe")


def _extract_ffmpeg_zip(zip_path: str, target_dir: str) -> list[str]:
    """Extract ffmpeg.exe, ffprobe.exe, and ffplay.exe cleanly into target_dir."""
    os.makedirs(target_dir, exist_ok=True)
    extracted: list[str] = []
    with zipfile.ZipFile(zip_path, "r") as zf:
        for member in zf.namelist():
            base = os.path.basename(member).lower()
            if base in _REQUIRED_EXES:
                dest = os.path.join(target_dir, base)
                with zf.open(member) as src, open(dest, "wb") as dst:
                    shutil.copyfileobj(src, dst)
                extracted.append(dest)
    return extracted


def _verify_ffmpeg_bin(target_dir: str) -> bool:
    ff = os.path.join(target_dir, "ffmpeg.exe" if os.name == "nt" else "ffmpeg")
    if not os.path.isfile(ff):
        return False
    kw = {"creationflags": CREATE_NO_WINDOW} if os.name == "nt" else {}
    try:
        r = subprocess.run([ff, "-hide_banner", "-version"], capture_output=True, timeout=10.0, **kw)
        return r.returncode == 0
    except Exception as exc:
        if is_antivirus_error(exc):
            return False
        return False


class FFmpegInstallWorker(QThread):
    """Downloads, extracts, and verifies FFmpeg into %LOCALAPPDATA%\\FrameForge\\bin."""

    progress = Signal(int, str)  # pct (0..100, or -1 for indeterminate), status_text
    finished_install = Signal(bool, str)  # ok, message_or_dir

    def __init__(self, edition: str = "full", use_winget: bool = False, parent=None) -> None:
        super().__init__(parent)
        self.edition = edition
        self.use_winget = use_winget
        self._cancelled = False

    def cancel(self) -> None:
        self._cancelled = True

    def run(self) -> None:
        if self.use_winget:
            self._run_winget()
            return
        self._run_zip_download()

    def _run_winget(self) -> None:
        if not shutil.which("winget"):
            self.finished_install.emit(False, "WinGet is not available on this PC. Use Automatic Download instead.")
            return
        self.progress.emit(-1, "Installing Gyan.FFmpeg via WinGet (may take a minute)...")
        kw = {"creationflags": CREATE_NO_WINDOW} if os.name == "nt" else {}
        try:
            r = subprocess.run(
                [
                    "winget", "install", "--id", "Gyan.FFmpeg", "-e",
                    "--accept-source-agreements", "--accept-package-agreements",
                ],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=600.0,
                **kw,
            )
            if r.returncode == 0:
                self.finished_install.emit(True, "winget")
            else:
                tail = (r.stderr or r.stdout or "").strip().splitlines()
                msg = tail[-1] if tail else f"WinGet exited with code {r.returncode}"
                self.finished_install.emit(False, msg)
        except Exception as exc:
            self.finished_install.emit(False, AV_BLOCKED_MSG if is_antivirus_error(exc) else str(exc))

    def _run_zip_download(self) -> None:
        target_dir = str(managed_bin_dir())
        sources = FFMPEG_SOURCES.get(self.edition, FFMPEG_SOURCES["full"])
        last_err = "Download failed"

        for label, url in sources:
            if self._cancelled:
                self.finished_install.emit(False, "Cancelled by user.")
                return
            tmp_zip = ""
            try:
                self.progress.emit(0, f"Connecting to {label}...")
                req = urllib.request.Request(url, headers={"User-Agent": "FrameForge/1.0"})
                with tempfile.NamedTemporaryFile(suffix=".zip", delete=False) as tf:
                    tmp_zip = tf.name
                    with urllib.request.urlopen(req, timeout=30.0) as resp:
                        total = int(resp.headers.get("Content-Length") or 0)
                        downloaded = 0
                        chunk_size = 256 * 1024
                        while True:
                            if self._cancelled:
                                self.finished_install.emit(False, "Cancelled by user.")
                                return
                            chunk = resp.read(chunk_size)
                            if not chunk:
                                break
                            tf.write(chunk)
                            downloaded += len(chunk)
                            if total > 0:
                                pct = min(85, int((downloaded / total) * 85))
                                self.progress.emit(
                                    pct,
                                    f"Downloading {label}... {format_bytes(downloaded)} / {format_bytes(total)}",
                                )
                            else:
                                self.progress.emit(-1, f"Downloading {label}... {format_bytes(downloaded)}")

                self.progress.emit(90, "Extracting ffmpeg.exe, ffprobe.exe, and ffplay.exe...")
                extracted = _extract_ffmpeg_zip(tmp_zip, target_dir)
                if not extracted or not _verify_ffmpeg_bin(target_dir):
                    last_err = f"{AV_BLOCKED_MSG} (FFmpeg was blocked or quarantined after download.)"
                    continue

                self.progress.emit(100, "FFmpeg installed and verified!")
                self.finished_install.emit(True, target_dir)
                return
            except Exception as exc:
                last_err = AV_BLOCKED_MSG if is_antivirus_error(exc) else str(exc)
            finally:
                if tmp_zip and os.path.exists(tmp_zip):
                    try:
                        os.remove(tmp_zip)
                    except Exception:
                        pass

        self.finished_install.emit(False, last_err)


class FFmpegSetupDialog(QDialog):
    """Sleek Obsidian Studio modal to auto-download/install or locate FFmpeg."""

    def __init__(self, parent=None, missing_mode: bool = True) -> None:
        super().__init__(parent)
        self.setWindowTitle("FrameForge — FFmpeg Setup")
        self.resize(540, 300)
        self.setStyleSheet(theme.STUDIO_QSS)
        self.installed_dir: str = ""
        self._worker: FFmpegInstallWorker | None = None

        lay = QVBoxLayout(self)
        lay.setContentsMargins(22, 20, 22, 18)
        lay.setSpacing(12)

        title = QLabel("FFmpeg Engine Not Found" if missing_mode else "Install / Update FFmpeg")
        title.setStyleSheet(f"font-size: 18px; font-weight: 800; color: {theme.TEXT_PRIMARY};")
        desc = QLabel(
            "FrameForge automatically searches this PC for FFmpeg first. "
            "No copy was detected — click Download & Install below to set it up automatically "
            f"in:\n{managed_bin_dir()}"
        )
        desc.setObjectName("MutedLabel")
        desc.setWordWrap(True)
        lay.addWidget(title)
        lay.addWidget(desc)

        ed_row = QHBoxLayout()
        ed_row.addWidget(QLabel("Build Edition:"))
        self.edition_cb = QComboBox()
        self.edition_cb.addItem("Full GPL Build (Recommended — All Filters & Codecs)", "full")
        self.edition_cb.addItem("Essentials Build (Smaller Download ~90 MB)", "essentials")
        ed_row.addWidget(self.edition_cb, 1)
        lay.addLayout(ed_row)

        self.bar = QProgressBar()
        self.bar.setRange(0, 100)
        self.bar.setValue(0)
        self.status_lbl = QLabel("Ready to install.")
        self.status_lbl.setObjectName("TinyLabel")
        self.status_lbl.setWordWrap(True)
        lay.addWidget(self.bar)
        lay.addWidget(self.status_lbl)

        wm_note = QLabel(f"FrameForge BETA  •  {theme.APP_WATERMARK}  —  If blocked, please allow in your Antivirus.")
        wm_note.setStyleSheet(f"color: {theme.TEXT_MUTED}; font-size: 10.5px;")
        wm_note.setWordWrap(True)
        lay.addWidget(wm_note)

        lay.addStretch(1)

        btns = QHBoxLayout()
        self.browse_btn = QPushButton("Locate Manually...")
        self.browse_btn.clicked.connect(self._browse_manual)
        self.winget_btn = QPushButton("Use WinGet")
        self.winget_btn.clicked.connect(self._start_winget)
        self.cancel_btn = QPushButton("Cancel")
        self.cancel_btn.clicked.connect(self._on_cancel)
        self.install_btn = QPushButton("⬇  Download & Install FFmpeg")
        self.install_btn.setObjectName("PrimaryBtn")
        self.install_btn.clicked.connect(self._start_download)

        btns.addWidget(self.browse_btn)
        btns.addWidget(self.winget_btn)
        btns.addStretch(1)
        btns.addWidget(self.cancel_btn)
        btns.addWidget(self.install_btn)
        lay.addLayout(btns)

    def _set_busy(self, busy: bool) -> None:
        self.install_btn.setEnabled(not busy)
        self.winget_btn.setEnabled(not busy)
        self.browse_btn.setEnabled(not busy)
        self.edition_cb.setEnabled(not busy)

    def _start_download(self) -> None:
        self._set_busy(True)
        edition = self.edition_cb.currentData() or "full"
        w = FFmpegInstallWorker(edition=edition, use_winget=False)
        w.progress.connect(self._on_progress)
        w.finished_install.connect(self._on_done)
        self._worker = w
        w.start()

    def _start_winget(self) -> None:
        self._set_busy(True)
        w = FFmpegInstallWorker(use_winget=True)
        w.progress.connect(self._on_progress)
        w.finished_install.connect(self._on_done)
        self._worker = w
        w.start()

    def _browse_manual(self) -> None:
        p, _ = QFileDialog.getOpenFileName(self, "Select ffmpeg.exe", "", "FFmpeg (ffmpeg.exe);;All (*.*)")
        if p and os.path.isfile(p):
            self.installed_dir = os.path.dirname(p)
            self.accept()

    def _on_progress(self, pct: int, text: str) -> None:
        if pct < 0:
            self.bar.setRange(0, 0)
        else:
            self.bar.setRange(0, 100)
            self.bar.setValue(pct)
        self.status_lbl.setText(text)

    def _on_done(self, ok: bool, msg: str) -> None:
        self._set_busy(False)
        self.bar.setRange(0, 100)
        if ok:
            self.bar.setValue(100)
            self.installed_dir = "" if msg == "winget" else msg
            self.status_lbl.setText("✓ FFmpeg installed successfully!")
            self.accept()
        else:
            self.bar.setValue(0)
            self.status_lbl.setText(f"✗ {msg}")

    def _on_cancel(self) -> None:
        if self._worker and self._worker.isRunning():
            self._worker.cancel()
            self._worker.wait(2000)
        self.reject()
