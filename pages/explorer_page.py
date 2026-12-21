"""All-Features Explorer — unlocks EVERY SINGLE FFmpeg component (all 2,440+ items)
and dynamically generates native Qt option forms for ALL 4,012+ AVOptions via
`ffmpeg -h <kind>=<name>`, complete with a live Universal Pipeline Builder.
"""

from __future__ import annotations

import os

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QButtonGroup,
    QComboBox,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QSplitter,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

import theme
from ffmpeg_core import (
    CapabilityRegistry,
    ComponentItem,
    JobSpec,
    MediaInfo,
    build_output_path,
    split_extra_args,
)
from widgets import BadgePill, DynamicOptionsWidget, SectionCard, make_page_header


_CATEGORIES: list[tuple[str, str]] = [
    ("filters", "Filters"),
    ("encoders", "Encoders"),
    ("decoders", "Decoders"),
    ("codecs", "Codecs"),
    ("muxers", "Muxers"),
    ("demuxers", "Demuxers"),
    ("bsfs", "BSFs"),
    ("protocols", "Protocols"),
    ("devices", "Devices"),
    ("hwaccels", "HWAccels"),
    ("pix_fmts", "Pixel Fmts"),
    ("sample_fmts", "Sample Fmts"),
    ("layouts", "Layouts"),
    ("colors", "Colors"),
    ("cli_flags", "CLI Flags"),
]


