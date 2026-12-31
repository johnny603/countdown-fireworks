import curses
from datetime import datetime
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch
from zoneinfo import ZoneInfo

from app_config import LaunchConfiguration, local_timezone_name
from audio_view import AudioView
from controller import ApplicationController
from dashboard_controller import DashboardController
from dashboard_view import DashboardView
from launch import (
    _build_configured_audio_view,
    _configuration_from_args,
    _run_configuration,
    build_parser,
    main,
)
from music_queue import TrackQueue


class ScriptedDashboardView(DashboardView):
    def __init__(self, keys=(), prompts=()):
        self.keys = iter(keys)
        self.prompts = iter(prompts)
        self.drawn = 0
        self.previews = 0
        self.messages = []
        self.statuses = []

    def draw(self, *_args):
        self.drawn += 1
        self.statuses.append(_args[-1])

    def read_key(self, _screen):
        return next(self.keys)

    def prompt(self, *_args, **_kwargs):
        return next(self.prompts)

    def show_message(self, _screen, message):
        self.messages.append(message)

    def show_preview(self, *_args):
        self.previews += 1


class ConfigurationDashboardTests(unittest.TestCase):
    def setUp(self):
        self.temporary_directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary_directory.cleanup)
        self.tracks = [
            str(Path(self.temporary_directory.name) / f"song-{index}.ogg")
            for index in range(3)
        ]
        for track in self.tracks:
            Path(track).touch()
        self.screen = Mock()
        self.screen.getmaxyx.return_value = (24, 80)

    @patch("dashboard_controller.curses.wrapper")
    def test_dashboard_toggles_features_adjusts_volume_and_previews(self, wrapper):
        view = ScriptedDashboardView(
            keys=[
                ord("M"),
                ord("B"),
                ord("S"),
                ord("F"),
                ord("K"),
                ord("W"),
                ord("v"),
                curses.KEY_RIGHT,
                curses.KEY_LEFT,
                ord("-"),
                ord("+"),
                ord("="),
                10,
                10,
                10,
            ]
        )
        wrapper.side_effect = lambda interaction: interaction(self.screen)
        settings = DashboardController(view=view).run()
        self.assertTrue(settings.music_enabled)
        self.assertTrue(settings.sound_enabled)
        self.assertTrue(settings.shuffle_enabled)
        self.assertTrue(settings.fireworks_enabled is False)
        self.assertFalse(settings.countdown_sound_enabled)
        self.assertFalse(settings.fireworks_sound_enabled)
        self.assertEqual(settings.volume, 75)
        self.assertEqual(view.previews, 1)

    @patch("dashboard_controller.curses.wrapper")
    def test_dashboard_adds_deletes_and_reorders_tracks(self, wrapper):
        view = ScriptedDashboardView(
            keys=[
                ord("a"),
                ord("a"),
                curses.KEY_UP,
                curses.KEY_DOWN,
                curses.KEY_UP,
                ord("."),
                ord(","),
                ord(">"),
                ord("<"),
                ord("d"),
                10,
                10,
            ],
            prompts=[self.tracks[0], self.tracks[1]],
        )
        wrapper.side_effect = lambda interaction: interaction(self.screen)
        settings = LaunchConfiguration()
        controller = DashboardController(settings, view)
        self.assertIs(controller.run(), settings)
        self.assertEqual(settings.queue.tracks, (self.tracks[1],))

    @patch("dashboard_controller.curses.wrapper")
    def test_dashboard_keyboard_controls_edit_reserved_tracks(self, wrapper):
        view = ScriptedDashboardView(
            keys=[ord("c"), ord("g"), 10, 10],
            prompts=[self.tracks[0], self.tracks[1]],
        )
        wrapper.side_effect = lambda interaction: interaction(self.screen)
        settings = LaunchConfiguration(queue=TrackQueue(self.tracks))
        controller = DashboardController(settings, view)
        self.assertIs(controller.run(), settings)
        self.assertEqual(settings.countdown_track, self.tracks[0])
        self.assertEqual(settings.celebration_track, self.tracks[1])
        self.assertEqual(settings.queue.tracks, (self.tracks[2],))

    @patch("dashboard_controller.curses.wrapper")
    def test_runtime_dashboard_escape_returns_settings_to_countdown(self, wrapper):
        queue = TrackQueue(self.tracks[:2])
        current = queue.next()
        settings = LaunchConfiguration(queue=queue)
        view = ScriptedDashboardView(keys=[ord("m"), ord("d"), 27])
        wrapper.side_effect = lambda interaction: interaction(self.screen)

        result = DashboardController(
            settings=settings,
            view=view,
            return_on_escape=True,
        ).run()

        self.assertIs(result, False)
        self.assertFalse(settings.music_enabled)
        self.assertIs(settings.queue, queue)
        self.assertEqual(queue.current, current)
        self.assertEqual(queue.played, [current])
        self.assertEqual(queue.upcoming, (self.tracks[1],))

    @patch("dashboard_controller.curses.wrapper")
    def test_runtime_dashboard_q_and_x_cancel_without_applying(self, wrapper):
        wrapper.side_effect = lambda interaction: interaction(self.screen)
        for cancel_key in (ord("q"), ord("x")):
            with self.subTest(key=cancel_key):
                settings = LaunchConfiguration()
                view = ScriptedDashboardView(keys=[ord("m"), cancel_key])
                result = DashboardController(
                    settings=settings,
                    view=view,
                    return_on_escape=True,
                ).run()
                self.assertIs(result, False)
                self.assertFalse(settings.music_enabled)

    @patch("dashboard_controller.curses.wrapper")
    def test_runtime_dashboard_enter_applies_only_after_preview_confirmation(
        self, wrapper
    ):
        settings = LaunchConfiguration()
        view = ScriptedDashboardView(keys=[ord("m"), 10, 10])
        wrapper.side_effect = lambda interaction: interaction(self.screen)

        result = DashboardController(
            settings=settings,
            view=view,
            return_on_escape=True,
        ).run()

        self.assertIs(result, settings)
        self.assertTrue(settings.music_enabled)
        self.assertEqual(view.previews, 1)

    @patch("dashboard_controller.curses.wrapper")
    def test_escape_from_runtime_preview_returns_to_dashboard_before_cancel(
        self, wrapper
    ):
        settings = LaunchConfiguration()
        view = ScriptedDashboardView(keys=[ord("m"), 10, 27, 27])
        wrapper.side_effect = lambda interaction: interaction(self.screen)

        result = DashboardController(
            settings=settings,
            view=view,
            return_on_escape=True,
        ).run()

        self.assertIs(result, False)
        self.assertFalse(settings.music_enabled)
        self.assertEqual(view.previews, 1)
        self.assertIn("Back to configuration.", view.statuses)

    @patch("dashboard_controller.curses.wrapper")
    def test_q_and_x_from_runtime_preview_cancel_settings(self, wrapper):
        wrapper.side_effect = lambda interaction: interaction(self.screen)
        for cancel_key in (ord("q"), ord("x")):
            with self.subTest(key=cancel_key):
                settings = LaunchConfiguration()
                view = ScriptedDashboardView(
                    keys=[ord("m"), 10, cancel_key]
                )
                result = DashboardController(
                    settings=settings,
                    view=view,
                    return_on_escape=True,
                ).run()
                self.assertIs(result, False)
                self.assertFalse(settings.music_enabled)

    def test_dashboard_keeps_return_hint_visible_in_short_terminal(self):
        screen = Mock()
        screen.getmaxyx.return_value = (6, 25)
        view = DashboardView()
        view.return_to_countdown = True

        view.draw(screen, LaunchConfiguration(), 0, "Settings")

        self.assertTrue(
            any(
                call.args[2] == "Esc/X cancel | Q return"
                for call in screen.addnstr.call_args_list
            )
        )

    def test_dashboard_and_preview_show_timezone_and_aware_schedule(self):
        screen = Mock()
        screen.getmaxyx.return_value = (24, 80)
        settings = LaunchConfiguration(
            at=datetime(2099, 1, 1, tzinfo=ZoneInfo("America/Los_Angeles")),
            timezone="America/Los_Angeles",
        )
        view = DashboardView()

        view.draw(screen, settings, 0, "Ready")
        view.show_preview(screen, settings)

        displayed_rows = [call.args[2] for call in screen.addnstr.call_args_list]
        self.assertEqual(
            displayed_rows.count("Timezone: America/Los_Angeles"), 2
        )
        self.assertEqual(
            displayed_rows.count(
                "Schedule: 2099-01-01 00:00:00-08:00"
            ),
            2,
        )

    @patch("dashboard_controller.curses.wrapper")
    def test_dashboard_test_audio_uses_injected_callback_and_reports_failure(
        self, wrapper
    ):
        test_audio = Mock(side_effect=[None, RuntimeError("afplay unavailable")])
        view = ScriptedDashboardView(keys=[ord("t"), ord("t"), ord("q")])
        wrapper.side_effect = lambda interaction: interaction(self.screen)
        controller = DashboardController(view=view, test_audio=test_audio)

        self.assertIsNone(controller.run())
        self.assertEqual(test_audio.call_count, 2)
        self.assertEqual(test_audio.call_args_list[0].args, (70,))
        self.assertIn("Test audio played.", view.statuses)
        self.assertIn("Audio test failed: afplay unavailable", view.statuses)

    @patch("dashboard_controller.curses.wrapper")
    def test_quitting_initial_dashboard_discards_unapplied_changes(self, wrapper):
        settings = LaunchConfiguration()
        view = ScriptedDashboardView(keys=[ord("m"), ord("q")])
        wrapper.side_effect = lambda interaction: interaction(self.screen)

        self.assertIsNone(DashboardController(settings, view).run())
        self.assertFalse(settings.music_enabled)

    def test_configuration_rejects_bad_duration_timezone_and_audio_sources(self):
        with self.assertRaisesRegex(ValueError, "Duration"):
            LaunchConfiguration(duration="not-a-duration").validate()
        with self.assertRaisesRegex(ValueError, "Unknown timezone"):
            LaunchConfiguration(timezone="Not/AZone").validate()
        settings = LaunchConfiguration()
        with self.assertRaisesRegex(ValueError, "existing audio file"):
            settings.queue.add("https://example.com/song.mp3")
        with self.assertRaisesRegex(ValueError, "future"):
            LaunchConfiguration(
                at=datetime(2000, 1, 1, tzinfo=ZoneInfo("UTC"))
            ).validate()

    def test_new_configuration_defaults_to_system_timezone(self):
        settings = LaunchConfiguration()
        self.assertEqual(settings.timezone, local_timezone_name())
        self.assertEqual(LaunchConfiguration(timezone="UTC").timezone, "UTC")

    @patch("launch.local_timezone_name", return_value="America/Los_Angeles")
    def test_cli_uses_local_timezone_by_default_and_preserves_explicit_zone(
        self, local_timezone
    ):
        args = build_parser().parse_args(
            ["--at", "2027-01-01 00:00:00", "--no-queue-interface"]
        )
        settings = _configuration_from_args(args)
        self.assertEqual(settings.timezone, "America/Los_Angeles")
        self.assertEqual(
            settings.at,
            datetime(2027, 1, 1, tzinfo=ZoneInfo("America/Los_Angeles")),
        )

        explicit = build_parser().parse_args(
            [
                "--at",
                "2027-01-01 00:00:00",
                "--timezone",
                "UTC",
                "--no-queue-interface",
            ]
        )
        self.assertEqual(_configuration_from_args(explicit).timezone, "UTC")
        local_timezone.assert_called_once()

    def test_cli_preserves_timezone_aware_schedule_input(self):
        args = build_parser().parse_args(
            [
                "--at",
                "2027-01-01 00:00:00-08:00",
                "--timezone",
                "UTC",
                "--no-queue-interface",
            ]
        )
        settings = _configuration_from_args(args)
        self.assertEqual(settings.timezone, "UTC")
        self.assertEqual(settings.at.utcoffset().total_seconds(), -8 * 3600)
        self.assertEqual(
            settings.validate().target.astimezone(ZoneInfo("UTC")),
            datetime(2027, 1, 1, 8, tzinfo=ZoneInfo("UTC")),
        )

    def test_cli_options_initialize_the_shared_configuration_model(self):
        args = build_parser().parse_args(
            [
                "--duration",
                "2h",
                "--event",
                "Launch",
                "--sound",
                "--music",
                "--shuffle",
                "--volume",
                "45",
                "--track",
                self.tracks[0],
                "--countdown-music",
                self.tracks[1],
                "--celebration-music",
                self.tracks[2],
            ]
        )
        settings = _configuration_from_args(args)
        self.assertEqual(settings.duration, "2h")
        self.assertEqual(settings.event_name, "Launch")
        self.assertTrue(settings.sound_enabled)
        self.assertTrue(settings.music_enabled)
        self.assertTrue(settings.shuffle_enabled)
        self.assertEqual(settings.volume, 45)
        self.assertEqual(settings.queue.tracks, (self.tracks[0],))
        self.assertEqual(settings.countdown_track, self.tracks[1])
        self.assertEqual(settings.celebration_track, self.tracks[2])

    def test_reserved_cli_celebration_track_is_removed_from_regular_queue(self):
        args = build_parser().parse_args(
            [
                "--duration",
                "10m",
                "--music",
                "--shuffle",
                "--track",
                self.tracks[0],
                "--track",
                self.tracks[1],
                "--celebration-music",
                self.tracks[0],
            ]
        )
        settings = _configuration_from_args(args)
        self.assertEqual(settings.queue.tracks, (self.tracks[1],))

    @patch("dashboard_controller.curses.wrapper")
    def test_dashboard_event_editor_validates_and_applies_settings(self, wrapper):
        view = ScriptedDashboardView(
            keys=[ord("e"), 10, 10],
            prompts=[
                "Graduation",
                "30m",
                "2099-05-21 10:00:00",
                "America/Los_Angeles",
            ],
        )
        wrapper.side_effect = lambda interaction: interaction(self.screen)
        settings = LaunchConfiguration()
        self.assertIs(DashboardController(settings, view).run(), settings)
        self.assertEqual(settings.event_name, "Graduation")
        self.assertEqual(settings.duration, "30m")
        self.assertEqual(
            settings.at,
            datetime(2099, 5, 21, 10, tzinfo=ZoneInfo("America/Los_Angeles")),
        )
        self.assertEqual(settings.timezone, "America/Los_Angeles")

    def test_audio_disabled_configuration_stays_disabled(self):
        settings = LaunchConfiguration()
        audio = _build_configured_audio_view(
            settings, queue_interface=False, chime=None
        )
        self.assertFalse(audio.active)
        self.assertFalse(audio.music_enabled)
        self.assertFalse(audio.sound_enabled)

    def test_fireworks_can_be_disabled_without_disabling_countdown(self):
        runner = Mock()
        runner.run_with_updates.return_value = True
        view = Mock()
        controller = ApplicationController(
            runner,
            view,
            audio_view=AudioView(player=None),
            fireworks_enabled=False,
        )
        self.assertTrue(controller.run(duration="10s"))
        runner.run_with_updates.assert_called_once()
        view.animate.assert_not_called()

    def test_disabling_fireworks_does_not_cut_off_completion_music(self):
        runner = Mock()
        runner.run_with_updates.return_value = True
        player = Mock()
        audio = AudioView(
            player=player,
            music_enabled=True,
            celebration_track="https://youtu.be/party",
        )
        controller = ApplicationController(
            runner, Mock(), audio_view=audio, fireworks_enabled=False
        )
        self.assertTrue(controller.run(duration="10s"))
        player.play.assert_called_once_with("https://youtu.be/party", 70)
        player.stop.assert_not_called()

    @patch("launch.TerminalView")
    @patch("launch.CountdownTimer")
    def test_configuration_runs_with_every_optional_feature_disabled(
        self, runner_type, view_type
    ):
        runner_type.return_value.run_with_updates.return_value = True
        settings = LaunchConfiguration(fireworks_enabled=False)
        self.assertEqual(
            _run_configuration(settings, queue_interface=False), 0
        )
        runner_type.return_value.run_with_updates.assert_called_once()
        view_type.return_value.animate.assert_not_called()

    @patch("launch._run_configuration", return_value=0)
    @patch("launch.DashboardController")
    def test_no_argument_tty_launch_opens_dashboard(self, dashboard, run):
        dashboard.return_value.run.return_value = LaunchConfiguration()
        with patch("launch.sys.stdin") as stdin, patch(
            "launch.sys.stdout"
        ) as stdout:
            stdin.isatty.return_value = True
            stdout.isatty.return_value = True
            self.assertEqual(main([]), 0)
        dashboard.return_value.run.assert_called_once()
        run.assert_called_once()


if __name__ == "__main__":
    unittest.main()
