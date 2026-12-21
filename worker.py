"""Background QThread workers for FFmpeg Studio: non-blocking capability loading,
GPU hardware probing, ffprobe inspection, cropdetect, frame extraction, and
crash-safe FFmpeg job execution with `-progress pipe:1` and graceful `q` cancel.
"""

from __future__ import annotations

import collections
import os
import re
import subprocess
import time
from typing import Any

from PySide6.QtCore import QThread, Signal

from ffmpeg_core import (
    CREATE_NO_WINDOW,
    CapabilityRegistry,
    FFmpegPaths,
    JobSpec,
    MediaInfo,
    format_duration,
    inspect_media,
)


def _subproc_flags() -> dict[str, Any]:
    return {"creationflags": CREATE_NO_WINDOW} if os.name == "nt" else {}


class CapabilityLoaderWorker(QThread):
    """Loads all FFmpeg capabilities and optionally probes real GPU encoders."""

    loaded = Signal(object)  # CapabilityRegistry
    gpu_probed = Signal(dict)  # dict[str, bool]
    status = Signal(str)

    def __init__(self, paths: FFmpegPaths, probe_gpu: bool = True, parent=None) -> None:
        super().__init__(parent)
        self.paths = paths
        self.probe_gpu = probe_gpu

    def run(self) -> None:
        reg = CapabilityRegistry(self.paths)
        if not self.paths.is_valid:
            self.status.emit("FFmpeg executable not found")
            self.loaded.emit(reg)
            return
        self.status.emit("Scanning FFmpeg components...")
        reg.load_all()
        self.loaded.emit(reg)
        if self.probe_gpu:
            self.status.emit("Probing GPU hardware encoders...")
            res = reg.probe_hardware()
            self.gpu_probed.emit(res)
        self.status.emit("Ready")


class GPUProbeWorker(QThread):
    finished_probe = Signal(dict)

    def __init__(self, registry: CapabilityRegistry, parent=None) -> None:
        super().__init__(parent)
        self.registry = registry

    def run(self) -> None:
        res = self.registry.probe_hardware()
        self.finished_probe.emit(res)


class ProbeWorker(QThread):
    probed = Signal(object)  # MediaInfo

    def __init__(self, paths: FFmpegPaths, file_path: str, parent=None) -> None:
        super().__init__(parent)
        self.paths = paths
        self.file_path = file_path

    def run(self) -> None:
        info = inspect_media(self.paths, self.file_path)
        self.probed.emit(info)


class CropDetectWorker(QThread):
    detected = Signal(str, str)  # (crop_expr, raw_info)

    def __init__(self, paths: FFmpegPaths, file_path: str, start_sec: float = 0.0, parent=None) -> None:
        super().__init__(parent)
        self.paths = paths
        self.file_path = file_path
        self.start_sec = start_sec

    def run(self) -> None:
        if not self.paths.is_valid or not os.path.isfile(self.file_path):
            self.detected.emit("", "No valid input file.")
            return
        cmd = [
            self.paths.ffmpeg, "-hide_banner",
            "-ss", f"{max(0.0, self.start_sec):.2f}",
            "-i", self.file_path,
            "-t", "12",
            "-vf", "cropdetect=limit=24:round=2:reset=0",
            "-f", "null", "-",
        ]
        try:
            res = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=30.0,
                **_subproc_flags(),
            )
            crops = re.findall(r"crop=(\d+:\d+:\d+:\d+)", res.stderr or "")
            if crops:
                most_common = collections.Counter(crops).most_common(1)[0][0]
                self.detected.emit(most_common, f"Detected across {len(crops)} frames: crop={most_common}")
            else:
                self.detected.emit("", "No black bars detected (or unreadable frames).")
        except Exception as exc:
            self.detected.emit("", f"cropdetect failed: {exc}")


class ColorDetectWorker(QThread):
    detected = Signal(str)

    def __init__(self, paths: FFmpegPaths, file_path: str, parent=None) -> None:
        super().__init__(parent)
        self.paths = paths
        self.file_path = file_path

    def run(self) -> None:
        if not self.paths.is_valid or not os.path.isfile(self.file_path):
            self.detected.emit("No valid input file.")
            return
        cmd = [
            self.paths.ffmpeg, "-hide_banner",
            "-i", self.file_path,
            "-frames:v", "15",
            "-vf", "colordetect",
            "-f", "null", "-",
        ]
        try:
            res = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=25.0,
                **_subproc_flags(),
            )
            lines = [
                l.strip() for l in (res.stderr or "").splitlines()
                if "colordetect" in l.lower() or "range" in l.lower() or "alpha" in l.lower()
            ]
            self.detected.emit("\n".join(lines[-12:]) if lines else "colordetect completed (no anomalies reported).")
        except Exception as exc:
            self.detected.emit(f"colordetect failed: {exc}")


class FramePreviewWorker(QThread):
    ready = Signal(bytes)

    def __init__(self, paths: FFmpegPaths, file_path: str, timestamp: float = 0.0, crop_expr: str = "", parent=None) -> None:
        super().__init__(parent)
        self.paths = paths
        self.file_path = file_path
        self.timestamp = timestamp
        self.crop_expr = crop_expr

    def run(self) -> None:
        if not self.paths.is_valid or not os.path.isfile(self.file_path):
            self.ready.emit(b"")
            return
        vf = "scale=640:-2"
        if self.crop_expr:
            vf = f"crop={self.crop_expr},scale=640:-2"
        cmd = [
            self.paths.ffmpeg, "-hide_banner", "-loglevel", "error",
            "-ss", f"{max(0.0, self.timestamp):.2f}",
            "-i", self.file_path,
            "-frames:v", "1",
            "-vf", vf,
            "-f", "image2pipe", "-vcodec", "png", "-",
        ]
        try:
            res = subprocess.run(cmd, capture_output=True, timeout=15.0, **_subproc_flags())
            self.ready.emit(res.stdout or b"")
        except Exception:
            self.ready.emit(b"")


