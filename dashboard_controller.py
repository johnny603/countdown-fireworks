"""Interaction and settings validation for the launch dashboard."""

import curses
from collections.abc import Callable
from typing import Any

from app_config import LaunchConfiguration
from dashboard_view import DashboardView
from event import Event


class DashboardController:
    """Apply dashboard input to configuration without owning presentation."""

    def __init__(
        self,
        settings: LaunchConfiguration | None = None,
        view: DashboardView | None = None,
        test_audio: Callable[[int], None] | None = None,
        return_on_escape: bool = False,
    ) -> None:
        self.settings = settings or LaunchConfiguration()
        self.view = view or DashboardView()
        self.test_audio = test_audio
        self.return_on_escape = return_on_escape
        set_return_hint = getattr(self.view, "set_return_to_countdown", None)
        if callable(set_return_hint):
            set_return_hint(return_on_escape)
        self._selected = 0

    def run(self) -> LaunchConfiguration | bool | None:
        """Run the curses dashboard; return None if the user quits."""
        try:
            return curses.wrapper(self._interact)
        except curses.error as exc:
            raise RuntimeError(
                "The interactive dashboard requires a usable terminal."
            ) from exc

    def _interact(self, screen: Any) -> LaunchConfiguration | bool | None:
        screen.keypad(True)
        self._set_cursor(0)
        snapshot = self._snapshot()
        status = "Configure options, then press Enter to preview."
        while True:
            self._clamp_selection()
            self.view.draw(screen, self.settings, self._selected, status)
            key = self.view.read_key(screen)
            if key == curses.KEY_UP:
                self._selected = max(0, self._selected - 1)
            elif key == curses.KEY_DOWN:
                self._selected = min(
                    max(0, len(self.settings.queue.upcoming) - 1),
                    self._selected + 1,
                )
            elif key in (ord("a"), ord("A")):
                status = self._add_track(screen)
            elif key in (ord("d"), ord("D")):
                status = self._remove_track()
            elif key in (ord("<"), ord(",")):
                status = self._move_track(-1)
            elif key in (ord(">"), ord(".")):
                status = self._move_track(1)
            elif key in (ord("s"), ord("S")):
                self.settings.shuffle_enabled = not self.settings.shuffle_enabled
                self.settings.queue.set_shuffle(self.settings.shuffle_enabled)
                status = f"Shuffle {'ON' if self.settings.shuffle_enabled else 'OFF'}."
            elif key in (ord("l"), ord("L")):
                self.settings.playlist_loop = not self.settings.playlist_loop
                status = (
                    f"Playlist loop "
                    f"{'ON' if self.settings.playlist_loop else 'OFF'}."
                )
            elif key in (ord("m"), ord("M")):
                self.settings.music_enabled = not self.settings.music_enabled
                status = f"Music {'ON' if self.settings.music_enabled else 'OFF'}."
            elif key in (ord("b"), ord("B")):
                self.settings.sound_enabled = not self.settings.sound_enabled
                status = (
                    f"Sound effects "
                    f"{'ON' if self.settings.sound_enabled else 'OFF'}."
                )
            elif key in (ord("k"), ord("K")):
                self.settings.countdown_sound_enabled = (
                    not self.settings.countdown_sound_enabled
                )
                status = (
                    "Countdown ticking "
                    f"{'ON' if self.settings.countdown_sound_enabled else 'OFF'}."
                )
            elif key in (ord("w"), ord("W")):
                self.settings.fireworks_sound_enabled = (
                    not self.settings.fireworks_sound_enabled
                )
                status = (
                    "Fireworks sound "
                    f"{'ON' if self.settings.fireworks_sound_enabled else 'OFF'}."
                )
            elif key in (ord("f"), ord("F")):
                self.settings.fireworks_enabled = (
                    not self.settings.fireworks_enabled
                )
                status = (
                    f"Fireworks "
                    f"{'ON' if self.settings.fireworks_enabled else 'OFF'}."
                )
            elif key in (ord("v"), ord("V")):
                status = self._adjust_volume(screen)
            elif key in (ord("t"), ord("T")):
                status = self._test_audio()
            elif key in (ord("e"), ord("E")):
                status = self._edit_event(screen)
            elif key in (ord("c"), ord("C")):
                status = self._edit_special_track(
                    screen, "countdown_track", "Countdown music"
                )
            elif key in (ord("g"), ord("G")):
                status = self._edit_special_track(
                    screen, "celebration_track", "Celebration music"
                )
            elif key in (10, 13, curses.KEY_ENTER):
                settings = self._preview(screen)
                if isinstance(settings, LaunchConfiguration):
                    return settings
                if settings is False:
                    self._restore(snapshot)
                    return False
                status = "Back to configuration."
            elif key in (ord("q"), ord("Q")):
                self._restore(snapshot)
                if self.return_on_escape:
                    return False
                return None
            elif key == 27:
                if self.return_on_escape:
                    self._restore(snapshot)
                    return False
                self._restore(snapshot)
                status = "Settings changes canceled."
            elif key in (ord("x"), ord("X")):
                self._restore(snapshot)
                if self.return_on_escape:
                    return False
                status = "Settings changes canceled."

    def _add_track(self, screen: Any) -> str:
        value = self.view.prompt(screen, "Track path or HTTPS YouTube URL")
        if value is None:
            return "Add canceled."
        try:
            position = self.settings.queue.add(value)
        except (OSError, ValueError) as exc:
            return f"Could not add track: {exc}"
        self._selected = position - 1
        return f"Track added at position {position}."

    def _remove_track(self) -> str:
        try:
            track = self.settings.queue.remove(self._selected + 1)
        except ValueError as exc:
            return str(exc)
        self._clamp_selection()
        return f"Removed {track}."

    def _move_track(self, offset: int) -> str:
        destination = self._selected + offset + 1
        try:
            self.settings.queue.move(self._selected + 1, destination)
        except ValueError as exc:
            return str(exc)
        self._selected = destination - 1
        return "Queue order updated."

    def _edit_special_track(
        self, screen: Any, attribute: str, label: str
    ) -> str:
        current = getattr(self.settings, attribute) or ""
        value = self.view.prompt(
            screen,
            f"{label} path/YouTube URL (blank clears)",
            current,
            allow_empty=True,
        )
        if value is None:
            return f"{label} unchanged."
        value = value.strip()
        try:
            self.settings.reserve_track(attribute, value or None)
        except (OSError, ValueError) as exc:
            return f"Invalid {label.lower()}: {exc}"
        return f"{label} {'cleared' if not value else 'updated'}."

    def _edit_event(self, screen: Any) -> str:
        name = self.view.prompt(screen, "Event name", self.settings.event_name)
        if name is None:
            return "Event editing canceled."
        duration = self.view.prompt(screen, "Duration", self.settings.duration)
        if duration is None:
            return "Event editing canceled."
        scheduled = self.view.prompt(
            screen,
            "Target date/time ISO (enter '-' for duration)",
            (
                self.settings.at.isoformat(sep=" ")
                if self.settings.at is not None
                else "-"
            ),
        )
        if scheduled is None:
            return "Event editing canceled."
        timezone = self.view.prompt(
            screen, "IANA timezone", self.settings.timezone
        )
        if timezone is None:
            return "Event editing canceled."
        previous = (
            self.settings.event_name,
            self.settings.duration,
            self.settings.at,
            self.settings.timezone,
        )
        try:
            target = (
                None
                if scheduled == "-"
                else Event.from_local_time(name, scheduled, timezone).target
            )
        except ValueError as exc:
            return f"Invalid event settings: {exc}"
        self.settings.event_name = name
        self.settings.duration = duration
        self.settings.at = target
        self.settings.timezone = timezone
        try:
            self.settings.validate()
        except ValueError as exc:
            (
                self.settings.event_name,
                self.settings.duration,
                self.settings.at,
                self.settings.timezone,
            ) = previous
            return f"Invalid event settings: {exc}"
        return "Event settings updated."

    def _adjust_volume(self, screen: Any) -> str:
        original = self.settings.volume
        while True:
            self.view.draw(
                screen,
                self.settings,
                self._selected,
                (
                    "Volume: Left/Right, -, +, or = changes by 5; "
                    "Enter saves; Esc cancels."
                ),
            )
            key = self.view.read_key(screen)
            if key in (curses.KEY_LEFT, ord("-")):
                self.settings.volume = max(0, self.settings.volume - 5)
            elif key in (curses.KEY_RIGHT, ord("+"), ord("=")):
                self.settings.volume = min(100, self.settings.volume + 5)
            elif key in (10, 13, curses.KEY_ENTER):
                return f"Volume set to {self.settings.volume}%."
            elif key == 27:
                self.settings.volume = original
                return "Volume change canceled."

    def _test_audio(self) -> str:
        if self.test_audio is None:
            return "Audio test is unavailable on this platform."
        try:
            self.test_audio(self.settings.volume)
        except (OSError, RuntimeError, ValueError) as exc:
            return f"Audio test failed: {exc}"
        return "Test audio played."

    def _preview(self, screen: Any) -> LaunchConfiguration | bool | None:
        try:
            self.settings.validate()
        except ValueError as exc:
            self.view.show_message(screen, f"Settings error: {exc}")
            self.view.read_key(screen)
            return None
        self.view.show_preview(screen, self.settings)
        key = self.view.read_key(screen)
        if key in (10, 13, curses.KEY_ENTER):
            return self.settings
        if self.return_on_escape and key in (ord("q"), ord("Q"), ord("x"), ord("X")):
            return False
        return None

    def _clamp_selection(self) -> None:
        self._selected = min(
            self._selected, max(0, len(self.settings.queue.upcoming) - 1)
        )

    def _snapshot(self) -> dict[str, Any]:
        fields = (
            "event_name",
            "duration",
            "at",
            "timezone",
            "sound_enabled",
            "countdown_sound_enabled",
            "fireworks_sound_enabled",
            "music_enabled",
            "shuffle_enabled",
            "playlist_loop",
            "fireworks_enabled",
            "volume",
            "countdown_track",
            "celebration_track",
            "music_allowed",
        )
        snapshot: dict[str, Any] = {field: getattr(self.settings, field) for field in fields}
        queue = self.settings.queue
        snapshot["queue"] = queue
        snapshot["queue_state"] = queue.snapshot_state()
        return snapshot

    def _restore(self, snapshot: dict[str, Any]) -> None:
        fields = (
            "event_name",
            "duration",
            "at",
            "timezone",
            "sound_enabled",
            "countdown_sound_enabled",
            "fireworks_sound_enabled",
            "music_enabled",
            "shuffle_enabled",
            "playlist_loop",
            "fireworks_enabled",
            "volume",
            "countdown_track",
            "celebration_track",
            "music_allowed",
        )
        for field in fields:
            setattr(self.settings, field, snapshot[field])
        queue = snapshot["queue"]
        queue.restore_state(snapshot["queue_state"])
        self.settings.queue = queue
        self._selected = 0

    @staticmethod
    def _set_cursor(visible: int) -> None:
        try:
            curses.curs_set(visible)
        except curses.error:
            pass

