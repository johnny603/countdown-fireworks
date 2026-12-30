"""Accessible line-oriented terminal controls for the music queue."""

import select
import sys
from typing import TextIO

from music_queue import TrackQueue


class QueueTerminalView:
    """Display queue state and read non-blocking, Enter-submitted commands."""

    INSTRUCTIONS = (
        "Queue controls (type a command and press Enter): "
        "a/add TRACK, d/remove N, m/move N M, p/pause, "
        "r/resume, n/next, l/list, s/shuffle on|off, "
        "music on|off, settings, h/help, q/quit."
    )

    def __init__(
        self,
        input_stream: TextIO = sys.stdin,
        output: TextIO = sys.stderr,
    ) -> None:
        self.input_stream = input_stream
        self.output = output

    def show(self, queue: TrackQueue, status: str, volume: int) -> None:
        """Print initial status and controls without taking over countdown output."""
        self.output.write("Interactive music queue enabled.\n")
        self.display(queue, status, volume)
        self.output.write(self.INSTRUCTIONS + "\n")
        self.output.flush()

    def display(self, queue: TrackQueue, status: str, volume: int) -> None:
        current = queue.current or "(none)"
        upcoming = ", ".join(
            f"{index}. {track}" for index, track in enumerate(queue.upcoming, 1)
        ) or "(empty)"
        self.output.write(
            f"Music: {status}; volume: {volume}%; "
            f"current: {current}; upcoming: {upcoming}\n"
        )
        self.output.flush()

    def poll(self) -> str | None:
        """Return one complete command when input is ready, otherwise None."""
        try:
            ready, _, _ = select.select([self.input_stream], [], [], 0)
        except (OSError, TypeError, ValueError):
            return None
        if not ready:
            return None
        command = self.input_stream.readline()
        return command.strip() if command else "q"

    def message(self, text: str) -> None:
        self.output.write(text + "\n")
        self.output.flush()
