



https://github.com/user-attachments/assets/fb3f7d24-6e80-4edf-b989-3ae97bf4dcd3





https://github.com/user-attachments/assets/db5f1d22-1c8a-4ce9-8013-079bf8a26262

﻿# FrameForge (Beta)

**By Oajdeept || SingedBeet**

> **A fast, lightweight, zero-bloat Windows FFmpeg desktop studio built for everyday creators — no subscriptions, no ads, no tracking, no export watermarks.**

[![Download FrameForge.exe](https://img.shields.io/badge/Download-FrameForge.exe%20(22.25%20MB)-00D4FF?style=for-the-badge)](https://github.com/Oajdeeptturbo/FrameForge/raw/main/FrameForge.exe)
[![Release](https://img.shields.io/github/v/release/Oajdeeptturbo/FrameForge?include_prereleases&style=for-the-badge&color=7C5CFF)](https://github.com/Oajdeeptturbo/FrameForge/releases/tag/v1.0.0-beta)

---

## Promo & Live Walkthrough Videos

- **[FrameForge_Promo_20s.mp4](FrameForge_Promo_20s.mp4)** — 20-second 1080p studio promo
- **[FrameForge_Live_Walkthrough.mp4](FrameForge_Live_Walkthrough.mp4)** — Real live app walkthrough

---

## Download & Quick Start

1. Download **[FrameForge.exe](https://github.com/Oajdeeptturbo/FrameForge/releases/download/v1.0.0-beta/FrameForge.exe)** (**22.25 MB**, Windows 10/11 — latest frameless + fullscreen build).
2. Double-click **`FrameForge.exe`** — no Python or installation required.
3. On first launch, FrameForge searches for FFmpeg (`bin\`, `%LOCALAPPDATA%\FrameForge\bin\`, and `PATH`). If missing, it opens a one-click **FFmpeg Setup** window to download official builds automatically (no admin rights needed).
   *(Note: FFmpeg's `bin\` binaries are ~220 MB each, which exceeds GitHub's 100 MB per-file repo limit, so FrameForge installs them automatically on first run.)*
4. **Drop any video, audio, or image** anywhere onto the window and create! Outputs save to your **Pictures** folder by default with instant **Open File / Show in Folder / Preview in ffplay** buttons.

---

## Why FrameForge Exists & Why You Can Trust It

- **Built for Everyday Creators:** Skip waiting for 5–10 GB suites just to trim losslessly, shrink clips for Discord/WhatsApp, auto-crop black bars, upscale to 4K, preserve **true 10-bit HDR10**, color-grade with scopes & LUTs, or normalize audio.
- **100% Local & Offline:** Your media **never leaves your PC**. Zero cloud uploads, zero accounts, zero telemetry, zero ads, zero watermarks on your exported videos.
- **Verify SHA-256 Checksum:**
  ```text
  File   : FrameForge.exe
  Size   : 22.25 MB (23,333,888 bytes)
  SHA256 : E0716C40EC1E02FD9D0EA46C4B32472DA51ABF2E5B75D3DFF24090C1E11F043B
  ```
- **Antivirus Note:** Because this is a new, unsigned solo-project beta binary packaged with Nuitka (`--onefile`), Windows Defender or some antivirus software may show a false positive. Verify the SHA-256 above and allow/whitelist `FrameForge.exe` (and `%LOCALAPPDATA%\FrameForge\bin\`) if blocked.

---

## Highlights (15 Studio Views + Modern Frameless UI)

- **Modern Frameless Dark UI** with Aero Snap dragging, edge resize, `F11` fullscreen, and `Ctrl+M` Cinema Expand Monitor
- **Permanent Program Monitor** — Before/After split-wipe, RGB Histogram, 3-ch Waveform Parade, Vectorscope, Rule-of-Thirds/Safe-Area guides, zoom, loop, IN/OUT markers, and PNG snapshots
- **Hardware-First GPU Encoding** — Auto-probes **NVIDIA NVENC → Intel QSV → AMD AMF → CPU** + Target File Size (MB) calculator
- **True 10-bit HDR10 Integrity** — Preserves `p010le`/`yuv420p10le`, `bt2020`, PQ/HLG + one-click HDR → SDR tone-mapping
- **Multi-Track Timeline (`V1`/`T1`/`A1`)**, **Color Grading & PowerGrades**, **Power Windows & 2-Pass `vidstab` Stabilization**, **Keyframes & Curve Graph**, **4K CAS Upscaling**, **29 `xfade` Transitions**, **Green Screen**, **CapCut 9:16 Blur Reframe**, **AI Whisper Subtitles**, **Screen Capture / Live Streaming**, and **All 2,435+ FFmpeg Features Explorer**

---

## Solo Project Beta Notice

FrameForge is a **solo project currently in BETA**, so some bugs may occur. Please **[report any issues on GitHub Issues](https://github.com/Oajdeeptturbo/FrameForge/issues)** with your Windows version, GPU, and any text from **Logs & Settings → Live FFmpeg Log**.

**Made by Oajdeept || SingedBeet** • Website: **https://oajdeeptturbo.github.io/**
