"""Core FFmpeg backend engine: locator, live capability introspection (all 2,440+
components and 4,012+ AVOptions), GPU hardware probing, ffprobe inspector, and
deterministic command builder.
"""

from __future__ import annotations

import json
import os
import re
import shlex
import shutil
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

# Windows flag to suppress console flash in GUI/Nuitka builds
CREATE_NO_WINDOW = 0x08000000 if os.name == "nt" else 0

AV_BLOCKED_MSG = "The AntiVirus is blocking me 😕😞 plz allow"


def is_antivirus_error(err: object) -> bool:
    """Detect Windows Defender / antivirus interference (WinError 225/226/5, quarantine, block)."""
    winerr = getattr(err, "winerror", None)
    if winerr in (225, 226):
        return True
    if isinstance(err, PermissionError):
        return True
    text = str(err).lower()
    markers = (
        "winerror 225",
        "winerror 226",
        "virus",
        "potentially unwanted",
        "antivirus",
        "anti-virus",
        "blocked by",
        "quarantin",
        "operation did not complete successfully",
        "access is denied",
        "defender",
        "threat",
    )
    return any(m in text for m in markers)


def _subprocess_kwargs() -> dict[str, Any]:
    kwargs: dict[str, Any] = {}
    if os.name == "nt":
        kwargs["creationflags"] = CREATE_NO_WINDOW
    return kwargs


def _app_base_dir() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent


@dataclass
class FFmpegPaths:
    ffmpeg: str = ""
    ffprobe: str = ""
    ffplay: str = ""

    @property
    def is_valid(self) -> bool:
        return bool(self.ffmpeg and os.path.isfile(self.ffmpeg))


def managed_bin_dir() -> Path:
    """Persistent per-user directory for auto-installed FFmpeg binaries (no admin needed)."""
    if os.name == "nt":
        base = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~\\AppData\\Local")
        return Path(base) / "FrameForge" / "bin"
    return Path.home() / ".local" / "share" / "frameforge" / "bin"


def _candidate_bin_dirs() -> list[Path]:
    dirs: list[Path] = []
    # Check script dir, exe dir (Nuitka onefile), argv[0] dir, parent (dist/), and managed auto-install dir
    anchors = [Path(__file__).resolve().parent]
    if sys.executable:
        anchors.append(Path(sys.executable).resolve().parent)
    if sys.argv and sys.argv[0]:
        try:
            anchors.append(Path(sys.argv[0]).resolve().parent)
        except Exception:
            pass
    if hasattr(sys, "_MEIPASS"):
        anchors.append(Path(getattr(sys, "_MEIPASS")))

    seen: set[str] = set()
    for a in anchors:
        for d in (a / "bin", a, a.parent / "bin"):
            key = str(d)
            if key not in seen:
                seen.add(key)
                dirs.append(d)
    # Include persistent auto-install dir
    m_dir = managed_bin_dir()
    if str(m_dir) not in seen:
        dirs.append(m_dir)
    return dirs


def locate_ffmpeg(
    custom_ffmpeg: str = "",
    custom_ffprobe: str = "",
    custom_ffplay: str = "",
) -> FFmpegPaths:
    """Resolve ffmpeg, ffprobe, and ffplay: custom -> bundled bin/ -> PATH."""
    cand_dirs = _candidate_bin_dirs()

    def _resolve(name: str, custom: str) -> str:
        if custom and os.path.isfile(custom):
            return custom
        exe = f"{name}.exe" if os.name == "nt" else name
        for d in cand_dirs:
            if (d / exe).is_file():
                return str(d / exe)
        found = shutil.which(name)
        return found or ""

    ffmpeg = _resolve("ffmpeg", custom_ffmpeg)
    ffprobe = _resolve("ffprobe", custom_ffprobe)
    ffplay = _resolve("ffplay", custom_ffplay)
    # Check sibling of ffmpeg if ffprobe/ffplay not yet found
    if ffmpeg:
        sib = Path(ffmpeg).parent
        ext = ".exe" if os.name == "nt" else ""
        if not ffprobe and (sib / f"ffprobe{ext}").is_file():
            ffprobe = str(sib / f"ffprobe{ext}")
        if not ffplay and (sib / f"ffplay{ext}").is_file():
            ffplay = str(sib / f"ffplay{ext}")
    return FFmpegPaths(ffmpeg=ffmpeg, ffprobe=ffprobe, ffplay=ffplay)


@dataclass
class ComponentItem:
    kind: str  # encoder, decoder, codec, muxer, demuxer, filter, bsf, protocol, device, hwaccel, pix_fmt, sample_fmt, layout, color, cli_flag
    name: str
    flags: str = ""
    media_type: str = ""  # V, A, S, D, T, Multi, Source, Sink, Input, Output
    description: str = ""
    extra: str = ""  # e.g. hw status, bit depth, hex color, I/O signature


