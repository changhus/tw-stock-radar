from __future__ import annotations
import sys
import threading
import time
from typing import Optional


def format_duration(seconds: float) -> str:
    sec = max(0, int(round(seconds)))
    mins, rem = divmod(sec, 60)
    if mins >= 60:
        hrs, mins = divmod(mins, 60)
        return f"{hrs:02d}:{mins:02d}:{rem:02d}"
    return f"{mins:02d}:{rem:02d}"


class LiveSpinnerTimer:
    """終端機即時跳秒計時器（不阻擋主執行緒，Windows cmd/PowerShell 友善）。"""

    def __init__(
        self,
        label: str,
        timeout_sec: Optional[int] = None,
        interval_sec: float = 0.5,
        enabled: bool = True,
    ) -> None:
        self.label = label
        self.timeout_sec = timeout_sec
        self.interval_sec = interval_sec
        self.enabled = enabled
        self._stop_event = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._start_time: float = 0.0
        self.elapsed_sec: float = 0.0
        self._last_line_len: int = 0

    def _render_line(self, elapsed: float) -> str:
        clock = format_duration(elapsed)
        if self.timeout_sec is not None:
            return f"  [計時 {clock} / 上限 {self.timeout_sec}s] {self.label}"
        return f"  [計時 {clock}] {self.label}"

    def _run_loop(self) -> None:
        while not self._stop_event.wait(self.interval_sec):
            elapsed = time.monotonic() - self._start_time
            line = self._render_line(elapsed)
            pad = max(0, self._last_line_len - len(line))
            try:
                sys.stdout.write(f"\r{line}{' ' * pad}")
                sys.stdout.flush()
                self._last_line_len = len(line)
            except Exception:
                break

    def __enter__(self) -> "LiveSpinnerTimer":
        self._start_time = time.monotonic()
        if self.enabled:
            line = self._render_line(0.0)
            self._last_line_len = len(line)
            try:
                sys.stdout.write(f"\r{line}")
                sys.stdout.flush()
            except Exception:
                pass
            self._thread = threading.Thread(target=self._run_loop, daemon=True)
            self._thread.start()
        return self

    def __exit__(self, exc_type, exc_val, exc_tb) -> None:
        self.elapsed_sec = round(time.monotonic() - self._start_time, 2)
        self._stop_event.set()
        if self._thread is not None:
            self._thread.join(timeout=1.0)
        if self.enabled:
            clear_len = max(self._last_line_len + 8, 60)
            try:
                sys.stdout.write(f"\r{' ' * clear_len}\r")
                sys.stdout.flush()
            except Exception:
                pass
