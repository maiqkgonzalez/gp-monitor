"""Pure presentation logic for the web dashboard (RF-10, RF-12 to RF-14,
RF-17 to RF-20, RF-25, RF-33, RF-34). No sqlite3, no requests, no fastapi,
no logging: "now" and the configured interval always arrive as
parameters (principle 3 of the constitution), never read from the clock
or the configuration here."""

from datetime import datetime, timedelta
from typing import NamedTuple, Optional

import clock

PRESETS = {"last_day": 1, "last_7_days": 7, "last_30_days": 30}  # U-19


class Window(NamedTuple):
    start: str  # 'YYYY-MM-DD HH:MM:SS', UTC
    end: str


def preset_window(now: datetime, preset: str) -> Window:
    """A moving window ending at `now` (RF-25, U-19): the preset's number
    of days back from `now`, to `now` itself, so the window never reaches
    into the future. Raises KeyError for an unknown preset name; the
    caller translates that into its own rejection (RF-26)."""
    days = PRESETS[preset]
    return Window(
        clock.format_timestamp(now - timedelta(days=days)),
        clock.format_timestamp(now),
    )


def custom_window(start_date: str, end_date: str) -> Window:
    """A full UTC calendar day range (RF-25, RF-35), from the start of
    `start_date` to the end of `end_date`. Raises ValueError when the
    start is after the end (RF-26); the 'YYYY-MM-DD' format is directly
    comparable as text, so no parsing is needed for that check."""
    if start_date > end_date:
        raise ValueError("custom range start is after its end")
    return Window(f"{start_date} 00:00:00", f"{end_date} 23:59:59")


def _minutes_since_midnight(timestamp_text) -> Optional[int]:
    """Minutes since 00:00:00 of the same day, or None if `timestamp_text`
    is not the history's own fixed-width format (decision 9 of the plan:
    a row written by hand, or from before this format, never breaks the
    view -- same tolerance the spec 003 purge already has)."""
    try:
        parsed = datetime.strptime(timestamp_text, "%Y-%m-%d %H:%M:%S")
    except (ValueError, TypeError):
        return None
    return parsed.hour * 60 + parsed.minute


def bucket_start(timestamp_text, interval_minutes: int) -> Optional[str]:
    """The start of the time block `timestamp_text` falls into, anchored
    to UTC midnight of its own day (RF-17, decision 24 of the spec): the
    block starts at the largest multiple of `interval_minutes` not after
    the mark's minutes-since-midnight. When `interval_minutes` does not
    divide 1440 evenly, the day's last block is shorter and the next day
    starts over at 00:00 -- the offset never carries over (RF-18).
    Returns None, never raising, for a mark that is not the history's
    fixed-width format (RF-36: no detection of pre-spec-003 rows either,
    they bucket like any other mark that still parses)."""
    minutes = _minutes_since_midnight(timestamp_text)
    if minutes is None:
        return None
    start = (minutes // interval_minutes) * interval_minutes
    date_part = timestamp_text.split(" ")[0]
    return f"{date_part} {start // 60:02d}:{start % 60:02d}"