@dataclass
class AVOptionDef:
    name: str
    opt_type: str = ""
    flags: str = ""
    description: str = ""
    default: str = ""
    min_val: str = ""
    max_val: str = ""
    choices: list[tuple[str, str]] = field(default_factory=list)  # (value_name, description)
    section: str = ""


@dataclass
class MediaStream:
    index: int
    codec_type: str
    codec_name: str
    codec_long_name: str = ""
    profile: str = ""
    width: int = 0
    height: int = 0
    fps: float = 0.0
    avg_fps_str: str = ""
    pix_fmt: str = ""
    bit_depth: int = 0
    color_space: str = ""
    color_transfer: str = ""
    color_primaries: str = ""
    color_range: str = ""
    bitrate: int = 0
    channels: int = 0
    channel_layout: str = ""
    sample_rate: int = 0
    sample_fmt: str = ""
    language: str = ""
    title: str = ""
    is_hdr: bool = False
    hdr_format: str = ""
    raw: dict[str, Any] = field(default_factory=dict)


@dataclass
class MediaInfo:
    path: str
    format_name: str = ""
    format_long_name: str = ""
    duration: float = 0.0
    size_bytes: int = 0
    bit_rate: int = 0
    tags: dict[str, str] = field(default_factory=dict)
    streams: list[MediaStream] = field(default_factory=list)
    chapters: list[dict[str, Any]] = field(default_factory=list)
    raw_json: dict[str, Any] = field(default_factory=dict)

    @property
    def video_stream(self) -> MediaStream | None:
        return next((s for s in self.streams if s.codec_type == "video"), None)

    @property
    def audio_streams(self) -> list[MediaStream]:
        return [s for s in self.streams if s.codec_type == "audio"]

    @property
    def subtitle_streams(self) -> list[MediaStream]:
        return [s for s in self.streams if s.codec_type == "subtitle"]

    @property
    def is_hdr(self) -> bool:
        return any(s.is_hdr for s in self.streams if s.codec_type == "video")


