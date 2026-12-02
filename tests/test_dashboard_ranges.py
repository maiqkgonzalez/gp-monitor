from datetime import datetime, timezone

import pytest

from dashboard import PRESETS, Window, custom_window, preset_window

FIXED_NOW = datetime(2026, 12, 2, 9, 0, 0, tzinfo=timezone.utc)


# --- preset_window: moving windows ending at "now" (RF-25, U-19) ---------


def test_preset_last_day_window():
    assert preset_window(FIXED_NOW, "last_day") == Window(
        "2026-12-01 09:00:00", "2026-12-02 09:00:00"
    )


def test_preset_last_7_days_window():
    assert preset_window(FIXED_NOW, "last_7_days") == Window(
        "2026-11-25 09:00:00", "2026-12-02 09:00:00"
    )


def test_preset_last_30_days_window():
    assert preset_window(FIXED_NOW, "last_30_days") == Window(
        "2026-11-02 09:00:00", "2026-12-02 09:00:00"
    )


@pytest.mark.parametrize("preset", list(PRESETS))
def test_preset_windows_never_end_in_the_future(preset):
    window = preset_window(FIXED_NOW, preset)
    assert window.end == "2026-12-02 09:00:00"


def test_preset_windows_shift_with_a_different_now():
    """decision 36 of the plan: each fetch recalculates the window from
    whatever 'now' it is given, never a value frozen at page load."""
    later = datetime(2026, 12, 3, 9, 0, 0, tzinfo=timezone.utc)
    assert preset_window(later, "last_day") == Window(
        "2026-12-02 09:00:00", "2026-12-03 09:00:00"
    )


def test_preset_unknown_name_raises_key_error():
    with pytest.raises(KeyError):
        preset_window(FIXED_NOW, "last_year")


# --- custom_window: full UTC calendar days (RF-25, RF-26, RF-35) ---------


def test_custom_window_spans_full_days_in_utc():
    assert custom_window("2026-11-01", "2026-11-03") == Window(
        "2026-11-01 00:00:00", "2026-11-03 23:59:59"
    )


def test_custom_window_same_start_and_end_day():
    assert custom_window("2026-11-01", "2026-11-01") == Window(
        "2026-11-01 00:00:00", "2026-11-01 23:59:59"
    )


def test_custom_window_start_after_end_is_rejected():
    with pytest.raises(ValueError):
        custom_window("2026-11-05", "2026-11-01")
