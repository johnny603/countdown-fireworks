"""Optional music and sound presentation for countdown events."""

import json
import importlib
import os
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import threading
import time
from collections.abc import Callable, Sequence
from pathlib import Path
from types import ModuleType
from typing import Protocol, TextIO

from music_queue import (
    TrackQueue,
    extract_youtube_video_id,
    is_youtube_url,
)


def _load_yt_dlp() -> ModuleType:
    return importlib.import_module("yt_dlp")


class _YtDlpLogger:
    def __init__(self) -> None:
        self.errors: list[str] = []

    def debug(self, _message: str) -> None:
        return

    def warning(self, message: str) -> None:
        return

    def error(self, message: str) -> None:
        self.errors.append(message)


class AudioPlayer(Protocol):
    """Small playback interface so audio behavior can be tested independently."""

    def play(self, path: str, volume: int, loop: bool = False) -> None:
        """Start playing a track, optionally looping until explicitly stopped."""

    def set_volume(self, volume: int) -> None:
        """Change the current track's volume."""

    def pause(self, paused: bool) -> None:
        """Pause or resume the current track."""

    def stop(self) -> None:
        """Stop current playback."""


class MPVAudioPlayer:
    """Use optional mpv playback and its IPC socket for live volume control."""

    supports_live_volume = True

    def __init__(self, executable: str | None = None) -> None:
        self.executable = executable or shutil.which("mpv")
        if self.executable is None:
            raise RuntimeError("The mpv executable was not found.")
        if not hasattr(socket, "AF_UNIX"):
            raise RuntimeError("mpv audio IPC is supported on Unix platforms.")
        self._process: subprocess.Popen[bytes] | None = None
        self._directory: tempfile.TemporaryDirectory[str] | None = None
        self._socket_path: str | None = None

    def play(self, path: str, volume: int, loop: bool = False) -> None:
        if not is_youtube_url(path) and not os.path.isfile(path):
            raise FileNotFoundError(f"Audio file was not found: {path}")
        if "://" in path and not is_youtube_url(path):
            raise ValueError("Only HTTPS YouTube URLs are supported.")
        self.stop()
        self._directory = tempfile.TemporaryDirectory(prefix="countdown-audio-")
        self._socket_path = os.path.join(self._directory.name, "mpv.sock")
        try:
            arguments = [
                self.executable,
                "--no-video",
                "--msg-level=all=error",
                f"--volume={volume}",
                f"--input-ipc-server={self._socket_path}",
            ]
            if loop:
                arguments.append("--loop-file=inf")
            arguments.append(path)
            self._process = subprocess.Popen(
                arguments,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
            )
        except OSError:
            self._cleanup()
            raise

    def set_volume(self, volume: int) -> None:
        if self._process is None or self._process.poll() is not None:
            return
        self._command(["set_property", "volume", volume])

    def pause(self, paused: bool) -> None:
        if self._process is None or self._process.poll() is not None:
            return
        self._command(["set_property", "pause", paused])

    def playback_result(self) -> int | None:
        """Return and collect an exited player process, if one has finished."""
        if self._process is None:
            return None
        result = self._process.poll()
        if result is not None:
            self._process = None
            self._cleanup()
        return result

    def stop(self) -> None:
        process = self._process
        try:
            if process is not None and process.poll() is None:
                try:
                    self._command(["quit"])
                except OSError:
                    pass
                if process.poll() is None:
                    try:
                        process.terminate()
                    except ProcessLookupError:
                        pass
        finally:
            self._process = None
            self._cleanup()

    def _command(self, command: list[object]) -> None:
        if self._socket_path is None:
            return
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as connection:
            connection.settimeout(0.1)
            connection.connect(self._socket_path)
            message = json.dumps({"command": command}).encode() + b"\n"
            connection.sendall(message)

    def _cleanup(self) -> None:
        self._socket_path = None
        if self._directory is not None:
            self._directory.cleanup()
            self._directory = None


