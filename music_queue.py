"""Playback queue state and track-source validation."""

import os
import random
import re
from typing import NamedTuple
from urllib.parse import urlparse


_YOUTUBE_HOSTS = {
    "youtube.com",
    "www.youtube.com",
    "m.youtube.com",
    "music.youtube.com",
    "youtu.be",
    "www.youtu.be",
}

_VIDEO_ID = re.compile(r"^[A-Za-z0-9_-]{3,64}$")


def extract_youtube_video_id(value: str) -> str:
    """Extract a video ID from one of the supported YouTube URL formats."""
    try:
        parsed = urlparse(value)
    except ValueError as exc:
        raise ValueError("Malformed YouTube URL.") from exc
    if parsed.scheme not in {"https", "http"}:
        raise ValueError("YouTube URLs must use HTTP or HTTPS.")
    if parsed.scheme != "https":
        raise ValueError("YouTube URLs must use HTTPS.")
    if parsed.username is not None or parsed.password is not None:
        raise ValueError("YouTube URLs must not contain credentials.")
    if parsed.hostname not in _YOUTUBE_HOSTS:
        raise ValueError("Only approved YouTube hostnames are supported.")
    if parsed.port not in (None, 443):
        raise ValueError("Invalid YouTube URL port.")

    video_id = None
    if parsed.hostname == "youtu.be":
        parts = [part for part in parsed.path.split("/") if part]
        if len(parts) == 1:
            video_id = parts[0]
    else:
        path_parts = [part for part in parsed.path.split("/") if part]
        if parsed.path == "/watch":
            video_id = _query_value(parsed.query, "v")
        elif len(path_parts) == 2 and path_parts[0] in {"shorts", "live", "embed"}:
            video_id = path_parts[1]
        else:
            raise ValueError(
                "Unsupported YouTube URL; provide a video, shorts, live, or embed URL."
            )

    if not video_id:
        raise ValueError("YouTube playlist-only URLs are not individual tracks.")
    if not _VIDEO_ID.fullmatch(video_id):
        raise ValueError("Invalid YouTube video ID.")
    return video_id


def normalize_youtube_url(value: str) -> str:
    """Normalize a supported YouTube URL to a stable individual-video URL."""
    video_id = extract_youtube_video_id(value)
    return f"https://www.youtube.com/watch?v={video_id}"


def parse_youtube_url(value: str) -> str:
    """Compatibility name for dedicated YouTube URL parsing."""
    return normalize_youtube_url(value)


def _query_value(query: str, name: str) -> str | None:
    from urllib.parse import parse_qs

    values = parse_qs(query, keep_blank_values=True).get(name)
    return values[0] if values else None


def _youtube_source_key(value: str) -> str:
    try:
        return normalize_youtube_url(value)
    except ValueError:
        return value


def extract_youtube_url_if_valid(value: str) -> str | None:
    """Return the original URL when it is a supported individual video URL."""
    try:
        extract_youtube_video_id(value)
        return value
    except ValueError:
        return None


def is_youtube_url(value: str) -> bool:
    """Return whether value is an HTTPS URL on a supported YouTube host."""
    try:
        extract_youtube_video_id(value)
        return True
    except (ValueError, AttributeError):
        return False


def validate_track_source(value: str) -> str:
    """Validate a local audio path or a directly streamed YouTube URL."""
    if extract_youtube_url_if_valid(value) is not None:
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


class _TrackQueueState(NamedTuple):
    tracks: tuple[str, ...]
    shuffle: bool
    upcoming: tuple[str, ...]
    current: str | None
    played: tuple[str, ...]
    started: bool
    random_state: object


class TrackQueue:
    """Manage unique upcoming tracks independently of terminal playback."""

    def __init__(
        self,
        tracks: tuple[str, ...] | list[str] = (),
        shuffle: bool = False,
        rng: random.Random | None = None,
    ) -> None:
        unique_tracks: list[str] = []
        seen: set[str] = set()
        for track in tracks:
            key = _youtube_source_key(track)
            if key not in seen:
                seen.add(key)
                unique_tracks.append(track)
        self._tracks = unique_tracks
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

    def rewind_to_start(self) -> None:
        """Restore the playlist's original order and reset playback state."""
        self.reset()
        # Shuffle mode reshuffles the restored order on the next advance.

    def add(self, track: str) -> int:
        """Validate and enqueue a track, returning its 1-based queue position."""
        validate_track_source(track)
        key = _youtube_source_key(track)
        if any(_youtube_source_key(existing) == key for existing in self._tracks):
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

    def snapshot_state(self) -> _TrackQueueState:
        """Capture queue state so an in-progress settings edit can be canceled."""
        return _TrackQueueState(
            tracks=tuple(self._tracks),
            shuffle=self.shuffle,
            upcoming=tuple(self._upcoming),
            current=self.current,
            played=tuple(self.played),
            started=self._started,
            random_state=self._rng.getstate(),
        )

    def restore_state(self, state: _TrackQueueState) -> None:
        """Restore a prior snapshot without replacing the live queue object."""
        self._tracks = list(state.tracks)
        self.shuffle = state.shuffle
        self._upcoming = list(state.upcoming)
        self.current = state.current
        self.played = list(state.played)
        self._started = state.started
        self._rng.setstate(state.random_state)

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
