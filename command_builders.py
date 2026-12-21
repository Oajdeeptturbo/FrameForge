"""Pure-Python, GUI-decoupled FFmpeg command builders for FrameForge.

Every workflow (Trim, Merge, Split, Auto-Crop, Pro Upscale, HDR10 Preserve,
HDR → SDR Tone-Map, Export, Audio Normalize) lives here so it can be
unit-tested headlessly with synthetic test clips without importing PySide6.
"""

from __future__ import annotations

import os
import tempfile
from typing import Sequence

from ffmpeg_core import (
    JobSpec,
    MediaInfo,
    build_output_path,
    calculate_target_bitrate_kbps,
    parse_timestamp,
)


# Priority order: NVIDIA NVENC -> Intel QSV -> AMD AMF -> CPU
VIDEO_ENCODER_PRIORITY: dict[str, list[str]] = {
    "h264": ["h264_nvenc", "h264_qsv", "h264_amf", "libx264"],
    "hevc": ["hevc_nvenc", "hevc_qsv", "hevc_amf", "libx265"],
    "av1": ["av1_nvenc", "av1_qsv", "av1_amf", "libsvtav1", "libaom-av1"],
}


def select_best_encoder(
    family: str,
    hw_status: dict[str, bool] | None = None,
    available_encoders: set[str] | None = None,
) -> str:
    """Select the fastest working hardware encoder for a codec family before CPU fallback."""
    candidates = VIDEO_ENCODER_PRIORITY.get(family.lower(), VIDEO_ENCODER_PRIORITY["h264"])
    hw_status = hw_status or {}
    for c in candidates:
        if hw_status.get(c, False):
            return c
    if available_encoders:
        for c in candidates:
            if c in available_encoders and not any(t in c for t in ("_nvenc", "_qsv", "_amf")):
                return c
    return candidates[-1]


def hdr_preserve_flags(media: MediaInfo | None, encoder: str, force_preserve: bool = False) -> list[str]:
    """Return exact 10-bit pixel format & BT.2020/PQ/HLG color tags to preserve HDR integrity."""
    if not media:
        return []
    vs = media.video_stream
    if not (force_preserve or (vs and vs.is_hdr)):
        return []
    is_hw_10 = any(k in encoder for k in ("nvenc", "qsv", "amf"))
    pix_fmt = "p010le" if is_hw_10 else "yuv420p10le"
    prim = (vs.color_primaries if vs and vs.color_primaries else "bt2020")
    trc = (vs.color_transfer if vs and vs.color_transfer else "smpte2084")
    csp = (vs.color_space if vs and vs.color_space else "bt2020nc")
    flags = [
        "-pix_fmt", pix_fmt,
        "-color_primaries", prim,
        "-color_trc", trc,
        "-colorspace", csp,
    ]
    # Note: libx265 accepts explicit HDR signaling via x265-params for strict players
    if encoder == "libx265":
        flags.extend([
            "-x265-params",
            f"colorprim={prim}:transfer={trc}:colormatrix={csp}:hdr10-opt=1" if trc == "smpte2084"
            else f"colorprim={prim}:transfer={trc}:colormatrix={csp}",
        ])
    return flags


def rate_control_flags(encoder: str, quality: int = 20) -> list[str]:
    q = str(quality)
    if "nvenc" in encoder:
        return ["-rc", "vbr", "-cq", q, "-b:v", "0"]
    if "qsv" in encoder:
        return ["-global_quality", q]
    if "amf" in encoder:
        return ["-rc", "cqp", "-qp_i", q, "-qp_p", q]
    if "prores" in encoder or encoder == "ffv1":
        return []
    return ["-crf", q]


def explain_ffmpeg_error(stderr_text: str) -> str:
    """Translate cryptic FFmpeg stderr output into a concise, human-readable hint."""
    from ffmpeg_core import AV_BLOCKED_MSG, is_antivirus_error

    if is_antivirus_error(stderr_text):
        return f"{AV_BLOCKED_MSG}  (Whitelist FrameForge.exe & FFmpeg bin folder in your Antivirus / Windows Security.)"
    low = (stderr_text or "").lower()
    if "nvenc" in low and ("cannot load" in low or "no capable devices" in low or "driver" in low or "unsupported" in low):
        return "NVIDIA NVENC failed (driver too old, GPU busy, or unsupported codec/bit-depth). Try updating NVIDIA drivers or switching to Intel QSV / CPU (libx264/libx265)."
    if "qsv" in low and ("error" in low or "failed" in low):
        return "Intel Quick Sync (QSV) could not initialize. Try switching to NVENC or CPU encoding."
    if "10 bit" in low or "10-bit" in low or "p010" in low:
        return "The selected encoder does not support 10-bit pixel format. Switch to hevc_nvenc, av1_nvenc, libx265, or 8-bit yuv420p."
    if "could not find tag for codec" in low or "muxing overhead" in low or "not currently supported in container" in low:
        return "This codec is not compatible with the selected container format. Try saving as .mkv (Matroska), which supports almost every codec."
    if "no such file or directory" in low:
        return "Input file, subtitle, LUT, or output folder could not be found. Check that all file paths exist."
    if "permission denied" in low:
        return "Permission denied writing the output file. Make sure it isn't open in another player or choose a different output folder."
    if "no space left on device" in low:
        return "Your disk is full. Free up space or select another drive in Settings."
    if "invalid argument" in low or "option not found" in low:
        return "An invalid FFmpeg flag or filter option was passed. Check Extra Raw Flags or reset advanced options."
    lines = [l.strip() for l in (stderr_text or "").splitlines() if l.strip()]
    return lines[-1] if lines else "Unknown FFmpeg error. Check the Live FFmpeg Log tab for full details."


