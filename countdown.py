"""Countdown engine integration."""

import subprocess
from typing import Protocol


class CountdownRunner(Protocol):
    """Interface for countdown implementations."""

    def run(self, timespec: str, title: str) -> bool:
        """Run a countdown; return true only when it completes."""


class TermdownRunner:
    """Run termdown as the application's countdown engine."""

    def __init__(self, executable: str = "termdown") -> None:
        self.executable = executable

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

        if result.returncode == 0:
            return True
        if result.returncode == 1:
            return False
        raise RuntimeError(
            f"termdown exited with unexpected status {result.returncode}."
        )
