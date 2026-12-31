"""Application orchestration."""

from contextlib import nullcontext
from datetime import datetime
import shutil
import shlex
import time
from typing import Callable

from audio_view import AudioView
from countdown import CountdownRunner
from event import Event
from firework_engine import FireworkEngine
from queue_view import QueueTerminalView
from terminal_view import TerminalView
from app_config import LaunchConfiguration


class ApplicationController:
    """Coordinate countdown execution and the terminal celebration."""

    def __init__(
        self,
        countdown_runner: CountdownRunner,
        view: TerminalView,
        fireworks: FireworkEngine | None = None,
        now: Callable[[], datetime] = lambda: datetime.now().astimezone(),
        audio_view: AudioView | None = None,
        queue_view: QueueTerminalView | None = None,
        fireworks_enabled: bool = True,
        settings_callback: Callable[[LaunchConfiguration], LaunchConfiguration | bool | None] | None = None,
        settings: LaunchConfiguration | None = None,
        playlist_loop: bool = False,
    ) -> None:
        self.countdown_runner = countdown_runner
        self.view = view
        self.fireworks = fireworks or FireworkEngine()
        self.now = now
        self.audio_view = audio_view
        self.queue_view = queue_view
        self.fireworks_enabled = fireworks_enabled
        self.settings_callback = settings_callback
        self.settings = settings
        self.playlist_loop = playlist_loop
        self._last_music_hour = 0
        self._runtime_sound_enabled = False
        self._last_fireworks_refresh = 0.0

    def run(
        self,
        event: Event | None = None,
        duration: str | None = None,
        sound: bool = False,
        event_name: str = "Countdown",
    ) -> bool:
        if event is None and duration is None:
            raise ValueError("Provide either an event or a duration.")
        if event is None:
            timespec = duration
        else:
            event_name = event.name
            timespec = (
                str(event.remaining_seconds(self.now()))
                if duration is None
                else duration
            )
        audio_active = self.audio_view is not None and self.audio_view.active
        self._runtime_sound_enabled = sound
        completed = False
        try:
            if self.queue_view is not None:
                self.queue_view.begin_input()
            if audio_active:
                self._last_music_hour = 0
                set_playlist_loop = getattr(
                    self.audio_view, "set_playlist_loop", None
                )
                if callable(set_playlist_loop):
                    set_playlist_loop(self.playlist_loop)
                self.audio_view.start_music()
            if self.queue_view is not None and self.audio_view is not None:
                self.queue_view.show(
                    self.audio_view.queue,
                    self.audio_view.playback_status,
                    self.audio_view.display_volume,
                )
            completed = self.countdown_runner.run_with_updates(
                timespec,
                (
                    self.queue_view.countdown_title(
                        event_name,
                        shutil.get_terminal_size((80, 24)).columns,
                    )
                    if self.queue_view is not None
                    else event_name
                ),
                lambda elapsed, remaining: self._countdown_update(
                    event_name, elapsed, remaining
                ),
            )
            if not completed:
                return False
            audio_active = self.audio_view is not None and self.audio_view.active
            if audio_active:
                self.audio_view.celebrate()
            if self.fireworks_enabled:
                if self.queue_view is not None and self.audio_view is not None:
                    self.view.animate(
                        event_name,
                        self.fireworks,
                        sound=self._runtime_sound_enabled if not audio_active else False,
                        on_frame=self._fireworks_update,
                    )
                else:
                    self.view.animate(
                        event_name,
                        self.fireworks,
                        sound=self._runtime_sound_enabled if not audio_active else False,
                    )
            return True
        finally:
            try:
                if self.queue_view is not None:
                    self.queue_view.end_input()
            finally:
                preserve_final_audio = completed and not self.fireworks_enabled
                if (
                    self.audio_view is not None
                    and self.audio_view.active
                    and not preserve_final_audio
                ):
                    self.audio_view.stop()

    def _audio_update(
        self, elapsed: float, remaining: int | None
    ) -> bool | None:
        """Coordinate time-based audio events without owning audio playback."""
        if self.audio_view is None:
            return None
        if self.queue_view is not None:
            self._refresh_queue_panel()
            command = self.queue_view.poll()
            if command and not self._handle_queue_command(command):
                return False
        else:
            self.audio_view.check_playback()
        hour = int(elapsed // 3600)
        while self._last_music_hour < hour:
            self._last_music_hour += 1
            self.audio_view.next_hourly_track()
        if remaining is not None and remaining <= 2 * 60 * 60:
            self.audio_view.begin_countdown_transition()
        self.audio_view.update_transition()
        self.audio_view.final_countdown(remaining)
        return None

    def _countdown_update(
        self, event_name: str, elapsed: float, remaining: int | None
    ) -> bool | None:
        result = self._audio_update(elapsed, remaining)
        if result is False:
            return False
        if remaining is not None:
            self.view.render_countdown(event_name, remaining)
        return result

    def _fireworks_update(self) -> None:
        if self.audio_view is None or self.queue_view is None:
            return
        now = time.monotonic()
        if now - self._last_fireworks_refresh < 0.1:
            return
        self._last_fireworks_refresh = now
        self._refresh_queue_panel()

    def _refresh_queue_panel(self) -> None:
        if self.audio_view is None or self.queue_view is None:
            return
        self.audio_view.check_playback()
        download_status = self.audio_view.consume_download_status()
        self.queue_view.display(
            self.audio_view.queue,
            self.audio_view.playback_status,
            self.audio_view.display_volume,
            download_status,
        )

    def _handle_queue_command(self, command: str) -> bool:
        """Dispatch one user command; return false when countdown should stop."""
        if self.queue_view is None or self.audio_view is None:
            return True
        try:
            parts = shlex.split(command)
            if not parts:
                return True
            action, *arguments = parts
            if action == "L":
                action = "loop"
            if action.lower() == "s" and not arguments:
                action = "settings"
            if (
                action.lower() == "m"
                and len(arguments) == 1
                and arguments[0].lower() in {"on", "off"}
            ):
                action = "music"
            aliases = {
                "a": "add",
                "d": "remove",
                "m": "move",
                "p": "pause",
                "r": "resume",
                "n": "next",
                "l": "list",
                "s": "shuffle",
                "?": "help",
                "h": "help",
                "q": "quit",
                "x": "settings",
            }
            action = aliases.get(action.lower(), action.lower())
            audio = self.audio_view
            if action == "quit":
                self.queue_view.message("Countdown canceled.")
                return False
            if action in {"settings", "configure", "back"}:
                if self.settings_callback is None:
                    self.queue_view.message("Runtime settings are unavailable.")
                else:
                    suspend_display = getattr(
                        self.view, "suspend_display", None
                    )
                    display_context = (
                        suspend_display()
                        if callable(suspend_display)
                        else nullcontext()
                    )
                    if not all(
                        hasattr(display_context, method)
                        for method in ("__enter__", "__exit__")
                    ):
                        display_context = nullcontext()
                    with display_context:
                        result = (
                            self.settings_callback(self.settings)
                            if self.settings is not None
                            else self.settings_callback()
                        )
                    if isinstance(result, LaunchConfiguration):
                        if self.audio_view is not None:
                            self.audio_view.apply_settings(result)
                        self.settings = result
                        self.fireworks_enabled = result.fireworks_enabled
                        self._runtime_sound_enabled = result.sound_enabled
                        self.playlist_loop = bool(
                            getattr(result, "playlist_loop", self.playlist_loop)
                        )
                        self.queue_view.message("Settings applied; countdown unchanged.")
                    elif result is False:
                        self.queue_view.message(
                            "Settings canceled; countdown unchanged."
                        )
                    else:
                        self.queue_view.message("Back to countdown.")
                # Settings navigation is complete; do not validate it as a
                # queue operation or continue through the remaining dispatch.
                return True
            if action == "help":
                self.queue_view.message(self.queue_view.INSTRUCTIONS)
            elif action == "list":
                self.queue_view.display(
                    audio.queue, audio.playback_status, audio.display_volume
                )
            elif action == "add" and len(arguments) == 1:
                position = audio.add_track(arguments[0])
                self.queue_view.message(f"Added at queue position {position}.")
            elif action == "remove" and len(arguments) == 1:
                track = audio.remove_track(int(arguments[0]))
                self.queue_view.message(f"Removed {track}.")
            elif action == "move" and len(arguments) == 2:
                audio.move_track(int(arguments[0]), int(arguments[1]))
                self.queue_view.message("Queue order updated.")
            elif action == "pause" and not arguments:
                self.queue_view.message(
                    "Music paused." if audio.pause_music()
                    else "No playing track to pause."
                )
            elif action == "resume" and not arguments:
                self.queue_view.message(
                    "Music resumed." if audio.resume_music()
                    else "No paused track to resume."
                )
            elif action == "next" and not arguments:
                self.queue_view.message(
                    "Skipped to the next track."
                    if audio.skip_track()
                    else "No next regular track is available."
                )
            elif action == "shuffle" and len(arguments) == 1:
                mode = arguments[0].lower()
                if mode not in {"on", "off"}:
                    raise ValueError("Use 'shuffle on' or 'shuffle off'.")
                audio.set_shuffle(mode == "on")
                self.queue_view.message(f"Shuffle {mode}.")
            elif action == "loop" and len(arguments) == 1:
                mode = arguments[0].lower()
                if mode not in {"on", "off"}:
                    raise ValueError("Use 'loop on' or 'loop off'.")
                self.playlist_loop = mode == "on"
                audio.set_playlist_loop(self.playlist_loop)
                self.queue_view.message(f"Playlist loop {mode}.")
            elif action == "music" and len(arguments) == 1:
                mode = arguments[0].lower()
                if mode not in {"on", "off"}:
                    raise ValueError("Use 'music on' or 'music off'.")
                if not audio.set_music_enabled(mode == "on"):
                    raise ValueError("Music cannot be enabled while muted.")
                self.queue_view.message(f"Music {mode}.")
            else:
                raise ValueError("Invalid command. Type 'h' for help.")
            if action not in {"list", "help"}:
                self.queue_view.display(
                    audio.queue, audio.playback_status, audio.display_volume
                )
        except (ValueError, OSError, RuntimeError) as exc:
            self.queue_view.message(f"Queue command failed: {exc}")
        return True
