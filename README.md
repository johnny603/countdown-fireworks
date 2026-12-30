# Countdown Fireworks

A lightweight, terminal-native event countdown that uses [`termdown`](https://github.com/trehn/termdown) for timing and celebrates with animated ASCII fireworks.

## Features

- Count down by duration or to an event's date and time.
- Display the event name in `termdown` and in the celebration banner.
- Schedule local times with IANA timezones and Python's `zoneinfo`.
- Animate rockets, gravity-driven particles, fading trails, and five explosion patterns.
- Use ANSI color when the terminal supports it; honor `NO_COLOR`.
- Optionally ring the terminal bell when the fireworks begin.
- Restore cursor visibility when the animation exits or is interrupted.
- Keep the countdown engine and animation independent for testing.

## Requirements

- Python 3.10 or later
- `termdown`
- A terminal that supports cursor movement for animation; ANSI colors are optional

## Installation

```bash
git clone https://github.com/johnny603/countdown-fireworks.git
cd countdown-fireworks
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install termdown
```

No third-party Python package is needed for the fireworks engine or tests.

## Usage

Start a duration countdown (the positional form remains supported):

```bash
python launch.py --duration 10m
python launch.py 30s
python launch.py --duration 2h --event "Doors open"
```

With no arguments, the application counts down for five minutes.

Schedule an event in a timezone:

```bash
python launch.py \
  --event "Graduation Day" \
  --at "2027-05-21 10:00:00" \
  --timezone "America/Los_Angeles"
```

`--at` accepts an ISO-format datetime. If it has no UTC offset, it is interpreted in `--timezone` (UTC by default). If it includes an offset, that offset determines the instant. A nonexistent local time during a daylight-saving transition is rejected; an ambiguous time uses its first occurrence. Dates in the past are rejected.

Enable the terminal bell for the beginning of the celebration:

```bash
python launch.py --duration 10s --event "A small celebration" --sound
```

Sound is off by default and uses only the terminal bell; environments that are not interactive do not receive a bell.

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
- **Countdown adapter:** `countdown.py` defines the runner interface and the `termdown` subprocess implementation.
- **CLI:** `launch.py` parses options and wires the components.
- **Compatibility entry point:** `fireworks.py` keeps the original direct fireworks command.

New explosion styles can implement `ExplosionPattern.generate_particles` and be supplied to `FireworkEngine`. The animation uses elapsed time, limits active particles, reuses its terminal-sized buffer, and redraws only changed rows after the initial frame. Its configurable frame rate defaults to 25 FPS.

## Testing

Run the standard-library unit and integration-focused tests from the repository root:

```bash
python -m unittest discover -s tests -v
```

Tests cover event validation, timezone and daylight-saving behavior, countdown duration calculations, subprocess exit handling, orchestration, particle physics, rocket trajectories, patterns, rendering bounds, and color fallback. They do not wait for a live countdown or require an interactive terminal.

## Troubleshooting

**`termdown` was not found**

Activate the virtual environment and install the dependency:

```bash
source .venv/bin/activate
python -m pip install termdown
```

**The fireworks do not start after the countdown**

The application starts fireworks only after `termdown` returns status 0. Pressing `Q` or `Ctrl+C` during the countdown cancels the celebration.

**A target time is rejected**

Use an ISO date/time such as `2027-05-21 10:00:00`, provide the correct IANA name with `--timezone`, and ensure the target is in the future. Local wall times skipped by daylight-saving changes are invalid.

**Colors are missing**

Colors are disabled when output is not a TTY, when `NO_COLOR` is set, or when `TERM=dumb`. The animation remains readable without colors.

**The display is cramped**

Resize the terminal; the renderer respects the reported terminal dimensions.

## Contributing

Contributions and suggestions are welcome. Keep the application terminal-native, preserve `termdown` as the countdown engine, and add tests for behavior changes. Run the test command above before opening a pull request.

## License

This checkout does not contain a `LICENSE` file, so redistribution and licensing terms have not been specified.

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