def format_duration(seconds: float) -> str:
    if seconds <= 0:
        return "00:00:00"
    h = int(seconds // 3600)
    m = int((seconds % 3600) // 60)
    s = seconds % 60
    if s % 1:
        return f"{h:02d}:{m:02d}:{s:05.2f}"
    return f"{h:02d}:{m:02d}:{int(s):02d}"


def parse_timestamp(text: str) -> float:
    text = text.strip()
    if not text:
        return 0.0
    try:
        return max(0.0, float(text))
    except ValueError:
        pass
    parts = text.split(":")
    try:
        if len(parts) == 3:
            return max(0.0, int(parts[0]) * 3600 + int(parts[1]) * 60 + float(parts[2]))
        if len(parts) == 2:
            return max(0.0, int(parts[0]) * 60 + float(parts[1]))
    except ValueError:
        pass
    return 0.0


def format_bytes(num: float) -> str:
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if abs(num) < 1024.0:
            return f"{num:.1f} {unit}" if unit != "B" else f"{int(num)} B"
        num /= 1024.0
    return f"{num:.2f} PB"


def _run_text(args: list[str], timeout: float = 15.0) -> str:
    try:
        res = subprocess.run(
            args,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            **_subprocess_kwargs(),
        )
        return (res.stdout or "") + ("\n" + res.stderr if not res.stdout and res.stderr else "")
    except Exception:
        return ""


def _parse_fps(rate_str: str) -> float:
    if not rate_str or rate_str in ("0/0", "N/A"):
        return 0.0
    if "/" in rate_str:
        a, b = rate_str.split("/", 1)
        try:
            fa, fb = float(a), float(b)
            return fa / fb if fb != 0 else 0.0
        except ValueError:
            return 0.0
    try:
        return float(rate_str)
    except ValueError:
        return 0.0


def _infer_bit_depth(pix_fmt: str) -> int:
    if not pix_fmt:
        return 0
    m = re.search(r"(\d+)(?:le|be)", pix_fmt)
    if m:
        val = int(m.group(1))
        if val in (8, 9, 10, 12, 14, 16):
            return val
    if "p010" in pix_fmt or "10" in pix_fmt:
        return 10
    if "p012" in pix_fmt or "12" in pix_fmt:
        return 12
    if "p016" in pix_fmt or "16" in pix_fmt:
        return 16
    return 8


def inspect_media(paths: FFmpegPaths, file_path: str) -> MediaInfo:
    """Inspect a media file using ffprobe JSON output."""
    info = MediaInfo(path=file_path)
    if not file_path or not os.path.exists(file_path):
        return info
    if not paths.ffprobe:
        info.size_bytes = os.path.getsize(file_path)
        return info

    cmd = [
        paths.ffprobe,
        "-v", "quiet",
        "-print_format", "json",
        "-show_format",
        "-show_streams",
        "-show_chapters",
        file_path,
    ]
    try:
        res = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=20.0,
            **_subprocess_kwargs(),
        )
        data = json.loads(res.stdout or "{}")
    except Exception:
        info.size_bytes = os.path.getsize(file_path) if os.path.exists(file_path) else 0
        return info

    info.raw_json = data
    fmt = data.get("format", {})
    info.format_name = fmt.get("format_name", "")
    info.format_long_name = fmt.get("format_long_name", "")
    try:
        info.duration = float(fmt.get("duration", 0.0) or 0.0)
    except ValueError:
        info.duration = 0.0
    try:
        info.size_bytes = int(fmt.get("size", 0) or 0)
    except ValueError:
        info.size_bytes = os.path.getsize(file_path)
    try:
        info.bit_rate = int(fmt.get("bit_rate", 0) or 0)
    except ValueError:
        info.bit_rate = 0
    info.tags = {str(k): str(v) for k, v in (fmt.get("tags") or {}).items()}
    info.chapters = list(data.get("chapters") or [])

    for s in data.get("streams") or []:
        tags = {str(k): str(v) for k, v in (s.get("tags") or {}).items()}
        pix_fmt = s.get("pix_fmt", "")
        transfer = (s.get("color_transfer") or "").lower()
        primaries = (s.get("color_primaries") or "").lower()
        is_hdr = transfer in ("smpte2084", "arib-std-b67") or (
            primaries == "bt2020" and _infer_bit_depth(pix_fmt) >= 10
        )
        hdr_fmt = ""
        if transfer == "smpte2084":
            hdr_fmt = "HDR10 (PQ)"
            side_data = s.get("side_data_list") or []
            for sd in side_data:
                st = str(sd.get("side_data_type", "")).lower()
                if "dovi" in st or "dolby vision" in st:
                    hdr_fmt = "Dolby Vision"
                    break
        elif transfer == "arib-std-b67":
            hdr_fmt = "HDR (HLG)"
        elif is_hdr:
            hdr_fmt = "BT.2020 10-bit"

        fps_str = s.get("avg_frame_rate") or s.get("r_frame_rate") or ""
        fps = _parse_fps(fps_str)
        if fps <= 0:
            fps = _parse_fps(s.get("r_frame_rate") or "")
        try:
            br = int(s.get("bit_rate", 0) or 0)
        except ValueError:
            br = 0
        try:
            sr = int(s.get("sample_rate", 0) or 0)
        except ValueError:
            sr = 0

        info.streams.append(
            MediaStream(
                index=int(s.get("index", 0)),
                codec_type=s.get("codec_type", ""),
                codec_name=s.get("codec_name", ""),
                codec_long_name=s.get("codec_long_name", ""),
                profile=s.get("profile", ""),
                width=int(s.get("width", 0) or 0),
                height=int(s.get("height", 0) or 0),
                fps=fps,
                avg_fps_str=fps_str,
                pix_fmt=pix_fmt,
                bit_depth=_infer_bit_depth(pix_fmt) if s.get("codec_type") == "video" else 0,
                color_space=s.get("color_space", ""),
                color_transfer=s.get("color_transfer", ""),
                color_primaries=s.get("color_primaries", ""),
                color_range=s.get("color_range", ""),
                bitrate=br,
                channels=int(s.get("channels", 0) or 0),
                channel_layout=s.get("channel_layout", ""),
                sample_rate=sr,
                sample_fmt=s.get("sample_fmt", ""),
                language=tags.get("language", ""),
                title=tags.get("title", ""),
                is_hdr=is_hdr,
                hdr_format=hdr_fmt,
                raw=s,
            )
        )
    return info


class CapabilityRegistry:
    """Introspects and caches every FFmpeg component, count, GPU probe result, and AVOption."""

    HW_CANDIDATES: list[str] = [
        "h264_nvenc", "hevc_nvenc", "av1_nvenc",
        "h264_qsv", "hevc_qsv", "av1_qsv", "vp9_qsv", "mjpeg_qsv",
        "h264_amf", "hevc_amf", "av1_amf",
        "h264_mf", "hevc_mf", "av1_mf",
    ]

    def __init__(self, paths: FFmpegPaths) -> None:
        self.paths = paths
        self.version_line: str = "Not detected"
        self.version_short: str = "—"
        self.libraries: list[tuple[str, str]] = []
        self.build_flags: list[str] = []

        self.codecs: list[ComponentItem] = []
        self.decoders: list[ComponentItem] = []
        self.encoders: list[ComponentItem] = []
        self.muxers: list[ComponentItem] = []
        self.demuxers: list[ComponentItem] = []
        self.filters: list[ComponentItem] = []
        self.bsfs: list[ComponentItem] = []
        self.protocols: list[ComponentItem] = []
        self.devices: list[ComponentItem] = []
        self.hwaccels: list[ComponentItem] = []
        self.pix_fmts: list[ComponentItem] = []
        self.sample_fmts: list[ComponentItem] = []
        self.layouts: list[ComponentItem] = []
        self.colors: list[ComponentItem] = []
        self.cli_flags: list[ComponentItem] = []

        self.hw_encoder_status: dict[str, bool] = {}
        self.hw_accel_status: dict[str, bool] = {}
        self._options_cache: dict[tuple[str, str], list[AVOptionDef]] = {}
        self.loaded: bool = False
        self.gpu_probed: bool = False

    def load_all(self) -> None:
        if not self.paths.is_valid:
            return
        ff = self.paths.ffmpeg
        self._parse_version(_run_text([ff, "-hide_banner", "-version"]))
        self._parse_buildconf(_run_text([ff, "-hide_banner", "-buildconf"]))
        self.codecs = self._parse_codecs(_run_text([ff, "-hide_banner", "-codecs"]))
        self.decoders = self._parse_dec_enc(_run_text([ff, "-hide_banner", "-decoders"]), "decoder")
        self.encoders = self._parse_dec_enc(_run_text([ff, "-hide_banner", "-encoders"]), "encoder")
        self.muxers = self._parse_mux_demux(_run_text([ff, "-hide_banner", "-muxers"]), "muxer")
        self.demuxers = self._parse_mux_demux(_run_text([ff, "-hide_banner", "-demuxers"]), "demuxer")
        self.filters = self._parse_filters(_run_text([ff, "-hide_banner", "-filters"]))
        self.bsfs = self._parse_bsfs(_run_text([ff, "-hide_banner", "-bsfs"]))
        self.protocols = self._parse_protocols(_run_text([ff, "-hide_banner", "-protocols"]))
        self.devices = self._parse_devices(_run_text([ff, "-hide_banner", "-devices"]))
        self.hwaccels = self._parse_hwaccels(_run_text([ff, "-hide_banner", "-hwaccels"]))
        self.pix_fmts = self._parse_pix_fmts(_run_text([ff, "-hide_banner", "-pix_fmts"]))
        self.sample_fmts = self._parse_sample_fmts(_run_text([ff, "-hide_banner", "-sample_fmts"]))
        self.layouts = self._parse_layouts(_run_text([ff, "-hide_banner", "-layouts"]))
        self.colors = self._parse_colors(_run_text([ff, "-hide_banner", "-colors"]))
        self.cli_flags = self._parse_cli_flags(_run_text([ff, "-hide_banner", "-h", "long"], timeout=20.0))
        self.loaded = True

    def probe_hardware(self) -> dict[str, bool]:
        """Run fast 1-frame null encode tests on hardware encoders to verify real availability."""
        if not self.paths.is_valid:
            return {}
        ff = self.paths.ffmpeg
        enc_names = {e.name for e in self.encoders}
        results: dict[str, bool] = {}
        for enc in self.HW_CANDIDATES:
            if enc not in enc_names:
                continue
            cmd = [
                ff, "-hide_banner", "-loglevel", "error",
                "-f", "lavfi", "-i", "color=c=black:s=256x256:d=0.04:r=25",
                "-frames:v", "1",
                "-c:v", enc,
                "-f", "null", "-",
            ]
            try:
                res = subprocess.run(
                    cmd,
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    timeout=5.0,
                    **_subprocess_kwargs(),
                )
                results[enc] = res.returncode == 0
            except Exception:
                results[enc] = False
        self.hw_encoder_status = results

        # Tag encoder items with live status
        for item in self.encoders:
            if item.name in results:
                item.extra = "HW: Working" if results[item.name] else "HW: Unavailable"
            elif any(s in item.name for s in ("_nvenc", "_qsv", "_amf", "_mf", "_vaapi", "_vulkan")):
                item.extra = "HW: Untested"
        self.gpu_probed = True
        return results

    def counts(self) -> dict[str, int]:
        return {
            "codecs": len(self.codecs),
            "decoders": len(self.decoders),
            "encoders": len(self.encoders),
            "muxers": len(self.muxers),
            "demuxers": len(self.demuxers),
            "filters": len(self.filters),
            "bsfs": len(self.bsfs),
            "protocols": len(self.protocols),
            "devices": len(self.devices),
            "hwaccels": len(self.hwaccels),
            "pix_fmts": len(self.pix_fmts),
            "sample_fmts": len(self.sample_fmts),
            "layouts": len(self.layouts),
            "colors": len(self.colors),
            "cli_flags": len(self.cli_flags),
            "build_flags": len(self.build_flags),
        }

    def total_components(self) -> int:
        # Count unique entries without double-counting codecs or dual muxer/demuxer formats
        unique_fmt_names = {f.name for f in self.muxers} | {f.name for f in self.demuxers}
        return (
            len(self.decoders)
            + len(self.encoders)
            + len(unique_fmt_names)
            + len(self.filters)
            + len(self.bsfs)
            + len(self.protocols)
            + len(self.hwaccels)
            + len(self.pix_fmts)
            + len(self.sample_fmts)
            + len(self.layouts)
            + len(self.colors)
        )

    def get_category(self, key: str) -> list[ComponentItem]:
        mapping = {
            "filters": self.filters,
            "encoders": self.encoders,
            "decoders": self.decoders,
            "codecs": self.codecs,
            "muxers": self.muxers,
            "demuxers": self.demuxers,
            "bsfs": self.bsfs,
            "protocols": self.protocols,
            "devices": self.devices,
            "hwaccels": self.hwaccels,
            "pix_fmts": self.pix_fmts,
            "sample_fmts": self.sample_fmts,
            "layouts": self.layouts,
            "colors": self.colors,
            "cli_flags": self.cli_flags,
        }
        return mapping.get(key, [])

    def get_component_help(self, kind: str, name: str) -> str:
        if not self.paths.is_valid:
            return ""
        help_map = {
            "encoder": f"encoder={name}",
            "decoder": f"decoder={name}",
            "filter": f"filter={name}",
            "muxer": f"muxer={name}",
            "demuxer": f"demuxer={name}",
            "bsf": f"bsf={name}",
            "protocol": f"protocol={name}",
            "device": f"demuxer={name}",
        }
        arg = help_map.get(kind)
        if not arg:
            return ""
        return _run_text([self.paths.ffmpeg, "-hide_banner", "-h", arg], timeout=10.0)

    def get_component_options(self, kind: str, name: str) -> list[AVOptionDef]:
        cache_key = (kind, name)
        if cache_key in self._options_cache:
            return self._options_cache[cache_key]
        raw = self.get_component_help(kind, name)
        opts = parse_avoptions_help(raw)
        self._options_cache[cache_key] = opts
        return opts

    # --- Parsers ---
    def _parse_version(self, text: str) -> None:
        lines = [l.strip() for l in text.splitlines() if l.strip()]
        if lines:
            self.version_line = lines[0]
            m = re.search(r"ffmpeg version\s+(\S+)", lines[0])
            if m:
                self.version_short = m.group(1)
        libs: list[tuple[str, str]] = []
        for l in lines[1:]:
            m = re.match(r"^(lib\w+)\s+([\d.\s]+)\s*/", l)
            if m:
                libs.append((m.group(1), m.group(2).replace(" ", "")))
        self.libraries = libs

    def _parse_buildconf(self, text: str) -> None:
        flags: list[str] = []
        for l in text.splitlines():
            s = l.strip()
            if s.startswith("--enable-"):
                flags.append(s)
        self.build_flags = flags

    def _parse_codecs(self, text: str) -> list[ComponentItem]:
        out: list[ComponentItem] = []
        lines = text.splitlines()
        started = False
        for l in lines:
            if not started:
                if re.match(r"^\s*-+\s*$", l):
                    started = True
                continue
            m = re.match(r"^\s([D\.][E\.][VASDT\.][I\.][L\.][S\.])\s+(\S+)\s*(.*)$", l)
            if m:
                flags, name, desc = m.groups()
                mt = {"V": "Video", "A": "Audio", "S": "Subtitle", "D": "Data", "T": "Attachment"}.get(flags[2], "Other")
                caps = []
                if flags[0] == "D":
                    caps.append("Decode")
                if flags[1] == "E":
                    caps.append("Encode")
                if flags[4] == "L":
                    caps.append("Lossy")
                if flags[5] == "S":
                    caps.append("Lossless")
                out.append(ComponentItem("codec", name, flags, mt, desc.strip(), " · ".join(caps)))
        return out

    def _parse_dec_enc(self, text: str, kind: str) -> list[ComponentItem]:
        out: list[ComponentItem] = []
        lines = text.splitlines()
        started = False
        for l in lines:
            if not started:
                if re.match(r"^\s*-+\s*$", l):
                    started = True
                continue
            m = re.match(r"^\s([VASDT\.][F\.][S\.][X\.][B\.][D\.])\s+(\S+)\s*(.*)$", l)
            if m:
                flags, name, desc = m.groups()
                mt = {"V": "Video", "A": "Audio", "S": "Subtitle", "D": "Data", "T": "Attachment"}.get(flags[0], "")
                extra = ""
                if kind == "encoder" and any(k in name for k in ("_nvenc", "_qsv", "_amf", "_mf", "_vaapi", "_vulkan")):
                    extra = "Hardware"
                out.append(ComponentItem(kind, name, flags, mt, desc.strip(), extra))
        return out

    def _parse_mux_demux(self, text: str, kind: str) -> list[ComponentItem]:
        out: list[ComponentItem] = []
        lines = text.splitlines()
        started = False
        for l in lines:
            if not started:
                if re.match(r"^\s*-+\s*$", l):
                    started = True
                continue
            m = re.match(r"^\s([D\s][E\s][d\s]?)\s+(\S+)\s*(.*)$", l)
            if m:
                flags, name, desc = m.groups()
                mt = "Device" if "d" in flags else ("Muxer" if kind == "muxer" else "Demuxer")
                out.append(ComponentItem(kind, name, flags.strip(), mt, desc.strip()))
        return out

    def _parse_filters(self, text: str) -> list[ComponentItem]:
        out: list[ComponentItem] = []
        lines = text.splitlines()
        started = False
        for l in lines:
            if not started:
                if re.match(r"^\s*-+\s*$", l):
                    started = True
                continue
            m = re.match(r"^\s([T\.][S\.])\s+(\S+)\s+(\S+->\S+)\s*(.*)$", l)
            if m:
                flags, name, sig, desc = m.groups()
                inp, outp = sig.split("->", 1)
                if inp == "|":
                    mt = "Source"
                elif outp == "|":
                    mt = "Sink"
                elif re.fullmatch(r"A+", inp) and re.fullmatch(r"A+", outp):
                    mt = "Audio"
                elif re.fullmatch(r"V+", inp) and re.fullmatch(r"V+", outp):
                    mt = "Video"
                else:
                    mt = "Multi"
                caps = [sig]
                if flags[0] == "T":
                    caps.append("Timeline")
                if flags[1] == "S":
                    caps.append("Threaded")
                out.append(ComponentItem("filter", name, flags, mt, desc.strip(), " · ".join(caps)))
        return out

    def _parse_bsfs(self, text: str) -> list[ComponentItem]:
        out: list[ComponentItem] = []
        for l in text.splitlines()[1:]:
            name = l.strip()
            if name and " " not in name:
                out.append(ComponentItem("bsf", name, "", "Bitstream", "Packet-level bitstream filter"))
        return out

    def _parse_protocols(self, text: str) -> list[ComponentItem]:
        proto_modes: dict[str, set[str]] = {}
        mode = ""
        for l in text.splitlines():
            s = l.strip()
            if s == "Input:":
                mode = "Input"
            elif s == "Output:":
                mode = "Output"
            elif mode and s and not s.startswith("Supported protocols"):
                proto_modes.setdefault(s, set()).add(mode)
        out: list[ComponentItem] = []
        for name in sorted(proto_modes.keys()):
            modes = sorted(proto_modes[name])
            out.append(ComponentItem("protocol", name, "", "/".join(modes), f"Supported: {', '.join(modes)}"))
        return out

    def _parse_devices(self, text: str) -> list[ComponentItem]:
        out: list[ComponentItem] = []
        lines = text.splitlines()
        started = False
        for l in lines:
            if not started:
                if re.match(r"^\s*-+\s*$", l):
                    started = True
                continue
            m = re.match(r"^\s([D\s][E\s])\s+(\S+)\s*(.*)$", l)
            if m:
                flags, name, desc = m.groups()
                modes = []
                if "D" in flags:
                    modes.append("Input")
                if "E" in flags:
                    modes.append("Output")
                out.append(ComponentItem("device", name, flags.strip(), "/".join(modes), desc.strip()))
        return out

    def _parse_hwaccels(self, text: str) -> list[ComponentItem]:
        out: list[ComponentItem] = []
        for l in text.splitlines():
            s = l.strip()
            if s and not s.lower().startswith("hardware acceleration"):
                out.append(ComponentItem("hwaccel", s, "", "Hardware", f"Hardware acceleration API: {s}"))
        return out

    def _parse_pix_fmts(self, text: str) -> list[ComponentItem]:
        out: list[ComponentItem] = []
        lines = text.splitlines()
        started = False
        for l in lines:
            if not started:
                if re.match(r"^\s*-+\s*$", l):
                    started = True
                continue
            m = re.match(r"^([I\.][O\.][H\.][P\.][B\.])\s+(\S+)\s+(\d+)\s+(\d+)\s*(.*)$", l)
            if m:
                flags, name, nb, bpp, bit_depths = m.groups()
                caps = []
                if flags[0] == "I":
                    caps.append("In")
                if flags[1] == "O":
                    caps.append("Out")
                if flags[2] == "H":
                    caps.append("HW")
                if flags[3] == "P":
                    caps.append("Pal")
                mt = "Hardware" if flags[2] == "H" else "Pixel"
                desc = f"{nb} components, {bpp} bpp (depths: {bit_depths.strip()})"
                out.append(ComponentItem("pix_fmt", name, flags, mt, desc, "/".join(caps)))
        return out

    def _parse_sample_fmts(self, text: str) -> list[ComponentItem]:
        out: list[ComponentItem] = []
        for l in text.splitlines():
            m = re.match(r"^\s*(\S+)\s+(\d+)\s*$", l)
            if m and m.group(1).lower() != "name":
                name, depth = m.groups()
                planar = "Planar" if name.endswith("p") else "Packed"
                out.append(ComponentItem("sample_fmt", name, "", planar, f"{depth}-bit {planar.lower()} audio sample format", f"{depth}-bit"))
        return out

    def _parse_layouts(self, text: str) -> list[ComponentItem]:
        out: list[ComponentItem] = []
        mode = ""
        for l in text.splitlines():
            s = l.strip()
            if s.startswith("Individual channels"):
                mode = "Channel"
                continue
            if s.startswith("Standard channel layouts"):
                mode = "Layout"
                continue
            if not mode or not s or s.startswith("NAME"):
                continue
            parts = s.split(None, 1)
            if len(parts) == 2:
                out.append(ComponentItem("layout", parts[0], "", mode, parts[1].strip()))
        return out

    def _parse_colors(self, text: str) -> list[ComponentItem]:
        out: list[ComponentItem] = []
        for l in text.splitlines():
            m = re.match(r"^\s*(\S+)\s+(#[0-9a-fA-F]{6,8})\s*$", l)
            if m:
                out.append(ComponentItem("color", m.group(1), "", "Color", f"Named color {m.group(2)}", m.group(2)))
        return out

    def _parse_cli_flags(self, text: str) -> list[ComponentItem]:
        out: list[ComponentItem] = []
        seen: set[str] = set()
        section = "Global"
        for l in text.splitlines():
            sec_m = re.match(r"^([A-Za-z][A-Za-z0-9\s/()\-]+):\s*$", l)
            if sec_m and not l.startswith(" "):
                section = sec_m.group(1).strip()
                continue
            m = re.match(r"^(-\S+)(?:\s+<[^>]+>|\s+\S+)?\s{2,}(.+)$", l)
            if m:
                flag, desc = m.group(1).strip(), m.group(2).strip()
                if flag not in seen:
                    seen.add(flag)
                    out.append(ComponentItem("cli_flag", flag, "", section, desc))
        return out


def parse_avoptions_help(text: str) -> list[AVOptionDef]:
    """Parse `ffmpeg -h <kind>=<name>` output into structured AVOptionDef objects."""
    options: list[AVOptionDef] = []
    section = ""
    current: AVOptionDef | None = None

    opt_re = re.compile(
        r"^\s{2,4}-?([A-Za-z0-9_.\-]+)\s+<([^>]+)>\s+([E\.][D\.][F\.][V\.][A\.][S\.][R\.][X\.][B\.][T\.][P\.]+)\s*(.*)$"
    )
    choice_re = re.compile(
        r"^\s{4,}([A-Za-z0-9_.\-+]+)\s+(?:(?:-?\d+)\s+)?([E\.][D\.][F\.][V\.][A\.][S\.][R\.][X\.][B\.][T\.][P\.]+)\s*(.*)$"
    )
    sec_re = re.compile(r"^([A-Za-z0-9_.\-\s]+AVOptions):\s*$")

    for line in text.splitlines():
        sec_m = sec_re.match(line.strip())
        if sec_m:
            section = sec_m.group(1).strip()
            current = None
            continue

        opt_m = opt_re.match(line)
        if opt_m:
            name, opt_type, flags, rest = opt_m.groups()
            default = ""
            min_val = ""
            max_val = ""
            def_m = re.search(r"\(default\s+([^)]+)\)", rest)
            if def_m:
                default = def_m.group(1).strip().strip('"')
            rng_m = re.search(r"\(from\s+([^\s]+)\s+to\s+([^)]+)\)", rest)
            if rng_m:
                min_val, max_val = rng_m.group(1).strip(), rng_m.group(2).strip()
            current = AVOptionDef(
                name=name,
                opt_type=opt_type.strip(),
                flags=flags.strip(),
                description=rest.strip(),
                default=default,
                min_val=min_val,
                max_val=max_val,
                section=section,
            )
            options.append(current)
            continue

        if current is not None:
            ch_m = choice_re.match(line)
            if ch_m:
                cname, _cflags, cdesc = ch_m.groups()
                current.choices.append((cname.strip(), cdesc.strip()))

    return options


def format_command_preview(args: list[str]) -> str:
    """Format a command list into a readable Windows/POSIX-friendly preview string."""
    parts: list[str] = []
    for i, a in enumerate(args):
        if i == 0:
            parts.append(os.path.basename(a) if os.path.sep in a or "/" in a else a)
            continue
        if any(ch in a for ch in (' ', '\t', '"', ';', ',', '[', ']', '(', ')', '=', ':')) and not a.startswith("-"):
            if " " in a or '"' in a or ";" in a or "(" in a or ")" in a:
                parts.append('"' + a.replace('"', '\\"') + '"')
            else:
                parts.append(a)
        elif " " in a:
            parts.append('"' + a.replace('"', '\\"') + '"')
        else:
            parts.append(a)
    return " ".join(parts)


@dataclass
class JobSpec:
    """Represents a single queued FFmpeg task."""
    title: str
    args: list[str]
    output_path: str = ""
    duration_hint: float = 0.0
    category: str = "General"
    status: str = "Pending"  # Pending, Running, Done, Cancelled, Failed
    progress: float = 0.0
    speed: str = ""
    fps: str = ""
    bitrate: str = ""
    eta: str = ""
    error_log: str = ""
    job_id: int = 0


def get_pictures_dir() -> str:
    """Return the user's Pictures folder (creating it if needed)."""
    pics = os.path.join(os.path.expanduser("~"), "Pictures")
    if os.name == "nt":
        try:
            import ctypes
            from ctypes import wintypes
            buf = ctypes.create_unicode_buffer(wintypes.MAX_PATH)
            # CSIDL_MYPICTURES = 0x0027
            if ctypes.windll.shell32.SHGetFolderPathW(None, 0x0027, None, 0, buf) == 0 and buf.value:
                pics = buf.value
        except Exception:
            pass
    try:
        os.makedirs(pics, exist_ok=True)
    except Exception:
        pass
    return pics


def open_with_default_app(path: str) -> bool:
    if not path or not os.path.exists(path):
        return False
    try:
        if os.name == "nt":
            os.startfile(path)  # type: ignore[attr-defined]
        else:
            subprocess.Popen(["xdg-open", path])
        return True
    except Exception:
        return False


def reveal_in_explorer(path: str) -> bool:
    if not path:
        return False
    try:
        if os.name == "nt":
            norm = os.path.normpath(path)
            if os.path.isfile(norm):
                subprocess.Popen(["explorer.exe", f"/select,{norm}"])
                return True
            folder = norm if os.path.isdir(norm) else os.path.dirname(norm)
            if folder and os.path.isdir(folder):
                os.startfile(folder)  # type: ignore[attr-defined]
                return True
        else:
            folder = path if os.path.isdir(path) else os.path.dirname(path)
            if folder and os.path.isdir(folder):
                subprocess.Popen(["xdg-open", folder])
                return True
    except Exception:
        pass
    return False


def build_output_path(
    input_path: str,
    suffix: str,
    ext: str,
    output_dir: str = "",
) -> str:
    p = Path(input_path) if input_path else Path("output.mp4")
    target_dir = Path(output_dir) if output_dir and os.path.isdir(output_dir) else p.parent
    ext_clean = ext if ext.startswith(".") else f".{ext}"
    if not ext_clean or ext_clean == ".":
        ext_clean = p.suffix or ".mp4"
    return str(target_dir / f"{p.stem}{suffix}{ext_clean}")


def calculate_target_bitrate_kbps(target_mb: float, duration_sec: float, audio_kbps: int = 128) -> int:
    """Compute target video bitrate (kbps) to fit within target_mb."""
    if duration_sec <= 0.1 or target_mb <= 0:
        return 1000
    total_kbits = target_mb * 8192.0 * 0.96  # 4% container overhead safety margin
    total_kbps = total_kbits / duration_sec
    return max(100, int(total_kbps - audio_kbps))


def split_extra_args(text: str) -> list[str]:
    text = text.strip()
    if not text:
        return []
    try:
        return shlex.split(text, posix=(os.name != "nt"))
    except ValueError:
        return text.split()
