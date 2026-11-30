"""Ride windows from the commute schedule.

Departure times are local wall-clock times. Candidates are built in the time
zone of ``now`` and compared as absolute instants, so daylight-saving changes
and day boundaries are handled by ``zoneinfo``. A wall-clock time that does not
exist on a spring-forward day resolves with the pre-transition offset (e.g.
02:30 becomes 03:30 local time).
"""

from __future__ import annotations

from datetime import UTC, datetime, time, timedelta

from .models import RideKind, RideWindow, Schedule

SEARCH_DAYS = 8


def _at(day: datetime, departure: time) -> datetime:
    return day.replace(
        hour=departure.hour, minute=departure.minute, second=0, microsecond=0, fold=0
    )


def next_departure(now: datetime, departure: time | None, schedule: Schedule) -> datetime | None:
    """Start of the next ride on a commute day that has not ended yet.

    A ride stays the current one until its end, so the outbound recommendation
    does not jump to the next day while riding.
    """
    if departure is None:
        return None
    now_utc = now.astimezone(UTC)
    for offset in range(SEARCH_DAYS):
        candidate = _at(now + timedelta(days=offset), departure)
        if candidate.isoweekday() not in schedule.commute_days:
            continue
        if candidate.astimezone(UTC) + schedule.duration > now_utc:
            return candidate
    return None


def window(kind: RideKind, start: datetime | None, schedule: Schedule) -> RideWindow:
    """Ride window for a start time (``None`` when no valid time exists)."""
    if start is None:
        return RideWindow(kind, None, None)
    start_utc = start.astimezone(UTC)
    tz = start.tzinfo
    return RideWindow(
        kind, start_utc.astimezone(tz), (start_utc + schedule.duration).astimezone(tz)
    )


def ride_windows(now: datetime, schedule: Schedule) -> tuple[RideWindow, RideWindow, RideWindow]:
    """Windows for riding now, the next outbound and the next return ride."""
    return (
        window(RideKind.NOW, now, schedule),
        window(RideKind.OUTBOUND, next_departure(now, schedule.outbound, schedule), schedule),
        window(RideKind.RETURN, next_departure(now, schedule.return_, schedule), schedule),
    )


def paired_return(outbound: RideWindow, schedule: Schedule) -> RideWindow:
    """Return ride belonging to an outbound ride (same day, else the next day).

    The reference implementation always used the same calendar day. Taking the
    next day when the return time is not after the departure supports night
    shifts and is identical for ordinary day commutes.
    """
    if outbound.start is None or schedule.return_ is None:
        return RideWindow(RideKind.RETURN, None, None)
    start = _at(outbound.start, schedule.return_)
    if start.astimezone(UTC) <= outbound.start.astimezone(UTC):
        start = _at(outbound.start + timedelta(days=1), schedule.return_)
    return window(RideKind.RETURN, start, schedule)
