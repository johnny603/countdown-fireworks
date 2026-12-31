import io
import random
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from unittest.mock import Mock, patch
from zoneinfo import ZoneInfo

from audio_view import AudioView, MPVAudioPlayer
from app_config import LaunchConfiguration
from controller import ApplicationController
from countdown import CountdownTimer
from queue_view import termios as terminal_termios
from terminal_view import TerminalView
from music_queue import (
    TrackQueue,
    extract_youtube_video_id,
    is_youtube_url,
    normalize_youtube_url,
    validate_track_source,
)
from queue_view import QueueTerminalView


class MusicQueueTests(unittest.TestCase):
    def setUp(self):
        self.temporary_directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary_directory.cleanup)
        self.paths = [
            str(Path(self.temporary_directory.name) / f"track-{index}.ogg")
            for index in range(4)
        ]
        for path in self.paths:
            Path(path).touch()

    def test_add_remove_and_reorder_upcoming_tracks(self):
        queue = TrackQueue(self.paths[:3])
        queue.move(3, 1)
        self.assertEqual(queue.upcoming, (self.paths[2], *self.paths[:2]))
        self.assertEqual(queue.remove(2), self.paths[0])
        self.assertEqual(queue.upcoming, (self.paths[2], self.paths[1]))
        self.assertEqual(queue.add(self.paths[3]), 3)
        self.assertEqual(
            queue.upcoming, (self.paths[2], self.paths[1], self.paths[3])
        )

    def test_shuffle_visits_each_regular_track_once(self):
        queue = TrackQueue(self.paths[:3], shuffle=True, rng=random.Random(17))
        played = [queue.next(), queue.next(), queue.next()]
        self.assertEqual(set(played), set(self.paths[:3]))
        self.assertEqual(len(played), len(set(played)))
        self.assertIsNone(queue.next())

    def test_celebration_track_is_separate_from_regular_queue(self):
        player = Mock()
        audio = AudioView(
            player=player,
            tracks=self.paths[:2],
            celebration_track="https://youtu.be/celebration",
            music_enabled=True,
            shuffle=True,
        )
        audio.start_music()
        self.assertNotIn(audio.celebration_track, audio.queue.upcoming)
        audio.celebrate()
        self.assertEqual(
            player.play.call_args_list[-1].args[0],
            audio.celebration_track,
        )
        self.assertNotIn(audio.celebration_track, audio.queue.tracks)

    def test_youtube_sources_are_validated_without_accepting_other_urls(self):
        self.assertTrue(is_youtube_url("https://www.youtube.com/watch?v=abc"))
        self.assertTrue(is_youtube_url("https://youtu.be/abc"))
        self.assertFalse(is_youtube_url("http://youtube.com/watch?v=abc"))
        self.assertFalse(is_youtube_url("https://youtube.com.evil.test/watch?v=x"))
        self.assertFalse(is_youtube_url("https://user@youtube.com/watch?v=x"))
        self.assertFalse(is_youtube_url("https://youtube.com:444/watch?v=x"))
        with self.assertRaisesRegex(ValueError, "existing audio file"):
            validate_track_source("https://example.com/song.mp3")
        self.assertEqual(
            validate_track_source("https://youtu.be/abc"),
            "https://youtu.be/abc",
        )
        with self.assertRaisesRegex(ValueError, "existing audio file"):
            validate_track_source("missing-file.ogg")

    def test_supported_youtube_formats_are_normalized_and_playlist_refs_allowed(self):
        urls = (
            "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
            "https://youtu.be/dQw4w9WgXcQ",
            "https://www.youtube.com/shorts/dQw4w9WgXcQ",
            "https://youtube.com/live/dQw4w9WgXcQ",
            "https://www.youtube.com/embed/dQw4w9WgXcQ",
        )
        for url in urls:
            with self.subTest(url=url):
                self.assertEqual(extract_youtube_video_id(url), "dQw4w9WgXcQ")
                self.assertEqual(
                    normalize_youtube_url(url),
                    "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
                )
        self.assertTrue(
            is_youtube_url(
                "https://www.youtube.com/watch?v=dQw4w9WgXcQ&list=PL123&t=42"
            )
        )

    def test_invalid_and_playlist_only_urls_are_rejected(self):
        invalid = (
            "http://youtu.be/dQw4w9WgXcQ",
            "ftp://youtube.com/watch?v=dQw4w9WgXcQ",
            "https://youtube.com.evil.test/watch?v=dQw4w9WgXcQ",
            "https://youtube.com/playlist?list=PL123",
            "https://youtu.be/",
            "https://youtu.be/x",
            "https://[::1/watch?v=dQw4w9WgXcQ",
            "https://user:pass@youtube.com/watch?v=dQw4w9WgXcQ",
            "https://youtube.com:444/watch?v=dQw4w9WgXcQ",
        )
        for url in invalid:
            with self.subTest(url=url):
                self.assertFalse(is_youtube_url(url))

    def test_duplicate_formats_using_the_same_video_id_are_not_added_twice(self):
        queue = TrackQueue()
        first = "https://youtu.be/dQw4w9WgXcQ"
        duplicate = "https://www.youtube.com/watch?v=dQw4w9WgXcQ&list=PL123"
        queue.add(first)
        with self.assertRaisesRegex(ValueError, "already"):
            queue.add(duplicate)

    def test_mpv_receives_youtube_url_directly_for_streaming(self):
        url = "https://youtu.be/stream-only"
        with patch("audio_view.subprocess.Popen") as popen:
            player = MPVAudioPlayer(executable="mpv")
            self.addCleanup(player.stop)
            player.play(url, 55, loop=True)
        self.assertEqual(popen.call_args.args[0][-1], url)
        self.assertIn("--loop-file=inf", popen.call_args.args[0])

    def test_playback_failure_is_reported_without_interrupting_countdown(self):
        player = Mock()
        player.play.side_effect = OSError("stream unavailable")
        warnings = []
        audio = AudioView(
            player=player,
            tracks=("https://youtu.be/track",),
            music_enabled=True,
            warning=warnings.append,
        )
        audio.start_music()
        self.assertEqual(len(warnings), 1)
        self.assertIn("stream unavailable", warnings[0])
        self.assertEqual(audio.playback_status, "stopped")

    def test_asynchronous_player_failure_is_reported_during_progress_updates(self):
        player = Mock()
        player.playback_result.return_value = 2
        warnings = []
        audio = AudioView(
            player=player,
            tracks=("https://youtu.be/track",),
            music_enabled=True,
            warning=warnings.append,
        )
        audio.start_music()
        audio.check_playback()
        self.assertIn("status 2", warnings[0])
        self.assertEqual(audio.playback_status, "stopped")

    def test_terminal_command_poll_and_controller_update_the_queue(self):
        output = io.StringIO()
        queue_view = QueueTerminalView(io.StringIO(), output)
        audio = AudioView(
            player=Mock(),
            tracks=self.paths[:2],
            music_enabled=True,
        )
        audio.start_music()
        controller = ApplicationController(
            Mock(), Mock(), audio_view=audio, queue_view=queue_view
        )

        self.assertTrue(controller._handle_queue_command(f'a "{self.paths[2]}"'))
        self.assertIn("Added at queue position", queue_view.renderer._status_message)
        self.assertTrue(controller._handle_queue_command("m 2 1"))
        self.assertTrue(controller._handle_queue_command("d 2"))
        self.assertEqual(audio.queue.upcoming, (self.paths[2],))
        self.assertTrue(controller._handle_queue_command("p"))
        self.assertEqual(audio.playback_status, "paused")
        self.assertTrue(controller._handle_queue_command("r"))
        self.assertEqual(audio.playback_status, "playing")

    def test_controller_delivers_download_status_through_queue_terminal_view(self):
        output = io.StringIO()
        queue_view = QueueTerminalView(io.StringIO(), output)
        audio = AudioView(player=Mock(), music_enabled=True)
        audio._set_download_status("Downloading track 2/5 — 45%")
        controller = ApplicationController(
            Mock(), Mock(), audio_view=audio, queue_view=queue_view
        )

        controller._audio_update(0, None)

        self.assertIn(
            "45%",
            "\n".join(queue_view.renderer._queue_panel),
        )

    def test_queue_panel_shows_position_current_next_and_download_status(self):
        queue = TrackQueue(
            (
                "https://youtu.be/current1",
                "https://youtu.be/nexttrack",
                "https://youtu.be/thirdtrk",
            )
        )
        queue.next()
        view = QueueTerminalView(renderer=TerminalView(io.StringIO()))
        view.display(queue, "playing", 70, "Downloading 2/3 nexttrack — 45%")

        panel = view.panel_lines(80, 10)
        rendered = "\n".join(panel)

        self.assertIn("playing | Vol:70%", rendered)
        self.assertIn("Now: current1", rendered)
        self.assertIn("Pos: 1/3", rendered)
        self.assertIn("Next: nexttrack", rendered)
        self.assertIn("45%", rendered)
        self.assertTrue(all(len(line) <= 36 for line in panel))

    def test_queue_panel_truncates_long_names_and_fits_narrow_terminal(self):
        queue = TrackQueue(
            ("https://youtu.be/current1", "https://youtu.be/nexttrack")
        )
        queue.next()
        view = QueueTerminalView()
        view.display(queue, "playing", 70)

        panel = view.panel_lines(12, 6)

        self.assertTrue(all(len(line) <= 12 for line in panel))
        self.assertLessEqual(len(panel), 6)
        self.assertIn("...", "\n".join(panel))

    def test_queue_panel_caps_visible_tracks_and_truncates_long_local_names(self):
        tracks = [
            f"/music/{index}-" + "long-name" * 10 + ".ogg"
            for index in range(20)
        ]
        queue = TrackQueue(tracks)
        queue.next()
        view = QueueTerminalView()
        view.display(queue, "playing", 70)

        panel = view.panel_lines(80, 40)
        rendered = "\n".join(panel)

        self.assertLessEqual(len(panel), 10)
        self.assertEqual(sum("Next:" in line for line in panel), 4)
        self.assertIn("...", rendered)
        self.assertNotIn(tracks[0], rendered)

    def test_completed_and_failed_download_statuses_expire_from_the_panel(self):
        view = QueueTerminalView()
        queue = TrackQueue()

        for status in ("Download complete: sample.ogg", "Download failed: sample.ogg"):
            with self.subTest(status=status), patch(
                "queue_view.time.monotonic",
                side_effect=[10.0, 11.0, 12.0, 14.0],
            ):
                view.display(queue, "stopped", 70, status)
                self.assertIn(
                    status.split(":")[0].split()[-1],
                    "\n".join(view.panel_lines(80, 8)),
                )
                self.assertNotIn(
                    status.split(":")[0].split()[-1],
                    "\n".join(view.panel_lines(80, 8)),
                )

    def test_interface_reads_a_submitted_keyboard_command(self):
        with tempfile.TemporaryFile(mode="w+") as input_stream:
            input_stream.write("l\n")
            input_stream.seek(0)
            interface = QueueTerminalView(input_stream, io.StringIO())
            self.assertEqual(interface.poll(), "l")

    def test_running_queue_view_advertises_shortcuts_and_fits_narrow_titles(self):
        output = io.StringIO()
        interface = QueueTerminalView(io.StringIO(), output)
        interface.show(TrackQueue(), "stopped", 70)
        self.assertIn("S settings, Q quit", interface.renderer._status_message)
        self.assertEqual(
            interface.countdown_title("A long event name", 80),
            "A long event name | Press S to open Settings | Q to Quit",
        )
        self.assertEqual(
            interface.countdown_title("Event", 24),
            "S: Settings | Q: Quit",
        )
        self.assertIn("settings/configure/back", interface.INSTRUCTIONS)
        self.assertIn("(S or x)", interface.INSTRUCTIONS)

    @unittest.skipIf(terminal_termios is None, "single-key input requires POSIX")
    def test_cbreak_shortcut_dispatches_settings_without_enter(self):
        class TTYInput(io.StringIO):
            def isatty(self):
                return True

            def fileno(self):
                return 17

        input_stream = TTYInput()
        output = io.StringIO()
        interface = QueueTerminalView(input_stream, output)
        attributes = [
            0,
            0,
            0,
            terminal_termios.ICANON | terminal_termios.ECHO,
            0,
            0,
            [0] * 32,
        ]
        with patch("queue_view.termios.tcgetattr", return_value=attributes), patch(
            "queue_view.termios.tcsetattr"
        ), patch("queue_view.select.select", return_value=([17], [], [])), patch(
            "queue_view.os.read", return_value=b"S"
        ):
            interface.begin_input()
            interface.show(TrackQueue(), "playing", 70)
            self.assertEqual(interface.poll(), "settings")
            interface.end_input()
        self.assertEqual(interface.renderer._input_line, "Queue command> ")

    @unittest.skipIf(terminal_termios is None, "single-key input requires POSIX")
    def test_cbreak_uppercase_q_quits_without_enter(self):
        class TTYInput(io.StringIO):
            def isatty(self):
                return True

            def fileno(self):
                return 17

        input_stream = TTYInput()
        interface = QueueTerminalView(input_stream, io.StringIO())
        attributes = [
            0,
            0,
            0,
            terminal_termios.ICANON | terminal_termios.ECHO,
            0,
            0,
            [0] * 32,
        ]
        with patch("queue_view.termios.tcgetattr", return_value=attributes), patch(
            "queue_view.termios.tcsetattr"
        ), patch("queue_view.select.select", return_value=([17], [], [])), patch(
            "queue_view.os.read", return_value=b"Q"
        ):
            interface.begin_input()
            self.assertEqual(interface.poll(), "quit")
            interface.end_input()

    def test_countdown_screen_is_suspended_only_while_settings_are_open(self):
        runner = CountdownTimer()
        queue_view = Mock()
        audio = Mock()
        audio.active = False
        view = TerminalView(io.StringIO())
        settings_callback = Mock(return_value=None)
        controller = ApplicationController(
            runner,
            view,
            audio_view=audio,
            queue_view=queue_view,
            settings_callback=settings_callback,
        )

        self.assertTrue(controller._handle_queue_command("settings"))
        self.assertEqual(view._suspend_count, 0)
        settings_callback.assert_called_once_with()

    def test_settings_return_does_not_restart_the_countdown_update_loop(self):
        runner = Mock()
        updates = []
        runner.run_with_updates.side_effect = (
            lambda _duration, _title, callback: (
                updates.append((4, 6)),
                callback(4, 6),
                updates.append((5, 5)),
                callback(5, 5),
                False,
            )[-1]
        )
        audio = Mock()
        audio.active = False
        audio.queue = TrackQueue()
        audio.playback_status = "stopped"
        audio.display_volume = 70
        audio.consume_download_status.return_value = None
        queue_view = QueueTerminalView(io.StringIO(), io.StringIO())
        queue_view.poll = Mock(side_effect=["settings", None])
        settings_callback = Mock(
            return_value=LaunchConfiguration(
                event_name="Changed",
                duration="3h",
                at=datetime(2099, 5, 21, 10, tzinfo=ZoneInfo("UTC")),
                fireworks_enabled=False,
                sound_enabled=True,
            )
        )
        controller = ApplicationController(
            runner,
            Mock(),
            audio_view=audio,
            queue_view=queue_view,
            settings_callback=settings_callback,
        )

        self.assertFalse(controller.run(duration="10s"))

        runner.run_with_updates.assert_called_once()
        self.assertEqual(runner.run_with_updates.call_args.args[0], "10s")
        self.assertTrue(
            runner.run_with_updates.call_args.args[1].startswith("Countdown | ")
        )
        audio.apply_settings.assert_called_once()
        self.assertFalse(controller.fireworks_enabled)
        self.assertTrue(controller._runtime_sound_enabled)
        settings_callback.assert_called_once_with()
        self.assertEqual(updates, [(4, 6), (5, 5)])

    def test_countdown_completion_starts_reserved_celebration_track(self):
        player = Mock()
        audio = AudioView(
            player=player,
            tracks=self.paths[:1],
            celebration_track="https://youtu.be/celebration",
            music_enabled=True,
        )
        runner = Mock()
        runner.run_with_updates.side_effect = (
            lambda _duration, _title, callback: (
                callback(0, 5),
                True,
            )[-1]
        )
        queue_view = QueueTerminalView(io.StringIO(), io.StringIO())
        controller = ApplicationController(
            runner, Mock(), audio_view=audio, queue_view=queue_view
        )
        self.assertTrue(controller.run(duration="5s"))
        self.assertEqual(
            player.play.call_args_list[-1].args[0],
            "https://youtu.be/celebration",
        )

    def test_queue_quit_command_cancels_without_celebration(self):
        audio = AudioView(
            player=Mock(),
            tracks=self.paths[:1],
            celebration_track="https://youtu.be/celebration",
            music_enabled=True,
        )
        interface = Mock()
        interface.poll.return_value = "q"
        runner = Mock()
        runner.run_with_updates.side_effect = (
            lambda _duration, _title, callback: callback(0, 5) is not False
        )
        controller = ApplicationController(
            runner, Mock(), audio_view=audio, queue_view=interface
        )
        self.assertFalse(controller.run(duration="5s"))
        audio.player.play.assert_called_once_with(self.paths[0], 70)

    def test_music_enabled_from_live_queue_controls_celebration(self):
        player = Mock()
        audio = AudioView(
            player=player,
            tracks=self.paths[:2],
            celebration_track="https://youtu.be/party",
        )
        queue_view = Mock()
        queue_view.poll.side_effect = ["music on", None]
        runner = Mock()

        def finish_after_update(_duration, _title, callback):
            callback(0, 5)
            return True

        runner.run_with_updates.side_effect = finish_after_update
        controller = ApplicationController(
            runner, Mock(), audio_view=audio, queue_view=queue_view
        )
        self.assertTrue(controller.run(duration="5s"))
        self.assertEqual(
            [call.args[0] for call in player.play.call_args_list],
            [self.paths[0], "https://youtu.be/party"],
        )

    def test_live_settings_command_applies_without_restarting_countdown(self):
        player = Mock()
        audio = AudioView(player=player, tracks=self.paths[:1], music_enabled=True)
        runner = Mock()
        runner.run.return_value = True
        settings_callback = Mock(return_value=None)
        controller = ApplicationController(
            runner,
            Mock(),
            audio_view=audio,
            queue_view=QueueTerminalView(io.StringIO(), io.StringIO()),
            settings_callback=settings_callback,
        )
        self.assertTrue(controller._handle_queue_command("settings"))
        settings_callback.assert_called_once_with()
        runner.run.assert_not_called()

    def test_runtime_settings_commands_and_shortcuts_do_not_fall_through(self):
        for command in ("settings", "configure", "back", "S", "s", "x", "X"):
            with self.subTest(command=command):
                output = io.StringIO()
                queue_view = QueueTerminalView(io.StringIO(), output)
                settings_callback = Mock(return_value=None)
                controller = ApplicationController(
                    Mock(),
                    Mock(),
                    audio_view=AudioView(player=Mock()),
                    queue_view=queue_view,
                    settings_callback=settings_callback,
                )

                self.assertTrue(controller._handle_queue_command(command))

                settings_callback.assert_called_once_with()
                self.assertEqual(
                    queue_view.renderer._status_message, "Back to countdown."
                )

    def test_remaining_runtime_commands_dispatch_to_their_queue_operations(self):
        for command, expected_method in (
            ("n", "skip_track"),
            ("l", "display"),
            ("s off", "set_shuffle"),
            ("m off", "set_music_enabled"),
        ):
            with self.subTest(command=command):
                audio = Mock()
                audio.queue = TrackQueue()
                audio.playback_status = "stopped"
                audio.display_volume = 70
                queue_view = QueueTerminalView(io.StringIO(), io.StringIO())
                if expected_method == "display":
                    queue_view.display = Mock()
                controller = ApplicationController(
                    Mock(),
                    Mock(),
                    audio_view=audio,
                    queue_view=queue_view,
                )

                self.assertTrue(controller._handle_queue_command(command))

                target = audio if expected_method != "display" else queue_view
                getattr(target, expected_method).assert_called_once()

        for command in ("h", "?"):
            with self.subTest(command=command):
                output = io.StringIO()
                controller = ApplicationController(
                    Mock(),
                    Mock(),
                    audio_view=Mock(),
                    queue_view=QueueTerminalView(io.StringIO(), output),
                )
                self.assertTrue(controller._handle_queue_command(command))
                self.assertIn(
                    "Queue controls", controller.queue_view.renderer._status_message
                )

    def test_settings_callback_result_is_applied_and_cancel_is_reported(self):
        settings = LaunchConfiguration()
        queue_view = QueueTerminalView(io.StringIO(), io.StringIO())
        audio = Mock()
        controller = ApplicationController(
            Mock(),
            Mock(),
            audio_view=audio,
            queue_view=queue_view,
            settings_callback=Mock(return_value=settings),
        )

        self.assertTrue(controller._handle_queue_command("settings"))

        audio.apply_settings.assert_called_once_with(settings)
        self.assertIs(controller.settings, settings)
        self.assertEqual(
            "Settings applied; countdown unchanged.",
            queue_view.renderer._status_message,
        )
        controller.settings_callback = Mock(return_value=False)
        self.assertTrue(controller._handle_queue_command("configure"))
        self.assertEqual(
            "Settings canceled; countdown unchanged.",
            queue_view.renderer._status_message,
        )


if __name__ == "__main__":
    unittest.main()
