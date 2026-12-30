"""Terminal presentation for countdown celebrations."""

import os
import shutil
import sys
import time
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

    def animate(
        self,
        event_name: str,
        engine: FireworkEngine,
        sound: bool = False,
    ) -> None:
        """Animate until interrupted, restoring cursor visibility in all cases."""
        size = shutil.get_terminal_size((80, 24))
        width, height = max(1, size.columns), max(1, size.lines)
        banner_lines = self.banner(event_name, width).splitlines()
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
                engine.update(elapsed, width, height)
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

        frame = [self._render_row(row) for row in grid]
        if self._previous_frame is None:
            self.output.write("\033[2J\033[H" + "\n".join(frame))
        else:
            for index, line in enumerate(frame):
                if line != self._previous_frame[index]:
                    self.output.write(f"\033[{index + 1};1H{line}")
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
