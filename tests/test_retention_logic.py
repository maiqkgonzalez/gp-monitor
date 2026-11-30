from datetime import datetime, timedelta, timezone

import pytest

import retention

FIXED_NOW = datetime(2026, 6, 15, 12, 0, 0, tzinfo=timezone.utc)


@pytest.mark.parametrize(
    "retention_days,expected",
    [
        (1, "2026-06-14 12:00:00"),
        (90, "2026-03-17 12:00:00"),
        (36500, "1926-07-10 12:00:00"),
    ],
)
def test_cutoff_is_a_moving_24_hour_window_back_from_now(retention_days, expected):
    assert retention.cutoff(FIXED_NOW, retention_days) == expected


def test_cutoff_returns_text_not_a_datetime():
    assert isinstance(retention.cutoff(FIXED_NOW, 1), str)


def test_cutoff_uses_the_same_fixed_width_format_as_the_history():
    text = retention.cutoff(FIXED_NOW, 1)
    assert text == "2026-06-14 12:00:00"
    datetime.strptime(text, "%Y-%m-%d %H:%M:%S")  # does not raise


def test_should_purge_with_no_previous_attempt_is_true():
    assert retention.should_purge(FIXED_NOW, None) is True


def test_should_purge_just_under_24_hours_is_false():
    last_attempt = FIXED_NOW - timedelta(hours=23, minutes=59)
    assert retention.should_purge(FIXED_NOW, last_attempt) is False


def test_should_purge_at_exactly_24_hours_is_true():
    last_attempt = FIXED_NOW - timedelta(hours=24)
    assert retention.should_purge(FIXED_NOW, last_attempt) is True


def test_should_purge_more_than_24_hours_is_true():
    last_attempt = FIXED_NOW - timedelta(hours=25)
    assert retention.should_purge(FIXED_NOW, last_attempt) is True


def test_should_purge_does_not_read_the_real_clock():
    """A `now`/`last_attempt` pair far from the actual wall-clock time
    proves nothing inside the function reads the real clock."""
    far_future = datetime(2099, 1, 1, tzinfo=timezone.utc)
    assert retention.should_purge(far_future, far_future - timedelta(hours=1)) is False
    assert retention.should_purge(far_future, far_future - timedelta(hours=24)) is True
