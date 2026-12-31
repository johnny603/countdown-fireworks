from contextlib import redirect_stderr
from datetime import datetime, timezone
import io
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

from controller import ApplicationController
from event import Event
from firework_engine import FireworkEngine
from launch import main
from music_queue import TrackQueue
from queue_view import QueueTerminalView
from terminal_view import TerminalView


class ApplicationControllerTests(unittest.TestCase):
    def setUp(self):
        self.runner = Mock()
        self.runner.run_with_updates.side_effect = (
            lambda _duration, _title, callback: (
                callback(0, 10),
                self.runner.run.return_value,
            )[-1]
        )
        self.view = Mock()
        self.controller = ApplicationController(
            self.runner,
            self.view,
            fireworks=FireworkEngine(),
            now=lambda: datetime(2030, 1, 1, tzinfo=timezone.utc),
        )
        self.event = Event(
            "Launch",
            datetime(2030, 1, 1, 0, 0, 10, tzinfo=timezone.utc),
        )

    def test_date_event_is_converted_and_celebrated_when_countdown_completes(self):
        self.runner.run.return_value = True
        self.assertTrue(self.controller.run(self.event, sound=True))
        self.runner.run_with_updates.assert_called_once()
        self.assertEqual(self.runner.run_with_updates.call_args.args[:2], ("10", "Launch"))
        self.view.animate.assert_called_once_with(
            "Launch", self.controller.fireworks, sound=True
        )

    def test_local_event_countdown_uses_its_absolute_target_timestamp(self):
        self.runner.run.return_value = False
        event = Event.from_local_time(
            "New Year", "2027-01-01 00:00:00", "America/Los_Angeles"
        )
        controller = ApplicationController(
            self.runner,
            self.view,
            now=lambda: datetime(2027, 1, 1, 7, 59, 30, tzinfo=timezone.utc),
        )

        self.assertFalse(controller.run(event))
        self.runner.run_with_updates.assert_called_once()
        self.assertEqual(self.runner.run_with_updates.call_args.args[0], "30")

    def test_interrupted_countdown_does_not_start_fireworks(self):
        self.runner.run.return_value = False
        self.assertFalse(self.controller.run(self.event))
        self.view.animate.assert_not_called()

    def test_duration_only_countdown_keeps_custom_event_name(self):
        self.runner.run.return_value = False
        self.assertFalse(
            self.controller.run(duration="10m", event_name="Party")
        )
        self.runner.run_with_updates.assert_called_once()
        self.assertEqual(self.runner.run_with_updates.call_args.args[:2], ("10m", "Party"))

    def test_missing_countdown_configuration_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "event or a duration"):
            self.controller.run()


