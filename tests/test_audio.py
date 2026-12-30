import io
import threading
import unittest
from unittest.mock import Mock, patch

from audio_view import AfplayPlayer, AudioView
from controller import ApplicationController
from countdown import parse_timespec_seconds
from launch import _build_audio_view, _queue_interface_enabled, build_parser
from music_queue import TrackQueue


class TTYOutput(io.StringIO):
    def isatty(self):
        return True


class AudioViewTests(unittest.TestCase):
    def setUp(self):
        self.player = Mock()
        self.warnings = []

    def make_view(self, **kwargs):
        kwargs.setdefault("tracks", ("one.ogg", "two.ogg"))
        return AudioView(
            player=self.player,
            music_enabled=True,
            warning=self.warnings.append,
            **kwargs,
        )

    def test_hourly_queue_advances_sequentially_and_exhausts_without_repeating(self):
        view = self.make_view(tracks=("one.ogg", "two.ogg", "one.ogg"))
        view.start_music()
        view.next_hourly_track()
        view.next_hourly_track()
        view.next_hourly_track()
        self.assertEqual(
            [call.args[0] for call in self.player.play.call_args_list],
            ["one.ogg", "two.ogg"],
        )
        self.assertEqual(view.track_index, 1)

    def test_empty_queue_is_a_graceful_no_op(self):
        view = self.make_view(tracks=())
        view.start_music()
        view.next_hourly_track()
        self.player.play.assert_not_called()

    def test_two_hour_transition_fades_background_before_countdown_track(self):
        now = [100.0]
        view = self.make_view(
            countdown_track="countdown.ogg",
            clock=lambda: now[0],
            fade_seconds=10,
        )
        view.start_music()
        view.begin_countdown_transition()
        view.update_transition()
        now[0] += 5
        view.update_transition()
        self.assertEqual(
            [call.args[0] for call in self.player.set_volume.call_args_list],
            [35],
        )
        self.assertEqual(view.display_volume, 35)
        self.assertEqual(self.player.play.call_args.args[0], "one.ogg")
        now[0] += 5
        view.update_transition()
        self.assertEqual(self.player.play.call_args.args[0], "countdown.ogg")
        self.assertEqual(self.player.play.call_args.args[1], 70)
        self.assertEqual(self.player.play.call_args.args[2], True)
        self.assertEqual(view.display_volume, 70)
        self.assertEqual(
            [call.args[0] for call in self.player.set_volume.call_args_list],
            [35, 0],
        )

    def test_transition_without_background_starts_countdown_track_immediately(self):
        view = self.make_view(countdown_track="countdown.ogg", tracks=())
        view.begin_countdown_transition()
        self.player.play.assert_called_once_with("countdown.ogg", 70, True)
        view.update_transition()
        self.player.play.assert_called_once()

    def test_countdown_music_remains_reserved_when_regular_queue_was_empty(self):
        view = self.make_view(countdown_track="countdown.ogg", tracks=())
        view.begin_countdown_transition()
        with patch("audio_view.os.path.isfile", return_value=True):
            view.add_track("late-track.ogg")
        self.assertFalse(view.skip_track())
        self.assertEqual(self.player.play.call_count, 1)
        self.assertEqual(self.player.play.call_args.args[0], "countdown.ogg")

    def test_enabling_music_inside_final_two_hours_starts_countdown_track(self):
        view = AudioView(
            player=self.player,
            tracks=("one.ogg",),
            countdown_track="countdown.ogg",
            music_allowed=True,
        )
        view.begin_countdown_transition()
        self.assertTrue(view.set_music_enabled(True))
        self.player.play.assert_called_once_with("countdown.ogg", 70, True)

    def test_final_beeps_increase_and_ignore_out_of_range_or_duplicate_ticks(self):
        output = TTYOutput()
        view = self.make_view(output=output, sound_enabled=True)
        for remaining in (11, 10, 10, 8, 1, 0):
            view.final_countdown(remaining)
        self.assertEqual(output.getvalue(), "\a\a\a\a\a\a\a\a")

    def test_celebration_chime_and_music_use_independent_players(self):
        effects = Mock()
        view = self.make_view(
            effect_player=effects,
            chime="chime.wav",
            celebration_track="celebration.ogg",
            sound_enabled=True,
        )
        view.start_music()
        view.celebrate()
        effects.play.assert_called_once_with("chime.wav", 70)
        self.player.play.assert_called_with("celebration.ogg", 70)
        self.player.stop.assert_called()

    def test_audio_disabled_is_a_no_op(self):
        view = AudioView(player=self.player, tracks=("one.ogg",))
        view.start_music()
        view.begin_countdown_transition()
        view.final_countdown(1)
        view.celebrate()
        view.stop()
        self.player.play.assert_not_called()
        self.player.set_volume.assert_not_called()

    def test_tracks_can_be_added_and_skipped_while_music_is_playing(self):
        view = self.make_view(tracks=("one.ogg", "two.ogg"))
        view.start_music()
        view.next_hourly_track()
        with patch("audio_view.os.path.isfile", return_value=True):
            view.add_track("three.ogg")
        self.assertTrue(view.skip_track())
        self.assertEqual(self.player.play.call_args.args[0], "three.ogg")
        self.assertTrue(view.pause_music())
        self.assertTrue(view.resume_music())
        self.player.pause.assert_any_call(True)
        self.player.pause.assert_any_call(False)

    def test_mute_does_not_allow_interactive_add_to_enable_music(self):
        view = AudioView(
            player=self.player,
            music_allowed=False,
            warning=self.warnings.append,
        )
        with patch("audio_view.os.path.isfile", return_value=True):
            view.add_track("queued.ogg")
        self.assertFalse(view.music_enabled)
        self.player.play.assert_not_called()

    def test_playback_error_is_reported_without_crashing_countdown(self):
        self.player.play.side_effect = OSError("device unavailable")
        view = self.make_view()
        view.start_music()
        self.assertEqual(len(self.warnings), 1)
        self.assertIn("device unavailable", self.warnings[0])

    def test_runtime_settings_apply_independently_and_preserve_queue_position(self):
        view = self.make_view(tracks=("one.ogg", "two.ogg"))
        view.start_music()
        view.next_hourly_track()
        position = view.queue.upcoming
        settings = type(
            "RuntimeSettings",
            (),
            {
                "music_enabled": False,
                "sound_enabled": False,
                "countdown_sound_enabled": False,
                "fireworks_sound_enabled": False,
                "volume": 25,
                "music_allowed": True,
                "queue": view.queue,
            },
        )()
        view.apply_settings(settings)
        self.assertFalse(view.music_enabled)
        self.assertFalse(view.sound_enabled)
        self.assertFalse(view.ticking_enabled)
        self.assertFalse(view.fireworks_sound_enabled)
        self.assertEqual(view.volume, 25)
        self.assertEqual(view.queue.upcoming, position)

    def test_unrelated_runtime_settings_preserve_paused_track_and_queue_state(self):
        view = self.make_view(tracks=("one.ogg", "two.ogg"))
        view.start_music()
        self.assertTrue(view.pause_music())
        current_track = view.current_track
        current_queue_track = view.queue.current
        upcoming = view.queue.upcoming
        track_index = view.track_index
        settings = type(
            "RuntimeSettings",
            (),
            {
                "music_enabled": True,
                "sound_enabled": False,
                "countdown_sound_enabled": True,
                "fireworks_sound_enabled": True,
                "volume": 70,
                "music_allowed": True,
                "queue": view.queue,
            },
        )()

        view.apply_settings(settings)

        self.assertTrue(view.paused)
        self.assertEqual(view.current_track, current_track)
        self.assertEqual(view.queue.current, current_queue_track)
        self.assertEqual(view.queue.upcoming, upcoming)
        self.assertEqual(view.track_index, track_index)

    def test_applying_settings_keeps_an_unchanged_active_preload(self):
        player = AfplayPlayer(executable="afplay")
        queue = TrackQueue(
            [
                "https://youtu.be/video1",
                "https://youtu.be/video2",
            ]
        )
        view = AudioView(player, queue=queue, music_enabled=True)
        cancel_event = threading.Event()
        view._preload_cancel = cancel_event
        view._preload_video_id = "video1"
        settings = type(
            "RuntimeSettings",
            (),
            {
                "music_enabled": True,
                "sound_enabled": False,
                "countdown_sound_enabled": True,
                "fireworks_sound_enabled": True,
                "volume": 70,
                "music_allowed": True,
                "queue": queue,
            },
        )()

        view.apply_settings(settings)

        self.assertFalse(cancel_event.is_set())
        self.assertIs(view._preload_cancel, cancel_event)