class AfplayPlayer:
    """Play local files with macOS afplay and cache YouTube audio via yt-dlp."""

    supports_live_volume = False
    _YOUTUBE_FORMATS = (
        "bestaudio[ext=m4a]/bestaudio[ext=mp3]/bestaudio[ext=wav]/"
        "bestaudio[ext=aiff]/bestaudio[ext=caf]"
    )
    _TEST_SOUND = "/System/Library/Sounds/Glass.aiff"
    _DOWNLOAD_ATTEMPTS = 3
    _CACHE_MAX_BYTES = 500 * 1024 * 1024
    _CACHE_MAX_AGE = 30 * 24 * 60 * 60
    _DOWNLOAD_MAX_BYTES = _CACHE_MAX_BYTES
    _DOWNLOAD_TIMEOUT_SECONDS = 5 * 60

    def __init__(
        self, executable: str | None = None, cache_directory: str | None = None
    ) -> None:
        if executable is None and sys.platform != "darwin":
            raise RuntimeError("afplay music playback is available only on macOS.")
        self.executable = executable or shutil.which("afplay")
        if self.executable is None:
            raise RuntimeError("The macOS afplay executable was not found.")
        self._process: subprocess.Popen[bytes] | None = None
        self._cache: tempfile.TemporaryDirectory[str] | None = None
        if cache_directory is None:
            cache_root = os.environ.get(
                "XDG_CACHE_HOME", os.path.join(Path.home(), ".cache")
            )
            cache_directory = os.path.join(
                cache_root, "countdown-fireworks", "youtube"
            )
        self._youtube_cache_directory = Path(cache_directory)
        self._youtube_locks: dict[str, threading.Lock] = {}
        self._youtube_locks_lock = threading.Lock()
        self._youtube_cache_lock = threading.Lock()
        self._play_path: str | None = None
        self._loop = False
        self._volume = 70

    def play(self, path: str, volume: int, loop: bool = False) -> None:
        if not 0 <= volume <= 100:
            raise ValueError("volume must be between 0 and 100.")
        if not is_youtube_url(path) and not os.path.isfile(path):
            raise FileNotFoundError(f"Audio file was not found: {path}")
        if "://" in path and not is_youtube_url(path):
            raise ValueError("Only HTTPS YouTube URLs are supported.")

        self.stop()
        self._volume = volume
        self._loop = loop
        try:
            if is_youtube_url(path):
                self._play_path = self._download_youtube_audio(path)
            else:
                self._play_path = path
            self._start_afplay()
        except (OSError, RuntimeError, ValueError):
            self._cleanup()
            self._play_path = None
            self._loop = False
            raise

    def set_volume(self, volume: int) -> None:
        if not 0 <= volume <= 100:
            raise ValueError("volume must be between 0 and 100.")
        # afplay has no live-volume control; use this level on the next play.
        self._volume = volume

    def pause(self, paused: bool) -> None:
        process = self._process
        if process is None or process.poll() is not None:
            return
        try:
            os.kill(process.pid, signal.SIGSTOP if paused else signal.SIGCONT)
        except ProcessLookupError:
            self.playback_result()

    def playback_result(self) -> int | None:
        """Return an exited process status, restarting looping tracks as needed."""
        process = self._process
        if process is None:
            return None
        result = process.poll()
        if result is None:
            return None
        self._process = None
        if self._loop and result == 0 and self._play_path is not None:
            try:
                self._start_afplay()
                return None
            except OSError:
                self._cleanup()
                self._play_path = None
                self._loop = False
                raise
        self._cleanup()
        self._play_path = None
        self._loop = False
        return result

    def stop(self) -> None:
        process = self._process
        self._process = None
        self._loop = False
        try:
            if process is not None and process.poll() is None:
                try:
                    process.terminate()
                except ProcessLookupError:
                    pass
                try:
                    process.wait(timeout=2)
                except subprocess.TimeoutExpired:
                    try:
                        process.kill()
                    except ProcessLookupError:
                        pass
                    process.wait()
        finally:
            self._cleanup()
            self._play_path = None

    def test_audio(self) -> None:
        """Play the built-in macOS sample synchronously from the dashboard."""
        if not os.path.isfile(self._TEST_SOUND):
            raise RuntimeError("The built-in macOS test sound was not found.")
        try:
            result = subprocess.run(
                [self.executable, "-v", str(self._volume / 100), self._TEST_SOUND],
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=5,
                check=False,
            )
        except subprocess.TimeoutExpired as exc:
            raise RuntimeError(
                "afplay timed out while playing the test sound."
            ) from exc
        if result.returncode != 0:
            raise RuntimeError(
                f"afplay could not play the test sound (status {result.returncode})."
            )

    def _download_youtube_audio(self, url: str) -> str:
        return self.prepare_youtube_audio(url)

    def prepare_youtube_audio(
        self,
        url: str,
        progress: Callable[[str, int | None], None] | None = None,
        cancel_event: threading.Event | None = None,
    ) -> str:
        """Return a validated cached file, downloading atomically when needed."""
        try:
            video_id = extract_youtube_video_id(url)
        except ValueError as exc:
            raise RuntimeError(f"Invalid YouTube URL: {exc}") from exc

        with self._youtube_locks_lock:
            download_lock = self._youtube_locks.setdefault(video_id, threading.Lock())
        with download_lock:
            if cancel_event is not None and cancel_event.is_set():
                raise _DownloadCancelled()
            with self._youtube_cache_lock:
                cached = self._cached_youtube_file(video_id)
            if cached is not None:
                if progress:
                    progress("Download complete", 100)
                return str(cached)

            try:
                self._youtube_cache_directory.mkdir(parents=True, exist_ok=True)
            except OSError as exc:
                raise RuntimeError(f"Could not create YouTube cache: {exc}") from exc
            self._cleanup_stale_downloads()
            if progress:
                progress("Extracting YouTube audio...", None)

            try:
                yt_dlp = _load_yt_dlp()
            except ImportError as exc:
                raise RuntimeError(
                    "YouTube playback requires yt-dlp; install it with "
                    "'python -m pip install yt-dlp'."
                ) from exc

            last_error: Exception | None = None
            deadline = time.monotonic() + self._DOWNLOAD_TIMEOUT_SECONDS
            for attempt in range(self._DOWNLOAD_ATTEMPTS):
                if cancel_event is not None and cancel_event.is_set():
                    raise _DownloadCancelled()
                if time.monotonic() >= deadline:
                    raise self._youtube_download_error(
                        RuntimeError("YouTube download exceeded its overall timeout.")
                    )
                temporary_directory = tempfile.mkdtemp(
                    prefix=f".{video_id}-", dir=self._youtube_cache_directory
                )
                try:
                    logger = _YtDlpLogger()
                    options = {
                        "format": self._YOUTUBE_FORMATS,
                        "outtmpl": os.path.join(
                            temporary_directory, f"{video_id}.%(ext)s"
                        ),
                        "noplaylist": True,
                        "quiet": True,
                        "no_warnings": True,
                        "socket_timeout": 20,
                        "max_filesize": self._DOWNLOAD_MAX_BYTES,
                        "retries": 0,
                        "fragment_retries": 0,
                        "extractor_retries": 0,
                        "logger": logger,
                        "progress_hooks": [
                            lambda state: self._report_youtube_progress(
                                state,
                                progress,
                                cancel_event,
                                deadline,
                                self._DOWNLOAD_MAX_BYTES,
                            )
                        ],
                    }
                    with yt_dlp.YoutubeDL(options) as downloader:
                        result = downloader.download(
                            [f"https://www.youtube.com/watch?v={video_id}"]
                        )
                    if time.monotonic() >= deadline:
                        raise RuntimeError(
                            "YouTube download exceeded its overall timeout."
                        )
                    if cancel_event is not None and cancel_event.is_set():
                        raise _DownloadCancelled()
                    if result not in (None, 0):
                        raise RuntimeError(
                            logger.errors[-1]
                            if logger.errors
                            else f"yt-dlp exited with status {result}."
                        )
                    downloaded = [
                        path
                        for path in Path(temporary_directory).glob(f"{video_id}.*")
                        if path.is_file() and self._is_valid_audio_file(path)
                    ]
                    if not downloaded:
                        raise RuntimeError(
                            "yt-dlp did not produce a valid "
                            "afplay-compatible audio file."
                        )
                    selected = downloaded[0]
                    destination = self._youtube_cache_directory / selected.name
                    with self._youtube_cache_lock:
                        if cancel_event is not None and cancel_event.is_set():
                            raise _DownloadCancelled()
                        os.replace(selected, destination)
                        self._prune_youtube_cache(destination)
                    if progress:
                        progress("Download complete", 100)
                    return str(destination)
                except _DownloadCancelled:
                    raise
                except Exception as exc:
                    if time.monotonic() >= deadline:
                        raise self._youtube_download_error(
                            RuntimeError(
                                "YouTube download exceeded its overall timeout."
                            )
                        ) from exc
                    last_error = exc
                    if not self._is_transient_download_error(exc):
                        raise self._youtube_download_error(exc) from exc
                    if attempt + 1 >= self._DOWNLOAD_ATTEMPTS:
                        break
                    if progress:
                        progress("Download failed — retrying", None)
                    if cancel_event is not None and cancel_event.wait(
                        0.25 * (2**attempt)
                    ):
                        raise _DownloadCancelled()
                    if cancel_event is None:
                        time.sleep(0.25 * (2**attempt))
                finally:
                    shutil.rmtree(temporary_directory, ignore_errors=True)
            assert last_error is not None
            raise self._youtube_download_error(last_error) from last_error

    @staticmethod
    def _report_youtube_progress(
        state: dict[str, object],
        callback: Callable[[str, int | None], None] | None,
        cancel_event: threading.Event | None,
        deadline: float | None = None,
        maximum_bytes: int | None = None,
    ) -> None:
        if cancel_event is not None and cancel_event.is_set():
            raise _DownloadCancelled()
        if deadline is not None and time.monotonic() >= deadline:
            raise RuntimeError("YouTube download exceeded its overall timeout.")
        downloaded = state.get("downloaded_bytes")
        if (
            maximum_bytes is not None
            and downloaded is not None
            and int(downloaded) > maximum_bytes
        ):
            raise RuntimeError(
                f"YouTube audio exceeded the {maximum_bytes}-byte download limit."
            )
        if callback is None:
            return
        if state.get("status") == "finished":
            callback("Downloading", 100)
            return
        if state.get("status") != "downloading":
            return
        total = state.get("total_bytes") or state.get("total_bytes_estimate")
        percent = (
            min(100, max(0, round(int(downloaded) * 100 / int(total))))
            if downloaded is not None and total
            else None
        )
        callback("Downloading", percent)

    def _cached_youtube_file(self, video_id: str) -> Path | None:
        try:
            candidates = self._youtube_cache_directory.glob(f"{video_id}.*")
            for candidate in candidates:
                if candidate.is_file() and self._is_valid_audio_file(candidate):
                    return candidate
                if candidate.is_file():
                    candidate.unlink(missing_ok=True)
        except OSError:
            return None
        return None

    @classmethod
    def _is_valid_audio_file(cls, path: Path) -> bool:
        try:
            if (
                not path.is_file()
                or path.stat().st_size < 8
                or path.stat().st_size > cls._DOWNLOAD_MAX_BYTES
            ):
                return False
            with path.open("rb") as audio_file:
                header = audio_file.read(16)
        except OSError:
            return False
        suffix = path.suffix.lower()
        if suffix == ".mp3":
            return header.startswith(b"ID3") or (
                header[0] == 0xFF and header[1] & 0xE0 == 0xE0
            )
        if suffix == ".wav":
            return header.startswith(b"RIFF") and header[8:12] == b"WAVE"
        if suffix in {".aif", ".aiff"}:
            return header.startswith(b"FORM") and header[8:12] in {b"AIFF", b"AIFC"}
        if suffix == ".caf":
            return header.startswith(b"caff")
        if suffix == ".m4a":
            return header[4:8] == b"ftyp"
        return False

    @staticmethod
    def _is_transient_download_error(error: Exception) -> bool:
        detail = str(error).lower()
        permanent_markers = (
            "private",
            "deleted",
            "unavailable",
            "not available",
            "video unavailable",
            "login required",
            "unsupported url",
            "requested format is not available",
        )
        if any(marker in detail for marker in permanent_markers):
            return False
        transient_markers = (
            "403",
            "forbidden",
            "429",
            "500",
            "502",
            "503",
            "504",
            "timed out",
            "timeout",
            "connection",
            "network",
            "temporary",
            "reset by peer",
            "remote end closed",
        )
        return isinstance(error, (OSError, TimeoutError)) or any(
            marker in detail for marker in transient_markers
        )

    @staticmethod
    def _youtube_download_error(error: Exception) -> RuntimeError:
        detail = str(error).strip()
        lowered = detail.lower()
        if "private" in lowered or "login required" in lowered:
            message = "This YouTube video is private or restricted."
        elif any(
            word in lowered for word in ("deleted", "unavailable", "not available")
        ):
            message = "This YouTube video is unavailable or deleted."
        elif "requested format is not available" in lowered:
            message = "No compatible audio-only format is available."
        elif "403" in lowered or "forbidden" in lowered:
            message = "YouTube returned HTTP 403 after the retry limit."
        else:
            message = "Could not download or extract YouTube audio"
            if detail:
                message += f": {detail[-500:]}"
            else:
                message += "."
        return RuntimeError(message)

    def _prune_youtube_cache(self, keep: Path) -> None:
        now = time.time()
        files = []
        self._cleanup_stale_downloads()
        try:
            for candidate in self._youtube_cache_directory.iterdir():
                if not candidate.is_file() or not self._is_valid_audio_file(candidate):
                    continue
                stat = candidate.stat()
                if candidate != keep and now - stat.st_mtime > self._CACHE_MAX_AGE:
                    candidate.unlink(missing_ok=True)
                    continue
                files.append((candidate, stat.st_mtime, stat.st_size))
            total = sum(size for _, _, size in files)
            for candidate, _, size in sorted(files, key=lambda item: item[1]):
                if total <= self._CACHE_MAX_BYTES or candidate == keep:
                    continue
                candidate.unlink(missing_ok=True)
                total -= size
        except OSError:
            return

    def _cleanup_stale_downloads(self) -> None:
        cutoff = time.time() - 60 * 60
        try:
            for candidate in self._youtube_cache_directory.iterdir():
                if (
                    candidate.is_dir()
                    and candidate.name.startswith(".")
                    and candidate.stat().st_mtime < cutoff
                ):
                    shutil.rmtree(candidate, ignore_errors=True)
        except OSError:
            return

    def _start_afplay(self) -> None:
        if self._play_path is None:
            raise RuntimeError("No audio file is ready for playback.")
        self._process = subprocess.Popen(
            [
                self.executable,
                "-v",
                str(self._volume / 100),
                self._play_path,
            ],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )

    def _cleanup(self) -> None:
        if self._cache is not None:
            self._cache.cleanup()
            self._cache = None


