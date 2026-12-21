"""Main studio shell window for FFmpeg Studio."""

from __future__ import annotations

import os
import subprocess

from PySide6.QtCore import Qt, QSize, QTimer
from PySide6.QtGui import QDragEnterEvent, QDropEvent, QIcon, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QButtonGroup,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QSplitter,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

import theme
from command_builders import select_best_encoder
from ffmpeg_core import (
    AV_BLOCKED_MSG,
    CREATE_NO_WINDOW,
    CapabilityRegistry,
    FFmpegPaths,
    JobSpec,
    MediaInfo,
    get_pictures_dir,
    is_antivirus_error,
    locate_ffmpeg,
    open_with_default_app,
    reveal_in_explorer,
    split_extra_args,
)
from ffmpeg_installer import FFmpegSetupDialog
from pages.audio_subs_page import AudioSubsPage
from pages.capture_page import CapturePage
from pages.color_page import ColorPage
from pages.creative_page import CreativePage
from pages.explorer_page import ExplorerPage
from pages.export_page import ExportPage
from pages.home_page import HomePage
from pages.keyframes_page import KeyframesPage
from pages.mask_stab_page import MaskStabPage
from pages.queue_page import QueuePage
from pages.settings_page import SettingsPage
from pages.timeline_page import TimelinePage
from pages.transform_page import TransformPage
from pages.trim_page import TrimPage
from pages.vfx_studio_page import VFXStudioPage
from preview_monitor import PreviewMonitor
from widgets import BadgePill, CommandDock
from worker import CapabilityLoaderWorker, GPUProbeWorker, JobRunner, ProbeWorker


