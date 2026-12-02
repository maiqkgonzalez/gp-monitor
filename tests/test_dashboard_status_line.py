from datetime import datetime, timezone

from dashboard import StatusLine, status_line

UTC = timezone.utc


def test_status_line_with_no_readings_yet():
    now = datetime(2026, 1, 1, 0, 0, 0, tzinfo=UTC)
    assert status_line(now, None) == StatusLine("no readings yet", False)


def test_status_line_malformed_timestamp_is_treated_as_no_readings():
    now = datetime(2026, 1, 1, 0, 0, 0, tzinfo=UTC)
    assert status_line(now, "not-a-timestamp") == StatusLine("no readings yet", False)


def test_status_line_minutes_format():
    now = datetime(2026, 1, 1, 0, 3, 0, tzinfo=UTC)
    assert status_line(now, "2026-01-01 00:00:00") == StatusLine(
        "last read: 3 min ago", True
    )


def test_status_line_future_mark_is_read_as_zero_not_a_negative_elapsed():
    now = datetime(2026, 1, 1, 0, 0, 0, tzinfo=UTC)
    result = status_line(now, "2026-01-01 00:05:00")
    assert result == StatusLine("last read: 0 min ago", True)


def test_status_line_hours_and_minutes_format():
    now = datetime(2026, 1, 1, 2, 5, 0, tzinfo=UTC)
    result = status_line(now, "2026-01-01 00:00:00")
    assert result.text == "last read: 2 h 5 min ago"


def test_status_line_days_and_hours_format():
    now = datetime(2026, 1, 5, 3, 0, 0, tzinfo=UTC)
    result = status_line(now, "2026-01-01 00:00:00")
    assert result.text == "last read: 4 d 3 h ago"


def test_status_line_never_mentions_the_next_reading():
    """U-24: the 'next reading' figure and any wording about it is gone
    for good, not just for the overdue case."""
    now = datetime(2026, 1, 1, 0, 8, 0, tzinfo=UTC)
    result = status_line(now, "2026-01-01 00:00:00")
    assert "next" not in result.text


def test_status_line_has_no_notion_of_status_it_just_formats_the_given_mark():
    """RF-33: the caller is the one that must pass get_latest_timestamp's
    result -- the mark of the most recent record of any status, not only
    `connected` -- status_line itself only ever sees a timestamp."""
    now = datetime(2026, 1, 1, 0, 3, 0, tzinfo=UTC)
    result = status_line(now, "2026-01-01 00:00:00")
    assert result.has_data is True