def build_trim_command(
    ffmpeg_bin: str,
    media: MediaInfo,
    start: str,
    end: str,
    lossless: bool = True,
    encoder: str = "libx264",
    quality: int = 18,
    output_path: str = "",
    output_dir: str = "",
    preserve_hdr: bool = True,
    extra_args: Sequence[str] | None = None,
) -> JobSpec:
    ext = os.path.splitext(media.path)[1] or ".mp4"
    out_path = output_path or build_output_path(media.path, "_trimmed", ext, output_dir)
    s_sec = parse_timestamp(start)
    e_sec = parse_timestamp(end)
    dur = max(0.0, e_sec - s_sec) if e_sec > s_sec else media.duration

    args = [ffmpeg_bin, "-y", "-ss", start.strip() or "0"]
    if end.strip():
        args.extend(["-to", end.strip()])
    args.extend(["-i", media.path])

    if lossless:
        args.extend(["-c", "copy", "-avoid_negative_ts", "make_zero"])
    else:
        args.extend(["-c:v", encoder, *rate_control_flags(encoder, quality)])
        if preserve_hdr and media.is_hdr:
            args.extend(hdr_preserve_flags(media, encoder, force_preserve=True))
        args.extend(["-c:a", "aac", "-b:a", "192k"])

    if extra_args:
        args.extend(extra_args)
    args.append(out_path)
    return JobSpec(f"Trim → {os.path.basename(out_path)}", args, out_path, dur, "Trim")


def build_split_command(
    ffmpeg_bin: str,
    media: MediaInfo,
    segment_seconds: int,
    reset_timestamps: bool = True,
    output_dir: str = "",
    extra_args: Sequence[str] | None = None,
) -> JobSpec:
    ext = os.path.splitext(media.path)[1] or ".mp4"
    base = os.path.splitext(build_output_path(media.path, "_part%03d", ext, output_dir))[0]
    out_pattern = f"{base}{ext}"
    args = [ffmpeg_bin, "-y", "-i", media.path, "-c", "copy", "-map", "0", "-f", "segment", "-segment_time", str(segment_seconds)]
    if reset_timestamps:
        args.extend(["-reset_timestamps", "1"])
    if extra_args:
        args.extend(extra_args)
    args.append(out_pattern)
    return JobSpec(f"Split ({segment_seconds}s) → {os.path.basename(out_pattern)}", args, os.path.dirname(out_pattern), media.duration, "Split")


def build_merge_command(
    ffmpeg_bin: str,
    clips: Sequence[str],
    output_path: str = "",
    output_dir: str = "",
    extra_args: Sequence[str] | None = None,
) -> JobSpec:
    list_file = os.path.join(tempfile.gettempdir(), "frameforge_concat.txt")
    with open(list_file, "w", encoding="utf-8") as fh:
        for c in clips:
            safe = c.replace("'", "'\\''")
            fh.write(f"file '{safe}'\n")
    ext = os.path.splitext(clips[0])[1] or ".mp4"
    out_path = output_path or build_output_path(clips[0], "_merged", ext, output_dir)
    args = [ffmpeg_bin, "-y", "-f", "concat", "-safe", "0", "-i", list_file, "-c", "copy"]
    if extra_args:
        args.extend(extra_args)
    args.append(out_path)
    return JobSpec(f"Merge {len(clips)} clips → {os.path.basename(out_path)}", args, out_path, 0.0, "Merge")


