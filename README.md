# Countdown Fireworks

A lightweight, terminal-native event countdown that uses [`termdown`](https://github.com/trehn/termdown) for timing and celebrates with animated ASCII fireworks.

## Features

- Count down by duration or to an event's date and time.
- Display the event name in `termdown` and in the celebration banner.
- Schedule local times with IANA timezones and Python's `zoneinfo`.
- Animate rockets, gravity-driven particles, fading trails, and five explosion patterns.
- Use ANSI color when the terminal supports it; honor `NO_COLOR`.
- Optionally play background, countdown, and celebration music, with terminal-bell effects.
- Manage an active music queue from the terminal, including local tracks and streamed YouTube URLs.
- Restore cursor visibility when the animation exits or is interrupted.
- Keep the countdown engine and animation independent for testing.

## Requirements

- Python 3.10 or later
- `termdown` (installed as a required Python dependency)
- macOS built-in `afplay` for music; YouTube playback also needs optional `yt-dlp`
- A terminal that supports cursor movement for animation; ANSI colors are optional

## Installation

Install from a source checkout:

```bash
git clone https://github.com/johnny603/countdown-fireworks.git
cd countdown-fireworks
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install .
```

To enable YouTube audio, install the optional extra in the same environment:

```bash
python -m pip install '.[youtube]'
```

`termdown` is the countdown engine. `yt-dlp` is only used for YouTube audio;
local audio playback uses macOS's built-in `afplay`. On unsupported platforms,
countdowns and fireworks remain available without music playback. After
installation, use the `countdown-fireworks` command or `python launch.py`.

### Homebrew (planned)

Homebrew support is planned, but is not available until a formula is added to
the tap. Once that formula exists, the intended installation will be:

```bash
brew tap johnny603/tap
brew install countdown-fireworks
```

The formula should install the package and its required Python dependencies in
a Homebrew-managed virtual environment. For `termdown` 2.0.1, declare formula
resources for `termdown` and its dependency tree: `art`, `pillow`,
`python-dateutil`, and `python-dateutil`'s current transitive dependency
`tzdata`. Pin each resource and use verified upstream checksums rather than
resolving packages during installation. Refresh this resource list if the
formula selects different dependency versions.
`yt-dlp` is optional and should not be required by the base formula.

## Usage

Start a duration countdown (the positional form remains supported):

```bash
python launch.py --duration 10m
python launch.py 30s
python launch.py --duration 2h --event "Doors open"
```

With no arguments in an interactive terminal, `launch.py` opens the
configuration dashboard. In a non-interactive terminal it retains the
five-minute default countdown.

The dashboard uses single-key controls:

| Key | Action |
| --- | --- |
| `A` | Add an existing audio file or HTTPS YouTube URL |
| `D` | Delete the selected upcoming track |
| `Up` / `Down` | Select a queue track |
| `<` / `,` and `>` / `.` | Reorder the selected track |
| `S` / `M` / `B` / `F` | Toggle shuffle, music, sound effects, or fireworks |
| `K` / `W` | Toggle countdown ticking or fireworks sound |
| `V` | Adjust volume with Left/Right, `-`, `+`, or `=`; Enter saves, Escape cancels |
| `C` / `G` | Select/clear countdown or celebration music |
| `T` | Play the built-in macOS test sound |
| `E` | Edit event name, duration/date-time, and timezone |
| `Enter` | Preview settings; Enter again applies them and starts the countdown |
| `Escape` / `X` | Cancel settings changes (`Escape` also returns from preview) |
| `Q` | Quit the dashboard |

The dashboard starts with a five-minute `Countdown` event, music and sound
disabled, shuffle disabled, fireworks enabled, and volume at 70%. Event times
must be future ISO datetimes in the selected IANA timezone. The dashboard
validates settings before preview and again before launch.

Schedule an event in a timezone:

```bash
python launch.py \
  --event "Graduation Day" \
  --at "2027-05-21 10:00:00" \
  --timezone "America/Los_Angeles"
```

`--at` accepts an ISO-format datetime. If it has no UTC offset, it is interpreted in `--timezone` (UTC by default). If it includes an offset, that offset determines the instant. A nonexistent local time during a daylight-saving transition is rejected; an ambiguous time uses its first occurrence. Dates in the past are rejected.

Enable ticking/bell effects and configure a queue of hourly background tracks:

```bash
python launch.py --duration 3h --event "A small celebration" \
  --sound --music \
  --track music/first.ogg --track music/second.ogg \
  --countdown-music music/last-two-hours.ogg \
  --celebration-music music/celebration.ogg \
  --volume 65
```

Music tracks play in queue order and advance hourly without looping when the queue
is exhausted. At two hours remaining, the optional countdown track starts after
the configured 30-second transition; that track loops until the event completes.
`--sound` enables progressively
stronger terminal-bell ticks in the final ten seconds and an event-completion
chime. A chime file can be selected with `--chime FILE`; it plays alongside
configured celebration music. `--mute` overrides all audio options. Music is off
by default and reports playback problems without interrupting the countdown or
fireworks. Music uses `afplay`; YouTube downloads and queue preloads run in the
background. Validated audio is cached under `~/.cache/countdown-fireworks/youtube`
(or `$XDG_CACHE_HOME/countdown-fireworks/youtube`), retained between plays, and
pruned by age and size. Interactive queue controls report extraction, download,
and retry status without writing from the worker threads. Downloads are limited
to 500 MiB per track and a five-minute overall transfer time, with a 20-second
socket timeout and bounded retries. Terminal bells are only emitted to
interactive terminals.

When a countdown is running in an interactive terminal, queue controls accept
line commands without pausing countdown updates. The countdown title and queue
status show `Press S to open Settings | Q to Quit`; press `S` without Enter, or
type `settings` and press Enter, to open the existing settings dashboard. The
runtime aliases `configure`, `back`, and `x` also open it. If single-key input
is unavailable, type `S` and press Enter. `S` in the dashboard still toggles
shuffle; dashboard controls are separate from runtime commands. Review changes
on the preview screen and press Enter to apply them. From the dashboard, press
Escape, `X`, or `Q` to cancel changes and return to the active countdown. From
the preview, Escape returns to the dashboard and `Q`/`X` cancels. Returning does
not restart the countdown, reset its target, or replace its queue/playback state.
The countdown screen pauses writing while the dashboard is open, but elapsed
time continues and downloads remain active.

| Command | Shortcut | Action |
| --- | --- | --- |
| `add TRACK` | `a TRACK` | Add an existing local file or HTTPS YouTube URL |
| `remove N` | `d N` | Remove upcoming track N |
| `move N M` | `m N M` | Move upcoming track N to position M |
| `pause` / `resume` | `p` / `r` | Pause or resume the current track |
| `next` | `n` | Skip to the next regular queued track |
| `list` | `l` | Show current track, upcoming tracks, playback status, and volume |
| `shuffle on` / `shuffle off` | `s on` / `s off` | Choose random or sequential playback |
| `music on` / `music off` | `m on` / `m off` | Start or stop music playback |
| `settings` | `S` or `x` | Open runtime settings; confirm on the preview to apply |
| `configure` / `back` | - | Alternate commands to open runtime settings |
| `help` / `quit` | `h` / `?` / `q` | Show commands or cancel the countdown |

Runtime command names are case-insensitive. Type a command and press Enter;
Backspace edits a partially typed command.

`--shuffle` starts in shuffle mode. The queue visits regular tracks without
repeating them; new tracks can be added during playback. Celebration music is
kept separate from this queue and is only started after the countdown completes.
`--no-queue-interface` disables the live queue controls; non-interactive runs do
not prompt. Supplying any CLI arguments skips the configuration dashboard and
uses those CLI values. All existing options remain available, including
`--sound`, `--music`, `--track`, `--countdown-music`, `--celebration-music`, and
`--volume`.
`--no-fireworks` disables the celebration animation while preserving the
countdown and configured sound/music behavior.

For example:

```bash
python launch.py --duration 3h --music --shuffle \
  --track music/first.ogg \
  --track 'https://www.youtube.com/watch?v=VIDEO_ID' \
  --countdown-music music/last-two-hours.ogg \
  --celebration-music music/celebration.ogg
```

Replace `VIDEO_ID` with a YouTube video available to yt-dlp.

The backend plays local files supported by the installed macOS `afplay`/Core
Audio codecs (commonly AIFF, WAV, MP3, and M4A/AAC). For YouTube, yt-dlp selects
an audio-only M4A or other afplay-compatible format and downloads it without
transcoding; it does not require FFmpeg. Some videos may not offer a compatible
audio-only format and will report a playback error.

`afplay` accepts volume when a track starts but has no live volume adjustment or
seek/pause API. Pause and resume suspend and continue the player process; stopping
and skipping terminate it. A configured volume is applied to each newly started
track, but the existing gradual volume fade cannot be applied while a track is
already playing. Looping restarts a completed audio file. The dashboard's `T`
option plays macOS's built-in Glass sample at the configured volume to test the
output.

The fireworks continue until `Ctrl+C`. The previous duration shorthand (`python launch.py 10m`) and direct animation entry point (`python fireworks.py`) remain available.

## How It Works

1. `launch.py` parses the command-line options and builds an event when using `--at`.
2. `Event` validates the timezone-aware target and calculates whole seconds remaining.
3. `TermdownRunner` invokes `termdown` without a shell, passing the event title and remaining duration.
4. A normal `termdown` completion (exit status 0) starts the animation. Status 1 means the countdown was interrupted or quit; other nonzero statuses are reported as errors.
5. The terminal view displays the event banner and renders the fireworks until interrupted.

`termdown`'s normal countdown completion returns status 0 in its current implementation; its countdown quit/interruption path exits nonzero. The integration does not treat every process exit as a completed countdown.

## Architecture

The small set of modules follows MVC boundaries and dependency inversion without requiring a framework:

- **Models and business logic:** `event.py` handles event/time calculations; `firework_engine.py` contains rockets, particles, and interchangeable explosion patterns.
- **View:** `terminal_view.py` owns terminal dimensions, color, banner, and frame rendering.
- **Controller:** `controller.py` coordinates an injected countdown runner and view.
- **Audio view:** `audio_view.py` coordinates sequential or shuffled playback, transitions, and sound effects through an injected player; `AfplayPlayer` uses built-in macOS playback and yt-dlp for YouTube audio.
- **Queue model and view:** `music_queue.py` owns regular-track ordering, shuffle, and source validation; `queue_view.py` presents status and reads line-oriented commands without blocking countdown progress.
- **Launch configuration:** `app_config.py` validates dashboard and CLI settings; `dashboard_controller.py` handles setting changes and `dashboard_view.py` renders the interactive terminal dashboard.
- **Countdown adapter:** `countdown.py` defines the runner interface and the `termdown` subprocess implementation.
- **CLI:** `launch.py` parses options and wires the components.
- **Compatibility entry point:** `fireworks.py` keeps the original direct fireworks command.

New explosion styles can implement `ExplosionPattern.generate_particles` and be supplied to `FireworkEngine`. The animation uses elapsed time, limits active particles, reuses its terminal-sized buffer, and redraws only changed rows after the initial frame. Its configurable frame rate defaults to 25 FPS.

## Testing

Run the standard-library unit and integration-focused tests from the repository root:

```bash
python -m unittest discover -s tests -v
```

Tests cover event validation, timezone and daylight-saving behavior, countdown duration calculations, subprocess exit handling, audio queue rotation and exhaustion, mocked afplay/yt-dlp playback and background downloads, caching, progress, retries, preloading, pause/resume and process cleanup, volume transitions, final countdown sounds, celebration playback, orchestration, particle physics, rocket trajectories, patterns, rendering bounds, and color fallback. Tests do not wait for a live countdown, download YouTube media, or require audio hardware or an interactive terminal.

## Troubleshooting

**`termdown` was not found**

Activate the virtual environment and install the dependency:

```bash
source .venv/bin/activate
python -m pip install termdown
```

**The fireworks do not start after the countdown**

The application starts fireworks only after `termdown` returns status 0. Pressing `Q` or `Ctrl+C` during the countdown cancels the celebration.

**Music is unavailable**

Music playback is available on macOS through the built-in `afplay`; it is not
available on other platforms with this backend. Provide existing supported
audio files with `--track`, `--countdown-music`, or `--celebration-music`.
YouTube tracks additionally require yt-dlp in the active Python environment:

```bash
python -m pip install yt-dlp
```

Missing files, unavailable YouTube videos, network errors, and unsupported
formats are reported without stopping the countdown. YouTube audio is cached
only for the duration of playback.

**YouTube playback fails**

Check that yt-dlp is installed in the same Python environment used to launch
the app, that the video is available, and that the network can reach YouTube.
The application requests an audio-only format supported by `afplay`; it does
not transcode formats requiring FFmpeg.

**Pause or volume controls behave differently**

`afplay` cannot adjust volume or seek while a track is playing. Pause/resume
uses operating-system process signals, and volume changes take effect on the
next track. The two-hour countdown transition therefore switches tracks but
cannot fade the current track's volume.

**A target time is rejected**

Use an ISO date/time such as `2027-05-21 10:00:00`, provide the correct IANA name with `--timezone`, and ensure the target is in the future. Local wall times skipped by daylight-saving changes are invalid.

**Colors are missing**

Colors are disabled when output is not a TTY, when `NO_COLOR` is set, or when `TERM=dumb`. The animation remains readable without colors.

**The display is cramped**

Resize the terminal; the renderer respects the reported terminal dimensions.

## Contributing

Contributions and suggestions are welcome. Keep the application terminal-native, preserve `termdown` as the countdown engine, and add tests for behavior changes. Run the test command above before opening a pull request.

## License

This project is distributed under the MIT License; see [LICENSE](LICENSE).

## Future Improvements

- [x] Support arbitrary event dates and times.
- [x] Add event names to the countdown display.
- [x] Add rocket launch animations.
- [x] Implement gravity, velocity, and particle fading.
- [x] Add multiple firework explosion patterns.
- [x] Add a final ASCII celebration banner.
- [x] Support configurable sound effects.
- [x] Add timezone configuration.
- [x] Add unit tests for countdown calculations.
- [x] Optimize terminal rendering.
