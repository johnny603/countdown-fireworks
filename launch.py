"""Command-line entry point for Midnight Fireworks."""

import argparse
import sys
from collections.abc import Callable

from audio_view import AfplayPlayer, AudioView
from app_config import LaunchConfiguration, local_timezone_name
from controller import ApplicationController
from countdown import CountdownTimer
from event import Event
from dashboard_controller import DashboardController
from music_queue import TrackQueue
from queue_view import QueueTerminalView
from terminal_view import TerminalView


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Count down to an event and celebrate with terminal fireworks."
    )
    countdown = parser.add_mutually_exclusive_group()
    countdown.add_argument(
        "--duration",
        help="countdown duration, for example 10m, 30s, or 2h",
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
        help="IANA timezone for a local --at datetime (default: system local timezone)",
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
        metavar="TRACK",
        help="local audio file or HTTPS YouTube URL (repeat to build the queue)",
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
        "--shuffle",
        action="store_true",
        help="shuffle regular queued tracks without repeating them",
    )
    parser.add_argument(
        "--loop-playlist",
        action="store_true",
        help="restart the regular queue after the last track",
    )
    parser.add_argument(
        "--no-queue-interface",
        action="store_true",
        help="disable interactive queue commands (enabled automatically in a TTY)",
    )
    parser.add_argument(
        "--no-fireworks",
        action="store_true",
        help="skip the fireworks animation after countdown completion",
    )
    parser.add_argument(
        "--mute",
        action="store_true",
        help="disable all music and sound, overriding --sound and --music",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    arguments = list(sys.argv[1:] if argv is None else argv)
    if not arguments and _interactive_terminal():
        try:
            settings = DashboardController(test_audio=_test_audio).run()
            if settings is None:
                return 0
            return _run_configuration(settings, queue_interface=True)
        except KeyboardInterrupt:
            print("\nConfiguration canceled.", file=sys.stderr)
            return 130
        except (RuntimeError, ValueError, OSError) as exc:
            parser.error(str(exc))

    args = parser.parse_args(arguments)
    if args.duration and args.legacy_duration:
        parser.error("Use either --duration or the positional duration, not both.")
    if args.at and args.legacy_duration:
        parser.error("A positional duration cannot be used with --at.")
    duration = args.duration or args.legacy_duration
    if args.at and duration:
        parser.error("Use either --at or a duration, not both.")
    try:
        queue_interface = _queue_interface_enabled(args)
        settings = _configuration_from_args(args, queue_interface)
        return _run_configuration(
            settings,
            queue_interface=queue_interface,
            chime=None if args.mute else args.chime,
        )
    except (RuntimeError, ValueError, OSError) as exc:
        parser.error(str(exc))
    except KeyboardInterrupt:
        print("\nCountdown interrupted.", file=sys.stderr)
        return 130
    return 0


def _configuration_from_args(
    args: argparse.Namespace, queue_interface: bool = False
) -> LaunchConfiguration:
    """Translate legacy CLI values into the same model used by the dashboard."""
    duration = args.duration or args.legacy_duration or "5m"
    timezone = (
        local_timezone_name() if args.timezone is None else args.timezone
    )
    event_time = (
        Event.from_local_time(args.event, args.at, timezone).target
        if args.at
        else None
    )
    return LaunchConfiguration(
        event_name=args.event,
        duration=duration,
        at=event_time,
        timezone=timezone,
        sound_enabled=args.sound and not args.mute,
        music_enabled=(
            not args.mute
            and bool(
                args.music
                or args.track
                or args.countdown_music
                or args.celebration_music
                or queue_interface
            )
        ),
        shuffle_enabled=args.shuffle,
        playlist_loop=args.loop_playlist,
        fireworks_enabled=not args.no_fireworks,
        volume=args.volume,
        queue=TrackQueue(args.track, shuffle=args.shuffle),
        countdown_track=None if args.mute else args.countdown_music,
        celebration_track=None if args.mute else args.celebration_music,
        music_allowed=not args.mute,
    )


def _run_configuration(
    settings: LaunchConfiguration,
    queue_interface: bool,
    chime: str | None = None,
) -> int:
    event = settings.validate()
    sound_enabled = settings.sound_enabled
    terminal_view = TerminalView()
    audio = _build_configured_audio_view(
        settings,
        queue_interface=queue_interface,
        chime=chime,
        warning=terminal_view.set_status_message,
    )
    controller = ApplicationController(
        countdown_runner=CountdownTimer(),
        view=terminal_view,
        audio_view=audio,
        queue_view=QueueTerminalView(renderer=terminal_view)
        if queue_interface
        else None,
        fireworks_enabled=settings.fireworks_enabled,
        settings=settings,
        playlist_loop=settings.playlist_loop,
        settings_callback=(
            lambda current: DashboardController(
                settings=current,
                test_audio=_test_audio,
                return_on_escape=True,
            ).run()
            if queue_interface
            else None
        ),
    )
    completed = controller.run(
        event=event,
        duration=None if event else settings.duration,
        sound=sound_enabled,
        event_name=settings.event_name,
    )
    if not completed:
        print("Countdown canceled.", file=sys.stderr)
        return 1
    return 0


def _build_configured_audio_view(
    settings: LaunchConfiguration,
    queue_interface: bool,
    chime: str | None,
    warning: Callable[[str], None] | None = None,
) -> AudioView:
    music_enabled = settings.music_enabled
    sound_enabled = settings.sound_enabled
    needs_player = bool(
        (
            settings.music_allowed
            and (
                (music_enabled and (
                    settings.queue.tracks
                    or settings.countdown_track
                    or settings.celebration_track
                ))
                or queue_interface
            )
        )
        or chime
    )
    player = effect_player = None
    if needs_player:
        try:
            player = AfplayPlayer()
            if chime and music_enabled:
                effect_player = AfplayPlayer()
        except RuntimeError:
            player = None
            effect_player = None
    return AudioView(
        player=player,
        effect_player=effect_player,
        queue=settings.queue,
        countdown_track=settings.countdown_track,
        celebration_track=settings.celebration_track,
        chime=chime,
        music_enabled=music_enabled,
        sound_enabled=sound_enabled,
        volume=settings.volume,
        music_allowed=settings.music_allowed,
        warning=warning,
    )


def _test_audio(volume: int) -> None:
    player = AfplayPlayer()
    player.set_volume(volume)
    player.test_audio()


def _build_audio_view(args: argparse.Namespace) -> AudioView:
    queue_interface_enabled = _queue_interface_enabled(args)
    settings = _configuration_from_args(args, queue_interface_enabled)
    return _build_configured_audio_view(
        settings,
        queue_interface=queue_interface_enabled,
        chime=None if args.mute else args.chime,
    )


def _queue_interface_enabled(args: argparse.Namespace) -> bool:
    return not args.no_queue_interface and _interactive_terminal()


def _interactive_terminal() -> bool:
    return sys.stdin.isatty() and sys.stdout.isatty()


if __name__ == "__main__":
    raise SystemExit(main())