class ExplorerPage(QWidget):
    command_changed = Signal()
    use_video_encoder = Signal(str)
    use_audio_encoder = Signal(str)
    use_container = Signal(str)

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._registry: CapabilityRegistry | None = None
        self._media: MediaInfo | None = None
        self._output_dir = ""
        self._active_category = "filters"
        self._filtered_items: list[ComponentItem] = []
        self._selected_item: ComponentItem | None = None

        self._vf_chain: list[str] = []
        self._af_chain: list[str] = []
        self._bsf_chain: list[str] = []
        self._cli_extras: list[str] = []

        outer = QVBoxLayout(self)
        outer.setContentsMargins(20, 16, 20, 14)
        outer.setSpacing(10)

        self.total_badge = BadgePill("Scanning...", theme.ACCENT_CYAN)
        outer.addWidget(
            make_page_header(
                "All-Features Explorer (Every FFmpeg Component)",
                "Search every codec, decoder, encoder, filter, muxer, demuxer, BSF, protocol, pixel format, color, and CLI flag — click any item to configure all of its native AVOptions.",
                self.total_badge,
            )
        )

        # Category Chip Strip
        chip_scroll = QScrollArea()
        chip_scroll.setWidgetResizable(True)
        chip_scroll.setFixedHeight(44)
        chip_scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        chip_host = QWidget()
        chip_lay = QHBoxLayout(chip_host)
        chip_lay.setContentsMargins(0, 0, 0, 2)
        chip_lay.setSpacing(6)
        self._cat_group = QButtonGroup(self)
        self._cat_group.setExclusive(True)
        self._cat_buttons: dict[str, QPushButton] = {}
        for key, label in _CATEGORIES:
            btn = QPushButton(label)
            btn.setObjectName("PresetChip")
            btn.setCheckable(True)
            if key == "filters":
                btn.setChecked(True)
            btn.clicked.connect(lambda _c=False, k=key: self._switch_category(k))
            self._cat_group.addButton(btn)
            self._cat_buttons[key] = btn
            chip_lay.addWidget(btn)
        chip_lay.addStretch(1)
        chip_scroll.setWidget(chip_host)
        outer.addWidget(chip_scroll)

        # Search Row
        srow = QHBoxLayout()
        self.search_edit = QLineEdit()
        self.search_edit.setPlaceholderText("Search by name, type, or description (e.g. nvenc, whisper, scale, hdr, cropdetect, h265, bt2020)...")
        self.search_edit.textChanged.connect(self._refresh_table)
        self.type_filter_cb = QComboBox()
        self.type_filter_cb.addItems(["All Types", "Video", "Audio", "Subtitle", "Multi", "Source", "Sink", "Hardware"])
        self.type_filter_cb.currentIndexChanged.connect(self._refresh_table)
        self.count_lbl = QLabel("0 items")
        self.count_lbl.setObjectName("MutedLabel")
        srow.addWidget(self.search_edit, 1)
        srow.addWidget(self.type_filter_cb)
        srow.addWidget(self.count_lbl)
        outer.addLayout(srow)

        # Main Splitter
        splitter = QSplitter(Qt.Orientation.Horizontal)

        # Left Table
        self.table = QTableWidget(0, 4)
        self.table.setHorizontalHeaderLabels(["Name", "Type", "Status / Info", "Description"])
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeMode.Stretch)
        self.table.setAlternatingRowColors(True)
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QTableWidget.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table.itemSelectionChanged.connect(self._on_row_selected)
        splitter.addWidget(self.table)

        # Right Dynamic Inspector & Options Builder
        right = QWidget()
        rlay = QVBoxLayout(right)
        rlay.setContentsMargins(10, 0, 0, 0)
        rlay.setSpacing(8)

        header_card = SectionCard()
        self.sel_title = QLabel("Select any FFmpeg item on the left")
        self.sel_title.setStyleSheet(f"font-size: 16px; font-weight: 700; color: {theme.ACCENT_CYAN};")
        self.sel_desc = QLabel("Its full native FFmpeg help & configurable AVOptions will appear here automatically.")
        self.sel_desc.setObjectName("MutedLabel")
        self.sel_desc.setWordWrap(True)
        header_card.add_widget(self.sel_title)
        header_card.add_widget(self.sel_desc)

        self.action_row = QHBoxLayout()
        self.act_primary = QPushButton("+ Add to Pipeline")
        self.act_primary.setObjectName("PrimaryBtn")
        self.act_primary.setEnabled(False)
        self.act_primary.clicked.connect(self._apply_primary_action)
        self.act_secondary = QPushButton("Use in Export Studio")
        self.act_secondary.setObjectName("AccentBtn")
        self.act_secondary.setVisible(False)
        self.act_secondary.clicked.connect(self._apply_secondary_action)
        self.opt_search = QLineEdit()
        self.opt_search.setPlaceholderText("Filter options...")
        self.opt_search.setMaximumWidth(180)
        self.opt_search.textChanged.connect(lambda t: self.dyn_opts.filter_options(t))
        self.action_row.addWidget(self.act_primary)
        self.action_row.addWidget(self.act_secondary)
        self.action_row.addStretch(1)
        self.action_row.addWidget(self.opt_search)
        header_card.add_layout(self.action_row)
        rlay.addWidget(header_card)

        self.detail_tabs = QTabWidget()
        opt_scroll = QScrollArea()
        opt_scroll.setWidgetResizable(True)
        self.dyn_opts = DynamicOptionsWidget()
        self.dyn_opts.options_changed.connect(self._on_opts_changed)
        opt_scroll.setWidget(self.dyn_opts)
        self.detail_tabs.addTab(opt_scroll, "Interactive Options (0)")

        self.raw_help = QPlainTextEdit()
        self.raw_help.setObjectName("CodeBox")
        self.raw_help.setReadOnly(True)
        self.detail_tabs.addTab(self.raw_help, "Raw FFmpeg Help")
        rlay.addWidget(self.detail_tabs, 1)

        splitter.addWidget(right)
        splitter.setSizes([520, 560])
        outer.addWidget(splitter, 1)

        # Bottom Custom Universal Pipeline Builder
        pipe_card = SectionCard(
            "Universal Custom Pipeline Builder",
            "Chain ANY of FFmpeg's 585 filters, 57 BSFs, and 4,012 options into a single job — runs directly via the bottom Run / Queue bar.",
        )
        pg = QGridLayout()
        pg.setSpacing(6)
        self.vf_edit = QLineEdit()
        self.vf_edit.setObjectName("CodeLine")
        self.vf_edit.setPlaceholderText("Custom -vf filter chain (comma-separated, e.g. scale=1920:-2,hqdn3d)")
        self.af_edit = QLineEdit()
        self.af_edit.setObjectName("CodeLine")
        self.af_edit.setPlaceholderText("Custom -af audio filter chain (e.g. loudnorm,afftdn)")
        self.bsf_edit = QLineEdit()
        self.bsf_edit.setObjectName("CodeLine")
        self.bsf_edit.setPlaceholderText("Custom -bsf:v bitstream filters (e.g. filter_units=remove_types=6)")
        self.pipe_enc_cb = QComboBox()
        self.pipe_enc_cb.setEditable(True)
        self.pipe_enc_cb.addItems(["copy", "libx264", "h264_nvenc", "hevc_nvenc", "libx265", "av1_nvenc"])
        self.pipe_clr_btn = QPushButton("Clear Pipeline")
        self.pipe_clr_btn.clicked.connect(self._clear_pipeline)

        for w in (self.vf_edit, self.af_edit, self.bsf_edit):
            w.textChanged.connect(lambda _t: self.command_changed.emit())
        self.pipe_enc_cb.currentTextChanged.connect(lambda _t: self.command_changed.emit())

        pg.addWidget(QLabel("-vf:"), 0, 0)
        pg.addWidget(self.vf_edit, 0, 1)
        pg.addWidget(QLabel("-af:"), 0, 2)
        pg.addWidget(self.af_edit, 0, 3)
        pg.addWidget(QLabel("-bsf:v:"), 1, 0)
        pg.addWidget(self.bsf_edit, 1, 1)
        pg.addWidget(QLabel("-c:v:"), 1, 2)
        erow = QHBoxLayout()
        erow.addWidget(self.pipe_enc_cb, 1)
        erow.addWidget(self.pipe_clr_btn)
        pg.addLayout(erow, 1, 3)
        pipe_card.add_layout(pg)

        # 1-Click FFmpeg Power Presets
        qrow = QHBoxLayout()
        qrow.setSpacing(6)
        qrow.addWidget(QLabel("Quick FFmpeg Recipes:"))
        for label, vf_val, af_val in [
            ("3×3 Contact Sheet", "fps=1/2,scale=480:-1,tile=3x3", ""),
            ("HQ Denoise (nlmeans)", "nlmeans", ""),
            ("Sin City Red", "colorhold=0xFF0000:0.25:0.05", ""),
            ("Edge Sketch", "edgedetect=mode=colormix", ""),
            ("Defish Lens", "lenscorrection=k1=-0.22:k2=-0.02", ""),
            ("Reverse Audio", "", "areverse"),
        ]:
            b = QPushButton(label)
            b.setObjectName("PresetChip")
            b.clicked.connect(lambda _c=False, v=vf_val, a=af_val: self._apply_quick_recipe(v, a))
            qrow.addWidget(b)
        qrow.addStretch(1)
        pipe_card.add_layout(qrow)

        outer.addWidget(pipe_card)

    def _apply_quick_recipe(self, vf_val: str, af_val: str) -> None:
        if vf_val:
            self.vf_edit.setText(vf_val)
            if self.pipe_enc_cb.currentText() == "copy":
                self.pipe_enc_cb.setCurrentText("h264_nvenc")
        if af_val:
            self.af_edit.setText(af_val)
        self.command_changed.emit()

    def set_registry(self, reg: CapabilityRegistry) -> None:
        self._registry = reg
        c = reg.counts()
        for key, label in _CATEGORIES:
            btn = self._cat_buttons.get(key)
            if btn:
                btn.setText(f"{label} ({c.get(key, 0)})")
        self.total_badge.set_tone(f"{reg.total_components():,} Components Loaded", theme.ACCENT_EMERALD)
        self._refresh_table()

    def set_media(self, info: MediaInfo) -> None:
        self._media = info
        self.command_changed.emit()

    def set_output_dir(self, out_dir: str) -> None:
        self._output_dir = out_dir

    def _switch_category(self, key: str) -> None:
        self._active_category = key
        self._refresh_table()

    def _refresh_table(self) -> None:
        if not self._registry:
            return
        items = self._registry.get_category(self._active_category)
        q = self.search_edit.text().strip().lower()
        tflt = self.type_filter_cb.currentText()

        filtered: list[ComponentItem] = []
        for it in items:
            if tflt != "All Types":
                if tflt.lower() not in it.media_type.lower() and tflt.lower() not in it.extra.lower():
                    continue
            if q and not (
                q in it.name.lower()
                or q in it.description.lower()
                or q in it.media_type.lower()
                or q in it.extra.lower()
            ):
                continue
            filtered.append(it)

        self._filtered_items = filtered
        self.count_lbl.setText(f"{len(filtered)} / {len(items)} items")
        self.table.setRowCount(len(filtered))
        for r, it in enumerate(filtered):
            self.table.setItem(r, 0, QTableWidgetItem(it.name))
            self.table.setItem(r, 1, QTableWidgetItem(it.media_type))
            self.table.setItem(r, 2, QTableWidgetItem(it.extra or it.flags))
            self.table.setItem(r, 3, QTableWidgetItem(it.description))

    def _on_row_selected(self) -> None:
        row = self.table.currentRow()
        if row < 0 or row >= len(self._filtered_items) or not self._registry:
            return
        it = self._filtered_items[row]
        self._selected_item = it
        self.sel_title.setText(f"{it.name}  [{it.kind.upper()}]")
        self.sel_desc.setText(f"{it.description}" + (f"   •   {it.extra}" if it.extra else ""))

        # Load native help & AVOptions dynamically
        raw = self._registry.get_component_help(it.kind, it.name)
        opts = self._registry.get_component_options(it.kind, it.name)
        self.dyn_opts.set_options(opts, self.opt_search.text())
        self.detail_tabs.setTabText(0, f"Interactive Options ({len(opts)})")
        self.raw_help.setPlainText(raw if raw.strip() else f"{it.kind}: {it.name}\n{it.description}\n{it.extra}")

        # Configure action buttons
        self.act_primary.setEnabled(True)
        self.act_secondary.setVisible(False)
        if it.kind == "filter":
            if it.media_type == "Audio":
                self.act_primary.setText("+ Add to -af Audio Pipeline")
            else:
                self.act_primary.setText("+ Add to -vf Video Pipeline")
        elif it.kind == "encoder":
            self.act_primary.setText("Use Encoder in Export Studio")
            self.act_secondary.setText("Use in Pipeline (-c:v)")
            self.act_secondary.setVisible(it.media_type == "Video")
        elif it.kind == "muxer":
            self.act_primary.setText("Use Container in Export Studio")
        elif it.kind == "bsf":
            self.act_primary.setText("+ Add to -bsf:v Pipeline")
        elif it.kind == "cli_flag":
            self.act_primary.setText("+ Append Flag to Pipeline")
        elif it.kind == "color":
            self.act_primary.setText(f"Copy Hex ({it.extra})")
        else:
            self.act_primary.setText("Copy Name")

    def _on_opts_changed(self) -> None:
        pass

    def _apply_primary_action(self) -> None:
        it = self._selected_item
        if not it:
            return
        if it.kind == "filter":
            opt_str = self.dyn_opts.to_filter_args()
            expr = f"{it.name}={opt_str}" if opt_str else it.name
            if it.media_type == "Audio":
                cur = self.af_edit.text().strip()
                self.af_edit.setText(f"{cur},{expr}" if cur else expr)
            else:
                cur = self.vf_edit.text().strip()
                self.vf_edit.setText(f"{cur},{expr}" if cur else expr)
            if self.pipe_enc_cb.currentText() == "copy" and it.media_type != "Audio":
                self.pipe_enc_cb.setCurrentText("libx264")
        elif it.kind == "encoder":
            if it.media_type == "Audio":
                self.use_audio_encoder.emit(it.name)
            else:
                self.use_video_encoder.emit(it.name)
        elif it.kind == "muxer":
            self.use_container.emit(it.name)
        elif it.kind == "bsf":
            cur = self.bsf_edit.text().strip()
            self.bsf_edit.setText(f"{cur},{it.name}" if cur else it.name)
        elif it.kind == "cli_flag":
            self._cli_extras.append(it.name)
            self.command_changed.emit()
        elif it.kind == "color":
            from PySide6.QtWidgets import QApplication
            QApplication.clipboard().setText(it.extra or it.name)
        else:
            from PySide6.QtWidgets import QApplication
            QApplication.clipboard().setText(it.name)

    def _apply_secondary_action(self) -> None:
        it = self._selected_item
        if it and it.kind == "encoder":
            self.pipe_enc_cb.setCurrentText(it.name)
            self._cli_extras.extend(self.dyn_opts.to_cli_flags())
            self.command_changed.emit()

    def _clear_pipeline(self) -> None:
        self.vf_edit.clear()
        self.af_edit.clear()
        self.bsf_edit.clear()
        self._cli_extras.clear()
        self.pipe_enc_cb.setCurrentText("copy")
        self.command_changed.emit()

    def build_preview_vf(self) -> str:
        return self.vf_edit.text().strip()

    def build_job(self, ffmpeg_bin: str, extra_args: list[str] | None = None) -> JobSpec | None:
        if not self._media or not self._media.path:
            return None
        inp = self._media.path
        out_path = build_output_path(inp, "_pipeline", ".mp4", self._output_dir)
        args = [ffmpeg_bin, "-y", "-i", inp]
        vf = self.vf_edit.text().strip()
        af = self.af_edit.text().strip()
        bsf = self.bsf_edit.text().strip()
        venc = self.pipe_enc_cb.currentText().strip() or "copy"
        if vf:
            args.extend(["-vf", vf])
            if venc == "copy":
                venc = "libx264"
        if af:
            args.extend(["-af", af])
        args.extend(["-c:v", venc])
        args.extend(["-c:a", "aac" if af else "copy"])
        if bsf:
            args.extend(["-bsf:v", bsf])
        if self._cli_extras:
            args.extend(self._cli_extras)
        if extra_args:
            args.extend(extra_args)
        args.append(out_path)
        return JobSpec(
            title=f"Custom Pipeline → {os.path.basename(out_path)}",
            args=args,
            output_path=out_path,
            duration_hint=self._media.duration,
            category="Explorer Pipeline",
        )
