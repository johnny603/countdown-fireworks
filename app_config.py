"""Launch configuration kept separate from countdown and playback logic."""

from dataclasses import dataclass, field
from datetime import datetime, timezone as datetime_timezone
import os
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from countdown import parse_timespec_seconds
from event import Event
from music_queue import TrackQueue, validate_track_source


def local_timezone_name() -> str:
    """Return the system's configured IANA timezone without guessing UTC."""
    timezone_env = os.environ.get("TZ", "").removeprefix(":")
    candidates = [timezone_env] if timezone_env else []

    if not timezone_env:
        localtime = Path("/etc/localtime")
        try:
            resolved = localtime.resolve(strict=True)
        except OSError:
            resolved = None
        if resolved is not None:
            parts = resolved.parts
            if "zoneinfo" in parts:
                candidates.append(
                    "/".join(parts[parts.index("zoneinfo") + 1 :])
                )

        try:
            configured = Path("/etc/timezone").read_text(
                encoding="utf-8"
            ).strip()
        except OSError:
            configured = ""
        if configured:
            candidates.append(configured)

    local_tz = datetime.now().astimezone().tzinfo
    key = getattr(local_tz, "key", None)
    if key:
        candidates.append(key)
    elif local_tz == datetime_timezone.utc:
        candidates.append("UTC")

    for candidate in candidates:
        try:
            ZoneInfo(candidate)
        except (ValueError, ZoneInfoNotFoundError):
            continue
        return candidate
    raise RuntimeError(
        "Unable to determine the system's IANA timezone; supply --timezone."
    )


@dataclass
class LaunchConfiguration:
    """Mutable settings edited by the dashboard and consumed at launch."""

    event_name: str = "Countdown"
    duration: str = "5m"
    at: datetime | None = None
    timezone: str = field(default_factory=local_timezone_name)
    sound_enabled: bool = False
    countdown_sound_enabled: bool = True
    fireworks_sound_enabled: bool = True
    music_enabled: bool = False
    shuffle_enabled: bool = False
    playlist_loop: bool = False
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
        if self.at is not None and (
            self.at.tzinfo is None or self.at.utcoffset() is None
        ):
            raise ValueError("Event target must include a timezone.")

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
        if self.at is not None:
            event = Event(self.event_name, self.at)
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

