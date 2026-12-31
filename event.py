"""Event and countdown domain models."""

from dataclasses import dataclass
from datetime import datetime, timezone
from math import ceil
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError


@dataclass(frozen=True)
class Event:
    """A named event scheduled for an aware datetime."""

    name: str
    target: datetime

    def __post_init__(self) -> None:
        if not self.name.strip():
            raise ValueError("Event name must not be empty.")
        if self.target.tzinfo is None or self.target.utcoffset() is None:
            raise ValueError("Event target must include a timezone.")

    @classmethod
    def from_local_time(
        cls, name: str, value: str, timezone_name: str
    ) -> "Event":
        """Parse an ISO datetime in an IANA timezone when it has no offset."""
        try:
            zone = ZoneInfo(timezone_name)
        except ZoneInfoNotFoundError as exc:
            raise ValueError(f"Unknown timezone: {timezone_name}") from exc

        try:
            target = datetime.fromisoformat(value)
        except ValueError as exc:
            raise ValueError(
                "Date/time must use ISO format, such as '2027-05-21 10:00:00'."
            ) from exc

        if target.tzinfo is None:
            first = target.replace(tzinfo=zone, fold=0)
            if first.astimezone(timezone.utc).astimezone(zone).replace(
                tzinfo=None
            ) != target:
                raise ValueError(
                    f"{value!r} does not exist in timezone {timezone_name} "
                    "because of a daylight-saving transition."
                )
            # An ambiguous local time uses its first occurrence (fold=0).
            target = first
        return cls(name=name, target=target)

    def remaining_seconds(self, now: datetime) -> int:
        """Return whole seconds remaining, rounding up for the countdown."""
        if now.tzinfo is None or now.utcoffset() is None:
            raise ValueError("Current time must include a timezone.")
        remaining = (
            self.target.astimezone(timezone.utc)
            - now.astimezone(timezone.utc)
        ).total_seconds()
        if remaining <= 0:
            raise ValueError("The event date and time must be in the future.")
        return ceil(remaining)
