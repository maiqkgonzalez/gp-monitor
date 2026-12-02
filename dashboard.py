"""Pure presentation logic for the web dashboard (RF-10, RF-12 to RF-14,
RF-17 to RF-20, RF-25, RF-33, RF-34). No sqlite3, no requests, no fastapi,
no logging: "now" and the configured interval always arrive as
parameters (principle 3 of the constitution), never read from the clock
or the configuration here."""

from datetime import datetime, timedelta, timezone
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


class ChartData(NamedTuple):
    buckets: list  # block start times, 'YYYY-MM-DD HH:MM', UTC
    series: list  # [{'firewall': str, 'values': [int | None, ...]}]


def firewall_series(rows, interval_minutes: int, names: list) -> ChartData:
    """Builds the chart series in two aggregation steps (RF-19, U-16) and
    leaves gaps as None, never zero (RF-20). `rows` is
    `[(timestamp, firewall, users), ...]` exactly as
    `db_reader.get_users_overtime` returns it: already `connected`-only
    and already bounded by the selected range. A row whose timestamp does
    not parse is skipped, not fatal (same tolerance as `bucket_start`)."""
    per_reading = {}  # (firewall, timestamp) -> sum of its gateways
    for timestamp, firewall, users in rows:
        if users is None:
            continue
        key = (firewall, timestamp)
        per_reading[key] = per_reading.get(key, 0) + users

    per_bucket = {}  # (firewall, bucket) -> maximum across readings
    for (firewall, timestamp), total in per_reading.items():
        bucket = bucket_start(timestamp, interval_minutes)
        if bucket is None:
            continue
        key = (firewall, bucket)
        per_bucket[key] = max(total, per_bucket.get(key, total))

    buckets = sorted({bucket for _firewall, bucket in per_bucket})
    series = [
        {
            "firewall": name,
            "values": [per_bucket.get((name, bucket)) for bucket in buckets],
        }
        for name in names
    ]
    return ChartData(buckets, series)


PRECEDENCE = ("error", "disconnected", "connected")  # most to least severe (RF-10)


def worst_status(statuses) -> str:
    """The most severe status present, in `PRECEDENCE` order (RF-10): a
    firewall with several gateways that disagree shows a problem instead
    of hiding it behind a gateway that did answer. "no_data" for an empty
    collection -- a firewall with no record at all."""
    for candidate in PRECEDENCE:
        if candidate in statuses:
            return candidate
    return "no_data"


def _index_card_sources(last_reading_rows, latest_connected_rows, max_rows):
    states = {}
    for firewall, _timestamp, status in last_reading_rows:
        states.setdefault(firewall, []).append(status)
    connected = {
        firewall: (timestamp, total)
        for firewall, timestamp, total in latest_connected_rows
    }
    maxima = {firewall: total for firewall, total in max_rows}
    return states, connected, maxima


def build_cards(names: list, last_reading_rows, latest_connected_rows, max_rows) -> list:
    """Builds one card per name, in that order (RF-9, RF-12 to RF-14,
    U-17, U-18). The three inputs come from unbounded-by-range reads:
    `last_reading_rows` is `[(firewall, timestamp, status), ...]` with
    records of any status (RF-10); `latest_connected_rows` is
    `[(firewall, timestamp, total), ...]`, the sum of gateways of each
    firewall's latest `connected` reading (RF-12, U-16); `max_rows` is
    `[(firewall, max_total), ...]`, the maximum of those per-reading sums
    (RF-12, U-17). A name absent from `last_reading_rows` has no record
    at all and gets "no_data" with every figure absent (RF-13); a name
    present there but absent from the other two never had a `connected`
    record and gets its state with every figure absent, not zero
    (RF-14)."""
    states, connected, maxima = _index_card_sources(
        last_reading_rows, latest_connected_rows, max_rows
    )
    cards = []
    for name in names:
        if name not in states:
            cards.append(
                {
                    "firewall": name,
                    "state": "no_data",
                    "sessions": None,
                    "sessions_at": None,
                    "max_sessions": None,
                }
            )
            continue
        sessions_at, sessions = connected.get(name, (None, None))
        cards.append(
            {
                "firewall": name,
                "state": worst_status(states[name]),
                "sessions": sessions,
                "sessions_at": sessions_at,
                "max_sessions": maxima.get(name),
            }
        )
    return cards


class StatusLine(NamedTuple):
    text: str  # English (principle 6 of the constitution)
    has_data: bool
    overdue: bool


def _parse_utc(timestamp_text) -> Optional[datetime]:
    """The history's fixed-width mark as an aware UTC instant, or None if
    it doesn't parse -- same tolerance as `_minutes_since_midnight`."""
    try:
        parsed = datetime.strptime(timestamp_text, "%Y-%m-%d %H:%M:%S")
    except (ValueError, TypeError):
        return None
    return parsed.replace(tzinfo=timezone.utc)


def _human(delta: timedelta) -> str:
    """A non-negative duration as '0m', '3m', '2h 5m' or '4d 3h': never
    more than two units, and minutes are dropped once the duration spans
    whole days."""
    total_minutes = int(delta.total_seconds() // 60)
    if total_minutes < 60:
        return f"{total_minutes}m"
    hours, minutes = divmod(total_minutes, 60)
    if hours < 24:
        return f"{hours}h {minutes}m"
    days, hours = divmod(hours, 24)
    return f"{days}d {hours}h"


def status_line(now: datetime, latest_timestamp, interval_minutes: int) -> StatusLine:
    """The "last read X ago · next in ~Y" line (RF-33, RF-34). `now` and
    `interval_minutes` always arrive as parameters (principle 3); the
    caller is the one that must pass the latest timestamp of records of
    *any* status (RF-33), not only `connected` -- this function has no
    notion of status at all. A mark in the future reads as "0m ago"
    instead of a negative duration; a reading already overdue says so
    instead of showing a negative time until the next one (RF-34)."""
    last = _parse_utc(latest_timestamp)
    if last is None:
        return StatusLine("no readings yet", has_data=False, overdue=False)

    elapsed = max(now - last, timedelta(0))
    remaining = (last + timedelta(minutes=interval_minutes)) - now
    stamp = f"{latest_timestamp} UTC"

    if remaining >= timedelta(0):
        return StatusLine(
            f"last read {_human(elapsed)} ago ({stamp}) · next in ~{_human(remaining)}",
            True,
            False,
        )
    return StatusLine(
        f"last read {_human(elapsed)} ago ({stamp}) · "
        f"next read overdue by {_human(-remaining)}",
        True,
        True,
    )
