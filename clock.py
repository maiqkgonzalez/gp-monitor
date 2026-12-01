"""The only module that reads the system clock (spec 003, RF-1, RF-2, RF-4)."""

from datetime import datetime, timedelta, timezone


def utc_now() -> datetime:
    """The single place the project reads the real clock. Returns an aware
    instant in UTC."""
    return datetime.now(timezone.utc)


def format_timestamp(instant: datetime) -> str:
    """Pure. Formats an aware UTC instant as the history's timestamp text,
    'YYYY-MM-DD HH:MM:SS', with no zone suffix. Requires an aware instant in
    UTC and never converts zones: a naive instant or one in another zone
    raises ValueError instead of being silently converted."""
    if instant.tzinfo is None or instant.utcoffset() != timedelta(0):
        raise ValueError("format_timestamp requires an aware UTC datetime")
    return instant.strftime("%Y-%m-%d %H:%M:%S")
