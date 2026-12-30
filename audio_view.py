"""Optional music and sound presentation for countdown events."""

import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
from collections.abc import Callable, Sequence
from typing import Protocol, TextIO


class AudioPlayer(Protocol):
    """Small playback interface so audio behavior can be tested independently."""

    def play(self, path: str, volume: int) -> None:
        """Start playing a track at the requested percentage volume."""

    def set_volume(self, volume: int) -> None:
        """Change the current track's volume."""

    def stop(self) -> None:
        """Stop current playback."""


class MPVAudioPlayer:
    """Use optional mpv playback and its IPC socket for live volume control."""

    def __init__(self, executable: str | None = None) -> None:
        self.executable = executable or shutil.which("mpv")
        if self.executable is None:
            raise RuntimeError("mpv is required for music playback.")
        if not hasattr(socket, "AF_UNIX"):
            raise RuntimeError("mpv audio IPC is supported on Unix platforms.")
        self._process: subprocess.Popen[bytes] | None = None
        self._directory: tempfile.TemporaryDirectory[str] | None = None
        self._socket_path: str | None = None

    def play(self, path: str, volume: int) -> None:
        if not os.path.isfile(path):
            raise FileNotFoundError(f"Audio file was not found: {path}")
        self.stop()
        self._directory = tempfile.TemporaryDirectory(prefix="countdown-audio-")
        self._socket_path = os.path.join(self._directory.name, "mpv.sock")
        try:
            self._process = subprocess.Popen(
                [
                    self.executable,
                    "--no-video",
                    "--msg-level=all=error",
                    f"--volume={volume}",
                    f"--input-ipc-server={self._socket_path}",
                    path,
                ],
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
        output: TextIO = sys.stdout,
        warning: Callable[[str], None] | None = None,
        clock: Callable[[], float] = time.monotonic,
        fade_seconds: float = 30.0,
    ) -> None:
        if not 0 <= volume <= 100:
            raise ValueError("volume must be between 0 and 100.")
        if fade_seconds <= 0:
            raise ValueError("fade_seconds must be positive.")
        self.player = player
        self.effect_player = effect_player
        self.tracks = tuple(dict.fromkeys(tracks))
        self.countdown_track = countdown_track
        self.celebration_track = celebration_track
        self.chime = chime
        self.music_enabled = music_enabled
        self.sound_enabled = sound_enabled
        self.volume = volume
        self.output = output
        self.warning = warning or (lambda message: print(message, file=sys.stderr))
        self.clock = clock
        self.fade_seconds = fade_seconds
        self.track_index = -1
        self.current_track: str | None = None
        self._last_set_volume: int | None = None
        self._transition_started: float | None = None
        self._transition_complete = False
        self._last_beep: int | None = None
        self._warned_missing_player = False

    @property
    def active(self) -> bool:
        return self.music_enabled or self.sound_enabled or self.chime is not None

    def start_music(self) -> None:
        if not self.music_enabled or not self.tracks:
            return
        self.track_index = 0
        self._play_music(self.tracks[self.track_index])

    def next_hourly_track(self) -> None:
        if (
            not self.music_enabled
            or self._transition_started is not None
            or self.track_index + 1 >= len(self.tracks)
        ):
            return
        self.track_index += 1
        self._play_music(self.tracks[self.track_index])

    def begin_countdown_transition(self) -> None:
        if (
            not self.music_enabled
            or not self.countdown_track
            or self._transition_started is not None
        ):
            return
        if self.current_track is None:
            self._play_music(self.countdown_track)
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
            and progress > 0
            and target_volume != self._last_set_volume
        ):
            if self._call_player(self.player, "set_volume", target_volume):
                self._last_set_volume = target_volume
        if progress >= 1.0:
            if self.countdown_track:
                self._play_music(self.countdown_track)
            else:
                self._stop_music()
            self._transition_complete = True

    def final_countdown(self, remaining_seconds: int | None) -> None:
        if (
            not self.sound_enabled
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
        if self.chime:
            self._play_effect(self.chime)
        elif self.sound_enabled and self.output.isatty():
            self.output.write("\a\a\a")
            self.output.flush()
        if self.music_enabled and self.celebration_track:
            self._play_music(self.celebration_track, stop_current=False)

    def stop(self) -> None:
        self._stop_music()
        if self.effect_player is not None:
            self._call_player(self.effect_player, "stop")

    def _play_music(self, path: str, stop_current: bool = True) -> None:
        if self.player is None:
            self._warn_missing_player()
            return
        if stop_current:
            self._stop_music()
        if self._call_player(self.player, "play", path, self.volume):
            self.current_track = path
            self._last_set_volume = self.volume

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
        except (OSError, RuntimeError) as exc:
            self.warning(f"Audio playback unavailable: {exc}")
            if player is self.player:
                self.current_track = None
                self.player = None
            if player is self.effect_player:
                self.effect_player = None
            return False
        return True

    def _warn_missing_player(self) -> None:
        if not self._warned_missing_player:
            self.warning("Music playback is unavailable; install mpv to enable it.")
            self._warned_missing_player = True
