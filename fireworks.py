"""Compatibility entry point for the terminal fireworks display."""

from firework_engine import FireworkEngine
from terminal_view import TerminalView


def fireworks(event_name: str = "Your event", sound: bool = False) -> None:
    """Run the terminal animation until interrupted."""
    TerminalView().animate(event_name, FireworkEngine(), sound=sound)


if __name__ == "__main__":
    fireworks()
