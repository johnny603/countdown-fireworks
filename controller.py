"""Application orchestration."""

from datetime import datetime
from typing import Callable

from audio_view import AudioView
from countdown import CountdownRunner
from event import Event
from firework_engine import FireworkEngine
from terminal_view import TerminalView


class ApplicationController:
    """Coordinate countdown execution and the terminal celebration."""

    def __init__(
        self,
        countdown_runner: CountdownRunner,
        view: TerminalView,
        fireworks: FireworkEngine | None = None,
        now: Callable[[], datetime] = lambda: datetime.now().astimezone(),
        audio_view: AudioView | None = None,
    ) -> None:
        self.countdown_runner = countdown_runner
        self.view = view
        self.fireworks = fireworks or FireworkEngine()
        self.now = now
        self.audio_view = audio_view
        self._last_music_hour = 0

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
        try:
            if audio_active:
                self._last_music_hour = 0
                self.audio_view.start_music()
                run_with_updates = getattr(
                    self.countdown_runner, "run_with_updates", None
                )
                if callable(run_with_updates):
                    completed = run_with_updates(
                        timespec,
                        event_name,
                        self._audio_update,
                    )
                else:
                    completed = self.countdown_runner.run(timespec, event_name)
            else:
                completed = self.countdown_runner.run(timespec, event_name)
            if not completed:
                return False
            if audio_active:
                self.audio_view.celebrate()
            self.view.animate(
                event_name,
                self.fireworks,
                sound=sound if not audio_active else False,
            )
            return True
        finally:
            if audio_active:
                self.audio_view.stop()

    def _audio_update(self, elapsed: float, remaining: int | None) -> None:
        """Coordinate time-based audio events without owning audio playback."""
        if self.audio_view is None:
            return
        hour = int(elapsed // 3600)
        while self._last_music_hour < hour:
            self._last_music_hour += 1
            self.audio_view.next_hourly_track()
        if remaining is not None and remaining <= 2 * 60 * 60:
            self.audio_view.begin_countdown_transition()
        self.audio_view.update_transition()
        self.audio_view.final_countdown(remaining)
