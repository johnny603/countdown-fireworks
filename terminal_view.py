"""Terminal presentation for countdown celebrations."""

import os
import shutil
import sys
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from typing import TextIO

from firework_engine import FireworkEngine

ANSI_RESET = "\033[0m"


class TerminalView:
    """Render event banners and fireworks directly in a terminal."""

    def __init__(
        self,
        output: TextIO = sys.stdout,
        frame_rate: int = 25,
    ) -> None:
        if frame_rate < 1:
            raise ValueError("frame_rate must be positive.")
        self.output = output
        self.frame_rate = frame_rate
        self._grid_dimensions: tuple[int, int] | None = None
        self._grid: list[list[str | tuple[str, str]]] = []
        self._previous_frame: list[str] | None = None
        self._queue_panel: list[str] = []
        self._status_message = ""
        self._input_line = ""
        self._suspend_count = 0
        self.color = (
            output.isatty()
            and os.environ.get("NO_COLOR") is None
            and os.environ.get("TERM") != "dumb"
        )

    @staticmethod
    def banner(event_name: str, width: int) -> str:
        message = "".join(
            character if character.isprintable() else " "
            for character in event_name
        ).strip().upper()
        content_width = max(1, width - 4)
        if len(message) > content_width:
            if content_width >= 4:
                message = message[: content_width - 3] + "..."
            else:
                message = message[:content_width]
        tagline = "Your event has arrived!"
        if len(tagline) > content_width:
            tagline = "Celebrate!"
        tagline = tagline[:content_width]
        border_width = min(width, max(len(message), len(tagline)) + 8)
        border = "=" * max(1, border_width)
        return (
            f"{border}\n\n{message.center(len(border))}\n\n"
            f"{tagline.center(len(border))}\n{border}"
        )

    def show_banner(self, event_name: str, sound: bool = False) -> None:
        width = shutil.get_terminal_size((80, 24)).columns
        self.output.write("\033[2J\033[H")
        self.output.write(self.banner(event_name, width) + "\n")
        if sound and self.output.isatty():
            self.output.write("\a")
        self.output.flush()

    def set_queue_panel(self, lines: list[str]) -> None:
        self._queue_panel = [self._clean_line(line) for line in lines]

    def set_status_message(self, message: str) -> None:
        self._status_message = self._clean_line(message)

    def set_input_line(self, line: str) -> None:
        self._input_line = self._clean_line(line)

    @staticmethod
    def _clean_line(value: str) -> str:
        return "".join(
            character if character.isprintable() else " " for character in value
        )

    def render_countdown(self, event_name: str, remaining: int) -> None:
        """Render a countdown and its overlays as one terminal frame."""
        if self._suspend_count:
            return
        size = shutil.get_terminal_size((80, 24))
        width, height = max(1, size.columns), max(1, size.lines)
        safe_name = "".join(
            character if character.isprintable() else " "
            for character in event_name
        ).strip()
        hours, remainder = divmod(max(0, remaining), 3600)
        minutes, seconds = divmod(remainder, 60)
        timer = (
            f"{hours:02}:{minutes:02}:{seconds:02}"
            if hours
            else f"{minutes:02}:{seconds:02}"
        )
        frame = [" " * width for _ in range(height)]
        if frame:
            suffix = f" | {timer}" if safe_name else timer
            if len(suffix) >= width:
                title = suffix[-width:]
            else:
                name_width = width - len(suffix)
                if len(safe_name) > name_width:
                    safe_name = safe_name[: max(0, name_width - 3)] + (
                        "..." if name_width >= 3 else ""
                    )
                title = safe_name + suffix
            frame[0] = title.ljust(width)
        frame = self._apply_overlays(frame, width, height, panel_offset=1)
        self._write_screen(frame)

    @contextmanager
    def suspend_display(self) -> Iterator[None]:
        """Suspend countdown drawing while a dashboard owns the terminal."""
        self._suspend_count += 1
        try:
            yield
        finally:
            self._suspend_count = max(0, self._suspend_count - 1)

    def animate(
        self,
        event_name: str,
        engine: FireworkEngine,
        sound: bool = False,
        on_frame: Callable[[], None] | None = None,
    ) -> None:
        """Animate until interrupted, restoring cursor visibility in all cases."""
        self._grid_dimensions = None
        self._previous_frame = None
        self.show_banner(event_name, sound=sound)
        self.output.write("\033[?25l")
        self.output.flush()
        previous = time.monotonic()
        try:
            while True:
                frame_start = time.monotonic()
                elapsed = frame_start - previous
                previous = frame_start
                size = shutil.get_terminal_size((80, 24))
                width, height = max(1, size.columns), max(1, size.lines)
                banner_lines = self.banner(event_name, width).splitlines()
                engine.update(elapsed, width, height)
                if on_frame is not None:
                    on_frame()
                self._draw(engine, width, height, banner_lines)
                remaining = 1 / self.frame_rate - (
                    time.monotonic() - frame_start
                )
                if remaining > 0:
                    time.sleep(remaining)
        except KeyboardInterrupt:
            self.output.write("\nThanks for celebrating!\n")
        finally:
            self.output.write("\033[?25h")
            self.output.flush()

    def _draw(
        self,
        engine: FireworkEngine,
        width: int,
        height: int,
        banner_lines: list[str],
    ) -> None:
        if self._grid_dimensions != (width, height):
            self._grid = [[" " for _ in range(width)] for _ in range(height)]
            self._grid_dimensions = (width, height)
            self._previous_frame = None
        grid = self._grid
        for row in grid:
            for column in range(width):
                row[column] = " "

        for index, line in enumerate(banner_lines[: min(6, height)]):
            for column, character in enumerate(line[:width]):
                grid[index][column] = character

        for rocket in engine.rockets:
            self._place(grid, rocket.x, rocket.y, "|", rocket.color)
            self._place(grid, rocket.x, rocket.y + 1, ".", rocket.color)
        for particle in engine.particles:
            self._place(
                grid, particle.x, particle.y, particle.glyph, particle.color
            )

        self._apply_overlays_to_grid(grid, width, height)
        frame = [self._render_row(row) for row in grid]
        self._write_screen(frame)

    def _apply_overlays(
        self,
        frame: list[str],
        width: int,
        height: int,
        panel_offset: int = 0,
    ) -> list[str]:
        frame = [line[:width].ljust(width) for line in frame[:height]]
        frame.extend([" " * width] * (height - len(frame)))
        panel = [
            line[:width] for line in self._queue_panel[: height - panel_offset]
        ]
        for index, line in enumerate(panel):
            row = index + panel_offset
            if row >= height:
                break
            start = max(0, width - len(line))
            frame[row] = frame[row][:start] + line[-width:]

        footer_lines = []
        if self._status_message:
            footer_lines.append(self._status_message)
        if self._input_line:
            footer_lines.append(self._input_line)
        for offset, line in enumerate(reversed(footer_lines), 1):
            row = height - offset
            if row < 0:
                continue
            if panel_offset <= row < panel_offset + len(panel):
                continue
            frame[row] = line[:width].ljust(width)
        return frame

    def _apply_overlays_to_grid(
        self, grid: list[list[str | tuple[str, str]]], width: int, height: int
    ) -> None:
        for row, line in enumerate(self._queue_panel[:height]):
            start = max(0, width - len(line))
            for offset, character in enumerate(line[-width:]):
                column = start + offset
                if column < width:
                    grid[row][column] = character

        footer_lines = []
        if self._status_message:
            footer_lines.append(self._status_message)
        if self._input_line:
            footer_lines.append(self._input_line)
        for offset, line in enumerate(reversed(footer_lines), 1):
            row = height - offset
            if 0 <= row < height and row >= len(self._queue_panel):
                for column, character in enumerate(line[:width]):
                    grid[row][column] = character

    def _write_screen(self, frame: list[str]) -> None:
        if self._suspend_count:
            return
        if self._previous_frame is None:
            self.output.write("\033[2J\033[H" + "\n".join(frame))
        else:
            for index, line in enumerate(frame):
                if (
                    index >= len(self._previous_frame)
                    or line != self._previous_frame[index]
                ):
                    self.output.write(f"\033[{index + 1};1H{line}")
            if len(frame) < len(self._previous_frame):
                self.output.write(f"\033[{len(frame) + 1};1H\033[J")
        if frame != self._previous_frame:
            self.output.flush()
        self._previous_frame = frame

    def _render_row(
        self, row: list[str | tuple[str, str]]
    ) -> str:
        current_color = None
        rendered = []
        for character in row:
            if isinstance(character, tuple):
                glyph, color = character
                if self.color and color != current_color:
                    rendered.append(f"\033[{color}m")
                    current_color = color
                rendered.append(glyph)
            else:
                if self.color and current_color is not None:
                    rendered.append(ANSI_RESET)
                    current_color = None
                rendered.append(character)
        if self.color and current_color is not None:
            rendered.append(ANSI_RESET)
        return "".join(rendered)

    @staticmethod
    def _place(
        grid: list[list[str | tuple[str, str]]],
        x: float,
        y: float,
        glyph: str,
        color: str,
    ) -> None:
        column, row = int(x), int(y)
        if 0 <= row < len(grid) and 0 <= column < len(grid[row]):
            grid[row][column] = (glyph, color)
