import os
import time
from datetime import datetime, timedelta, timezone

import pytest

import clock


def test_format_timestamp_fixed_instant():
    instant = datetime(2026, 1, 2, 3, 4, 5, tzinfo=timezone.utc)
    assert clock.format_timestamp(instant) == "2026-01-02 03:04:05"


def test_format_timestamp_another_fixed_instant():
    instant = datetime(2030, 12, 31, 23, 59, 59, tzinfo=timezone.utc)
    assert clock.format_timestamp(instant) == "2030-12-31 23:59:59"


def test_format_timestamp_has_no_zone_suffix():
    instant = datetime(2026, 7, 1, 0, 0, 0, tzinfo=timezone.utc)
    text = clock.format_timestamp(instant)
    assert "Z" not in text
    assert "+" not in text
    assert text == "2026-07-01 00:00:00"


def test_utc_now_returns_aware_utc_instant():
    now = clock.utc_now()
    assert now.tzinfo is not None
    assert now.utcoffset() == timedelta(0)


def test_format_timestamp_rejects_naive_instant():
    instant = datetime(2026, 1, 2, 3, 4, 5)
    with pytest.raises(ValueError):
        clock.format_timestamp(instant)


def test_format_timestamp_rejects_non_utc_zone():
    other_zone = timezone(timedelta(hours=-5))
    instant = datetime(2026, 1, 2, 3, 4, 5, tzinfo=other_zone)
    with pytest.raises(ValueError):
        clock.format_timestamp(instant)


def test_format_timestamp_has_no_default_argument():
    with pytest.raises(TypeError):
        clock.format_timestamp()


@pytest.mark.skipif(not hasattr(time, "tzset"), reason="platform has no tzset")
def test_format_timestamp_does_not_depend_on_process_timezone():
    original_tz = os.environ.get("TZ")
    os.environ["TZ"] = "America/Argentina/Buenos_Aires"
    time.tzset()
    try:
        instant = datetime(2026, 6, 15, 12, 0, 0, tzinfo=timezone.utc)
        assert clock.format_timestamp(instant) == "2026-06-15 12:00:00"
    finally:
        if original_tz is None:
            os.environ.pop("TZ", None)
        else:
            os.environ["TZ"] = original_tz
        time.tzset()
