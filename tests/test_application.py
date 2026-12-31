from contextlib import redirect_stderr
from datetime import datetime, timezone
import io
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

from controller import ApplicationController
from event import Event
from firework_engine import FireworkEngine
from launch import main
from terminal_view import TerminalView


class ApplicationControllerTests(unittest.TestCase):
    def setUp(self):
        self.runner = Mock()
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
        self.runner.run.assert_called_once_with("10", "Launch")
        self.view.animate.assert_called_once_with(
            "Launch", self.controller.fireworks, sound=True
        )

    def test_interrupted_countdown_does_not_start_fireworks(self):
        self.runner.run.return_value = False
        self.assertFalse(self.controller.run(self.event))
        self.view.animate.assert_not_called()

    def test_duration_only_countdown_keeps_custom_event_name(self):
        self.runner.run.return_value = False
        self.assertFalse(
            self.controller.run(duration="10m", event_name="Party")
        )
        self.runner.run.assert_called_once_with("10m", "Party")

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
