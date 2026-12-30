"""Playback queue state and track-source validation."""

import os
import random
from urllib.parse import urlparse


_YOUTUBE_HOSTS = {
    "youtube.com",
    "www.youtube.com",
    "m.youtube.com",
    "music.youtube.com",
    "youtu.be",
    "www.youtu.be",
}


def is_youtube_url(value: str) -> bool:
    """Return whether value is an HTTPS URL on a supported YouTube host."""
    try:
        parsed = urlparse(value)
        return (
            parsed.scheme == "https"
            and parsed.hostname in _YOUTUBE_HOSTS
            and parsed.username is None
            and parsed.password is None
            and parsed.port in (None, 443)
            and bool(parsed.path.strip("/"))
        )
    except ValueError:
        return False


def validate_track_source(value: str) -> str:
    """Validate a local audio path or a directly streamed YouTube URL."""
    if is_youtube_url(value):
        return value
    try:
        parsed = urlparse(value)
    except ValueError as exc:
        raise ValueError(
            "Track must be an existing audio file or an HTTPS YouTube URL."
        ) from exc
    if parsed.scheme or not os.path.isfile(value):
        raise ValueError(
            "Track must be an existing audio file or an HTTPS YouTube URL."
        )
    return value


class TrackQueue:
    """Manage unique upcoming tracks independently of terminal playback."""

    def __init__(
        self,
        tracks: tuple[str, ...] | list[str] = (),
        shuffle: bool = False,
        rng: random.Random | None = None,
    ) -> None:
        self._tracks = list(dict.fromkeys(tracks))
        for track in self._tracks:
            try:
                has_scheme = bool(urlparse(track).scheme)
            except ValueError as exc:
                raise ValueError("Invalid track URL.") from exc
            if has_scheme and not is_youtube_url(track):
                raise ValueError("Only HTTPS YouTube URLs are supported.")
        self._rng = rng or random.Random()
        self.shuffle = shuffle
        self._upcoming: list[str] = []
        self.current: str | None = None
        self.played: list[str] = []
        self._started = False
        self.reset()

    @property
    def upcoming(self) -> tuple[str, ...]:
        return tuple(self._upcoming)

    @property
    def tracks(self) -> tuple[str, ...]:
        return tuple(self._tracks)

    def reset(self) -> None:
        """Restore the configured tracks for a new countdown run."""
        self._upcoming = list(self._tracks)
        self.current = None
        self.played = []
        self._started = False

    def add(self, track: str) -> int:
        """Validate and enqueue a track, returning its 1-based queue position."""
        validate_track_source(track)
        if track in self._tracks:
            raise ValueError("That track is already in the queue.")
        self._tracks.append(track)
        if self.shuffle and self._started:
            position = self._rng.randrange(len(self._upcoming) + 1)
            self._upcoming.insert(position, track)
        else:
            self._upcoming.append(track)
        return self._upcoming.index(track) + 1

    def remove(self, position: int) -> str:
        """Remove and return a 1-based upcoming queue position."""
        self._check_position(position)
        track = self._upcoming.pop(position - 1)
        self._tracks.remove(track)
        return track

    def move(self, source: int, destination: int) -> None:
        """Move an upcoming track between 1-based queue positions."""
        self._check_position(source)
        self._check_position(destination)
        track = self._upcoming.pop(source - 1)
        self._upcoming.insert(destination - 1, track)
        if self.current is None and not self._started:
            self._tracks = list(self._upcoming)

    def set_shuffle(self, enabled: bool) -> None:
        """Change playback mode without replaying tracks already played."""
        self.shuffle = enabled
        if enabled and self._started:
            self._rng.shuffle(self._upcoming)

    def next(self) -> str | None:
        """Advance once, never repeating a track before the queue is reset."""
        if not self._started:
            self._started = True
            if self.shuffle:
                self._rng.shuffle(self._upcoming)
        if not self._upcoming:
            self.current = None
            return None
        self.current = self._upcoming.pop(0)
        self.played.append(self.current)
        return self.current

    def _check_position(self, position: int) -> None:
        if not 1 <= position <= len(self._upcoming):
            raise ValueError("Queue position is out of range.")
