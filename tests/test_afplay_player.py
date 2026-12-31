import os
import signal
import tempfile
import threading
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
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
        self.cache_directory = Path(self.temporary_directory.name) / "cache"
        self.process = Mock()
        self.process.pid = 1234
        self.process.poll.return_value = None

    def test_default_afplay_player_is_unavailable_outside_macos(self):
        with patch("audio_view.sys.platform", "linux"):
            with self.assertRaisesRegex(RuntimeError, "only on macOS"):
                AfplayPlayer()

    @staticmethod
    def ytdlp_module(download=None):
        class FakeYoutubeDL:
            def __init__(self, options):
                self.options = options

            def __enter__(self):
                return self

            def __exit__(self, *_args):
                return False

            def download(self, urls):
                if download is not None:
                    return download(self.options, urls)
                output_template = self.options["outtmpl"]
                output_path = output_template.replace("%(ext)s", "m4a")
                Path(output_path).write_bytes(
                    b"\0\0\0\x18ftypM4A \0\0\0\0audio"
                )
                for hook in self.options["progress_hooks"]:
                    hook(
                        {
                            "status": "downloading",
                            "downloaded_bytes": 45,
                            "total_bytes": 100,
                        }
                    )
                    hook({"status": "finished"})
                return 0

        return SimpleNamespace(YoutubeDL=FakeYoutubeDL)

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

    def test_shell_metacharacters_in_local_path_are_passed_as_one_argument(self):
        path = Path(self.temporary_directory.name) / "$(not-executed); audio.wav"
        path.touch()
        with patch("audio_view.subprocess.Popen", return_value=self.process) as popen:
            player = AfplayPlayer(executable="afplay")
            player.play(str(path), 70)

        self.assertEqual(popen.call_args.args[0][-1], str(path))
        self.assertNotEqual(popen.call_args.kwargs.get("shell"), True)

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
        with patch(
            "audio_view._load_yt_dlp",
            return_value=self.ytdlp_module(),
        ), patch("audio_view.subprocess.Popen", return_value=self.process) as popen:
            player = AfplayPlayer(
                executable="afplay", cache_directory=str(self.cache_directory)
            )
            player.play("https://youtu.be/example", 60)
            cached_file = popen.call_args.args[0][-1]

            self.assertTrue(os.path.isfile(cached_file))
            self.assertEqual(
                popen.call_args.args[0],
                ["afplay", "-v", "0.6", cached_file],
            )
            player.stop()

        self.assertTrue(os.path.exists(cached_file))
        self.assertFalse(list(self.cache_directory.glob(".example-*")))

    def test_missing_yt_dlp_is_reported_as_an_installation_error(self):
        with patch(
            "audio_view._load_yt_dlp",
            side_effect=ImportError("No module named yt_dlp"),
        ):
            player = AfplayPlayer(
                executable="afplay", cache_directory=str(self.cache_directory)
            )
            with self.assertRaisesRegex(RuntimeError, "pip install yt-dlp"):
                player.play("https://youtu.be/example", 70)

    def test_cached_track_skips_yt_dlp_and_corrupt_cache_is_replaced(self):
        self.cache_directory.mkdir()
        cached = self.cache_directory / "example.m4a"
        cached.write_bytes(b"not audio")
        with patch(
            "audio_view._load_yt_dlp",
            return_value=self.ytdlp_module(),
        ) as importer:
            player = AfplayPlayer(
                executable="afplay", cache_directory=str(self.cache_directory)
            )
            path = player.prepare_youtube_audio("https://youtu.be/example")
            self.assertEqual(path, str(cached))
            self.assertTrue(player._is_valid_audio_file(cached))
        importer.assert_called_once_with()

    def test_valid_cached_track_does_not_import_or_download_yt_dlp(self):
        self.cache_directory.mkdir()
        cached = self.cache_directory / "example.m4a"
        cached.write_bytes(b"\0\0\0\x18ftypM4A \0\0\0\0audio")
        with patch("audio_view._load_yt_dlp") as importer:
            player = AfplayPlayer(
                executable="afplay", cache_directory=str(self.cache_directory)
            )
            self.assertEqual(
                player.prepare_youtube_audio("https://youtu.be/example"),
                str(cached),
            )
        importer.assert_not_called()

    def test_progress_hook_reports_download_percent(self):
        progress = []
        with patch(
            "audio_view._load_yt_dlp",
            return_value=self.ytdlp_module(),
        ):
            player = AfplayPlayer(
                executable="afplay", cache_directory=str(self.cache_directory)
            )
            player.prepare_youtube_audio(
                "https://youtu.be/example",
                progress=lambda stage, percent: progress.append((stage, percent)),
            )
        self.assertIn(("Downloading", 45), progress)
        self.assertIn(("Download complete", 100), progress)

    def test_download_size_limit_aborts_and_removes_temporary_files(self):
        def oversized_download(options, _urls):
            options["progress_hooks"][0](
                {"status": "downloading", "downloaded_bytes": 65}
            )
            return 0

        with patch(
            "audio_view._load_yt_dlp",
            return_value=self.ytdlp_module(oversized_download),
        ):
            player = AfplayPlayer(
                executable="afplay", cache_directory=str(self.cache_directory)
            )
            player._DOWNLOAD_MAX_BYTES = 64
            with self.assertRaisesRegex(RuntimeError, "download limit"):
                player.prepare_youtube_audio("https://youtu.be/example")

        self.assertFalse(list(self.cache_directory.glob(".example-*")))
        self.assertFalse(list(self.cache_directory.glob("example.*")))

    def test_download_overall_timeout_aborts_and_removes_temporary_files(self):
        def slow_download(options, _urls):
            hook = options["progress_hooks"][0]
            hook({"status": "downloading", "downloaded_bytes": 1})
            time.sleep(0.02)
            hook({"status": "downloading", "downloaded_bytes": 2})
            return 0

        with patch(
            "audio_view._load_yt_dlp",
            return_value=self.ytdlp_module(slow_download),
        ):
            player = AfplayPlayer(
                executable="afplay", cache_directory=str(self.cache_directory)
            )
            player._DOWNLOAD_TIMEOUT_SECONDS = 0.01
            with self.assertRaisesRegex(RuntimeError, "overall timeout"):
                player.prepare_youtube_audio("https://youtu.be/example")

        self.assertFalse(list(self.cache_directory.glob(".example-*")))
        self.assertFalse(list(self.cache_directory.glob("example.*")))

    def test_concurrent_requests_for_same_video_download_only_once(self):
        entered = threading.Event()
        release = threading.Event()
        calls = []

        def delayed_download(options, _urls):
            calls.append(1)
            entered.set()
            self.assertTrue(release.wait(2))
            path = options["outtmpl"].replace("%(ext)s", "m4a")
            Path(path).write_bytes(b"\0\0\0\x18ftypM4A \0\0\0\0audio")
            return 0

        with patch(
            "audio_view._load_yt_dlp",
            return_value=self.ytdlp_module(delayed_download),
        ):
            player = AfplayPlayer(
                executable="afplay", cache_directory=str(self.cache_directory)
            )
            results = []
            first = threading.Thread(
                target=lambda: results.append(
                    player.prepare_youtube_audio("https://youtu.be/example")
                )
            )
            second = threading.Thread(
                target=lambda: results.append(
                    player.prepare_youtube_audio(
                        "https://www.youtube.com/watch?v=example"
                    )
                )
            )
            first.start()
            self.assertTrue(entered.wait(1))
            second.start()
            release.set()
            first.join(2)
            second.join(2)
        self.assertEqual(len(calls), 1)
        self.assertEqual(results[0], results[1])

    def test_background_download_reports_progress_without_blocking_audio_view(self):
        entered = threading.Event()
        release = threading.Event()
        progress_reported = threading.Event()

        def delayed_download(options, _urls):
            hook = options["progress_hooks"][0]
            hook(
                {
                    "status": "downloading",
                    "downloaded_bytes": 45,
                    "total_bytes": 100,
                }
            )
            progress_reported.set()
            entered.set()
            self.assertTrue(release.wait(2))
            hook({"status": "finished"})
            path = options["outtmpl"].replace("%(ext)s", "m4a")
            Path(path).write_bytes(b"\0\0\0\x18ftypM4A \0\0\0\0audio")
            return 0

        with patch(
            "audio_view._load_yt_dlp",
            return_value=self.ytdlp_module(delayed_download),
        ), patch("audio_view.subprocess.Popen", return_value=self.process) as popen:
            player = AfplayPlayer(
                executable="afplay", cache_directory=str(self.cache_directory)
            )
            audio = AudioView(
                player,
                tracks=("https://youtu.be/example",),
                music_enabled=True,
                warning=Mock(),
            )
            started = time.monotonic()
            audio.start_music()
            self.assertLess(time.monotonic() - started, 0.5)
            self.assertTrue(entered.wait(1))
            self.assertTrue(progress_reported.is_set())
            self.assertEqual(
                audio.consume_download_status(),
                "Downloading 1/1 example — 45%",
            )
            self.assertEqual(audio.playback_status, "waiting")
            audio.check_playback()
            popen.assert_not_called()
            release.set()
            self.assertTrue(self._wait_until(lambda: popen.called))
            audio.stop()
            self.assertTrue(self._wait_until(lambda: not audio._youtube_workers))
            self.assertEqual(
                audio.consume_download_status(),
                "Download complete: example",
            )

    def test_background_download_failure_reports_track_and_stops_waiting(self):
        warnings = []
        player = AfplayPlayer(
            executable="afplay", cache_directory=str(self.cache_directory)
        )
        audio = AudioView(
            player,
            tracks=("https://youtu.be/example",),
            music_enabled=True,
            warning=warnings.append,
        )
        with patch.object(
            player,
            "prepare_youtube_audio",
            side_effect=RuntimeError("network unavailable"),
        ):
            audio.start_music()
            self.assertTrue(self._wait_until(lambda: not audio._youtube_workers))

        self.assertEqual(
            audio.consume_download_status(), "Download failed: example"
        )
        self.assertEqual(audio.playback_status, "stopped")
        audio.check_playback()
        self.assertIn("network unavailable", warnings[0])
        audio.stop()

    def test_next_youtube_track_preloads_and_starts_from_cache(self):
        cache_ready = threading.Event()

        def preload_download(options, _urls):
            output_path = options["outtmpl"].replace("%(ext)s", "m4a")
            Path(output_path).write_bytes(b"\0\0\0\x18ftypM4A \0\0\0\0audio")
            cache_ready.set()
            return 0

        second_process = Mock()
        second_process.pid = 5678
        second_process.poll.return_value = None
        with patch(
            "audio_view._load_yt_dlp",
            return_value=self.ytdlp_module(preload_download),
        ) as importer, patch(
            "audio_view.subprocess.Popen",
            side_effect=[self.process, second_process],
        ) as popen:
            player = AfplayPlayer(
                executable="afplay", cache_directory=str(self.cache_directory)
            )
            audio = AudioView(
                player,
                tracks=(str(self.track), "https://youtu.be/example"),
                music_enabled=True,
                warning=Mock(),
            )
            audio.start_music()
            self.assertTrue(cache_ready.wait(1))
            self.assertTrue(
                self._wait_until(
                    lambda: bool(list(self.cache_directory.glob("example.*")))
                )
            )
            self.assertEqual(popen.call_count, 1)
            self.assertTrue(audio.skip_track())
            self.assertTrue(self._wait_until(lambda: popen.call_count == 2))
            self.assertEqual(
                popen.call_args.args[0][-1],
                str(self.cache_directory / "example.m4a"),
            )
            self.assertEqual(importer.call_count, 1)
            audio.stop()

    def test_removed_preload_is_cancelled_and_never_plays(self):
        entered = threading.Event()
        release = threading.Event()

        def delayed_download(options, _urls):
            entered.set()
            self.assertTrue(release.wait(2))
            for hook in options["progress_hooks"]:
                hook({"status": "finished"})
            output_path = options["outtmpl"].replace("%(ext)s", "m4a")
            Path(output_path).write_bytes(b"\0\0\0\x18ftypM4A \0\0\0\0audio")
            return 0

        with patch(
            "audio_view._load_yt_dlp",
            return_value=self.ytdlp_module(delayed_download),
        ), patch("audio_view.subprocess.Popen", return_value=self.process) as popen:
            player = AfplayPlayer(
                executable="afplay", cache_directory=str(self.cache_directory)
            )
            audio = AudioView(
                player,
                tracks=(str(self.track), "https://youtu.be/example"),
                music_enabled=True,
                warning=Mock(),
            )
            audio.start_music()
            self.assertTrue(entered.wait(1))
            self.assertEqual(audio.remove_track(1), "https://youtu.be/example")
            release.set()
            self.assertTrue(self._wait_until(lambda: not audio._youtube_workers))
            self.assertFalse(list(self.cache_directory.glob("example.*")))
            self.assertFalse(audio.skip_track())
            self.assertEqual(popen.call_count, 1)
            audio.stop()

    @staticmethod
    def _wait_until(predicate, timeout=2):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if predicate():
                return True
            time.sleep(0.01)
        return bool(predicate())

    def test_transient_failures_retry_with_a_limit_and_permanent_failures_once(self):
        attempts = []

        def eventually_succeeds(options, _urls):
            attempts.append(1)
            if len(attempts) == 1:
                options["logger"].error("HTTP Error 403: Forbidden")
                return 1
            if len(attempts) == 2:
                raise RuntimeError("network connection timed out")
            path = options["outtmpl"].replace("%(ext)s", "m4a")
            Path(path).write_bytes(b"\0\0\0\x18ftypM4A \0\0\0\0audio")
            return 0

        with patch(
            "audio_view._load_yt_dlp",
            return_value=self.ytdlp_module(eventually_succeeds),
        ), patch("audio_view.time.sleep"):
            player = AfplayPlayer(
                executable="afplay", cache_directory=str(self.cache_directory)
            )
            player.prepare_youtube_audio("https://youtu.be/example")
        self.assertEqual(len(attempts), 3)

        attempts.clear()

        def permanent_failure(options, _urls):
            attempts.append(1)
            options["logger"].error("Video unavailable: deleted")
            return 1

        with patch(
            "audio_view._load_yt_dlp",
            return_value=self.ytdlp_module(permanent_failure),
        ):
            player = AfplayPlayer(
                executable="afplay",
                cache_directory=str(self.cache_directory / "permanent"),
            )
            with self.assertRaisesRegex(RuntimeError, "unavailable or deleted"):
                player.prepare_youtube_audio("https://youtu.be/permanent")
        self.assertEqual(len(attempts), 1)
        self.assertFalse(
            list((self.cache_directory / "permanent").glob(".permanent-*"))
        )

    def test_failed_or_cancelled_download_leaves_no_temporary_files(self):
        entered = threading.Event()
        release = threading.Event()

        def cancellable_download(options, _urls):
            entered.set()
            release.wait(2)
            for hook in options["progress_hooks"]:
                hook({"status": "finished"})
            return 0

        with patch(
            "audio_view._load_yt_dlp",
            return_value=self.ytdlp_module(cancellable_download),
        ):
            player = AfplayPlayer(
                executable="afplay", cache_directory=str(self.cache_directory)
            )
            cancel_event = threading.Event()
            errors = []
            worker = threading.Thread(
                target=lambda: self._capture_error(
                    errors,
                    lambda: player.prepare_youtube_audio(
                        "https://youtu.be/example", cancel_event=cancel_event
                    ),
                )
            )
            worker.start()
            self.assertTrue(entered.wait(1))
            cancel_event.set()
            release.set()
            worker.join(2)
        self.assertTrue(errors)
        self.assertFalse(list(self.cache_directory.glob(".example-*")))
        self.assertFalse(list(self.cache_directory.glob("example.*")))

    @staticmethod
    def _capture_error(errors, operation):
        try:
            operation()
        except Exception as exc:
            errors.append(exc)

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
