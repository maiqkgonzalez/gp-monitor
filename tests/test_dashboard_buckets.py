import pytest

from dashboard import bucket_start


# --- 10-minute interval: marks a few seconds apart share a bucket --------


def test_marks_a_few_seconds_apart_land_in_the_same_10_minute_bucket():
    assert bucket_start("2026-01-01 00:10:03", 10) == "2026-01-01 00:10"
    assert bucket_start("2026-01-01 00:10:57", 10) == "2026-01-01 00:10"


# --- 7-minute interval: the spec's own worked example (RF-17) -----------


def test_bucket_with_a_7_minute_interval():
    assert bucket_start("2026-01-01 00:10:30", 7) == "2026-01-01 00:07"
    assert bucket_start("2026-01-01 23:58:00", 7) == "2026-01-01 23:55"
    assert bucket_start("2026-01-01 00:00:00", 7) == "2026-01-01 00:00"


def test_last_bucket_of_the_day_is_shorter_and_the_offset_never_carries_over():
    """RF-17, RF-18: with a 7-minute interval the last bucket of the day
    starts at 23:55 and lasts 5 minutes; the next day starts over at
    00:00, with no carried-over offset."""
    assert bucket_start("2026-01-01 23:59:59", 7) == "2026-01-01 23:55"
    assert bucket_start("2026-01-02 00:00:00", 7) == "2026-01-02 00:00"
    assert bucket_start("2026-01-02 00:01:00", 7) == "2026-01-02 00:00"


def test_bucket_size_changes_with_the_configured_interval():
    assert bucket_start("2026-01-01 00:19:00", 10) == "2026-01-01 00:10"
    assert bucket_start("2026-01-01 00:19:00", 30) == "2026-01-01 00:00"


@pytest.mark.parametrize(
    "value",
    [
        "not-a-timestamp",
        "2026-01-01",
        "2026/01/01 00:00:00",
        "",
        None,
    ],
)
def test_malformed_timestamp_returns_none_without_raising(value):
    assert bucket_start(value, 10) is None


def test_a_pre_spec_003_local_time_row_is_treated_like_any_other():
    """RF-36: this layer never detects or special-cases a row written
    before spec 003's UTC switch -- if it parses, it buckets."""
    assert bucket_start("2026-01-01 23:58:00", 7) == "2026-01-01 23:55"
