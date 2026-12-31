import unittest
from datetime import datetime, timezone
from unittest.mock import patch
from zoneinfo import ZoneInfo

from countdown import TermdownRunner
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
        with self.assertRaisesRegex(ValueError, "does not exist"):
            Event.from_local_time(
                "Missing hour", "2027-03-14 02:30:00", "America/New_York"
            )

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


class TermdownRunnerTests(unittest.TestCase):
    def test_default_runner_prefers_termdown_in_current_python_environment(self):
        with patch("countdown.sys.executable", "/venv/bin/python"), patch(
            "countdown.shutil.which", return_value="/venv/bin/termdown"
        ) as which:
            runner = TermdownRunner()
        self.assertEqual(runner.executable, "/venv/bin/termdown")
        which.assert_called_once_with("termdown", path="/venv/bin")

    @patch("countdown.subprocess.run")
    def test_zero_exit_means_natural_completion(self, run):
        run.return_value.returncode = 0
        self.assertTrue(TermdownRunner(executable="termdown").run("10", "Launch"))
        self.assertEqual(
            run.call_args.args[0],
            ["termdown", "--no-bell", "--title", "Launch", "10"],
        )
        self.assertFalse(run.call_args.kwargs["check"])

    @patch("countdown.subprocess.run")
    def test_nonzero_exit_does_not_start_celebration(self, run):
        run.return_value.returncode = 1
        self.assertFalse(TermdownRunner().run("10m", "Launch"))

    @patch("countdown.subprocess.run", side_effect=FileNotFoundError)
    def test_missing_termdown_has_install_guidance(self, run):
        with self.assertRaisesRegex(RuntimeError, "Install it"):
            TermdownRunner().run("10m", "Launch")

    @patch("countdown.subprocess.run")
    def test_unexpected_exit_status_is_an_error(self, run):
        run.return_value.returncode = 2
        with self.assertRaisesRegex(RuntimeError, "status 2"):
            TermdownRunner().run("10m", "Launch")

    @patch("countdown.time.sleep")
    @patch("countdown.time.monotonic", side_effect=[100.0, 100.0, 101.0])
    @patch("countdown.subprocess.Popen")
    def test_progress_runner_reports_remaining_time(
        self, popen, monotonic, sleep
    ):
        process = popen.return_value
        process.poll.side_effect = [None, 0, 0]
        updates = []
        completed = TermdownRunner().run_with_updates(
            "10s", "Launch", lambda elapsed, remaining: updates.append(
                (elapsed, remaining)
            )
        )
        self.assertTrue(completed)
        self.assertEqual(updates, [(0.0, 10), (1.0, 9)])
        process.terminate.assert_not_called()

    @patch("countdown.time.monotonic", return_value=100.0)
    @patch("countdown.subprocess.Popen")
    def test_progress_callback_can_cancel_and_reaps_termdown(
        self, popen, monotonic
    ):
        process = popen.return_value
        process.poll.return_value = None
        self.assertFalse(
            TermdownRunner().run_with_updates(
                "10s", "Launch", lambda _elapsed, _remaining: False
            )
        )
        process.terminate.assert_called_once()
        process.wait.assert_called_once_with(timeout=1)


if __name__ == "__main__":
    unittest.main()
