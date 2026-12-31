"""Curses presentation for launch configuration."""

import curses
from typing import Any

from app_config import LaunchConfiguration


class DashboardView:
    """Render the configuration dashboard and collect focused text inputs."""

    def __init__(self) -> None:
        self.return_to_countdown = False

    def set_return_to_countdown(self, enabled: bool) -> None:
        self.return_to_countdown = enabled

    def draw(
        self,
        screen: Any,
        settings: LaunchConfiguration,
        selected: int,
        status: str,
    ) -> None:
        screen.erase()
        height, width = screen.getmaxyx()
        confirmation = "Enter applies" if self.return_to_countdown else "Enter confirms"
        exit_hint = "Q returns" if self.return_to_countdown else "Q Quit"
        schedule = (
            settings.at.isoformat(sep=" ")
            if settings.at is not None
            else settings.duration
        )
        rows = [
            "MIDNIGHT FIREWORKS - LAUNCH DASHBOARD",
            "",
            f"Event: {settings.event_name}",
            f"Schedule: {schedule}",
            f"Timezone: {settings.timezone}",
            f"Sound effects: {'ON' if settings.sound_enabled else 'OFF'}  [B]",
            f"Ticking: {'ON' if settings.countdown_sound_enabled else 'OFF'}  [K]",
            f"Fireworks sound: {'ON' if settings.fireworks_sound_enabled else 'OFF'}  [W]",
            f"Music: {'ON' if settings.music_enabled else 'OFF'}  [M]",
            f"Shuffle: {'ON' if settings.shuffle_enabled else 'OFF'}  [S]",
            f"Playlist loop: {'ON' if settings.playlist_loop else 'OFF'}  [L]",
            f"Fireworks: {'ON' if settings.fireworks_enabled else 'OFF'}  [F]",
            f"Volume: {settings.volume}%  [V]",
            f"Countdown music: {settings.countdown_track or '(none)'}  [C]",
            f"Celebration music: {settings.celebration_track or '(none)'}  [G]",
            "",
            "Regular queue (Up/Down select; </> or ,/. reorder):",
        ]
        track_count = len(settings.queue.upcoming)
        queue_rows = max(0, height - len(rows) - 5)
        first_visible = max(0, selected - queue_rows + 1)
        last_visible = min(track_count, first_visible + queue_rows)
        if track_count:
            rows[-1] = (
                f"Queue {first_visible + 1}-{last_visible} of {track_count} "
                "(Up/Down select; </> or ,/. reorder):"
            )
        rows.extend(
            f"{'>' if index == selected else ' '} {index + 1}. {track}"
            for index, track in enumerate(
                settings.queue.upcoming[first_visible:last_visible],
                first_visible,
            )
        )
        rows.extend(
            [
                "",
                "A Add track/YouTube URL | D Delete selected | E Edit event",
                "T Test audio | V Volume | L Playlist loop",
                "C Countdown music | G Celebration music",
                f"Enter Preview; {confirmation} | Esc/X cancel | {exit_hint}",
                status,
            ]
        )
        available_rows = max(0, height - 1)
        for row, text in enumerate(rows[:available_rows]):
            self._safe_addstr(screen, row, 0, text, max(0, width - 1))
        if self.return_to_countdown:
            footer = self._countdown_return_hint(width)
        else:
            footer = "Enter Preview | Esc/X cancel changes | Q Quit"
        self._safe_addstr(
            screen, max(0, height - 1), 0, footer, max(0, width - 1)
        )
        screen.refresh()

    @staticmethod
    def read_key(screen: Any) -> int:
        return screen.getch()

    def prompt(
        self,
        screen: Any,
        label: str,
        default: str = "",
        allow_empty: bool = False,
    ) -> str | None:
        """Read a single value; Escape cancels the prompt."""
        height, width = screen.getmaxyx()
        curses.echo()
        self._set_cursor(1)
        try:
            row = max(0, height - 2)
            prompt = f"{label}: "
            start = min(len(prompt), max(0, width - 1))
            screen.move(row, 0)
            screen.clrtoeol()
            screen.addnstr(row, 0, prompt, max(0, width - 1))
            screen.refresh()
            value = screen.getstr(row, start, max(1, width - start - 1))
        finally:
            curses.noecho()
            self._set_cursor(0)
        if value == b"\x1b":
            return None
        decoded = value.decode("utf-8", errors="replace").strip()
        return decoded if decoded or allow_empty else default

    def show_message(self, screen: Any, message: str) -> None:
        height, width = screen.getmaxyx()
        self._safe_addstr(screen, max(0, height - 1), 0, message, max(0, width - 1))
        screen.refresh()

    def show_preview(self, screen: Any, settings: LaunchConfiguration) -> None:
        screen.erase()
        height, width = screen.getmaxyx()
        schedule = (
            settings.at.isoformat(sep=" ")
            if settings.at is not None
            else settings.duration
        )
        preview = [
            "PREVIEW - CONFIRM COUNTDOWN",
            f"Event: {settings.event_name}",
            f"Schedule: {schedule}",
            f"Timezone: {settings.timezone}",
            f"Sound: {'ON' if settings.sound_enabled else 'OFF'}",
            f"Ticking: {'ON' if settings.countdown_sound_enabled else 'OFF'}",
            f"Fireworks sound: {'ON' if settings.fireworks_sound_enabled else 'OFF'}",
            f"Music: {'ON' if settings.music_enabled else 'OFF'}",
            f"Shuffle: {'ON' if settings.shuffle_enabled else 'OFF'}",
            f"Playlist loop: {'ON' if settings.playlist_loop else 'OFF'}",
            f"Fireworks: {'ON' if settings.fireworks_enabled else 'OFF'}",
            f"Volume: {settings.volume}%",
            f"Regular tracks: {len(settings.queue.upcoming)}",
            f"Countdown music: {settings.countdown_track or '(none)'}",
            f"Celebration music: {settings.celebration_track or '(none)'}",
            "",
            (
                "Enter applies | Esc back | Q/X cancel"
                if self.return_to_countdown
                else "Enter starts | Esc returns to dashboard"
            ),
        ]
        for row, text in enumerate(preview[:height]):
            self._safe_addstr(screen, row, 0, text, max(0, width - 1))
        screen.refresh()

    @staticmethod
    def _safe_addstr(screen: Any, row: int, column: int, value: str, limit: int) -> None:
        try:
            screen.addnstr(row, column, value, limit)
        except curses.error:
            pass

    @staticmethod
    def _set_cursor(visible: int) -> None:
        try:
            curses.curs_set(visible)
        except curses.error:
            pass

    @staticmethod
    def _countdown_return_hint(width: int) -> str:
        hint = "Enter applies | Esc/X cancel | Q cancels & returns"
        if width - 1 >= len(hint):
            return hint
        hint = "Enter applies | Esc/X cancel | Q returns"
        if width - 1 >= len(hint):
            return hint
        hint = "Esc/X cancel | Q return"
        if width - 1 >= len(hint):
            return hint
        return "Esc/X cancel"