class MainWindow(QMainWindow):
    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle(f"FrameForge Beta — {theme.APP_WATERMARK}")
        self.resize(1380, 860)
        self.setMinimumSize(1080, 700)
        self.setAcceptDrops(True)

        icon_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "app.ico")
        if os.path.isfile(icon_path):
            self.setWindowIcon(QIcon(icon_path))

        self._paths: FFmpegPaths = locate_ffmpeg()
        self._registry: CapabilityRegistry | None = None
        self._media: MediaInfo | None = None
        self._output_dir: str = get_pictures_dir()
        self._last_output_path: str = ""
        self._next_job_id = 1
        self._active_runner: JobRunner | None = None
        self._cap_worker: CapabilityLoaderWorker | None = None
        self._gpu_worker: GPUProbeWorker | None = None
        self._probe_worker: ProbeWorker | None = None
        self._queue_running = False

        self._build_ui()
        self._wire_signals()
        self._wire_shortcuts()
        self.settings_page.set_paths_display(self._paths)
        self.settings_page.out_edit.setText(self._output_dir)
        self._on_output_dir_changed(self._output_dir)
        self._load_capabilities()

    def _build_ui(self) -> None:
        root = QWidget()
        root.setObjectName("RootCanvas")
        self.setCentralWidget(root)
        root_lay = QVBoxLayout(root)
        root_lay.setContentsMargins(0, 0, 0, 0)
        root_lay.setSpacing(0)

        # --- Top Bar ---
        topbar = QFrame()
        topbar.setObjectName("TopBar")
        topbar.setFixedHeight(56)
        tbl = QHBoxLayout(topbar)
        tbl.setContentsMargins(16, 0, 16, 0)
        tbl.setSpacing(12)

        logo = QLabel()
        logo.setPixmap(theme.make_brand_pixmap(32))
        brand = QLabel("FrameForge")
        brand.setObjectName("BrandTitle")

        beta_badge = BadgePill("BETA", theme.ACCENT_AMBER)
        wm_lbl = QLabel(f"by {theme.APP_WATERMARK}")
        wm_lbl.setStyleSheet(f"color: {theme.TEXT_MUTED}; font-size: 11px; font-weight: 600;")

        self.ver_badge = BadgePill("Detecting...", theme.TEXT_MUTED)
        self.gpu_badge = BadgePill("GPU: Probing", theme.ACCENT_AMBER)

        self.active_file_lbl = QLabel("No media loaded")
        self.active_file_lbl.setObjectName("MutedLabel")
        self.active_file_lbl.setMaximumWidth(360)

        open_btn = QPushButton("Open File")
        open_btn.setObjectName("AccentBtn")
        open_btn.clicked.connect(self._open_file_dialog)

        self.monitor_toggle_btn = QPushButton("Monitor ▾")
        self.monitor_toggle_btn.setCheckable(True)
        self.monitor_toggle_btn.setChecked(True)
        self.monitor_toggle_btn.setToolTip("Show / hide the permanent Program Monitor")
        self.monitor_toggle_btn.toggled.connect(self._toggle_global_monitor)

        tbl.addWidget(logo)
        tbl.addWidget(brand)
        tbl.addWidget(beta_badge)
        tbl.addWidget(wm_lbl)
        tbl.addWidget(self.ver_badge)
        tbl.addWidget(self.gpu_badge)
        tbl.addStretch(1)
        tbl.addWidget(self.active_file_lbl)
        tbl.addWidget(self.monitor_toggle_btn)
        tbl.addWidget(open_btn)
        root_lay.addWidget(topbar)

        # --- Body (Sidebar + Stacked Pages) ---
        body = QHBoxLayout()
        body.setContentsMargins(0, 0, 0, 0)
        body.setSpacing(0)

        sidebar = QFrame()
        sidebar.setObjectName("Sidebar")
        sidebar.setFixedWidth(226)
        sbl = QVBoxLayout(sidebar)
        sbl.setContentsMargins(10, 10, 10, 10)
        sbl.setSpacing(3)

        self._nav_group = QButtonGroup(self)
        self._nav_group.setExclusive(True)
        self._nav_buttons: dict[str, QPushButton] = {}
        self._page_keys: dict[str, int] = {}

        self.stack = QStackedWidget()

        # Instantiate pages
        self.home_page = HomePage()
        self.timeline_page = TimelinePage()
        self.export_page = ExportPage()
        self.trim_page = TrimPage()
        self.transform_page = TransformPage()
        self.color_page = ColorPage()
        self.vfx_page = VFXStudioPage()
        self.keyframes_page = KeyframesPage()
        self.mask_stab_page = MaskStabPage()
        self.audio_page = AudioSubsPage()
        self.creative_page = CreativePage()
        self.capture_page = CapturePage()
        self.explorer_page = ExplorerPage()
        self.queue_page = QueuePage()
        self.settings_page = SettingsPage()

        nav_sections: list[tuple[str, list[tuple[str, str, str, QWidget]]]] = [
            ("STUDIO WORKFLOWS", [
                ("home", "Home & Inspector", "home", self.home_page),
                ("timeline", "Multi-Track Timeline", "layers", self.timeline_page),
                ("export", "Export & Hardware", "export", self.export_page),
                ("trim", "Trim, Cut & Merge", "trim", self.trim_page),
                ("transform", "Crop & Upscale", "crop", self.transform_page),
                ("color", "Color Grading & HDR", "color", self.color_page),
                ("vfx", "Upscale, VFX & CapCut", "bolt", self.vfx_page),
                ("keyframes", "Keyframes & Graph", "bolt", self.keyframes_page),
                ("maskstab", "Masks & Stabilize", "crop", self.mask_stab_page),
                ("audio", "Audio, Subs & AI", "audio", self.audio_page),
                ("creative", "GIF, Overlays & Utils", "layers", self.creative_page),
                ("capture", "Capture & Stream", "capture", self.capture_page),
            ]),
            ("POWER ENGINE", [
                ("explorer", "All Features Explorer", "explorer", self.explorer_page),
                ("queue", "Render Queue", "queue", self.queue_page),
                ("settings", "Logs & Settings", "settings", self.settings_page),
            ]),
        ]

        for sec_title, items in nav_sections:
            sec = QLabel(sec_title)
            sec.setObjectName("NavSection")
            sbl.addWidget(sec)
            for key, label, icon_name, widget in items:
                idx = self.stack.addWidget(widget)
                self._page_keys[key] = idx
                btn = QPushButton(f"  {label}")
                btn.setObjectName("NavBtn")
                btn.setCheckable(True)
                btn.setIcon(theme.make_icon(icon_name, theme.TEXT_SECONDARY, 16))
                btn.setIconSize(QSize(16, 16))
                btn.clicked.connect(lambda _c=False, k=key: self.navigate_to(k))
                self._nav_group.addButton(btn)
                self._nav_buttons[key] = btn
                sbl.addWidget(btn)

        sbl.addStretch(1)

        # Sidebar Footer status
        self.sb_status = QLabel("Loading FFmpeg...")
        self.sb_status.setObjectName("TinyLabel")
        self.sb_status.setWordWrap(True)
        self.sb_status.setStyleSheet(f"padding: 6px 10px 2px 10px; color: {theme.TEXT_MUTED};")
        sbl.addWidget(self.sb_status)

        sb_wm = QLabel(f"{theme.APP_WATERMARK}\nSolo Project • BETA")
        sb_wm.setStyleSheet(
            f"padding: 4px 10px 8px 10px; color: {theme.ACCENT_CYAN}; "
            f"font-size: 10.5px; font-weight: 600;"
        )
        sbl.addWidget(sb_wm)

        body.addWidget(sidebar)

        # Permanent Studio Stage: Always-visible Program Monitor (top) + Active Workflow Panel (bottom)
        self.stage_splitter = QSplitter(Qt.Orientation.Vertical)
        self.stage_splitter.setChildrenCollapsible(False)

        self.global_monitor = PreviewMonitor("Program Monitor")
        self.global_monitor.set_paths(self._paths)
        self.global_monitor.setMinimumHeight(290)
        self.global_monitor.mark_in_requested.connect(self.trim_page.set_in_time)
        self.global_monitor.mark_out_requested.connect(self.trim_page.set_out_time)

        self.stage_splitter.addWidget(self.global_monitor)
        self.stage_splitter.addWidget(self.stack)
        self.stage_splitter.setStretchFactor(0, 4)
        self.stage_splitter.setStretchFactor(1, 5)
        self.stage_splitter.setSizes([340, 410])

        body.addWidget(self.stage_splitter, 1)
        root_lay.addLayout(body, 1)

        # --- Output Ready Banner (Open File / Show in Folder / ffplay) ---
        self.ready_bar = QFrame()
        self.ready_bar.setVisible(False)
        self.ready_bar.setStyleSheet(
            f"background-color: rgba(16, 185, 129, 32); border-top: 1px solid rgba(16, 185, 129, 120);"
        )
        rbl = QHBoxLayout(self.ready_bar)
        rbl.setContentsMargins(16, 6, 16, 6)
        rbl.setSpacing(8)
        self.ready_lbl = QLabel("✓ Render complete")
        self.ready_lbl.setStyleSheet(f"color: {theme.ACCENT_EMERALD}; font-weight: 600;")
        self.rb_open_btn = QPushButton("▶  Open File")
        self.rb_open_btn.setObjectName("SuccessBtn")
        self.rb_open_btn.clicked.connect(lambda: open_with_default_app(self._last_output_path))
        self.rb_folder_btn = QPushButton("Show in Folder")
        self.rb_folder_btn.setObjectName("AccentBtn")
        self.rb_folder_btn.clicked.connect(lambda: reveal_in_explorer(self._last_output_path))
        self.rb_play_btn = QPushButton("Preview in ffplay")
        self.rb_play_btn.clicked.connect(lambda: self._preview_in_ffplay(self._last_output_path))
        rb_close = QPushButton("✕")
        rb_close.setFixedWidth(30)
        rb_close.clicked.connect(lambda: self.ready_bar.setVisible(False))
        rbl.addWidget(self.ready_lbl, 1)
        rbl.addWidget(self.rb_open_btn)
        rbl.addWidget(self.rb_folder_btn)
        rbl.addWidget(self.rb_play_btn)
        rbl.addWidget(rb_close)
        root_lay.addWidget(self.ready_bar)

        # --- Bottom Command Dock ---
        self.cmd_dock = CommandDock()
        root_lay.addWidget(self.cmd_dock)

        self.navigate_to("home")

    def _wire_signals(self) -> None:
        self.home_page.file_selected.connect(self.load_media_file)
        self.home_page.navigate_to.connect(self.navigate_to)
        self.home_page.preview_requested.connect(self._preview_in_ffplay)

        for pg in (
            self.timeline_page,
            self.export_page,
            self.trim_page,
            self.transform_page,
            self.color_page,
            self.vfx_page,
            self.keyframes_page,
            self.mask_stab_page,
            self.audio_page,
            self.creative_page,
            self.capture_page,
            self.explorer_page,
        ):
            pg.command_changed.connect(self._refresh_command_preview)
            if pg in (self.transform_page, self.color_page, self.vfx_page, self.keyframes_page, self.mask_stab_page, self.explorer_page):
                pg.command_changed.connect(self.global_monitor.schedule_refresh)

        self.mask_stab_page.stab_completed.connect(self._show_ready_banner)

        self.explorer_page.use_video_encoder.connect(self._jump_video_encoder)
        self.explorer_page.use_audio_encoder.connect(self._jump_audio_encoder)
        self.explorer_page.use_container.connect(self._jump_container)

        self.cmd_dock.extra_args_changed.connect(self._refresh_command_preview)
        self.cmd_dock.queue_clicked.connect(lambda: self._enqueue_current(auto_start=False))
        self.cmd_dock.run_clicked.connect(lambda: self._enqueue_current(auto_start=True))

        self.queue_page.start_queue.connect(self._start_next_job)
        self.queue_page.cancel_current.connect(self._cancel_active_job)
        self.queue_page.preview_file.connect(self._preview_in_ffplay)

        self.settings_page.paths_changed.connect(self._on_paths_changed)
        self.settings_page.output_dir_changed.connect(self._on_output_dir_changed)
        self.settings_page.reprobe_gpu_requested.connect(self._reprobe_gpu)
        self.settings_page.install_ffmpeg_requested.connect(lambda: self._open_ffmpeg_installer(missing_mode=False))

    def _toggle_global_monitor(self, visible: bool) -> None:
        self.global_monitor.setVisible(visible)
        self.monitor_toggle_btn.setText("Monitor ▾" if visible else "Monitor ▸")
        if visible:
            self.global_monitor.schedule_refresh()

    def _active_monitor(self):
        return self.global_monitor

    def _wire_shortcuts(self) -> None:
        QShortcut(QKeySequence("Ctrl+O"), self, activated=self._open_file_dialog)
        QShortcut(QKeySequence("Ctrl+Return"), self, activated=lambda: self._enqueue_current(auto_start=True))
        QShortcut(QKeySequence(Qt.Key.Key_Space), self, activated=self._shortcut_play_pause)
        QShortcut(QKeySequence("I"), self, activated=self._shortcut_mark_in)
        QShortcut(QKeySequence("O"), self, activated=self._shortcut_mark_out)
        QShortcut(QKeySequence(Qt.Key.Key_Home), self, activated=lambda: self.global_monitor.seek_to(0.0))
        QShortcut(QKeySequence(Qt.Key.Key_End), self, activated=lambda: self.global_monitor.seek_to(self._media.duration if self._media else 0.0))
        QShortcut(QKeySequence(Qt.Key.Key_Left), self, activated=lambda: self._shortcut_step(frames=-1))
        QShortcut(QKeySequence(Qt.Key.Key_Right), self, activated=lambda: self._shortcut_step(frames=1))
        QShortcut(QKeySequence("Shift+Left"), self, activated=lambda: self._shortcut_step(seconds=-5.0))
        QShortcut(QKeySequence("Shift+Right"), self, activated=lambda: self._shortcut_step(seconds=5.0))

    def _focus_in_text_input(self) -> bool:
        from PySide6.QtWidgets import QLineEdit, QPlainTextEdit, QTextEdit
        fw = self.focusWidget()
        return isinstance(fw, (QLineEdit, QPlainTextEdit, QTextEdit))

    def _shortcut_play_pause(self) -> None:
        if self._focus_in_text_input():
            return
        self.global_monitor._toggle_play()

    def _shortcut_mark_in(self) -> None:
        if self._focus_in_text_input():
            return
        self.global_monitor.mark_in()

    def _shortcut_mark_out(self) -> None:
        if self._focus_in_text_input():
            return
        self.global_monitor.mark_out()

    def _shortcut_step(self, frames: int = 0, seconds: float = 0.0) -> None:
        if self._focus_in_text_input():
            return
        delta = seconds if seconds else frames * self.global_monitor._frame_dt()
        self.global_monitor.seek_relative(delta)

    def navigate_to(self, key: str) -> None:
        idx = self._page_keys.get(key)
        if idx is None:
            return
        self.stack.setCurrentIndex(idx)
        btn = self._nav_buttons.get(key)
        if btn and not btn.isChecked():
            btn.setChecked(True)
        # Bind permanent Program Monitor to live FX preview of active page
        fx_map = {
            "color": (self.color_page.build_preview_vf, "Live FX: Color Grading"),
            "vfx": (self.vfx_page.build_preview_vf, "Live FX: Upscale / VFX"),
            "keyframes": (self.keyframes_page.build_preview_vf, "Live FX: Keyframes"),
            "maskstab": (self.mask_stab_page.build_preview_vf, "Live FX: Power Window"),
            "transform": (self.transform_page.build_preview_vf, "Live FX: Crop / Transform"),
            "explorer": (self.explorer_page.build_preview_vf, "Live FX: Custom Pipeline"),
        }
        if key in fx_map:
            fn, lbl = fx_map[key]
            self.global_monitor.set_vf_provider(fn, lbl)
        else:
            self.global_monitor.set_vf_provider(None, "Source View")
        self._refresh_command_preview()

    def _open_file_dialog(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self,
            "Open Media File",
            "",
            "All Media (*.*);;Video (*.mp4 *.mkv *.mov *.avi *.webm *.flv *.ts *.m2ts *.wmv *.mxf);;Audio (*.mp3 *.wav *.flac *.aac *.m4a *.opus *.ogg)",
        )
        if path:
            self.load_media_file(path)

    def dragEnterEvent(self, event: QDragEnterEvent) -> None:
        if event.mimeData().hasUrls():
            event.acceptProposedAction()

    def dropEvent(self, event: QDropEvent) -> None:
        urls = event.mimeData().urls()
        if urls:
            local = urls[0].toLocalFile()
            if local and os.path.isfile(local):
                self.load_media_file(local)

    def _load_capabilities(self) -> None:
        if not self._paths.is_valid:
            self.ver_badge.set_tone("FFmpeg Missing", theme.ACCENT_ROSE)
            self.gpu_badge.set_tone("Setup Needed", theme.ACCENT_ROSE)
            self.sb_status.setText("FFmpeg not found — launching auto-installer...")
            QTimer.singleShot(250, lambda: self._open_ffmpeg_installer(missing_mode=True))
            return
        self._cap_worker = CapabilityLoaderWorker(self._paths, probe_gpu=True)
        self._cap_worker.status.connect(self.sb_status.setText)
        self._cap_worker.loaded.connect(self._on_capabilities_loaded)
        self._cap_worker.gpu_probed.connect(self._on_gpu_probed)
        self._cap_worker.start()

    def _on_capabilities_loaded(self, reg: CapabilityRegistry) -> None:
        self._registry = reg
        self.ver_badge.set_tone(f"FFmpeg {reg.version_short}", theme.ACCENT_CYAN)
        self.export_page.set_registry(reg)
        self.audio_page.set_registry(reg)
        self.creative_page.set_registry(reg)
        self.explorer_page.set_registry(reg)
        self.timeline_page.set_paths(self._paths)
        self.transform_page.set_paths(self._paths)
        self.color_page.set_paths(self._paths)
        self.vfx_page.set_paths(self._paths)
        self.mask_stab_page.set_paths(self._paths)
        self.trim_page.set_paths(self._paths)
        self.global_monitor.set_paths(self._paths)
        self.settings_page.set_registry(reg)

        c = reg.counts()
        self.home_page.update_capabilities_summary(
            f"Detected {reg.total_components():,} components: "
            f"{c['filters']} filters · {c['encoders']} encoders · {c['decoders']} decoders · "
            f"{c['muxers']} muxers · {c['demuxers']} demuxers · {c['bsfs']} BSFs · "
            f"{c['protocols']} protocols · {c['hwaccels']} hwaccels"
        )
        self.settings_page.append_log(f"✓ Loaded {reg.version_line} ({reg.total_components():,} components)")
        self._refresh_command_preview()

    def _on_gpu_probed(self, status: dict[str, bool]) -> None:
        if not self._registry:
            return
        working = [k for k, v in status.items() if v]
        if working:
            labels = []
            if any("nvenc" in k for k in working):
                labels.append("NVENC")
            if any("qsv" in k for k in working):
                labels.append("QSV")
            if any("amf" in k for k in working):
                labels.append("AMF")
            if any("_mf" in k for k in working):
                labels.append("MF")
            self.gpu_badge.set_tone(f"GPU: {'/'.join(labels)} ✓", theme.ACCENT_EMERALD)
        else:
            self.gpu_badge.set_tone("CPU Mode", theme.ACCENT_AMBER)
        self.export_page.update_gpu_status(status)
        # Hardware-First Encoding: auto-select fastest working GPU encoder across pages
        enc_names = {e.name for e in self._registry.encoders}
        best_h264 = select_best_encoder("h264", status, enc_names)
        best_hevc = select_best_encoder("hevc", status, enc_names)
        for cb, target in (
            (self.timeline_page.enc_cb, best_h264),
            (self.trim_page.acc_enc_cb, best_h264),
            (self.transform_page.enc_cb, best_h264),
            (self.vfx_page.enc_cb, best_h264),
            (self.keyframes_page.enc_cb, best_h264),
            (self.mask_stab_page.enc_cb, best_h264),
            (self.color_page.enc_cb, best_hevc),
        ):
            idx = cb.findText(target)
            if idx >= 0:
                cb.setCurrentIndex(idx)
            else:
                cb.insertItem(0, target)
                cb.setCurrentIndex(0)
        self.settings_page.set_registry(self._registry)
        self.settings_page.append_log(f"✓ GPU probe finished: {len(working)} working HW encoders (default: {best_h264} / {best_hevc})")

    def _reprobe_gpu(self) -> None:
        if not self._registry:
            return
        self.gpu_badge.set_tone("GPU: Probing...", theme.ACCENT_AMBER)
        self._gpu_worker = GPUProbeWorker(self._registry)
        self._gpu_worker.finished_probe.connect(self._on_gpu_probed)
        self._gpu_worker.start()

    def load_media_file(self, path: str) -> None:
        self.active_file_lbl.setText(os.path.basename(path))
        self.active_file_lbl.setToolTip(path)
        self._probe_worker = ProbeWorker(self._paths, path)
        self._probe_worker.probed.connect(self._on_media_probed)
        self._probe_worker.start()

    def _on_media_probed(self, info: MediaInfo) -> None:
        self._media = info
        self.home_page.set_media_info(info)
        self.global_monitor.set_media(info)
        for pg in (
            self.timeline_page,
            self.export_page,
            self.trim_page,
            self.transform_page,
            self.color_page,
            self.vfx_page,
            self.keyframes_page,
            self.mask_stab_page,
            self.audio_page,
            self.creative_page,
            self.capture_page,
            self.explorer_page,
        ):
            pg.set_media(info)
        self.settings_page.append_log(f"▶ Loaded media: {info.path}")
        self._refresh_command_preview()

    def _current_page_job(self) -> JobSpec | None:
        if not self._paths.is_valid:
            return None
        w = self.stack.currentWidget()
        extra = split_extra_args(self.cmd_dock.extra_args_text())
        if hasattr(w, "build_job"):
            return w.build_job(self._paths.ffmpeg, extra)
        return None

    def _refresh_command_preview(self) -> None:
        job = self._current_page_job()
        self.cmd_dock.set_command(job.args if job else [])

    def _enqueue_current(self, auto_start: bool) -> None:
        job = self._current_page_job()
        if not job:
            QMessageBox.information(
                self,
                "Nothing to Run",
                "Load a media file (or fill in the required inputs on this tab) first.",
            )
            return
        job.job_id = self._next_job_id
        self._next_job_id += 1
        self.queue_page.add_job(job)
        self.settings_page.append_log(f"+ Queued: {job.title}")
        if auto_start:
            self.navigate_to("queue")
            if not self._active_runner:
                self._start_next_job()

    def _start_next_job(self) -> None:
        if self._active_runner is not None:
            return
        job = self.queue_page.next_pending()
        if not job:
            self._queue_running = False
            self.queue_page.set_running(False)
            return
        self._queue_running = True
        self.queue_page.mark_job_status(job.job_id, "Running")
        self.queue_page.set_running(True, job.title)
        runner = JobRunner(job)
        runner.progress_update.connect(self.queue_page.update_job_progress)
        runner.log_line.connect(self.settings_page.append_log)
        runner.job_finished.connect(self._on_job_finished)
        self._active_runner = runner
        runner.start()

    def _show_ready_banner(self, out_path: str) -> None:
        self._last_output_path = out_path
        self.ready_lbl.setText(f"✓ Saved to: {out_path}")
        self.ready_lbl.setToolTip(out_path)
        self.rb_open_btn.setEnabled(os.path.isfile(out_path))
        self.rb_play_btn.setEnabled(os.path.isfile(out_path))
        self.ready_bar.setVisible(True)

    def _on_job_finished(self, job_id: int, status: str, err: str) -> None:
        self.queue_page.mark_job_status(job_id, status, err)
        if status == "Done":
            job = next((j for j in self.queue_page.jobs() if j.job_id == job_id), None)
            if job and job.output_path:
                self._show_ready_banner(job.output_path)
        elif status == "Failed" and (AV_BLOCKED_MSG in (err or "") or is_antivirus_error(err)):
            QMessageBox.warning(
                self,
                "Blocked by Antivirus",
                f"{AV_BLOCKED_MSG}\n\n"
                "Please allow/whitelist FrameForge.exe and the FFmpeg bin folder "
                "in Windows Security or your Antivirus, then click Retry.",
            )
        self._active_runner = None
        if self._queue_running and status != "Cancelled":
            self._start_next_job()
        else:
            self._queue_running = False
            self.queue_page.set_running(False)

    def _cancel_active_job(self) -> None:
        self._queue_running = False
        if self._active_runner:
            self._active_runner.request_cancel()

    def _jump_video_encoder(self, name: str) -> None:
        self.export_page.select_video_encoder(name)
        self.navigate_to("export")

    def _jump_audio_encoder(self, name: str) -> None:
        self.export_page.select_audio_encoder(name)
        self.navigate_to("export")

    def _jump_container(self, name: str) -> None:
        self.export_page.select_container(name)
        self.navigate_to("export")

    def _open_ffmpeg_installer(self, missing_mode: bool = False) -> None:
        dlg = FFmpegSetupDialog(self, missing_mode=missing_mode)
        if dlg.exec() == FFmpegSetupDialog.DialogCode.Accepted:
            custom_ff = os.path.join(dlg.installed_dir, "ffmpeg.exe" if os.name == "nt" else "ffmpeg") if dlg.installed_dir else ""
            self._paths = locate_ffmpeg(custom_ffmpeg=custom_ff)
            self.settings_page.set_paths_display(self._paths)
            if self._paths.is_valid:
                self.settings_page.append_log(f"✓ FFmpeg ready at: {self._paths.ffmpeg}")
                self._load_capabilities()
            else:
                self.settings_page.append_log("⚠ FFmpeg installer finished — restart FrameForge if WinGet updated PATH.")

    def _on_paths_changed(self, ff: str, fp: str, fl: str) -> None:
        self._paths = locate_ffmpeg(ff, fp, fl)
        self.settings_page.set_paths_display(self._paths)
        self._load_capabilities()

    def _on_output_dir_changed(self, out_dir: str) -> None:
        self._output_dir = out_dir
        for pg in (
            self.timeline_page, self.export_page, self.trim_page, self.transform_page,
            self.color_page, self.vfx_page, self.keyframes_page, self.mask_stab_page,
            self.audio_page, self.creative_page, self.capture_page, self.explorer_page,
        ):
            pg.set_output_dir(out_dir)

    def _preview_in_ffplay(self, path: str) -> None:
        if not self._paths.ffplay or not path or not os.path.isfile(path):
            QMessageBox.information(self, "ffplay Unavailable", "ffplay.exe or media file not found.")
            return
        kw = {"creationflags": CREATE_NO_WINDOW} if os.name == "nt" else {}
        try:
            subprocess.Popen([self._paths.ffplay, "-autoexit", path], **kw)
        except Exception as exc:
            if is_antivirus_error(exc):
                QMessageBox.warning(self, "Blocked by Antivirus", f"{AV_BLOCKED_MSG}\n\nPlease allow ffplay.exe in your Antivirus.")
            else:
                QMessageBox.warning(self, "Playback Error", str(exc))

    def closeEvent(self, event) -> None:
        self.global_monitor.shutdown()
        if self._active_runner and self._active_runner.isRunning():
            self._active_runner.request_cancel()
            self._active_runner.wait(2000)
        for w in (self._cap_worker, self._gpu_worker, self._probe_worker):
            if w and w.isRunning():
                w.wait(1000)
        super().closeEvent(event)
