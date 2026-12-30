"""Application orchestration."""

from datetime import datetime
from typing import Callable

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
    ) -> None:
        self.countdown_runner = countdown_runner
        self.view = view
        self.fireworks = fireworks or FireworkEngine()
        self.now = now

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
        completed = self.countdown_runner.run(timespec, event_name)
        if not completed:
            return False
        self.view.animate(event_name, self.fireworks, sound=sound)
        return True
