# FrameForge (Beta)

**By Oajdeept || SingedBeet**

> **A fast, lightweight, zero-bloat FFmpeg desktop studio for Windows — built for the everyday 80% of video editing, HDR10 processing, color grading, upscaling, VFX, and GPU-accelerated encoding creators actually do.**

[![Latest Release](https://img.shields.io/github/v/release/Oajdeeptturbo/FrameForge?include_prereleases&style=flat-square&color=00D4FF)](https://github.com/Oajdeeptturbo/FrameForge/releases)
[![Platform](https://img.shields.io/badge/Platform-Windows%2010%20%2F%2011-7C5CFF?style=flat-square)](https://github.com/Oajdeeptturbo/FrameForge/releases)
[![Status](https://img.shields.io/badge/Status-Solo%20Project%20%E2%80%A2%20Beta-F59E0B?style=flat-square)](https://github.com/Oajdeeptturbo/FrameForge/issues)

---

## Why I Built FrameForge (The Motive)

Most creators don't need to wait 20 seconds for a 5–10 GB video suite to launch just to:
- trim a clip without losing quality,
- shrink a huge recording to fit Discord/WhatsApp,
- auto-crop black bars and upscale cleanly to 4K,
- preserve **true 10-bit HDR10** instead of accidentally washing it out to SDR,
- throw on a quick color grade, LUT, green screen key, or `loudnorm`, or
- convert 10 files in a queue overnight.

**FFmpeg** can already do all of that faster and more accurately than almost anything else on earth — but memorizing 400+ cryptic command-line flags shouldn't be a barrier.

I built **FrameForge** as a **free, open-source solo project** to give everyday editors, gamers, YouTubers, and power users a clean, modern, DaVinci-inspired desktop GUI right on top of FFmpeg — **with zero subscriptions, zero ads, zero tracking, zero watermarks on your exported videos, and zero bloat.**

---

## Trust, Privacy & Transparency

You should **always** know what software you run on your PC:

- **100% Local & Offline Processing:** Your videos, audio, and images **never leave your computer**. There are no cloud uploads, no accounts, and no analytics/telemetry.
- **Open Source Code:** Every line of Python/PySide6 code powering `FrameForge.exe` is right here in this repository so you can inspect it or build it yourself with `build_exe.ps1`.
- **Official FFmpeg Builds Only:** If FFmpeg isn't already installed on your PC, FrameForge offers a one-click auto-installer that downloads directly from official Windows builds ([BtbN/FFmpeg-Builds](https://github.com/BtbN/FFmpeg-Builds) or [gyan.dev](https://www.gyan.dev/ffmpeg/builds/)). No hidden installers, no admin rights required (`%LOCALAPPDATA%\FrameForge\bin\`).
- **Why Might Windows Defender / Antivirus Warn You?**
  Because FrameForge is an **unsigned solo-developer beta executable** packaged with **Nuitka (`--onefile`)**, some antivirus scanners occasionally trigger a false positive simply because the binary is new and doesn't have an expensive EV code-signing certificate yet.
  - You can verify the exact `SHA-256` checksum listed on every release page.
  - Or build `FrameForge.exe` yourself from this repo.
  - If blocked, add an exclusion for `FrameForge.exe` and `%LOCALAPPDATA%\FrameForge\bin\` in **Windows Security → Virus & threat protection → Exclusions**.
- **No Export Watermarks:** The `Oajdeept || SingedBeet` credit only appears inside the app interface/about info — your exported videos stay **100% clean**.

---

## Download & Quick Start

1. Go to **[Releases](https://github.com/Oajdeeptturbo/FrameForge/releases)** and download **`FrameForge.exe`** (~22.2 MB).
2. Double-click **`FrameForge.exe`** — no Python or installation required.
3. On first launch, FrameForge automatically searches for FFmpeg (`bin\`, `%LOCALAPPDATA%\FrameForge\bin\`, and `PATH`). If FFmpeg isn't installed, it opens a clean **FFmpeg Setup** window to download & install it in one click (or use WinGet / locate manually).
4. **Drop any video, audio, or image** anywhere onto the window and start editing!
5. Rendered files save cleanly to your **Pictures** folder by default (changeable in **Logs & Settings**), with instant **Open File**, **Show in Folder**, and **Preview in ffplay** buttons as soon as a render completes.

---

## Features (15 Studio Views)

| View | What It Does |
| --- | --- |
| **Permanent Program Monitor** | Always-visible across tabs: Before/After split-wipe comparison, RGB Histogram, 3-Channel Waveform Parade (Y/U/V), Vectorscope, Rule-of-Thirds/Safe-Area guides, zoom (`Fit`/`50%`/`100%`/`200%`), frame step, loop, visual IN/OUT markers, and PNG snapshots. |
| **Home & Media Inspector** | Instant `ffprobe` summary cards (resolution, FPS, codec, bitrate, duration, size), **10-bit / HDR10 / HLG / Dolby Vision** detection badges, stream table, chapters, metadata, and raw JSON. |
| **Multi-Track Visual Timeline** | `V1` video clips (trim, split at playhead, reorder, delete), `T1` timed title cues, and `A1` background music/voiceover track. |
| **Export & Hardware Studio** | Auto-probes real working GPU encoders (**NVENC → QSV → AMF → CPU**), every compiled encoder/muxer/pixel format, CRF/CQ/VBR/CBR/**Target File Size (MB)** calculator, one-click presets (Remux, YouTube 4K HDR, AV1, Discord ≤25 MB, WhatsApp ≤16 MB, FFV1, ProRes), and **All Encoder Options** dynamic form. |
| **Trim, Cut, Split & Merge** | Instant lossless trim (`-c copy`), frame-accurate re-encode cut (HDR-safe), equal-length splitting (`segment`), and multi-clip merge (`concat`). |
| **Crop, Resize & Upscale** | One-click `cropdetect` black-bar removal with live frame preview, Lanczos/Spline scaling, 9:16 Shorts padding, speed/slow-mo (`setpts` + synced `atempo`), FPS/`minterpolate`, deinterlace (`yadif`/`bwdif`), denoise (`hqdn3d`), sharpen, rotate/flip. |
| **Color Grading & HDR** | 10 cinematic looks, primary exposure/contrast/saturation/gamma/temperature/hue sliders, **Lift/Gamma/Gain** color balance wheels, **Vibrance**, **Auto-Balance (`normalize`)**, **Soft Skin (`bilateral`)**, `.cube` 3D LUTs, **Save/Load PowerGrades (`.json`)**, **HDR10 10-bit Preserve**, HDR → SDR tone-mapping (`zscale` + `tonemap`), and `colordetect`. |
| **Upscale, VFX & CapCut Studio** | Multi-stage **4K / 2× CAS Upscaling** + deband, **Green Screen Chroma Key** (replace BG or transparent WebM), **29 `xfade` transitions**, **16:9 → 9:16 blurred background**, **auto-silence remover**, **animated bottom progress bar**, reverse, Ken Burns zoom, RGB glitch, motion blur, glow, mirror, echo trails, neon edge sketch, Sin City `colorhold`, pixelate, lens defish, camera shake, vintage film, boomerang loop, 360° VR flatten, and **4 audio visualizers** (`showwaves`/`showfreqs`/`showspectrum`/`showcqt`). |
| **Keyframes & Graph Editor** | Visual easing curve graph (Linear, Ease In, Ease Out, Ease In-Out, Pulse/Bounce) animating Zoom/Scale, Rotation, Blur Focus Rack, and Fade In opacity. |
| **Power Windows & Stabilization** | 5 selective region mask modes (blur, pixelate, color pop, spotlight outside, background blur) + true **2-Pass Optical Video Stabilization (`vidstabdetect` + `vidstabtransform`)**. |
| **Audio, Subtitles & AI Whisper** | Extract/mute/replace/mix (`amix`), loudness normalize (`loudnorm` YouTube/Podcast/Broadcast), denoise (`afftdn`), lip-sync offset, channel layouts & sample formats, soft/hard subtitles, and local **AI Whisper** speech-to-text transcription. |
| **GIF, Overlays & Metadata** | Watermark/PiP (`overlay`), side-by-side (`hstack`/`vstack`), `drawtext` (auto Windows font + 140 named colors), HQ palette GIF & animated WebP maker, frame/sequence extraction, cover image + audio → video, and lossless metadata editor. |
| **Capture & Live Stream** | Windows `gfxcapture` / `gdigrab` screen recording, `dshow` webcam/mic, `lavfi` test patterns, and live streaming (`RTMP`/`SRT`/`HLS`/`DASH`/`RTSP`/`UDP`). |
| **All-Features Explorer** | Search every single **2,435+ FFmpeg component** (filters, encoders, decoders, codecs, muxers, demuxers, BSFs, protocols, devices, hwaccels, pixel/sample formats, layouts, colors, CLI flags) with **dynamically generated interactive option forms**, quick recipes, and a custom pipeline builder. |
| **Render Queue, Logs & Settings** | Sequential batch queue with live `-progress pipe:1` telemetry (%, FPS, speed multiplier, bitrate, ETA), graceful `q` cancel with 3s safety fallback, human-readable error hints, full stderr logs, binary path config, and GPU re-probing. |

---

## Honest Scope (What It Is — and Isn't)

I believe in being straight with users:
- FrameForge is **not** a 100% clone of full DaVinci Resolve Studio or After Effects. It does **not** include neural AI masking (*Magic Mask / Roto Brush*), 3D camera tracking/lights/particles, Fusion-style node compositing, or a VST3 DAW mixer (*Fairlight*).
- What it **does** give you is a blazing-fast, **22.2 MB** Windows studio covering **the everyday ~80–85% of creator editing, HDR, upscaling, grading, audio, and GPU encoding workflows** — plus full access to every tool inside FFmpeg 9.1.

---

## Keyboard Shortcuts

- `Ctrl+O` — Open media file
- `Ctrl+Enter` — Run current job immediately
- `Space` — Play / Pause preview monitor
- `I` / `O` — Set IN / OUT trim markers at playhead
- `←` / `→` — Step ±1 frame (`Shift+←` / `Shift+→` for ±5s)
- `Home` / `End` — Jump to start / end (or IN / OUT marker)

---

## Build From Source (Windows)

```powershell
git clone https://github.com/Oajdeeptturbo/FrameForge.git
cd FrameForge
.\build_exe.ps1
```

Creates `.venv`, installs `PySide6` + `nuitka`, generates `app.ico`, bundles local FFmpeg binaries if found on `PATH`, compiles in `%TEMP%` (to prevent OneDrive locking), and outputs `dist\FrameForge.exe`.

Run directly from Python source:

```powershell
.\run.ps1
```

---

## Feedback & Bug Reports (Beta)

FrameForge is a **solo project currently in beta** — if you hit a bug, crash, or have a feature request, please **[open an Issue on GitHub](https://github.com/Oajdeeptturbo/FrameForge/issues)** with:
1. Your Windows version and GPU (NVIDIA / Intel / AMD),
2. What tab/action caused the issue, and
3. Any error text from the **Logs & Settings → Live FFmpeg Log** tab.

---

**Made with passion by Oajdeept || SingedBeet**
