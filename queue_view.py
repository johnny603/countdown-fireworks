"""Accessible line-oriented terminal controls for the music queue."""

import os
import select
import shutil
import sys
import time
from typing import TextIO

from music_queue import TrackQueue, extract_youtube_video_id, is_youtube_url
from terminal_view import TerminalView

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
        "L/loop on|off, music/m on|off, settings/configure/back (S or x), "
        "?/h/help, q/quit. Backspace edits; Enter submits."
    )

    def __init__(
        self,
        input_stream: TextIO = sys.stdin,
        output: TextIO = sys.stderr,
        renderer: TerminalView | None = None,
    ) -> None:
        self.input_stream = input_stream
        self.renderer = (
            renderer if renderer is not None else TerminalView(output=output)
        )
        self._terminal_attributes: list[object] | None = None
        self._command_buffer: list[str] = []
        self._single_key_enabled = False
        self._queue = TrackQueue()
        self._playback_status = "stopped"
        self._volume = 70
        self._download_status: str | None = None
        self._download_status_at = 0.0

    def show(self, queue: TrackQueue, status: str, volume: int) -> None:
        """Publish initial panel and controls without taking over the terminal."""
        self.display(queue, status, volume)
        self.renderer.set_status_message(
            "Queue: a add, d remove, m move, p pause, r resume, n next, "
            "h help; S settings, Q quit"
        )
        self.renderer.set_input_line("Queue command> ")

    @staticmethod
    def countdown_title(event_name: str, width: int) -> str:
        """Fit a settings and quit hint into the countdown runner's title."""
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

    def display(
        self,
        queue: TrackQueue,
        status: str,
        volume: int,
        download_status: str | None = None,
    ) -> None:
        self._queue = queue
        self._playback_status = status
        self._volume = volume
        if download_status is not None:
            self._download_status = download_status
            self._download_status_at = time.monotonic()
        size = shutil.get_terminal_size((80, 24))
        lines = self.panel_lines(size.columns, size.lines)
        self.renderer.set_queue_panel(lines)

    def panel_lines(self, width: int, height: int) -> list[str]:
        """Return a compact, right-aligned panel that fits the terminal."""
        panel_width = min(max(10, width // 3), 36, width)
        if panel_width <= 0 or height <= 0:
            return []

        def fit(value: str) -> str:
            safe = "".join(
                character if character.isprintable() else " "
                for character in value
            )
            if panel_width < 4:
                return safe[:panel_width].ljust(panel_width)
            inner_width = max(0, panel_width - 4)
            if len(safe) > inner_width:
                safe = safe[: max(0, inner_width - 3)] + (
                    "..." if inner_width >= 3 else ""
                )
            return "| " + safe.ljust(inner_width) + " |"

        def fit_track(label: str, track: str | None) -> str:
            inner_width = max(0, panel_width - 4)
            if inner_width < 4:
                label = {"Now:": "N:", "Next:": "N>"}.get(label, label[:1])
            name_width = max(0, inner_width - len(label) - 1)
            name = self._track_label(track)
            if len(name) > name_width:
                name = name[: max(0, name_width - 3)] + (
                    "..." if name_width >= 3 else ""
                )
            return fit(f"{label} {name}".rstrip())

        def fit_download(value: str) -> str:
            if " — " not in value:
                return fit(value)
            label, percentage = value.rsplit(" — ", 1)
            if not percentage.endswith("%"):
                return fit(value)
            inner_width = max(0, panel_width - 4)
            label_width = max(0, inner_width - len(percentage) - 1)
            if label.startswith("Downloading "):
                detail = label.removeprefix("Downloading ")
                parts = detail.split()
                if len(parts) > 1 and "/" in parts[0]:
                    detail = " ".join(parts[1:])
                label = f"DL: {detail}" if label_width >= 5 else detail
            safe_label = "".join(
                character if character.isprintable() else " "
                for character in label
            )
            if len(safe_label) > label_width:
                if label_width >= 4:
                    safe_label = safe_label[:label_width - 3] + "..."
                else:
                    safe_label = safe_label[:label_width]
            return fit(f"{safe_label} {percentage}".strip())

        border = "+" + "-" * max(0, panel_width - 2) + "+"
        if height == 1:
            return [border[:panel_width].ljust(panel_width)]

        position = len(self._queue.played) if self._queue.current else 0
        total = len(self._queue.tracks)
        status = (
            "downloading"
            if self._playback_status == "waiting"
            else self._playback_status
        )
        rows = [
            fit("MUSIC QUEUE"),
            fit(f"{status} | Vol:{self._volume}%"),
            fit_track("Now:", self._queue.current),
            fit(f"Pos: {position}/{total}"),
        ]
        if self._download_status:
            is_terminal = self._download_status.startswith(
                ("Download complete", "Download failed", "Download cancelled")
            )
            if not is_terminal or time.monotonic() - self._download_status_at < 3:
                rows.append(fit_download(self._download_status))

        visible_height = min(height, 10)
        available_rows = max(0, visible_height - 2)
        next_tracks = list(self._queue.upcoming)
        for track in next_tracks:
            if len(rows) >= available_rows:
                break
            rows.append(fit_track("Next:", track))

        visible = rows[:available_rows]
        result = [border]
        result.extend(visible)
        if visible_height >= 2:
            result.append(border)
        return result[:visible_height]

    @staticmethod
    def _track_label(track: str | None) -> str:
        if not track:
            return "(none)"
        if is_youtube_url(track):
            return extract_youtube_video_id(track)
        return os.path.basename(track) or track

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
                command = "".join(self._command_buffer).strip()
                self._command_buffer.clear()
                self._set_input_line("Queue command> ")
                if command:
                    return command
                continue
            if character in {"\x7f", "\b"}:
                if self._command_buffer:
                    self._command_buffer.pop()
                    self._set_input_line(
                        "Queue command> " + "".join(self._command_buffer)
                    )
                continue
            if not self._command_buffer and character in {"S", "Q"}:
                self._set_input_line("Queue command> ")
                return "settings" if character == "S" else "quit"
            if character.isprintable():
                self._command_buffer.append(character)
                self._set_input_line(
                    "Queue command> " + "".join(self._command_buffer)
                )

    def message(self, text: str) -> None:
        self.renderer.set_status_message(text)

    def _set_input_line(self, text: str) -> None:
        self.renderer.set_input_line(text)
