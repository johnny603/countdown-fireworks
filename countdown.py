"""Countdown engine integration."""

import math
import re
import time
from collections.abc import Callable
from typing import Protocol


_UNIT_SECONDS = {"s": 1, "m": 60, "h": 3600, "d": 86400}


def parse_timespec_seconds(timespec: str) -> int | None:
    """Parse common countdown duration formats for progress notifications."""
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

    def run_with_updates(
        self,
        timespec: str,
        title: str,
        on_update: Callable[[float, int | None], bool | None],
    ) -> bool:
        """Run a countdown and provide updates without rendering directly."""


class CountdownTimer:
    """Provide countdown timing updates without writing to the terminal."""

    def run(self, timespec: str, _title: str) -> bool:
        """Run a countdown without taking ownership of terminal output."""
        return self.run_with_updates(
            timespec, _title, lambda _elapsed, _left: None
        )

    def run_with_updates(
        self,
        timespec: str,
        _title: str,
        on_update: Callable[[float, int | None], bool | None],
    ) -> bool:
        """Report elapsed and remaining seconds at a responsive UI cadence."""
        total_seconds = parse_timespec_seconds(timespec)
        if total_seconds is None or total_seconds <= 0:
            raise ValueError("Duration must be a positive countdown time.")
        started = time.monotonic()
        while True:
            elapsed = time.monotonic() - started
            remaining = max(0, math.ceil(total_seconds - elapsed))
            if on_update(elapsed, remaining) is False:
                return False
            if elapsed >= total_seconds:
                return True
            time.sleep(min(0.1, total_seconds - elapsed))

# Preserve the old import name for callers migrating from the subprocess runner.
TermdownRunner = CountdownTimer
