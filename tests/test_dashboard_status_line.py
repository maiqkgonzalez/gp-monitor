from datetime import datetime, timezone

from dashboard import StatusLine, status_line

UTC = timezone.utc


def test_status_line_with_no_readings_yet():
    now = datetime(2026, 1, 1, 0, 0, 0, tzinfo=UTC)
    assert status_line(now, None, 5) == StatusLine("no readings yet", False, False)


def test_status_line_malformed_timestamp_is_treated_as_no_readings():
    now = datetime(2026, 1, 1, 0, 0, 0, tzinfo=UTC)
    assert status_line(now, "not-a-timestamp", 5) == StatusLine(
        "no readings yet", False, False
    )


def test_status_line_recent_reading_not_yet_due():
    now = datetime(2026, 1, 1, 0, 3, 0, tzinfo=UTC)
    assert status_line(now, "2026-01-01 00:00:00", 5) == StatusLine(
        "last read 3m ago (2026-01-01 00:00:00 UTC) · next in ~2m", True, False
    )


def test_status_line_overdue_reading_never_shows_a_negative_time():
    now = datetime(2026, 1, 1, 0, 8, 0, tzinfo=UTC)
    assert status_line(now, "2026-01-01 00:00:00", 5) == StatusLine(
        "last read 8m ago (2026-01-01 00:00:00 UTC) · next read overdue by 3m",
        True,
        True,
    )


def test_status_line_future_mark_is_read_as_now_not_a_negative_elapsed():
    now = datetime(2026, 1, 1, 0, 0, 0, tzinfo=UTC)
    result = status_line(now, "2026-01-01 00:05:00", 5)
    assert result.text.startswith("last read 0m ago")
    assert "overdue" not in result.text
    assert result.overdue is False


def test_status_line_hours_and_minutes_format():
    now = datetime(2026, 1, 1, 2, 5, 0, tzinfo=UTC)
    result = status_line(now, "2026-01-01 00:00:00", 5)
    assert result.text.startswith("last read 2h 5m ago")


def test_status_line_days_and_hours_format():
    now = datetime(2026, 1, 5, 3, 0, 0, tzinfo=UTC)
    result = status_line(now, "2026-01-01 00:00:00", 5)
    assert result.text.startswith("last read 4d 3h ago")


def test_status_line_shows_the_utc_marker_next_to_the_timestamp():
    now = datetime(2026, 1, 1, 0, 3, 0, tzinfo=UTC)
    result = status_line(now, "2026-01-01 00:00:00", 5)
    assert "2026-01-01 00:00:00 UTC" in result.text


def test_status_line_has_no_notion_of_status_it_just_formats_the_given_mark():
    """RF-33: the caller is the one that must pass get_latest_timestamp's
    result -- the mark of the most recent record of any status, not only
    `connected` -- status_line itself only ever sees a timestamp."""
    now = datetime(2026, 1, 1, 0, 3, 0, tzinfo=UTC)
    result = status_line(now, "2026-01-01 00:00:00", 5)
    assert result.has_data is True
