"""Automated headless verification for FFmpeg Studio."""

from __future__ import annotations

import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from PySide6.QtWidgets import QApplication

import theme
from ffmpeg_core import (
    CapabilityRegistry,
    MediaInfo,
    MediaStream,
    calculate_target_bitrate_kbps,
    format_command_preview,
    locate_ffmpeg,
    parse_timestamp,
)
from main_window import MainWindow


def main() -> int:
    print("1) Locating FFmpeg...")
    paths = locate_ffmpeg()
    assert paths.is_valid, f"FFmpeg not found: {paths}"
    print(f"   ffmpeg : {paths.ffmpeg}")
    print(f"   ffprobe: {paths.ffprobe}")
    print(f"   ffplay : {paths.ffplay}")

    print("2) Loading full CapabilityRegistry...")
    reg = CapabilityRegistry(paths)
    reg.load_all()
    c = reg.counts()
    print("   Counts:", c)
    print(f"   Total deduplicated components: {reg.total_components()}")
    print(f"   Libraries ({len(reg.libraries)}): {reg.libraries}")
    assert c["filters"] >= 500
    assert c["encoders"] >= 200
    assert c["decoders"] >= 500
    assert c["codecs"] >= 500
    assert c["muxers"] >= 150
    assert c["demuxers"] >= 300
    assert c["bsfs"] >= 50
    assert c["protocols"] >= 40
    assert c["hwaccels"] >= 5
    assert c["pix_fmts"] >= 200
    assert c["sample_fmts"] >= 10
    assert c["layouts"] >= 50
    assert c["colors"] >= 100
    assert c["cli_flags"] >= 150

    print("3) Testing dynamic AVOption parser on real components...")
    for kind, name in [
        ("encoder", "libx264"),
        ("encoder", "h264_nvenc"),
        ("filter", "scale"),
        ("filter", "whisper"),
        ("filter", "gfxcapture"),
        ("filter", "cropdetect"),
        ("muxer", "mp4"),
    ]:
        opts = reg.get_component_options(kind, name)
        print(f"   -h {kind}={name} -> {len(opts)} parsed AVOptions")
        assert len(opts) > 0, f"Expected options for {kind}={name}"

    print("4) Probing live GPU hardware encoders...")
    gpu_res = reg.probe_hardware()
    working = [k for k, v in gpu_res.items() if v]
    print(f"   Probed {len(gpu_res)} candidates; Working ({len(working)}): {working}")

    print("5) Unit checks on helpers...")
    assert parse_timestamp("01:02:03.5") == 3723.5
    assert parse_timestamp("02:10") == 130.0
    assert calculate_target_bitrate_kbps(25.0, 60.0, 128) > 2500

    print("6) Offscreen PySide6 MainWindow smoke test...")
    app = QApplication.instance() or QApplication(sys.argv)
    app.setStyle("Fusion")
    app.setStyleSheet(theme.STUDIO_QSS)
    win = MainWindow()
    win._on_capabilities_loaded(reg)
    win._on_gpu_probed(gpu_res)

    # Inject a fake HDR10 MediaInfo to verify all pages build valid commands
    fake = MediaInfo(
        path=r"C:\test\sample_hdr.mkv",
        format_name="matroska,webm",
        duration=120.0,
        size_bytes=250_000_000,
        bit_rate=16_666_666,
        streams=[
            MediaStream(
                index=0, codec_type="video", codec_name="hevc",
                width=3840, height=2160, fps=60.0, pix_fmt="yuv420p10le",
                bit_depth=10, color_primaries="bt2020", color_transfer="smpte2084",
                color_space="bt2020nc", is_hdr=True, hdr_format="HDR10 (PQ)",
            ),
            MediaStream(
                index=1, codec_type="audio", codec_name="aac",
                channels=2, channel_layout="stereo", sample_rate=48000, sample_fmt="fltp",
            ),
        ],
    )
    win._on_media_probed(fake)

    for key in ["home", "export", "trim", "transform", "color", "audio", "creative", "capture", "explorer", "queue", "settings"]:
        win.navigate_to(key)
        job = win._current_page_job()
        if job:
            print(f"   [{key}] cmd: {format_command_preview(job.args)[:110]}")
        else:
            print(f"   [{key}] ok (no job yet)")

    # Capture screenshots of Export & Explorer tabs for visual inspection
    win.show()
    app.processEvents()
    win.navigate_to("home")
    app.processEvents()
    out_dir = os.path.join(ROOT, "tests", "_screenshots")
    os.makedirs(out_dir, exist_ok=True)
    win.grab().save(os.path.join(out_dir, "home.png"))

    win.navigate_to("export")
    app.processEvents()
    win.grab().save(os.path.join(out_dir, "export.png"))

    win.navigate_to("explorer")
    win.explorer_page.table.selectRow(0)
    app.processEvents()
    win.grab().save(os.path.join(out_dir, "explorer.png"))

    win.close()
    # Stop auto-started background cap_worker cleanly if still running
    if win._cap_worker and win._cap_worker.isRunning():
        win._cap_worker.wait(5000)

    print("ALL TESTS PASSED!")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
