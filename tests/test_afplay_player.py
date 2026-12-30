import os
import signal
import tempfile
import unittest
from pathlib import Path
from subprocess import CompletedProcess
from unittest.mock import Mock, patch

from audio_view import AfplayPlayer, AudioView


class AfplayPlayerTests(unittest.TestCase):
    def setUp(self):
        self.temporary_directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary_directory.cleanup)
        self.track = Path(self.temporary_directory.name) / "track.wav"
        self.track.touch()
        self.second_track = Path(self.temporary_directory.name) / "second.wav"
        self.second_track.touch()
        self.process = Mock()
        self.process.pid = 1234
        self.process.poll.return_value = None

    def test_local_file_uses_afplay_volume_and_cleans_up_process(self):
        with patch("audio_view.subprocess.Popen", return_value=self.process) as popen:
            player = AfplayPlayer(executable="afplay")
            player.play(str(self.track), 45)
            player.stop()

        self.assertEqual(
            popen.call_args.args[0],
            ["afplay", "-v", "0.45", str(self.track)],
        )
        self.process.terminate.assert_called_once()
        self.process.wait.assert_called_once_with(timeout=2)

    def test_pause_resume_suspend_and_continue_afplay_process(self):
        with patch("audio_view.subprocess.Popen", return_value=self.process):
            player = AfplayPlayer(executable="afplay")
            player.play(str(self.track), 70)
            with patch("audio_view.os.kill") as kill:
                player.pause(True)
                player.pause(False)

        self.assertEqual(
            [call.args for call in kill.call_args_list],
            [
                (self.process.pid, signal.SIGSTOP),
                (self.process.pid, signal.SIGCONT),
            ],
        )
        player.stop()

    def test_youtube_audio_is_downloaded_to_temporary_cache_then_played(self):
        def download(arguments, **_kwargs):
            output_template = arguments[arguments.index("--output") + 1]
            output_path = output_template.replace("%(ext)s", "m4a")
            Path(output_path).write_bytes(b"audio")
            return CompletedProcess(arguments, 0, "", "")

        with patch("audio_view.subprocess.run", side_effect=download) as run, patch(
            "audio_view.subprocess.Popen", return_value=self.process
        ) as popen:
            player = AfplayPlayer(executable="afplay")
            player.play("https://youtu.be/example", 60)
            cached_file = popen.call_args.args[0][-1]
            cache_directory = os.path.dirname(cached_file)

            self.assertTrue(os.path.isfile(cached_file))
            self.assertEqual(run.call_args.args[0][1:3], ["-m", "yt_dlp"])
            self.assertEqual(
                popen.call_args.args[0],
                ["afplay", "-v", "0.6", cached_file],
            )
            player.stop()

        self.assertFalse(os.path.exists(cache_directory))

    def test_missing_yt_dlp_is_reported_as_an_installation_error(self):
        missing_module = CompletedProcess(
            [], 1, "", "/usr/bin/python: No module named yt_dlp"
        )
        with patch("audio_view.subprocess.run", return_value=missing_module):
            player = AfplayPlayer(executable="afplay")
            with self.assertRaisesRegex(RuntimeError, "pip install yt-dlp"):
                player.play("https://youtu.be/example", 70)

    def test_missing_afplay_is_reported_without_requiring_macos_for_tests(self):
        with patch("audio_view.sys.platform", "darwin"), patch(
            "audio_view.shutil.which", return_value=None
        ):
            with self.assertRaisesRegex(RuntimeError, "afplay executable"):
                AfplayPlayer()

    def test_missing_local_file_is_reported_before_spawning_afplay(self):
        with patch("audio_view.subprocess.Popen") as popen:
            player = AfplayPlayer(executable="afplay")
            with self.assertRaises(FileNotFoundError):
                player.play(str(self.track) + ".missing", 70)
        popen.assert_not_called()

    def test_queue_next_stops_current_afplay_track_and_starts_the_next(self):
        second_process = Mock()
        second_process.pid = 5678
        second_process.poll.return_value = None
        with patch(
            "audio_view.subprocess.Popen",
            side_effect=[self.process, second_process],
        ) as popen:
            player = AfplayPlayer(executable="afplay")
            audio = AudioView(
                player,
                tracks=(str(self.track), str(self.second_track)),
                music_enabled=True,
            )
            audio.start_music()
            self.assertTrue(audio.skip_track())

        self.process.terminate.assert_called_once()
        self.assertEqual(popen.call_count, 2)
        self.assertEqual(
            popen.call_args.args[0][-1],
            str(self.second_track),
        )

    def test_countdown_transition_does_not_claim_unsupported_live_fade(self):
        second_process = Mock()
        second_process.pid = 5678
        second_process.poll.return_value = None
        now = [0.0]
        with patch(
            "audio_view.subprocess.Popen",
            side_effect=[self.process, second_process],
        ) as popen:
            player = AfplayPlayer(executable="afplay")
            audio = AudioView(
                player,
                tracks=(str(self.track),),
                countdown_track=str(self.second_track),
                music_enabled=True,
                clock=lambda: now[0],
                fade_seconds=5,
            )
            audio.start_music()
            audio.begin_countdown_transition()
            now[0] = 2.5
            audio.update_transition()
            self.assertEqual(popen.call_count, 1)
            now[0] = 5
            audio.update_transition()

        self.assertEqual(popen.call_count, 2)
        self.assertEqual(
            popen.call_args.args[0],
            ["afplay", "-v", "0.7", str(self.second_track)],
        )


if __name__ == "__main__":
    unittest.main()
