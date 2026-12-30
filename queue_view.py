"""Accessible line-oriented terminal controls for the music queue."""

import os
import select
import sys
from typing import TextIO

from music_queue import TrackQueue

try:
    import termios
except ImportError:  # pragma: no cover - terminal input fallback on non-POSIX hosts
    termios = None


class QueueTerminalView:
    """Display queue state and read non-blocking, Enter-submitted commands."""

    INSTRUCTIONS = (
        "Queue controls (type a command and press Enter): "
        "a/add TRACK, d/remove N, m/move N M, p/pause, "
        "r/resume, n/next, l/list, s/shuffle on|off, "
        "music/m on|off, settings/configure/back (S or x), "
        "?/h/help, q/quit. Backspace edits; Enter submits."
    )

    def __init__(
        self,
        input_stream: TextIO = sys.stdin,
        output: TextIO = sys.stderr,
    ) -> None:
        self.input_stream = input_stream
        self.output = output
        self._terminal_attributes: list[object] | None = None
        self._command_buffer: list[str] = []
        self._single_key_enabled = False

    def show(self, queue: TrackQueue, status: str, volume: int) -> None:
        """Print initial status and controls without taking over countdown output."""
        self.output.write("Interactive music queue enabled.\n")
        shortcut = (
            "Press S to open Settings | Q to Quit"
            if self._single_key_enabled
            else "Type S and press Enter for Settings | Q to Quit"
        )
        self.output.write(shortcut + "\n")
        self.display(queue, status, volume)
        self.output.write(self.INSTRUCTIONS + "\n")
        self.output.write("Queue command (Enter to submit): ")
        self.output.flush()

    @staticmethod
    def countdown_title(event_name: str, width: int) -> str:
        """Fit a discoverable settings and quit hint into termdown's title."""
        full_hint = "Press S to open Settings | Q to Quit"
        short_hint = "S: Settings | Q: Quit"
        compact_hint = "S Settings Q Quit"
        hint = full_hint if width >= len(full_hint) else short_hint
        if width < len(hint):
            hint = compact_hint
        event = "".join(
            character if character.isprintable() else " "
            for character in event_name
        ).strip()
        event_width = width - len(hint) - 3
        if event_width > 0:
            return f"{event[:event_width]} | {hint}"
        return hint[:width]

    def begin_input(self) -> None:
        """Enable single-key shortcuts while preserving normal terminal signals."""
        if termios is None:
            return
        try:
            if not self.input_stream.isatty():
                return
            descriptor = self.input_stream.fileno()
            self._terminal_attributes = termios.tcgetattr(descriptor)
            attributes = termios.tcgetattr(descriptor)
            attributes[3] &= ~(termios.ICANON | termios.ECHO)
            attributes[6][termios.VMIN] = 1
            attributes[6][termios.VTIME] = 0
            termios.tcsetattr(descriptor, termios.TCSANOW, attributes)
            self._single_key_enabled = True
        except (AttributeError, OSError, ValueError):
            self._terminal_attributes = None
            self._single_key_enabled = False

    def end_input(self) -> None:
        """Restore the terminal mode saved before the countdown started."""
        if self._terminal_attributes is None or termios is None:
            return
        try:
            termios.tcsetattr(
                self.input_stream.fileno(),
                termios.TCSANOW,
                self._terminal_attributes,
            )
        finally:
            self._terminal_attributes = None
            self._single_key_enabled = False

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
        """Return a single-key shortcut or submitted queue command when ready."""
        if self._terminal_attributes is not None:
            return self._poll_character_input()
        try:
            ready, _, _ = select.select([self.input_stream], [], [], 0)
        except (OSError, TypeError, ValueError):
            return None
        if not ready:
            return None
        command = self.input_stream.readline()
        return command.strip() if command else "q"

    def _poll_character_input(self) -> str | None:
        descriptor = self.input_stream.fileno()
        command = None
        while True:
            try:
                ready, _, _ = select.select([descriptor], [], [], 0)
            except (OSError, TypeError, ValueError):
                return command
            if not ready:
                return command
            value = os.read(descriptor, 1)
            if not value:
                return "quit"
            character = value.decode("utf-8", errors="replace")
            if character in {"\r", "\n"}:
                self.output.write("\nQueue command (Enter to submit): ")
                self.output.flush()
                command = "".join(self._command_buffer).strip()
                self._command_buffer.clear()
                if command:
                    return command
                continue
            if character in {"\x7f", "\b"}:
                if self._command_buffer:
                    self._command_buffer.pop()
                    self.output.write("\b \b")
                    self.output.flush()
                continue
            if not self._command_buffer and character in {"S", "Q"}:
                self.output.write("\nQueue command (Enter to submit): ")
                self.output.flush()
                return "settings" if character == "S" else "quit"
            if character.isprintable():
                self._command_buffer.append(character)
                self.output.write(character)
                self.output.flush()

    def message(self, text: str) -> None:
        self.output.write(text + "\n")
        self.output.flush()
