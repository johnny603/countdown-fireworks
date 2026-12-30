"""Command-line entry point for Midnight Fireworks."""

import argparse
import sys

from audio_view import AudioView, MPVAudioPlayer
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
        help="enable terminal-bell ticks and the event-completion chime",
    )
    parser.add_argument(
        "--music",
        action="store_true",
        help="enable configured background, countdown, and celebration music",
    )
    parser.add_argument(
        "--track",
        action="append",
        default=[],
        metavar="FILE",
        help="background music track (repeat to build the hourly queue)",
    )
    parser.add_argument(
        "--countdown-music",
        metavar="FILE",
        help="music to transition to when two hours remain",
    )
    parser.add_argument(
        "--celebration-music",
        metavar="FILE",
        help="music to play when the event begins",
    )
    parser.add_argument(
        "--chime",
        metavar="FILE",
        help="audio file to play as the event-completion chime",
    )
    parser.add_argument(
        "--volume",
        type=int,
        choices=range(101),
        default=70,
        metavar="0-100",
        help="music volume percentage (default: 70)",
    )
    parser.add_argument(
        "--mute",
        action="store_true",
        help="disable all music and sound, overriding --sound and --music",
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
            audio_view=_build_audio_view(args),
        )
        if duration is None and event is None:
            duration = "5m"
        completed = controller.run(
            event=event,
            duration=duration,
            sound=args.sound and not args.mute,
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


def _build_audio_view(args: argparse.Namespace) -> AudioView:
    music_enabled = not args.mute and (
        args.music
        or args.track
        or args.countdown_music
        or args.celebration_music
    )
    sound_enabled = not args.mute and args.sound
    chime = None if args.mute else args.chime
    needs_player = bool(
        not args.mute
        and (
            (
                music_enabled
                and (
                    args.track
                    or args.countdown_music
                    or args.celebration_music
                )
            )
            or chime
        )
    )
    player = effect_player = None
    if needs_player:
        try:
            player = MPVAudioPlayer()
            if chime and music_enabled:
                effect_player = MPVAudioPlayer()
        except RuntimeError:
            player = None
            effect_player = None
    return AudioView(
        player=player,
        effect_player=effect_player,
        tracks=args.track,
        countdown_track=args.countdown_music,
        celebration_track=args.celebration_music,
        chime=chime,
        music_enabled=music_enabled,
        sound_enabled=bool(sound_enabled),
        volume=args.volume,
    )


if __name__ == "__main__":
    raise SystemExit(main())