def build_crop_upscale_command(
    ffmpeg_bin: str,
    media: MediaInfo,
    crop_expr: str = "",
    scale_w: int = 0,
    scale_h: int = 0,
    algo: str = "lanczos",
    cas_strength: float = 0.0,
    deband: bool = False,
    encoder: str = "libx264",
    quality: int = 20,
    preserve_hdr: bool = True,
    output_path: str = "",
    output_dir: str = "",
    extra_args: Sequence[str] | None = None,
) -> JobSpec:
    out_path = output_path or build_output_path(media.path, "_upscaled", ".mp4", output_dir)
    vf: list[str] = []
    if crop_expr:
        vf.append(f"crop={crop_expr}")
    if scale_w and scale_h:
        vf.append(f"scale={scale_w}:{scale_h}:flags={algo}+accurate_rnd")
    if cas_strength > 0.01:
        vf.append(f"cas={cas_strength:.2f}")
    if deband:
        vf.append("deband")

    args = [ffmpeg_bin, "-y", "-i", media.path]
    if vf:
        args.extend(["-vf", ",".join(vf)])
    args.extend(["-c:v", encoder, *rate_control_flags(encoder, quality)])
    if preserve_hdr and media.is_hdr:
        args.extend(hdr_preserve_flags(media, encoder, force_preserve=True))
    args.extend(["-c:a", "copy"])
    if extra_args:
        args.extend(extra_args)
    args.append(out_path)
    return JobSpec(f"Crop/Upscale → {os.path.basename(out_path)}", args, out_path, media.duration, "Upscale")


def build_hdr_color_command(
    ffmpeg_bin: str,
    media: MediaInfo,
    mode: str = "preserve",  # "preserve", "tonemap", "none"
    tonemap_algo: str = "hable",
    npl: float = 100.0,
    encoder: str = "libx265",
    quality: int = 18,
    extra_vf: Sequence[str] | None = None,
    output_path: str = "",
    output_dir: str = "",
    extra_args: Sequence[str] | None = None,
) -> JobSpec:
    out_path = output_path or build_output_path(media.path, "_hdr" if mode == "preserve" else "_sdr", ".mp4", output_dir)
    vf: list[str] = []
    if mode == "tonemap":
        vf.extend([
            f"zscale=t=linear:npl={npl:g}",
            "format=gbrpf32le",
            "zscale=p=bt709",
            f"tonemap=tonemap={tonemap_algo}:desat=0",
            "zscale=t=bt709:m=bt709:r=tv",
            "format=yuv420p",
        ])
    if extra_vf:
        vf.extend(extra_vf)

    args = [ffmpeg_bin, "-y", "-i", media.path]
    if vf:
        args.extend(["-vf", ",".join(vf)])
    args.extend(["-c:v", encoder, *rate_control_flags(encoder, quality)])
    if mode == "preserve":
        args.extend(hdr_preserve_flags(media, encoder, force_preserve=True))
    elif mode == "tonemap":
        args.extend(["-color_primaries", "bt709", "-color_trc", "bt709", "-colorspace", "bt709"])
    args.extend(["-c:a", "copy"])
    if extra_args:
        args.extend(extra_args)
    args.append(out_path)
    return JobSpec(f"HDR/Color → {os.path.basename(out_path)}", args, out_path, media.duration, "HDR")


def build_audio_normalize_command(
    ffmpeg_bin: str,
    media: MediaInfo,
    target_lufs: float = -14.0,
    audio_encoder: str = "aac",
    bitrate: str = "192k",
    output_path: str = "",
    output_dir: str = "",
    extra_args: Sequence[str] | None = None,
) -> JobSpec:
    ext = os.path.splitext(media.path)[1] or ".mp4"
    out_path = output_path or build_output_path(media.path, "_norm", ext, output_dir)
    args = [
        ffmpeg_bin, "-y", "-i", media.path,
        "-c:v", "copy",
        "-af", f"loudnorm=I={target_lufs:g}:TP=-1.5:LRA=11",
        "-c:a", audio_encoder,
    ]
    if audio_encoder not in ("flac", "pcm_s16le", "pcm_s24le", "alac"):
        args.extend(["-b:a", bitrate])
    if extra_args:
        args.extend(extra_args)
    args.append(out_path)
    return JobSpec(f"Normalize ({target_lufs:g} LUFS) → {os.path.basename(out_path)}", args, out_path, media.duration, "Audio")


def build_export_target_size_command(
    ffmpeg_bin: str,
    media: MediaInfo,
    target_mb: float,
    encoder: str = "h264_nvenc",
    audio_kbps: int = 128,
    preserve_hdr: bool = True,
    output_path: str = "",
    output_dir: str = "",
) -> JobSpec:
    out_path = output_path or build_output_path(media.path, f"_{int(target_mb)}mb", ".mp4", output_dir)
    vbr = calculate_target_bitrate_kbps(target_mb, media.duration, audio_kbps)
    args = [
        ffmpeg_bin, "-y", "-i", media.path,
        "-c:v", encoder,
        "-b:v", f"{vbr}k",
        "-maxrate", f"{int(vbr * 1.3)}k",
        "-bufsize", f"{vbr * 2}k",
    ]
    if preserve_hdr and media.is_hdr:
        args.extend(hdr_preserve_flags(media, encoder, force_preserve=True))
    args.extend(["-c:a", "aac", "-b:a", f"{audio_kbps}k", "-movflags", "+faststart", out_path])
    return JobSpec(f"Target {target_mb:g}MB → {os.path.basename(out_path)}", args, out_path, media.duration, "Export")
