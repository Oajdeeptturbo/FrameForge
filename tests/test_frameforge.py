"""Headless unit & integration tests for FrameForge's decoupled command_builders.py.

Generates real synthetic SDR & 10-bit HDR10 test clips in %TEMP% and runs every
core workflow without importing PySide6.
"""

from __future__ import annotations

import os
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from command_builders import (
    build_audio_normalize_command,
    build_crop_upscale_command,
    build_export_target_size_command,
    build_hdr_color_command,
    build_merge_command,
    build_trim_command,
    explain_ffmpeg_error,
    select_best_encoder,
)
from ffmpeg_core import inspect_media, locate_ffmpeg


def _run(args: list[str]) -> None:
    res = subprocess.run(args, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60)
    if res.returncode != 0:
        raise AssertionError(f"FFmpeg failed ({res.returncode}):\nCMD: {' '.join(args)}\nERR:\n{res.stderr[-1000:]}")


def main() -> int:
    paths = locate_ffmpeg()
    assert paths.is_valid, "FFmpeg binary missing!"

    with tempfile.TemporaryDirectory(prefix="frameforge_test_") as td:
        sdr = os.path.join(td, "sdr.mp4")
        hdr = os.path.join(td, "hdr10.mkv")

        print("1) Generating synthetic SDR & real 10-bit HDR10 clips...")
        _run([
            paths.ffmpeg, "-y", "-hide_banner", "-loglevel", "error",
            "-f", "lavfi", "-i", "testsrc2=size=640x360:duration=2:rate=30",
            "-f", "lavfi", "-i", "sine=frequency=440:duration=2",
            "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p",
            "-c:a", "aac", sdr,
        ])
        _run([
            paths.ffmpeg, "-y", "-hide_banner", "-loglevel", "error",
            "-f", "lavfi", "-i", "testsrc2=size=640x360:duration=1.5:rate=30",
            "-f", "lavfi", "-i", "sine=frequency=440:duration=1.5",
            "-c:v", "libx265", "-preset", "ultrafast", "-pix_fmt", "yuv420p10le",
            "-color_primaries", "bt2020", "-color_trc", "smpte2084", "-colorspace", "bt2020nc",
            "-x265-params", "colorprim=bt2020:transfer=smpte2084:colormatrix=bt2020nc:hdr10-opt=1",
            "-c:a", "aac", hdr,
        ])

        sdr_info = inspect_media(paths, sdr)
        hdr_info = inspect_media(paths, hdr)
        assert not sdr_info.is_hdr
        assert hdr_info.is_hdr, f"Expected HDR detected on synthetic clip, got {hdr_info.video_stream}"
        print(f"   HDR detected via ffprobe: {hdr_info.video_stream.hdr_format}, {hdr_info.video_stream.pix_fmt}, {hdr_info.video_stream.bit_depth}-bit")

        print("2) Testing GPU-first encoder selection...")
        assert select_best_encoder("h264", {"h264_nvenc": True, "h264_qsv": True}) == "h264_nvenc"
        assert select_best_encoder("hevc", {"hevc_qsv": True}) == "hevc_qsv"
        assert select_best_encoder("av1", {}) == "libaom-av1"
        assert select_best_encoder("av1", {}, {"libsvtav1"}) == "libsvtav1"

        print("3) Testing Lossless Trim (-c copy)...")
        trim_job = build_trim_command(paths.ffmpeg, sdr_info, "00:00:00.2", "00:00:01.5", lossless=True, output_dir=td)
        _run(trim_job.args)
        assert os.path.isfile(trim_job.output_path)

        print("4) Testing Merge / Concat...")
        merge_job = build_merge_command(paths.ffmpeg, [sdr, sdr], output_dir=td)
        _run(merge_job.args)
        m_info = inspect_media(paths, merge_job.output_path)
        assert m_info.duration >= 3.8, f"Expected ~4s merged clip, got {m_info.duration}"
        print(f"   Merged duration: {m_info.duration:.2f}s")

        print("5) Testing Auto-Crop & Pro Upscale (Lanczos + CAS + Deband)...")
        up_job = build_crop_upscale_command(
            paths.ffmpeg, sdr_info, crop_expr="600:320:20:20", scale_w=1280, scale_h=720,
            algo="lanczos", cas_strength=0.4, deband=True, encoder="libx264", output_dir=td,
        )
        _run(up_job.args)
        u_info = inspect_media(paths, up_job.output_path)
        assert u_info.video_stream.width == 1280 and u_info.video_stream.height == 720
        print(f"   Upscaled output: {u_info.video_stream.width}x{u_info.video_stream.height}")

        print("6) Testing TRUE 10-bit HDR10 Integrity Preserve...")
        hdr_job = build_hdr_color_command(paths.ffmpeg, hdr_info, mode="preserve", encoder="libx265", output_dir=td)
        _run(hdr_job.args)
        hp_info = inspect_media(paths, hdr_job.output_path)
        vs = hp_info.video_stream
        assert vs.is_hdr and vs.bit_depth == 10 and vs.color_primaries == "bt2020" and vs.color_transfer == "smpte2084", (
            f"HDR10 integrity lost! Got {vs.pix_fmt} {vs.color_primaries} {vs.color_transfer}"
        )
        print(f"   HDR10 PRESERVED: {vs.pix_fmt}, {vs.color_primaries}/{vs.color_transfer}/{vs.color_space}")

        print("7) Testing HDR -> SDR Tone-Mapping (zscale + tonemap)...")
        sdr_job = build_hdr_color_command(paths.ffmpeg, hdr_info, mode="tonemap", tonemap_algo="hable", encoder="libx264", output_dir=td)
        _run(sdr_job.args)
        tm_info = inspect_media(paths, sdr_job.output_path)
        assert not tm_info.is_hdr and tm_info.video_stream.bit_depth == 8
        print(f"   Tone-mapped SDR output: {tm_info.video_stream.pix_fmt}, {tm_info.video_stream.color_primaries}")

        print("8) Testing Audio Normalize (loudnorm -14 LUFS)...")
        aud_job = build_audio_normalize_command(paths.ffmpeg, sdr_info, target_lufs=-14.0, output_dir=td)
        _run(aud_job.args)
        assert os.path.isfile(aud_job.output_path)

        print("9) Testing Target File Size Builder...")
        sz_job = build_export_target_size_command(paths.ffmpeg, sdr_info, target_mb=2.0, encoder="libx264", output_dir=td)
        _run(sz_job.args)
        assert os.path.isfile(sz_job.output_path)

        print("10) Testing Human-Readable Error Hints...")
        assert "NVENC" in explain_ffmpeg_error("Error: Cannot load nvcuda.dll / nvenc unsupported")
        assert ".mkv" in explain_ffmpeg_error("Could not find tag for codec flac in stream #0")
        assert "disk is full" in explain_ffmpeg_error("No space left on device")

    print("ALL 10 HEADLESS FRAMEFORGE INTEGRATION TESTS PASSED!")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
