import logging
import os
import time

import pytest

import main


def _record(level, message, created):
    record = logging.LogRecord(
        name="test",
        level=level,
        pathname=__file__,
        lineno=1,
        msg=message,
        args=None,
        exc_info=None,
    )
    record.created = created
    return record


def test_formatter_converter_is_gmtime():
    formatter = main.build_log_formatter()
    assert formatter.converter is time.gmtime


def test_formatted_line_keeps_the_literal_utc_marker_level_and_message():
    formatter = main.build_log_formatter()
    text = formatter.format(_record(logging.WARNING, "something happened", 0))

    assert "UTC [WARNING] something happened" in text


@pytest.mark.skipif(not hasattr(time, "tzset"), reason="platform has no tzset")
def test_formatted_line_uses_utc_time_not_the_process_local_time():
    original_tz = os.environ.get("TZ")
    os.environ["TZ"] = "America/Argentina/Buenos_Aires"  # UTC-3, no DST
    time.tzset()
    try:
        formatter = main.build_log_formatter()
        known_instant = 1735700645  # an arbitrary, fixed Unix timestamp
        text = formatter.format(_record(logging.INFO, "hello", known_instant))

        utc_time_text = time.strftime("%Y-%m-%d %H:%M:%S", time.gmtime(known_instant))
        local_time_text = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(known_instant))
    finally:
        if original_tz is None:
            os.environ.pop("TZ", None)
        else:
            os.environ["TZ"] = original_tz
        time.tzset()

    assert local_time_text != utc_time_text  # otherwise this test proves nothing
    assert utc_time_text in text
    assert local_time_text not in text
