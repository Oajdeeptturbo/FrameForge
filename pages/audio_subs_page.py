"""Audio, Subtitles & AI Whisper Transcription page."""

from __future__ import annotations

import os

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QFileDialog,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QRadioButton,
    QSpinBox,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from ffmpeg_core import CapabilityRegistry, JobSpec, MediaInfo, build_output_path
from widgets import SectionCard, make_output_row, make_page_header, make_scroll_container


class AudioSubsPage(QWidget):
    command_changed = Signal()

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._media: MediaInfo | None = None
        self._registry: CapabilityRegistry | None = None
        self._output_dir = ""

        scroll, _inner, lay = make_scroll_container()
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(scroll)

        lay.addWidget(
            make_page_header(
                "Audio, Subtitles & AI Whisper",
                "Extract, mute, mix, normalize loudness (loudnorm), denoise (afftdn), fix sync drift, burn/mux subtitles, and transcribe with FFmpeg's built-in Whisper filter.",
            )
        )

        self.tabs = QTabWidget()
        self.tabs.currentChanged.connect(lambda _i: self.command_changed.emit())

        # --- Tab 1: Audio Processing ---
        atab = QWidget()
        al = QVBoxLayout(atab)
        al.setContentsMargins(14, 14, 14, 14)
        al.setSpacing(12)

        acard = SectionCard("Audio Action Mode")
        self.mode_cb = QComboBox()
        self.mode_cb.addItems([
            "Process & Keep Video (re-encode audio only, copy video)",
            "Extract Audio Only (rip soundtrack)",
            "Mute Video Completely (-an, instant copy)",
            "Replace Audio Track (swap in external audio file)",
            "Mix External Audio With Original (amix)",
        ])
        self.mode_cb.currentIndexChanged.connect(lambda _i: self.command_changed.emit())
        acard.add_widget(self.mode_cb)

        ext_row = QHBoxLayout()
        self.ext_audio_edit = QLineEdit()
        self.ext_audio_edit.setPlaceholderText("External audio file (for Replace or Mix modes)...")
        self.ext_audio_edit.textChanged.connect(lambda _t: self.command_changed.emit())
        ext_btn = QPushButton("Browse Audio...")
        ext_btn.clicked.connect(self._pick_audio)
        ext_row.addWidget(self.ext_audio_edit, 1)
        ext_row.addWidget(ext_btn)
        acard.add_layout(ext_row)
        al.addWidget(acard)

        fcard = SectionCard("Audio Filters, Format & Sync")
        fg = QGridLayout()
        fg.setSpacing(10)

        self.aenc_cb = QComboBox()
        self.aenc_cb.addItems(["aac", "libmp3lame", "flac", "libopus", "libvorbis", "pcm_s16le", "pcm_s24le", "alac", "ac3", "eac3"])
        self.aenc_cb.currentTextChanged.connect(lambda _t: self.command_changed.emit())

        self.ab_cb = QComboBox()
        self.ab_cb.setEditable(True)
        self.ab_cb.addItems(["96k", "128k", "160k", "192k", "256k", "320k", "512k"])
        self.ab_cb.setCurrentText("192k")
        self.ab_cb.currentTextChanged.connect(lambda _t: self.command_changed.emit())

        self.sr_cb = QComboBox()
        self.sr_cb.addItems(["(Keep)", "8000", "16000", "22050", "44100", "48000", "96000", "192000"])
        self.sr_cb.currentTextChanged.connect(lambda _t: self.command_changed.emit())

        self.layout_cb = QComboBox()
        self.layout_cb.addItem("(Keep)", "")
        for l in ("mono", "stereo", "2.1", "5.1", "7.1"):
            self.layout_cb.addItem(l, l)
        self.layout_cb.currentIndexChanged.connect(lambda _i: self.command_changed.emit())

        self.sfmt_cb = QComboBox()
        self.sfmt_cb.addItem("(Auto)", "")
        self.sfmt_cb.currentIndexChanged.connect(lambda _i: self.command_changed.emit())

        self.vol_spin = QDoubleSpinBox()
        self.vol_spin.setRange(-40.0, 40.0)
        self.vol_spin.setValue(0.0)
        self.vol_spin.setSuffix(" dB")
        self.vol_spin.valueChanged.connect(lambda _v: self.command_changed.emit())

        self.offset_spin = QSpinBox()
        self.offset_spin.setRange(-60000, 60000)
        self.offset_spin.setValue(0)
        self.offset_spin.setSuffix(" ms")
        self.offset_spin.valueChanged.connect(lambda _v: self.command_changed.emit())

        self.loudnorm_chk = QCheckBox("Loudness Normalize (loudnorm)")
        self.loudnorm_chk.toggled.connect(lambda _v: self.command_changed.emit())
        self.lufs_cb = QComboBox()
        self.lufs_cb.addItem("YouTube / Spotify (-14 LUFS)", "-14")
        self.lufs_cb.addItem("Podcast / Apple (-16 LUFS)", "-16")
        self.lufs_cb.addItem("Broadcast EBU R128 (-24 LUFS)", "-24")
        self.lufs_cb.currentIndexChanged.connect(lambda _i: self.command_changed.emit())

        self.denoise_chk = QCheckBox("Reduce Background Hiss / Hum (afftdn)")
        self.denoise_chk.toggled.connect(lambda _v: self.command_changed.emit())

        fg.addWidget(QLabel("Audio Codec:"), 0, 0)
        fg.addWidget(self.aenc_cb, 0, 1)
        fg.addWidget(QLabel("Bitrate:"), 0, 2)
        fg.addWidget(self.ab_cb, 0, 3)

        fg.addWidget(QLabel("Sample Rate:"), 1, 0)
        fg.addWidget(self.sr_cb, 1, 1)
        fg.addWidget(QLabel("Channel Layout:"), 1, 2)
        fg.addWidget(self.layout_cb, 1, 3)

        fg.addWidget(QLabel("Sample Format:"), 2, 0)
        fg.addWidget(self.sfmt_cb, 2, 1)
        fg.addWidget(QLabel("Volume Gain:"), 2, 2)
        fg.addWidget(self.vol_spin, 2, 3)

        fg.addWidget(QLabel("Audio Sync Offset:"), 3, 0)
        fg.addWidget(self.offset_spin, 3, 1)
        fg.addWidget(self.denoise_chk, 3, 2, 1, 2)

        fg.addWidget(self.loudnorm_chk, 4, 0)
        fg.addWidget(self.lufs_cb, 4, 1, 1, 3)
        fcard.add_layout(fg)
        al.addWidget(fcard)

        aout_card = SectionCard("Output File")
        aorow, self.aout_edit, _ = make_output_row("Auto-generated output file")
        self.aout_edit.textChanged.connect(lambda _t: self.command_changed.emit())
        aout_card.add_layout(aorow)
        al.addWidget(aout_card)
        al.addStretch(1)
        self.tabs.addTab(atab, "Audio Tools")

        # --- Tab 2: Subtitles ---
        stab = QWidget()
        sl = QVBoxLayout(stab)
        sl.setContentsMargins(14, 14, 14, 14)
        sl.setSpacing(12)
        scard = SectionCard("Subtitles — Extract, Soft Mux, or Burn-In (Hardsub)")
        self.sub_extract_rb = QRadioButton("Extract Embedded Subtitle Track → .srt")
        self.sub_mux_rb = QRadioButton("Mux External .srt / .ass as Soft Subtitle (toggleable)")
        self.sub_burn_rb = QRadioButton("Burn-In External .srt / .ass Onto Video (hardsub)")
        self.sub_burn_rb.setChecked(True)
        for rb in (self.sub_extract_rb, self.sub_mux_rb, self.sub_burn_rb):
            rb.toggled.connect(lambda _v: self.command_changed.emit())
        scard.add_widget(self.sub_extract_rb)
        scard.add_widget(self.sub_mux_rb)
        scard.add_widget(self.sub_burn_rb)

        srow = QHBoxLayout()
        self.sub_file_edit = QLineEdit()
        self.sub_file_edit.setPlaceholderText("Path to .srt / .ass / .vtt subtitle file...")
        self.sub_file_edit.textChanged.connect(lambda _t: self.command_changed.emit())
        sbtn = QPushButton("Browse Subtitles...")
        sbtn.clicked.connect(self._pick_sub)
        srow.addWidget(self.sub_file_edit, 1)
        srow.addWidget(sbtn)
        scard.add_layout(srow)

        trrow = QHBoxLayout()
        trrow.addWidget(QLabel("Subtitle Track Index (for extract):"))
        self.sub_track_spin = QSpinBox()
        self.sub_track_spin.setRange(0, 32)
        self.sub_track_spin.valueChanged.connect(lambda _v: self.command_changed.emit())
        trrow.addWidget(self.sub_track_spin)
        trrow.addStretch(1)
        scard.add_layout(trrow)
        sl.addWidget(scard)
        sl.addStretch(1)
        self.tabs.addTab(stab, "Subtitles")

        # --- Tab 3: AI Whisper Transcription ---
        wtab = QWidget()
        wl = QVBoxLayout(wtab)
        wl.setContentsMargins(14, 14, 14, 14)
        wl.setSpacing(12)
        wcard = SectionCard(
            "AI Speech-to-Text Transcription (Built-in Whisper Filter)",
            "Uses FFmpeg 8/9's native `whisper` audio filter to generate .srt/.vtt/text transcripts using a local ggml Whisper model.",
        )
        wg = QGridLayout()
        self.w_model_edit = QLineEdit()
        self.w_model_edit.setPlaceholderText("Path to ggml-base.bin / ggml-medium.bin / ggml-large-v3.bin...")
        self.w_model_edit.textChanged.connect(lambda _t: self.command_changed.emit())
        wm_btn = QPushButton("Browse Model...")
        wm_btn.clicked.connect(self._pick_model)
        self.w_lang_cb = QComboBox()
        self.w_lang_cb.setEditable(True)
        self.w_lang_cb.addItems(["auto", "en", "hi", "es", "fr", "de", "ja", "zh", "pt", "ru", "ar"])
        self.w_lang_cb.currentTextChanged.connect(lambda _t: self.command_changed.emit())
        self.w_fmt_cb = QComboBox()
        self.w_fmt_cb.addItems(["srt", "json", "text"])
        self.w_fmt_cb.currentTextChanged.connect(lambda _t: self.command_changed.emit())
        self.w_gpu_chk = QCheckBox("Use GPU acceleration (use_gpu=1)")
        self.w_gpu_chk.setChecked(True)
        self.w_gpu_chk.toggled.connect(lambda _v: self.command_changed.emit())
        self.w_out_edit = QLineEdit()
        self.w_out_edit.setPlaceholderText("Output transcript path (auto .srt next to input)")
        self.w_out_edit.textChanged.connect(lambda _t: self.command_changed.emit())

        wg.addWidget(QLabel("Whisper Model (.bin):"), 0, 0)
        wg.addWidget(self.w_model_edit, 0, 1)
        wg.addWidget(wm_btn, 0, 2)
        wg.addWidget(QLabel("Language:"), 1, 0)
        wg.addWidget(self.w_lang_cb, 1, 1)
        wg.addWidget(QLabel("Format:"), 2, 0)
        wg.addWidget(self.w_fmt_cb, 2, 1)
        wg.addWidget(self.w_gpu_chk, 2, 2)
        wg.addWidget(QLabel("Transcript File:"), 3, 0)
        wg.addWidget(self.w_out_edit, 3, 1, 1, 2)
        wcard.add_layout(wg)
        wl.addWidget(wcard)
        wl.addStretch(1)
        self.tabs.addTab(wtab, "AI Whisper")

        lay.addWidget(self.tabs, 1)

    def set_registry(self, reg: CapabilityRegistry) -> None:
        self._registry = reg
        self.layout_cb.blockSignals(True)
        self.layout_cb.clear()
        self.layout_cb.addItem("(Keep)", "")
        for item in reg.layouts:
            if item.media_type == "Layout":
                self.layout_cb.addItem(f"{item.name} ({item.description})", item.name)
        self.layout_cb.blockSignals(False)

        self.sfmt_cb.blockSignals(True)
        self.sfmt_cb.clear()
        self.sfmt_cb.addItem("(Auto)", "")
        for s in reg.sample_fmts:
            self.sfmt_cb.addItem(f"{s.name} ({s.extra} {s.media_type})", s.name)
        self.sfmt_cb.blockSignals(False)

    def set_media(self, info: MediaInfo) -> None:
        self._media = info
        self.command_changed.emit()

    def set_output_dir(self, out_dir: str) -> None:
        self._output_dir = out_dir

    def _pick_audio(self) -> None:
        p, _ = QFileDialog.getOpenFileName(self, "Select Audio File", "", "Audio (*.mp3 *.wav *.flac *.aac *.m4a *.opus *.ogg);;All (*.*)")
        if p:
            self.ext_audio_edit.setText(p)

    def _pick_sub(self) -> None:
        p, _ = QFileDialog.getOpenFileName(self, "Select Subtitle File", "", "Subtitles (*.srt *.ass *.ssa *.vtt);;All (*.*)")
        if p:
            self.sub_file_edit.setText(p)

    def _pick_model(self) -> None:
        p, _ = QFileDialog.getOpenFileName(self, "Select Whisper GGML Model", "", "GGML Model (*.bin);;All (*.*)")
        if p:
            self.w_model_edit.setText(p)

    def build_job(self, ffmpeg_bin: str, extra_args: list[str] | None = None) -> JobSpec | None:
        if not self._media or not self._media.path:
            return None
        inp = self._media.path
        tab = self.tabs.currentIndex()

        if tab == 0:
            mode = self.mode_cb.currentIndex()
            aenc = self.aenc_cb.currentText()
            ext_map = {
                "libmp3lame": ".mp3", "flac": ".flac", "libopus": ".opus",
                "libvorbis": ".ogg", "pcm_s16le": ".wav", "pcm_s24le": ".wav",
                "alac": ".m4a", "aac": ".m4a", "ac3": ".ac3", "eac3": ".eac3",
            }
            if mode == 1:
                ext = ext_map.get(aenc, ".m4a")
                out_path = self.aout_edit.text().strip() or build_output_path(inp, "_audio", ext, self._output_dir)
            elif mode == 2:
                out_path = self.aout_edit.text().strip() or build_output_path(inp, "_muted", os.path.splitext(inp)[1] or ".mp4", self._output_dir)
            else:
                out_path = self.aout_edit.text().strip() or build_output_path(inp, "_audio_edit", os.path.splitext(inp)[1] or ".mp4", self._output_dir)

            args = [ffmpeg_bin, "-y"]
            off_ms = self.offset_spin.value()
            if off_ms != 0 and mode != 3:
                args.extend(["-itsoffset", f"{off_ms / 1000.0:.3f}"])
            args.extend(["-i", inp])

            ext_audio = self.ext_audio_edit.text().strip()
            if mode in (3, 4) and ext_audio:
                if off_ms != 0 and mode == 3:
                    args.extend(["-itsoffset", f"{off_ms / 1000.0:.3f}"])
                args.extend(["-i", ext_audio])

            if mode == 2:
                args.extend(["-c:v", "copy", "-an"])
            else:
                af: list[str] = []
                if abs(self.vol_spin.value()) > 0.01:
                    af.append(f"volume={self.vol_spin.value():g}dB")
                if self.denoise_chk.isChecked():
                    af.append("afftdn")
                if self.loudnorm_chk.isChecked():
                    lufs = self.lufs_cb.currentData()
                    af.append(f"loudnorm=I={lufs}:TP=-1.5:LRA=11")

                if mode == 1:
                    args.append("-vn")
                elif mode == 3 and ext_audio:
                    args.extend(["-map", "0:v:0", "-map", "1:a:0", "-c:v", "copy", "-shortest"])
                elif mode == 4 and ext_audio:
                    mix = "[0:a][1:a]amix=inputs=2:duration=longest:dropout_transition=2"
                    if af:
                        mix += "," + ",".join(af)
                    mix += "[aout]"
                    args.extend(["-filter_complex", mix, "-map", "0:v:0", "-map", "[aout]", "-c:v", "copy"])
                    af = []
                else:
                    args.extend(["-c:v", "copy"])

                if af:
                    args.extend(["-af", ",".join(af)])
                args.extend(["-c:a", aenc])
                if aenc not in ("flac", "pcm_s16le", "pcm_s24le", "alac"):
                    args.extend(["-b:a", self.ab_cb.currentText().strip() or "192k"])
                sr = self.sr_cb.currentText()
                if sr and not sr.startswith("("):
                    args.extend(["-ar", sr])
                lo = self.layout_cb.currentData()
                if lo:
                    args.extend(["-channel_layout", lo])
                sf = self.sfmt_cb.currentData()
                if sf:
                    args.extend(["-sample_fmt", sf])

            if extra_args:
                args.extend(extra_args)
            args.append(out_path)
            return JobSpec(
                title=f"Audio → {os.path.basename(out_path)}",
                args=args,
                output_path=out_path,
                duration_hint=self._media.duration,
                category="Audio",
            )

        if tab == 1:
            if self.sub_extract_rb.isChecked():
                out_path = build_output_path(inp, f"_sub{self.sub_track_spin.value()}", ".srt", self._output_dir)
                args = [ffmpeg_bin, "-y", "-i", inp, "-map", f"0:s:{self.sub_track_spin.value()}", out_path]
                return JobSpec(f"Extract Subs → {os.path.basename(out_path)}", args, out_path, self._media.duration, "Subtitles")
            sub_file = self.sub_file_edit.text().strip()
            if not sub_file:
                return None
            if self.sub_mux_rb.isChecked():
                out_path = build_output_path(inp, "_softsub", ".mkv", self._output_dir)
                args = [ffmpeg_bin, "-y", "-i", inp, "-i", sub_file, "-c", "copy", "-c:s", "srt", out_path]
                return JobSpec(f"Mux Soft Subs → {os.path.basename(out_path)}", args, out_path, self._media.duration, "Subtitles")
            out_path = build_output_path(inp, "_hardsub", ".mp4", self._output_dir)
            esc = sub_file.replace("\\", "/").replace(":", "\\:")
            args = [ffmpeg_bin, "-y", "-i", inp, "-vf", f"subtitles='{esc}'", "-c:v", "libx264", "-crf", "19", "-c:a", "copy", out_path]
            return JobSpec(f"Burn Subs → {os.path.basename(out_path)}", args, out_path, self._media.duration, "Subtitles")

        # AI Whisper filter
        model = self.w_model_edit.text().strip()
        if not model:
            return None
        fmt = self.w_fmt_cb.currentText()
        ext = ".json" if fmt == "json" else (".txt" if fmt == "text" else ".srt")
        out_txt = self.w_out_edit.text().strip() or build_output_path(inp, "_whisper", ext, self._output_dir)
        esc_m = model.replace("\\", "/").replace(":", "\\:")
        esc_d = out_txt.replace("\\", "/").replace(":", "\\:")
        lang = self.w_lang_cb.currentText().strip() or "auto"
        gpu = "true" if self.w_gpu_chk.isChecked() else "false"
        af = f"whisper=model='{esc_m}':language={lang}:use_gpu={gpu}:destination='{esc_d}':format={fmt}"
        args = [ffmpeg_bin, "-y", "-i", inp, "-vn", "-af", af, "-f", "null", "-"]
        if extra_args:
            args = args[:-2] + extra_args + args[-2:]
        return JobSpec(
            title=f"AI Whisper → {os.path.basename(out_txt)}",
            args=args,
            output_path=out_txt,
            duration_hint=self._media.duration,
            category="Whisper AI",
        )