class _DownloadCancelled(Exception):
    """Internal signal used to stop work for stale YouTube queue entries."""


class AudioView:
    """Manage background music, transitions, effects, and audio shutdown."""

    def __init__(
        self,
        player: AudioPlayer | None,
        tracks: Sequence[str] = (),
        countdown_track: str | None = None,
        celebration_track: str | None = None,
        chime: str | None = None,
        effect_player: AudioPlayer | None = None,
        music_enabled: bool = False,
        sound_enabled: bool = False,
        volume: int = 70,
        shuffle: bool = False,
        music_allowed: bool = True,
        queue: TrackQueue | None = None,
        output: TextIO = sys.stdout,
        warning: Callable[[str], None] | None = None,
        clock: Callable[[], float] = time.monotonic,
        fade_seconds: float = 30.0,
        ticking_enabled: bool = True,
        fireworks_sound_enabled: bool = True,
    ) -> None:
        if not 0 <= volume <= 100:
            raise ValueError("volume must be between 0 and 100.")
        if fade_seconds <= 0:
            raise ValueError("fade_seconds must be positive.")
        self.player = player
        self.effect_player = effect_player
        self.queue = queue or TrackQueue(list(tracks), shuffle=shuffle)
        self.countdown_track = countdown_track
        self.celebration_track = celebration_track
        self.chime = chime
        self.music_enabled = music_enabled
        self.music_allowed = music_allowed
        self.playlist_loop = False
        self.sound_enabled = sound_enabled
        self.volume = volume
        self.output = output
        self.warning = warning or (lambda message: print(message, file=sys.stderr))
        self.clock = clock
        self.fade_seconds = fade_seconds
        self.track_index = -1
        self.current_track: str | None = None
        self.paused = False
        self._last_set_volume: int | None = None
        self._transition_started: float | None = None
        self._transition_complete = False
        self._countdown_mode = False
        self._last_beep: int | None = None
        self._warned_missing_player = False
        self.ticking_enabled = ticking_enabled
        self.fireworks_sound_enabled = fireworks_sound_enabled
        self._youtube_workers: set[threading.Thread] = set()
        self._worker_lock = threading.RLock()
        self._play_generation = 0
        self._current_download_cancel: threading.Event | None = None
        self._preload_cancel: threading.Event | None = None
        self._preload_video_id: str | None = None
        self._download_status: str | None = None
        self._download_status_version = 0
        self._reported_status_version = 0
        self._download_warnings: list[str] = []
        self._youtube_waiting = False
        self._music_started = False

    @property
    def active(self) -> bool:
        return self.music_enabled or self.sound_enabled or self.chime is not None

    def start_music(self) -> None:
        if self._music_started:
            return
        self._cancel_preload()
        self._music_started = True
        self.queue.reset()
        self.track_index = -1
        self.paused = False
        self._transition_started = None
        self._transition_complete = False
        self._countdown_mode = False
        self._last_beep = None
        if not self.music_enabled:
            return
        self._play_next_track()

    @property
    def tracks(self) -> tuple[str, ...]:
        """Return configured regular tracks for compatibility and inspection."""
        return self.queue.tracks

    def next_hourly_track(self) -> None:
        if (
            not self.music_enabled
            or self._countdown_mode
        ):
            return
        self._play_next_track()

    def add_track(self, track: str) -> int:
        """Add a validated local file or a streamed YouTube URL."""
        position = self.queue.add(track)
        if (
            self.music_enabled
            and self.current_track is None
            and not self._countdown_mode
        ):
            self._play_next_track()
        else:
            self._refresh_preload()
        return position

    def remove_track(self, position: int) -> str:
        track = self.queue.remove(position)
        self._refresh_preload()
        return track

    def move_track(self, source: int, destination: int) -> None:
        self.queue.move(source, destination)
        self._refresh_preload()

    def set_shuffle(self, enabled: bool) -> None:
        self.queue.set_shuffle(enabled)
        self._refresh_preload()

    def set_playlist_loop(self, enabled: bool) -> None:
        self.playlist_loop = enabled

    def set_music_enabled(self, enabled: bool) -> bool:
        """Enable or stop music while respecting an explicit mute setting."""
        if enabled and not self.music_allowed:
            return False
        if self.music_enabled == enabled:
            return True
        self.music_enabled = enabled
        if not enabled:
            self._stop_music()
            self._cancel_preload()
            self.paused = False
        elif self._countdown_mode and self.countdown_track:
            self._play_music(self.countdown_track, loop=True)
        elif self.queue.upcoming:
            self._play_next_track()
        return True

    def set_sound_enabled(self, enabled: bool) -> None:
        """Apply the master sound-effects toggle independently of music."""
        self.sound_enabled = enabled

    def set_ticking_enabled(self, enabled: bool) -> None:
        self.ticking_enabled = enabled

    def set_fireworks_sound_enabled(self, enabled: bool) -> None:
        self.fireworks_sound_enabled = enabled

    def set_volume(self, volume: int) -> None:
        if not 0 <= volume <= 100:
            raise ValueError("volume must be between 0 and 100.")
        self.volume = volume
        if (
            self.current_track is not None
            and getattr(self.player, "supports_live_volume", False)
        ):
            self._call_player(self.player, "set_volume", volume)
            self._last_set_volume = volume

    def apply_settings(self, settings: object) -> None:
        """Apply runtime configuration without replacing the countdown or queue."""
        self.set_playlist_loop(
            bool(getattr(settings, "playlist_loop", self.playlist_loop))
        )
        music_allowed = getattr(settings, "music_allowed", True)
        self.music_allowed = music_allowed
        music_enabled = bool(getattr(settings, "music_enabled", False))
        if not music_allowed:
            music_enabled = False
        self.set_music_enabled(music_enabled)
        self.set_volume(int(getattr(settings, "volume", self.volume)))
        self.set_sound_enabled(bool(getattr(settings, "sound_enabled", False)))
        self.set_ticking_enabled(
            bool(getattr(settings, "countdown_sound_enabled", True))
        )
        self.set_fireworks_sound_enabled(
            bool(getattr(settings, "fireworks_sound_enabled", True))
        )
        queue = getattr(settings, "queue", None)
        if queue is not None:
            if queue is not self.queue:
                current = self.queue.current
                self.queue = queue
                self.queue.current = current
            self._refresh_preload()

    def skip_track(self) -> bool:
        """Skip current regular music; keep countdown music reserved."""
        if not self.music_enabled or self._countdown_mode:
            return False
        return self._play_next_track()

    def pause_music(self) -> bool:
        if self.current_track is None or self.paused:
            return False
        if self.player is None or not self._call_player(
            self.player, "pause", True
        ):
            return False
        self.paused = True
        return True

    def resume_music(self) -> bool:
        if self.current_track is None or not self.paused:
            return False
        if self.player is None or not self._call_player(
            self.player, "pause", False
        ):
            return False
        self.paused = False
        return True

    def check_playback(self) -> None:
        """Report asynchronous player failures without blocking the countdown."""
        with self._worker_lock:
            warnings, self._download_warnings = self._download_warnings, []
        for message in warnings:
            self.warning(message)
        if self.player is None or self.current_track is None:
            return
        result_reader = getattr(self.player, "playback_result", None)
        if not callable(result_reader):
            return
        try:
            result = result_reader()
        except (OSError, RuntimeError, ValueError) as exc:
            self.warning(f"Audio playback unavailable: {exc}")
            self.current_track = None
            self._last_set_volume = None
            self.paused = False
            self.player = None
            return
        if isinstance(result, int):
            track = self.current_track
            self.current_track = None
            self._last_set_volume = None
            self.paused = False
            if result != 0:
                self.warning(
                    f"Audio playback failed for {track!r} "
                    f"(player exited with status {result})."
                )

    @property
    def playback_status(self) -> str:
        if self.paused:
            return "paused"
        if self._youtube_waiting:
            return "waiting"
        return "playing" if self.current_track else "stopped"

    def consume_download_status(self) -> str | None:
        """Return a new worker status for delivery by the terminal controller."""
        with self._worker_lock:
            if self._reported_status_version == self._download_status_version:
                return None
            self._reported_status_version = self._download_status_version
            return self._download_status

    @property
    def display_volume(self) -> int:
        """Return the active output volume, including an in-progress fade."""
        return (
            self._last_set_volume
            if self.current_track is not None and self._last_set_volume is not None
            else self.volume
        )

    def begin_countdown_transition(self) -> None:
        if not self.countdown_track or self._countdown_mode:
            return
        self._countdown_mode = True
        self._cancel_preload()
        if not self.music_enabled:
            return
        if self.current_track is None:
            self._play_music(self.countdown_track, loop=True)
            self._transition_complete = True
            return
        self._transition_started = self.clock()

    def update_transition(self) -> None:
        if self._transition_started is None or self._transition_complete:
            return
        progress = min(
            1.0,
            max(0.0, (self.clock() - self._transition_started) / self.fade_seconds),
        )
        target_volume = round(self.volume * (1.0 - progress))
        if (
            self.player is not None
            and getattr(self.player, "supports_live_volume", True)
            and progress > 0
            and target_volume != self._last_set_volume
        ):
            if self._call_player(self.player, "set_volume", target_volume):
                self._last_set_volume = target_volume
        if progress >= 1.0:
            if self.countdown_track:
                self._play_music(self.countdown_track, loop=True)
            else:
                self._stop_music()
            self._transition_complete = True

    def final_countdown(self, remaining_seconds: int | None) -> None:
        if (
            not self.sound_enabled
            or not self.ticking_enabled
            or remaining_seconds is None
            or not 1 <= remaining_seconds <= 10
            or remaining_seconds == self._last_beep
        ):
            return
        self._last_beep = remaining_seconds
        count = min(5, 1 + (10 - remaining_seconds) // 2)
        if self.output.isatty():
            self.output.write("\a" * count)
            self.output.flush()

    def celebrate(self) -> None:
        self._stop_music()
        self._cancel_preload()
        if self.chime and self.sound_enabled and self.fireworks_sound_enabled:
            self._play_effect(self.chime)
        elif (
            self.sound_enabled
            and self.fireworks_sound_enabled
            and self.output.isatty()
        ):
            self.output.write("\a\a\a")
            self.output.flush()
        if self.music_enabled and self.celebration_track:
            self._play_music(self.celebration_track, stop_current=False)

    def stop(self) -> None:
        self._stop_music()
        self._cancel_preload()
        self._music_started = False
        with self._worker_lock:
            workers = tuple(self._youtube_workers)
        for worker in workers:
            worker.join(timeout=0.1)
        if self.effect_player is not None:
            self._call_player(self.effect_player, "stop")

    def _play_music(
        self, path: str, stop_current: bool = True, loop: bool = False
    ) -> None:
        if self.player is None:
            self._warn_missing_player()
            return
        if stop_current:
            self._stop_music()
        play_args = (path, self.volume, True) if loop else (path, self.volume)
        if isinstance(self.player, AfplayPlayer) and is_youtube_url(path):
            with self._worker_lock:
                self._play_generation += 1
                generation = self._play_generation
                cancel_event = threading.Event()
                self._current_download_cancel = cancel_event
                self.current_track = path
                self._youtube_waiting = True
            position = max(1, self.track_index + 1)
            total = max(position, len(self.queue.tracks))
            self._set_download_status("Waiting for download...")
            self._start_youtube_worker(
                self._play_youtube_in_worker,
                (path, play_args, generation, position, total, cancel_event),
                "countdown-youtube-playback",
            )
            self._refresh_preload()
            return
        if self._call_player(self.player, "play", *play_args):
            self.current_track = path
            self._last_set_volume = self.volume
        self._youtube_waiting = False
        self._refresh_preload()

    def _play_youtube_in_worker(
        self,
        path: str,
        play_args: tuple[object, ...],
        generation: int,
        position: int,
        total: int,
        cancel_event: threading.Event,
    ) -> None:
        """Prepare audio and start playback only if its queue generation is current."""
        assert isinstance(self.player, AfplayPlayer)
        try:
            prepared = self.player.prepare_youtube_audio(
                path,
                progress=lambda stage, percent: (
                    self._report_track_progress(
                        stage, percent, position, total, path
                    )
                    if not cancel_event.is_set()
                    else None
                ),
                cancel_event=cancel_event,
            )
            with self._worker_lock:
                if (
                    generation != self._play_generation
                    or cancel_event.is_set()
                    or not self.music_enabled
                ):
                    return
                self.player.play(prepared, *play_args[1:])
                self._youtube_waiting = False
                self._last_set_volume = self.volume
                self._set_download_status(
                    f"Download complete: {self._track_display_name(path)}"
                )
        except _DownloadCancelled:
            return
        except (OSError, RuntimeError, ValueError) as exc:
            with self._worker_lock:
                if generation == self._play_generation:
                    self.current_track = None
                    self._youtube_waiting = False
                    self._last_set_volume = None
                    self._download_warnings.append(
                        f"Audio playback unavailable: {exc}"
                    )
                    self._set_download_status(
                        f"Download failed: {self._track_display_name(path)}"
                    )
        finally:
            with self._worker_lock:
                if self._current_download_cancel is cancel_event:
                    self._current_download_cancel = None

    def _preload_youtube_in_worker(
        self,
        path: str,
        position: int,
        total: int,
        cancel_event: threading.Event,
    ) -> None:
        assert isinstance(self.player, AfplayPlayer)
        try:
            self.player.prepare_youtube_audio(
                path,
                progress=lambda stage, percent: (
                    self._report_track_progress(
                        stage, percent, position, total, path
                    )
                    if not cancel_event.is_set()
                    else None
                ),
                cancel_event=cancel_event,
            )
            with self._worker_lock:
                if (
                    not cancel_event.is_set()
                    and self._preload_cancel is cancel_event
                ):
                    self._set_download_status(
                        f"Download complete: {self._track_display_name(path)}"
                    )
        except _DownloadCancelled:
            return
        except (OSError, RuntimeError, ValueError) as exc:
            with self._worker_lock:
                if not cancel_event.is_set():
                    self._download_warnings.append(
                        f"Audio preload unavailable: {exc}"
                    )
                    self._set_download_status(
                        f"Download failed: {self._track_display_name(path)}"
                    )
        finally:
            with self._worker_lock:
                if self._preload_cancel is cancel_event:
                    self._preload_cancel = None
                    self._preload_video_id = None

    def _start_youtube_worker(
        self, target: Callable[..., None], args: tuple[object, ...], name: str
    ) -> None:
        def run() -> None:
            try:
                target(*args)
            finally:
                with self._worker_lock:
                    self._youtube_workers.discard(threading.current_thread())

        worker = threading.Thread(target=run, daemon=True, name=name)
        with self._worker_lock:
            self._youtube_workers.add(worker)
        worker.start()

    def _report_track_progress(
        self,
        stage: str,
        percent: int | None,
        position: int,
        total: int,
        path: str,
    ) -> None:
        name = self._track_display_name(path)
        if stage == "Downloading":
            message = (
                f"Downloading {position}/{total} {name} — {percent}%"
                if percent is not None
                else f"Downloading {position}/{total} {name}"
            )
        elif stage == "Download complete":
            message = f"Download complete: {name}"
        elif stage == "Download failed — retrying":
            message = f"Retrying download: {name}"
        else:
            message = f"{stage}: {name}"
        self._set_download_status(message)

    @staticmethod
    def _track_display_name(path: str) -> str:
        if is_youtube_url(path):
            return extract_youtube_video_id(path)
        return os.path.basename(path) or path

    def _set_download_status(self, message: str) -> None:
        with self._worker_lock:
            self._download_status = message
            self._download_status_version += 1

    def _refresh_preload(self) -> None:
        if (
            not self.music_enabled
            or self._countdown_mode
            or not self.queue.upcoming
            or not isinstance(self.player, AfplayPlayer)
            or not is_youtube_url(self.queue.upcoming[0])
        ):
            self._cancel_preload()
            return
        path = self.queue.upcoming[0]
        video_id = extract_youtube_video_id(path)
        with self._worker_lock:
            if self._preload_video_id == video_id:
                return
        self._cancel_preload()
        position = max(1, self.track_index + 2)
        total = max(position, len(self.queue.tracks))
        cancel_event = threading.Event()
        with self._worker_lock:
            self._preload_video_id = video_id
            self._preload_cancel = cancel_event
        self._set_download_status("Waiting for download...")
        self._start_youtube_worker(
            self._preload_youtube_in_worker,
            (path, position, total, cancel_event),
            "countdown-youtube-preload",
        )

    def _cancel_preload(self) -> None:
        with self._worker_lock:
            cancel_event = self._preload_cancel
            self._preload_cancel = None
            self._preload_video_id = None
        if cancel_event is not None:
            cancel_event.set()

    def _play_effect(self, path: str) -> None:
        player = self.effect_player or self.player
        if player is None:
            self._warn_missing_player()
            return
        self._call_player(player, "play", path, self.volume)

    def _stop_music(self) -> None:
        with self._worker_lock:
            self._play_generation += 1
            cancel_event = self._current_download_cancel
            self._current_download_cancel = None
            should_stop = self.current_track is not None
            was_waiting = self._youtube_waiting
            self.current_track = None
            self._youtube_waiting = False
            self._last_set_volume = None
            if cancel_event is not None:
                cancel_event.set()
            if should_stop and self.player is not None:
                self._call_player(self.player, "stop")
        if was_waiting:
            self._set_download_status("Download cancelled")

    def _call_player(
        self, player: AudioPlayer, method_name: str, *args: object
    ) -> bool:
        try:
            getattr(player, method_name)(*args)
        except (OSError, RuntimeError, ValueError) as exc:
            self.warning(f"Audio playback unavailable: {exc}")
            if player is self.player:
                self.current_track = None
                self.player = None
            if player is self.effect_player:
                self.effect_player = None
            return False
        return True

    def _play_next_track(self) -> bool:
        track = self.queue.next()
        if track is None and self.playlist_loop and self.queue.tracks:
            self.queue.rewind_to_start()
            track = self.queue.next()
        if track is None:
            self._stop_music()
            return False
        self.track_index += 1
        self._play_music(track)
        return self.current_track == track

    def _warn_missing_player(self) -> None:
        if not self._warned_missing_player:
            self.warning(
                "Audio playback is unavailable; music requires macOS afplay "
                "and YouTube tracks also require yt-dlp."
            )
            self._warned_missing_player = True
