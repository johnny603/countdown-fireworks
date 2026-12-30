"""Command-line entry point for Midnight Fireworks."""

import argparse
import sys

from controller import ApplicationController
from countdown import TermdownRunner
from event import Event
from terminal_view import TerminalView


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Count down to an event and celebrate with terminal fireworks."
    )
    countdown = parser.add_mutually_exclusive_group()
    countdown.add_argument(
        "--duration",
        help="termdown duration, for example 10m, 30s, or 2h",
    )
    countdown.add_argument(
        "--at",
        help="event date/time in ISO format, for example '2027-05-21 10:00:00'",
    )
    parser.add_argument(
        "legacy_duration",
        nargs="?",
        help="duration shorthand retained for compatibility, e.g. 10m",
    )
    parser.add_argument("--event", default="Countdown", help="event name")
    parser.add_argument(
        "--timezone",
        default="UTC",
        help="IANA timezone for a local --at datetime (default: UTC)",
    )
    parser.add_argument(
        "--sound",
        action="store_true",
        help="ring the terminal bell when the celebration starts",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.duration and args.legacy_duration:
        parser.error("Use either --duration or the positional duration, not both.")
    if args.at and args.legacy_duration:
        parser.error("A positional duration cannot be used with --at.")
    duration = args.duration or args.legacy_duration
    if args.at and duration:
        parser.error("Use either --at or a duration, not both.")
    try:
        event = (
            Event.from_local_time(args.event, args.at, args.timezone)
            if args.at
            else None
        )
        controller = ApplicationController(
            countdown_runner=TermdownRunner(),
            view=TerminalView(),
        )
        if duration is None and event is None:
            duration = "5m"
        completed = controller.run(
            event=event,
            duration=duration,
            sound=args.sound,
            event_name=args.event,
        )
        if not completed:
            print("Countdown canceled.", file=sys.stderr)
            return 1
    except (RuntimeError, ValueError, OSError) as exc:
        parser.error(str(exc))
    except KeyboardInterrupt:
        print("\nCountdown interrupted.", file=sys.stderr)
        return 130
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
