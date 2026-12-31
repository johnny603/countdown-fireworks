"""Launch configuration kept separate from countdown and playback logic."""

from dataclasses import dataclass, field
from datetime import datetime
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from countdown import parse_timespec_seconds
from event import Event
from music_queue import TrackQueue, validate_track_source


@dataclass
class LaunchConfiguration:
    """Mutable settings edited by the dashboard and consumed at launch."""

    event_name: str = "Countdown"
    duration: str = "5m"
    at: str | None = None
    timezone: str = "UTC"
    sound_enabled: bool = False
    countdown_sound_enabled: bool = True
    fireworks_sound_enabled: bool = True
    music_enabled: bool = False
    shuffle_enabled: bool = False
    fireworks_enabled: bool = True
    volume: int = 70
    queue: TrackQueue = field(default_factory=TrackQueue)
    countdown_track: str | None = None
    celebration_track: str | None = None
    music_allowed: bool = True

    def __post_init__(self) -> None:
        self.queue.set_shuffle(self.shuffle_enabled)
        self._exclude_reserved_tracks()
        if not 0 <= self.volume <= 100:
            raise ValueError("volume must be between 0 and 100.")

    def validate(self) -> Event | None:
        """Validate all launch settings and return a configured date event."""
        if not self.event_name.strip():
            raise ValueError("Event name must not be empty.")
        if not 0 <= self.volume <= 100:
            raise ValueError("volume must be between 0 and 100.")
        try:
            ZoneInfo(self.timezone)
        except ZoneInfoNotFoundError as exc:
            raise ValueError(f"Unknown timezone: {self.timezone}") from exc
        if self.at:
            event = Event.from_local_time(
                self.event_name, self.at, self.timezone
            )
            event.remaining_seconds(datetime.now().astimezone())
            return event
        seconds = parse_timespec_seconds(self.duration)
        if seconds is None or seconds <= 0:
            raise ValueError(
                "Duration must be a positive countdown time, such as 10m or 1h."
            )
        return None

    def reserve_track(self, attribute: str, value: str | None) -> None:
        """Assign a special track, removing it from the regular queue."""
        if attribute not in {"countdown_track", "celebration_track"}:
            raise ValueError("Only special music tracks can be reserved.")
        if value:
            validate_track_source(value)
        setattr(self, attribute, value)
        self._exclude_reserved_tracks()

    def _exclude_reserved_tracks(self) -> None:
        reserved = {self.countdown_track, self.celebration_track}
        for position in range(len(self.queue.upcoming), 0, -1):
            if self.queue.upcoming[position - 1] in reserved:
                self.queue.remove(position)

