"""Optional music and sound presentation for countdown events."""

import json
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
from typing import Protocol, TextIO

from music_queue import (
    TrackQueue,
    extract_youtube_video_id,
    is_youtube_url,
)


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
    """Play local files with macOS afplay and YouTube audio via yt-dlp."""

    supports_live_volume = False
    _YOUTUBE_FORMATS = (
        "bestaudio[ext=m4a]/bestaudio[ext=mp3]/bestaudio[ext=wav]/"
        "bestaudio[ext=aiff]/bestaudio[ext=caf]"
    )
    _TEST_SOUND = "/System/Library/Sounds/Glass.aiff"

    def __init__(self, executable: str | None = None) -> None:
        if executable is None and sys.platform != "darwin":
            raise RuntimeError("afplay music playback is available only on macOS.")
        self.executable = executable or shutil.which("afplay")
        if self.executable is None:
            raise RuntimeError("The macOS afplay executable was not found.")
        self._process: subprocess.Popen[bytes] | None = None
        self._cache: tempfile.TemporaryDirectory[str] | None = None
        self._youtube_cache_directory: tempfile.TemporaryDirectory[str] | None = None
        self._youtube_cache: dict[str, str] = {}
        self._preserve_youtube_cache = False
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

        self._preserve_youtube_cache = True
        try:
            self.stop()
        finally:
            self._preserve_youtube_cache = False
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
        try:
            video_id = extract_youtube_video_id(url)
        except ValueError as exc:
            raise RuntimeError(f"Invalid YouTube URL: {exc}") from exc

        if self._youtube_cache_directory is None:
            self._youtube_cache_directory = tempfile.TemporaryDirectory(
                prefix="countdown-youtube-cache-"
            )
        cache_directory = self._youtube_cache_directory.name
        cached = self._youtube_cache.get(video_id)
        if cached and os.path.isfile(cached) and os.path.getsize(cached) > 0:
            return cached

        output_template = os.path.join(cache_directory, f"{video_id}.%(ext)s")
        try:
            result = subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "yt_dlp",
                    "--no-playlist",
                    "--no-warnings",
                    "--format",
                    self._YOUTUBE_FORMATS,
                    "--output",
                    output_template,
                    url,
                ],
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                timeout=300,
                check=False,
            )
            if result.returncode != 0:
                detail = (result.stderr or "").strip()
                if "No module named yt_dlp" in detail:
                    raise RuntimeError(
                        "YouTube playback requires yt-dlp; install it with "
                        "'python -m pip install yt-dlp'."
                    )
                lowered = detail.lower()
                if "403" in lowered or "forbidden" in lowered:
                    raise RuntimeError(
                        "YouTube returned HTTP 403 while extracting audio."
                    )
                if any(word in lowered for word in ("private", "login")):
                    raise RuntimeError("This YouTube video is private or restricted.")
                if any(word in lowered for word in ("deleted", "not available", "unavailable")):
                    raise RuntimeError("This YouTube video is unavailable or deleted.")
                if "requested format is not available" in lowered:
                    raise RuntimeError("No compatible audio-only format is available.")
                if "network" in lowered or "timed out" in lowered or "connection" in lowered:
                    raise RuntimeError(f"YouTube network failure: {detail[-500:]}")
                raise RuntimeError(
                    "Could not download or extract YouTube audio"
                    + (f": {detail[-500:]}" if detail else ".")
                )
            downloaded = [
                os.path.join(cache_directory, name)
                for name in os.listdir(cache_directory)
                if name.startswith(video_id + ".")
                and os.path.isfile(os.path.join(cache_directory, name))
                and os.path.getsize(os.path.join(cache_directory, name)) > 0
            ]
            if not downloaded:
                raise RuntimeError(
                    "yt-dlp did not produce an afplay-compatible audio file."
                )
            selected = downloaded[0]
            self._youtube_cache[video_id] = selected
            return selected
        except subprocess.TimeoutExpired as exc:
            raise RuntimeError(
                "Timed out while downloading YouTube audio."
            ) from exc
        except (OSError, RuntimeError, subprocess.SubprocessError):
            raise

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
        if (
            not self._preserve_youtube_cache
            and self._youtube_cache_directory is not None
        ):
            self._youtube_cache_directory.cleanup()
            self._youtube_cache_directory = None
        self._youtube_cache.clear()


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
        self._music_started = False

    @property
    def active(self) -> bool:
        return self.music_enabled or self.sound_enabled or self.chime is not None

    def start_music(self) -> None:
        if self._music_started:
            return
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
        return position

    def remove_track(self, position: int) -> str:
        return self.queue.remove(position)

    def move_track(self, source: int, destination: int) -> None:
        self.queue.move(source, destination)

    def set_shuffle(self, enabled: bool) -> None:
        self.queue.set_shuffle(enabled)

    def set_music_enabled(self, enabled: bool) -> bool:
        """Enable or stop music while respecting an explicit mute setting."""
        if enabled and not self.music_allowed:
            return False
        if self.music_enabled == enabled:
            return True
        self.music_enabled = enabled
        if not enabled:
            self._stop_music()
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
        if queue is not None and queue is not self.queue:
            current = self.queue.current
            self.queue = queue
            self.queue.current = current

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
        return "playing" if self.current_track else "stopped"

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
        self._music_started = False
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
            thread = threading.Thread(
                target=self._play_youtube_in_worker,
                args=(path, play_args),
                daemon=True,
                name="countdown-youtube-download",
            )
            self._youtube_workers.add(thread)
            thread.start()
            self.current_track = path
            self._last_set_volume = self.volume
            return
        if self._call_player(self.player, "play", *play_args):
            self.current_track = path
            self._last_set_volume = self.volume

    def _play_youtube_in_worker(
        self, path: str, play_args: tuple[object, ...]
    ) -> None:
        """Download and start YouTube playback without blocking countdown updates."""
        thread = threading.current_thread()
        try:
            if self._call_player(self.player, "play", *play_args):
                self.current_track = path
                self._last_set_volume = self.volume
        finally:
            self._youtube_workers.discard(thread)

    def _play_effect(self, path: str) -> None:
        player = self.effect_player or self.player
        if player is None:
            self._warn_missing_player()
            return
        self._call_player(player, "play", path, self.volume)

    def _stop_music(self) -> None:
        if self.player is not None and self.current_track is not None:
            self._call_player(self.player, "stop")
        self.current_track = None
        self._last_set_volume = None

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