class JobRunner(QThread):
    """Runs a single FFmpeg JobSpec with live `-progress pipe:1` parsing and graceful `q` stop."""

    progress_update = Signal(int, float, str, str, str, str)  # job_id, pct, speed, fps, bitrate, eta
    log_line = Signal(str)
    job_finished = Signal(int, str, str)  # job_id, status (Done/Cancelled/Failed), error_summary

    def __init__(self, job: JobSpec, parent=None) -> None:
        super().__init__(parent)
        self.job = job
        self._proc: subprocess.Popen[str] | None = None
        self._cancel_requested = False

    def request_cancel(self) -> None:
        self._cancel_requested = True
        proc = self._proc
        if proc and proc.poll() is None:
            try:
                if proc.stdin:
                    proc.stdin.write("q\n")
                    proc.stdin.flush()
            except Exception:
                pass
            # Safety fallback: only force-terminate if FFmpeg stays frozen > 3s
            import threading

            def _kill_if_frozen() -> None:
                try:
                    proc.wait(timeout=3.0)
                except subprocess.TimeoutExpired:
                    try:
                        proc.terminate()
                    except Exception:
                        pass

            threading.Thread(target=_kill_if_frozen, daemon=True).start()

    def _inject_progress_args(self, args: list[str]) -> list[str]:
        if not args:
            return args
        # Insert `-progress pipe:1 -nostats` right after executable
        out = [args[0], "-progress", "pipe:1", "-nostats"]
        for a in args[1:]:
            if a == "-nostats":
                continue
            out.append(a)
        return out

    def run(self) -> None:
        cmd = self._inject_progress_args(self.job.args)
        self.log_line.emit(f"▶ [{self.job.title}] Running command...")
        self.log_line.emit("  " + " ".join(cmd))
        stderr_tail: collections.deque[str] = collections.deque(maxlen=80)
        start_wall = time.monotonic()

        try:
            self._proc = subprocess.Popen(
                cmd,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                encoding="utf-8",
                errors="replace",
                bufsize=1,
                **_subproc_flags(),
            )
        except Exception as exc:
            from ffmpeg_core import AV_BLOCKED_MSG, is_antivirus_error
            if is_antivirus_error(exc):
                msg = AV_BLOCKED_MSG
            else:
                msg = f"Failed to launch FFmpeg: {exc}"
            self.log_line.emit(f"✗ {msg}")
            self.job_finished.emit(self.job.job_id, "Failed", msg)
            return

        # Drain stderr on a helper Python thread so stdout never deadlocks
        import threading

        def _drain_stderr() -> None:
            assert self._proc is not None and self._proc.stderr is not None
            for raw_line in self._proc.stderr:
                line = raw_line.rstrip()
                if line:
                    stderr_tail.append(line)
                    self.log_line.emit(line)

        err_thread = threading.Thread(target=_drain_stderr, daemon=True)
        err_thread.start()

        # Parse -progress pipe:1 key=value lines from stdout
        duration = max(0.0, self.job.duration_hint)
        cur_pct = 0.0
        cur_speed = ""
        cur_fps = ""
        cur_bitrate = ""
        cur_eta = ""

        assert self._proc.stdout is not None
        for raw in self._proc.stdout:
            line = raw.strip()
            if not line or "=" not in line:
                continue
            k, v = line.split("=", 1)
            k = k.strip()
            v = v.strip()
            if k in ("out_time_us", "out_time_ms"):
                try:
                    us = float(v)
                    sec = us / 1_000_000.0
                    if duration > 0.05:
                        cur_pct = max(0.0, min(99.9, (sec / duration) * 100.0))
                        elapsed = time.monotonic() - start_wall
                        if sec > 0.1 and elapsed > 0.2:
                            rate = sec / elapsed
                            if rate > 0:
                                rem = max(0.0, (duration - sec) / rate)
                                cur_eta = format_duration(rem)
                except ValueError:
                    pass
            elif k == "speed":
                cur_speed = v
            elif k == "fps":
                cur_fps = v
            elif k == "bitrate":
                cur_bitrate = v
            elif k == "progress":
                if v == "end":
                    cur_pct = 100.0
                    cur_eta = "00:00:00"
                self.progress_update.emit(
                    self.job.job_id, cur_pct, cur_speed, cur_fps, cur_bitrate, cur_eta
                )

            if self._cancel_requested and self._proc.poll() is None:
                # Give graceful `q` up to 3 seconds then terminate
                if time.monotonic() - start_wall > 0:
                    pass

        rc = self._proc.wait()
        err_thread.join(timeout=1.5)
        self.job.error_log = "\n".join(stderr_tail)

        if self._cancel_requested:
            self.log_line.emit(f"■ [{self.job.title}] Cancelled gracefully.")
            self.job_finished.emit(self.job.job_id, "Cancelled", "Cancelled by user")
        elif rc == 0:
            self.progress_update.emit(self.job.job_id, 100.0, cur_speed, cur_fps, cur_bitrate, "00:00:00")
            self.log_line.emit(f"✓ [{self.job.title}] Completed successfully.")
            self.job_finished.emit(self.job.job_id, "Done", "")
        else:
            from command_builders import explain_ffmpeg_error
            hint = explain_ffmpeg_error(self.job.error_log)
            self.log_line.emit(f"✗ [{self.job.title}] Failed (exit {rc}): {hint}")
            self.job_finished.emit(self.job.job_id, "Failed", hint)
