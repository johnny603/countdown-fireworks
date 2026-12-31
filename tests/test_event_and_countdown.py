import unittest
from datetime import datetime, timezone
from unittest.mock import patch
from zoneinfo import ZoneInfo

from countdown import CountdownTimer
from event import Event


class EventTests(unittest.TestCase):
    def test_requires_named_event_and_aware_target(self):
        target = datetime(2030, 1, 1, tzinfo=timezone.utc)
        with self.assertRaisesRegex(ValueError, "name"):
            Event("  ", target)
        with self.assertRaisesRegex(ValueError, "timezone"):
            Event("Launch", datetime(2030, 1, 1))

    def test_remaining_seconds_rounds_up_and_rejects_past(self):
        event = Event(
            "Launch",
            datetime(2030, 1, 1, 0, 0, 2, 500000, tzinfo=timezone.utc),
        )
        self.assertEqual(
            event.remaining_seconds(datetime(2030, 1, 1, tzinfo=timezone.utc)),
            3,
        )
        with self.assertRaisesRegex(ValueError, "future"):
            event.remaining_seconds(datetime(2030, 1, 1, 0, 0, 3, tzinfo=timezone.utc))

    def test_timezone_conversion_and_daylight_saving_validation(self):
        event = Event.from_local_time(
            "Spring event", "2027-06-01 10:00:00", "America/Los_Angeles"
        )
        self.assertEqual(event.target.utcoffset().total_seconds(), -7 * 3600)
        self.assertEqual(
            event.target.astimezone(timezone.utc),
            datetime(2027, 6, 1, 17, tzinfo=timezone.utc),
        )
        with self.assertRaisesRegex(ValueError, "does not exist"):
            Event.from_local_time(
                "Missing hour", "2027-03-14 02:30:00", "America/New_York"
            )

    def test_utc_target_and_timezone_aware_input_keep_their_absolute_time(self):
        utc_event = Event.from_local_time(
            "UTC event", "2027-01-01 00:00:00", "UTC"
        )
        self.assertEqual(
            utc_event.target, datetime(2027, 1, 1, tzinfo=timezone.utc)
        )

        aware_event = Event.from_local_time(
            "Offset event", "2027-01-01 00:00:00-08:00", "UTC"
        )
        self.assertEqual(aware_event.target.utcoffset().total_seconds(), -8 * 3600)
        self.assertEqual(
            aware_event.target.astimezone(timezone.utc),
            datetime(2027, 1, 1, 8, tzinfo=timezone.utc),
        )

    def test_remaining_time_uses_absolute_instants_across_dst_transition(self):
        event = Event.from_local_time(
            "Spring event", "2027-03-14 03:00:00", "America/Los_Angeles"
        )
        now = datetime(2027, 3, 14, 1, 59, 30, tzinfo=ZoneInfo("America/Los_Angeles"))
        self.assertEqual(event.remaining_seconds(now), 30)

    def test_ambiguous_time_uses_first_occurrence(self):
        event = Event.from_local_time(
            "Fall event", "2027-11-07 01:30:00", "America/New_York"
        )
        self.assertEqual(event.target.fold, 0)
        self.assertEqual(event.target.tzinfo, ZoneInfo("America/New_York"))

    def test_unknown_timezone_and_invalid_datetime_are_reported(self):
        with self.assertRaisesRegex(ValueError, "Unknown timezone"):
            Event.from_local_time("Event", "2030-01-01", "Not/AZone")
        with self.assertRaisesRegex(ValueError, "ISO format"):
            Event.from_local_time("Event", "not a date", "UTC")


class CountdownTimerTests(unittest.TestCase):
    @patch("countdown.time.sleep")
    @patch("countdown.time.monotonic", side_effect=[100.0, 100.0, 100.1, 101.0])
    def test_progress_runner_reports_remaining_time_at_ten_fps(
        self, monotonic, sleep
    ):
        updates = []
        completed = CountdownTimer().run_with_updates(
            "1s", "Launch", lambda elapsed, remaining: updates.append(
                (elapsed, remaining)
            )
        )
        self.assertTrue(completed)
        self.assertEqual(
            [round(elapsed, 1) for elapsed, _remaining in updates],
            [0.0, 0.1, 1.0],
        )
        self.assertEqual([remaining for _elapsed, remaining in updates], [1, 1, 0])
        self.assertEqual(sleep.call_args_list[0].args, (0.1,))
        self.assertEqual(sleep.call_args_list[1].args, (0.1,))

    @patch("countdown.time.monotonic", return_value=100.0)
    def test_progress_callback_can_cancel_without_terminal_process(self, monotonic):
        self.assertFalse(
            CountdownTimer().run_with_updates(
                "10s", "Launch", lambda _elapsed, _remaining: False
            )
        )

    def test_runner_rejects_unparseable_duration(self):
        with self.assertRaisesRegex(ValueError, "positive countdown"):
            CountdownTimer().run_with_updates("tomorrow", "Launch", lambda *_: None)


if __name__ == "__main__":
    unittest.main()
