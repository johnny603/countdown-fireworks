"""Countdown engine integration."""

from contextlib import contextmanager
import math
import os
import re
import shutil
import signal
import subprocess
import sys
import time
from collections.abc import Callable
from typing import Iterator, Protocol


_UNIT_SECONDS = {"s": 1, "m": 60, "h": 3600, "d": 86400}


def parse_timespec_seconds(timespec: str) -> int | None:
    """Parse common termdown duration forms for progress notifications."""
    value = timespec.strip()
    if not value:
        return None
    if re.fullmatch(r"\d+(?::\d{1,2}){1,2}", value):
        parts = [int(part) for part in value.split(":")]
        if len(parts) == 2:
            hours, minutes, seconds = 0, *parts
        else:
            hours, minutes, seconds = parts
        if minutes >= 60 or seconds >= 60:
            return None
        return hours * 3600 + minutes * 60 + seconds

    matches = list(re.finditer(r"(\d+(?:\.\d+)?)\s*([smhd])", value, re.I))
    if not matches:
        return int(value) if value.isdecimal() else None
    remainder = re.sub(r"[\d.]+\s*[smhd]", "", value, flags=re.I)
    if remainder.strip():
        return None
    total = sum(
        float(match.group(1)) * _UNIT_SECONDS[match.group(2).lower()]
        for match in matches
    )
    return math.ceil(total) if total > 0 else None


class CountdownRunner(Protocol):
    """Interface for countdown implementations."""

    def run(self, timespec: str, title: str) -> bool:
        """Run a countdown; return true only when it completes."""


class TermdownRunner:
    """Run termdown as the application's countdown engine."""

    def __init__(self, executable: str | None = None) -> None:
        if executable is None:
            executable = (
                shutil.which("termdown", path=os.path.dirname(sys.executable))
                or shutil.which("termdown")
                or "termdown"
            )
        self.executable = executable
        self._process: subprocess.Popen[bytes] | None = None

    def run(self, timespec: str, title: str) -> bool:
        """Launch termdown without a shell and distinguish completion."""
        try:
            result = subprocess.run(
                [
                    self.executable,
                    "--no-bell",
                    "--title",
                    title,
                    timespec,
                ],
                check=False,
            )
        except FileNotFoundError as exc:
            raise RuntimeError(
                "termdown was not found. Install it with: "
                "python -m pip install termdown"
            ) from exc

        return self._completed(result.returncode)

    def run_with_updates(
        self,
        timespec: str,
        title: str,
        on_update: Callable[[float, int | None], bool | None],
    ) -> bool:
        """Run termdown and report elapsed and estimated remaining seconds."""
        try:
            process = subprocess.Popen(
                [
                    self.executable,
                    "--no-bell",
                    "--title",
                    title,
                    timespec,
                ],
                stdin=subprocess.DEVNULL,
            )
        except FileNotFoundError as exc:
            raise RuntimeError(
                "termdown was not found. Install it with: "
                "python -m pip install termdown"
            ) from exc
        self._process = process

        total_seconds = parse_timespec_seconds(timespec)
        started = time.monotonic()
        try:
            while True:
                return_code = process.poll()
                elapsed = time.monotonic() - started
                remaining = (
                    max(0, math.ceil(total_seconds - elapsed))
                    if total_seconds is not None
                    else None
                )
                should_cancel = on_update(elapsed, remaining) is False
                if return_code is not None:
                    return self._completed(return_code)
                if should_cancel:
                    return False
                time.sleep(0.25)
        finally:
            self._process = None
            if process.poll() is None:
                try:
                    process.terminate()
                except ProcessLookupError:
                    pass
                try:
                    process.wait(timeout=1)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait()

    @contextmanager
    def suspend_display(self) -> Iterator[None]:
        """Stop countdown screen writes while a curses dashboard owns the TTY."""
        process = self._process
        stop_signal = getattr(signal, "SIGSTOP", None)
        continue_signal = getattr(signal, "SIGCONT", None)
        suspended = False
        if (
            process is not None
            and process.poll() is None
            and stop_signal is not None
            and continue_signal is not None
        ):
            try:
                process.send_signal(stop_signal)
                suspended = True
            except (OSError, ProcessLookupError):
                suspended = False
        try:
            yield
        finally:
            if suspended and process is not None and process.poll() is None:
                try:
                    process.send_signal(continue_signal)
                except (OSError, ProcessLookupError):
                    pass

    @staticmethod
    def _completed(return_code: int) -> bool:
        if return_code == 0:
            return True
        if return_code == 1:
            return False
        raise RuntimeError(
            f"termdown exited with unexpected status {return_code}."
        )
