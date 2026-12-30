# Countdown Fireworks

A lightweight, terminal-based event countdown with animated ASCII fireworks. Built with Python and [`termdown`](https://github.com/trehn/termdown).

Turn any upcoming event into a celebration. Set a target date and time, watch the countdown in your terminal, and enjoy an animated fireworks display when the timer reaches zero.

## Features

- **Any event:** Count down to birthdays, graduations, holidays, launches, deadlines, anniversaries, and more.
- **Terminal-native:** Everything happens directly in your terminal.
- **Animated fireworks:** Colorful ASCII particle explosions using keyboard characters.
- **Lightweight:** Uses `termdown` for countdown timing and Python for the fireworks animation.
- **Customizable:** Choose your event name, date, and time.
- **No browser required:** No web server or graphical interface needed.

## Preview

```text
       *           .          +
              .        *
    +                 o
          *       .        +

       MIDNIGHT FIREWORKS

       HAPPY NEW YEAR!

    Your event has arrived!
```

*Actual fireworks are animated and use ANSI terminal colors.*

## Requirements

- macOS, Linux, or another compatible Unix-like terminal
- Python 3
- `pip`
- `termdown`
- A terminal with ANSI color support

## Installation

### 1. Clone the repository

```bash
git clone https://github.com/YOUR_USERNAME/midnight-fireworks.git

cd midnight-fireworks
```

### 2. Create a virtual environment

```bash
python3 -m venv ~/venvs/termdown
source ~/venvs/termdown/bin/activate
```

### 3. Install dependencies

```bash
python -m pip install --upgrade pip
python -m pip install termdown
```

## Usage

### Count down using a duration

```bash
python launch.py 10m
```

This starts a 10-minute countdown.

Other examples:

```bash
python launch.py 30s
python launch.py 2h
python launch.py 1d
```

### Count down to a specific event

The intended date-based interface is:

```bash
python launch.py --event "My Birthday" --at "2027-06-15 18:00:00"
```

Another example:

```bash
python launch.py --event "Graduation Day" --at "2027-05-21 10:00:00"
```

The countdown should calculate the remaining time from the target date and time, then launch the fireworks automatically when the event arrives.

**Note:** Date-based arguments require the date/time parsing functionality in `launch.py`; the initial duration-based launcher does not implement these arguments yet.

## Project Structure

```text
midnight-fireworks/
│
├── launch.py       # Countdown and event launcher
├── fireworks.py    # Terminal fireworks animation
├── README.md       # Project documentation
└── LICENSE         # Open-source license
```

## How It Works

1. The launcher receives an event duration or target date and time.
2. Python determines the countdown duration.
3. `termdown` handles the terminal countdown.
4. When the countdown completes, Python launches the fireworks engine.
5. The fireworks engine generates animated particle explosions using terminal characters.
6. The celebration continues until the user exits with `Ctrl + C`.

## Customization

Potential customization options include:

| Setting | Description |
|---|---|
| Event name | Display a custom event title |
| Target date | Set the event date |
| Target time | Set the exact event time |
| Firework colors | Customize ANSI color combinations |
| Particle characters | Change `*`, `+`, `o`, `x`, and `✦` |
| Animation speed | Control explosion timing |
| Celebration message | Customize the final message |

## Performance

The countdown and fireworks are separated into two stages:

- During the countdown, `termdown` handles timing.
- After the countdown, Python runs the terminal animation.

This avoids continuously rendering fireworks while waiting for an event.

## Troubleshooting

**Command not found: termdown**

Activate the virtual environment:

```bash
source ~/venvs/termdown/bin/activate
```

**Fireworks do not display colors**

Check whether your terminal supports ANSI escape sequences and color output.

**Countdown ends but fireworks do not start**

Check that `fireworks.py` is in the same directory as `launch.py` and that the launcher invokes the fireworks function after the countdown.

**Terminal animation looks distorted**

Resize the terminal window and try again.

## Future Improvements

- [ ] Support arbitrary event dates and times.
- [ ] Add event names to the countdown display.
- [ ] Add rocket launch animations.
- [ ] Implement gravity, velocity, and particle fading.
- [ ] Add multiple firework explosion patterns.
- [ ] Add a final ASCII celebration banner.
- [ ] Support configurable sound effects.
- [ ] Add timezone configuration.
- [ ] Add unit tests for countdown calculations.
- [ ] Optimize terminal rendering.

## Contributing

Contributions, suggestions, and improvements are welcome.

1. Fork the repository.
2. Create a feature branch.
3. Commit your changes.
4. Open a pull request.

## License

This project is open source. See `LICENSE` for details.