class TerminalViewTests(unittest.TestCase):
    def test_banner_includes_event_name_and_bounds_very_long_names(self):
        banner = TerminalView.banner("Launch Day", 40)
        self.assertIn("LAUNCH DAY", banner)
        self.assertLessEqual(max(map(len, banner.splitlines())), 40)
        for width in (1, 8, 24):
            with self.subTest(width=width):
                compact = TerminalView.banner("A very long event name", width)
                self.assertLessEqual(
                    max(map(len, compact.splitlines())), width
                )
        self.assertNotIn("\033", TerminalView.banner("New\nYear", 40))

    def test_non_tty_rendering_omits_ansi_color_sequences(self):
        output = io.StringIO()
        view = TerminalView(output=output)
        view._draw(FireworkEngine(), 20, 8, ["EVENT"])
        self.assertFalse(view.color)
        self.assertNotIn("\033[91m", output.getvalue())

    def test_unchanged_frame_is_not_redrawn(self):
        output = io.StringIO()
        view = TerminalView(output=output)
        engine = FireworkEngine()
        view._draw(engine, 20, 8, ["EVENT"])
        output.seek(0)
        output.truncate(0)
        view._draw(engine, 20, 8, ["EVENT"])
        self.assertEqual(output.getvalue(), "")

    def test_countdown_frame_resizes_and_keeps_panel_out_of_title_row(self):
        output = io.StringIO()
        view = TerminalView(output=output)
        view.set_queue_panel(["+--------+", "| Queue  |", "+--------+"])
        with patch(
            "terminal_view.shutil.get_terminal_size",
            side_effect=[
                os.terminal_size((18, 5)),
                os.terminal_size((12, 4)),
            ],
        ):
            view.render_countdown("A very long event name", 65)
            self.assertEqual(len(view._previous_frame), 5)
            self.assertTrue(all(len(line) == 18 for line in view._previous_frame))
            self.assertIn("01:05", view._previous_frame[0])
            self.assertIn("+--------+", view._previous_frame[1])
            view.render_countdown("Launch", 64)
        self.assertEqual(len(view._previous_frame), 4)
        self.assertTrue(all(len(line) == 12 for line in view._previous_frame))

    def test_countdown_and_fireworks_updates_share_the_queue_overlay(self):
        output = io.StringIO()
        view = TerminalView(output=output)
        queue = TrackQueue(
            ("https://youtu.be/current1", "https://youtu.be/nexttrack")
        )
        queue.next()
        audio = Mock()
        audio.active = False
        audio.queue = queue
        audio.playback_status = "playing"
        audio.display_volume = 70
        audio.consume_download_status.side_effect = [
            "Downloading 2/2 nexttrack — 45%",
            "Download complete: nexttrack",
            None,
        ]
        queue_view = QueueTerminalView(renderer=view)
        queue_view.poll = Mock(return_value=None)
        controller = ApplicationController(
            Mock(),
            view,
            audio_view=audio,
            queue_view=queue_view,
        )

        controller._countdown_update("Launch", 0, 60)
        first_panel = "\n".join(view._queue_panel)
        with patch(
            "controller.time.monotonic",
            side_effect=[1.0, 1.0, 1.05, 1.05, 1.11, 1.11],
        ):
            controller._last_fireworks_refresh = 0.0
            controller._fireworks_update()
            controller._fireworks_update()
            controller._fireworks_update()
        second_panel = "\n".join(view._queue_panel)

        self.assertIn("45%", first_panel)
        self.assertIn("Download complete", second_panel)
        self.assertIn("Launch", output.getvalue())

    def test_animation_interruption_restores_cursor_and_exits_cleanly(self):
        output = io.StringIO()
        view = TerminalView(output=output)
        engine = Mock()
        engine.update.side_effect = KeyboardInterrupt
        view.animate("Launch", engine)
        rendered = output.getvalue()
        self.assertIn("\033[?25l", rendered)
        self.assertIn("\033[?25h", rendered)
        self.assertIn("Thanks for celebrating!", rendered)


class CommandLineTests(unittest.TestCase):
    @patch("launch.ApplicationController")
    def test_canceled_countdown_returns_nonzero(self, controller):
        controller.return_value.run.return_value = False
        with redirect_stderr(io.StringIO()):
            result = main(["--duration", "10s"])
        self.assertEqual(result, 1)

    def test_unavailable_audio_backend_does_not_block_countdown_or_fireworks(self):
        with tempfile.TemporaryDirectory() as directory:
            track = Path(directory) / "track.wav"
            track.touch()
            application = Mock()
            application.run.return_value = True
            with patch("launch._interactive_terminal", return_value=False), patch(
                "launch.AfplayPlayer",
                side_effect=RuntimeError(
                    "afplay music playback is available only on macOS."
                ),
            ), patch(
                "launch.ApplicationController", return_value=application
            ) as controller:
                result = main(
                    ["--duration", "1s", "--music", "--track", str(track)]
                )

        self.assertEqual(result, 0)
        self.assertTrue(controller.call_args.kwargs["fireworks_enabled"])
        application.run.assert_called_once()


if __name__ == "__main__":
    unittest.main()