class CountdownAudioCoordinationTests(unittest.TestCase):
    def test_controller_rotates_tracks_and_starts_transition_at_two_hours(self):
        runner = Mock()
        runner.run.return_value = True
        runner.run_with_updates.side_effect = (
            lambda _timespec, _title, callback: (
                callback(0, 8000),
                callback(3600, 7200),
                True,
            )[-1]
        )
        audio = Mock()
        audio.active = True
        controller = ApplicationController(runner, Mock(), audio_view=audio)
        controller.run(duration="3h")
        audio.start_music.assert_called_once()
        audio.next_hourly_track.assert_called_once()
        audio.begin_countdown_transition.assert_called_once()
        audio.final_countdown.assert_any_call(7200)
        audio.celebrate.assert_called_once()
        audio.stop.assert_called_once()

    def test_duration_parser_covers_units_clock_and_invalid_values(self):
        self.assertEqual(parse_timespec_seconds("1h 30m"), 5400)
        self.assertEqual(parse_timespec_seconds("10:30"), 630)
        self.assertEqual(parse_timespec_seconds("01:02:03"), 3723)
        self.assertEqual(parse_timespec_seconds("90"), 90)
        self.assertIsNone(parse_timespec_seconds("tomorrow"))

    def test_cli_mute_overrides_sound_music_and_chime(self):
        args = build_parser().parse_args(
            [
                "--duration",
                "10s",
                "--sound",
                "--music",
                "--track",
                "background.ogg",
                "--chime",
                "chime.wav",
                "--mute",
            ]
        )
        audio = _build_audio_view(args)
        self.assertFalse(audio.active)
        self.assertFalse(audio.music_enabled)
        self.assertFalse(audio.sound_enabled)
        self.assertIsNone(audio.chime)

    def test_queue_interface_is_enabled_automatically_for_terminal_input(self):
        args = build_parser().parse_args([])
        with patch("launch.sys.stdin", TTYOutput()), patch(
            "launch.sys.stdout", TTYOutput()
        ), patch("launch.AfplayPlayer"):
            self.assertTrue(_queue_interface_enabled(args))
            audio = _build_audio_view(args)
        self.assertTrue(audio.music_enabled)
        self.assertTrue(audio.active)

        args = build_parser().parse_args(["--no-queue-interface"])
        with patch("launch.sys.stdin", TTYOutput()), patch(
            "launch.sys.stdout", TTYOutput()
        ):
            self.assertFalse(_queue_interface_enabled(args))


if __name__ == "__main__":
    unittest.main()
