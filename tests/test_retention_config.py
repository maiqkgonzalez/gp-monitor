import pytest

import config_reader
from config_reader import MAX_RETENTION_DAYS, resolve_retention_days


def test_absent_field_means_never_purge():
    assert resolve_retention_days({}) is None


def test_null_field_means_never_purge():
    assert resolve_retention_days({"retention_days": None}) is None


@pytest.mark.parametrize(
    "value,expected",
    [
        (90, 90),
        ("90", 90),
        (" 90 ", 90),
        ("090", 90),
        (1, 1),
        ("1", 1),
        (MAX_RETENTION_DAYS, MAX_RETENTION_DAYS),
        (str(MAX_RETENTION_DAYS), MAX_RETENTION_DAYS),
    ],
)
def test_accepted_values_resolve_to_the_integer(value, expected):
    assert resolve_retention_days({"retention_days": value}) == expected


@pytest.mark.parametrize(
    "value",
    [
        # "-1" as a *string* fails the form check instead (a sign is not a
        # digit, RF-21): only integers can be out of range on the low end
        # without also failing the form check.
        0,
        "0",
        -1,
        MAX_RETENTION_DAYS + 1,
        str(MAX_RETENTION_DAYS + 1),
        1_000_000,
        "1000000",
    ],
)
def test_out_of_range_values_are_rejected_naming_the_cap(value):
    with pytest.raises(ValueError, match="retention_days") as exc_info:
        resolve_retention_days({"retention_days": value})
    assert str(MAX_RETENTION_DAYS) in str(exc_info.value)


@pytest.mark.parametrize(
    "value",
    [
        90.0,
        0.0,
        True,
        False,
        [],
        ["90"],
        {},
        {"days": 90},
        "",
        "   ",
        "90 days",
        "+90",
        "9o",
        "-90",
        "-1",
    ],
)
def test_malformed_values_are_rejected_naming_the_field(value):
    with pytest.raises(ValueError, match="retention_days"):
        resolve_retention_days({"retention_days": value})


def test_rejection_names_the_offending_value():
    with pytest.raises(ValueError, match="9o"):
        resolve_retention_days({"retention_days": "9o"})


def test_resolve_retention_days_never_logs(caplog):
    with caplog.at_level("DEBUG"):
        for value in (None, 90, "090", 0, 1_000_000, "1000000", 90.0, True, [], "9o"):
            try:
                resolve_retention_days({"retention_days": value})
            except ValueError:
                pass

    assert caplog.records == []


def test_startup_config_includes_resolved_retention_days(tmp_path, monkeypatch):
    monkeypatch.setattr(config_reader, "project_dir", lambda: tmp_path)
    monkeypatch.setattr(
        config_reader, "get_firewalls", lambda config: [{"name": "fw-test", "api_key": "k"}]
    )

    startup = config_reader.validate_startup_config({"retention_days": "90"})

    assert startup.retention_days == 90


def test_startup_config_retention_days_is_none_when_field_absent(tmp_path, monkeypatch):
    monkeypatch.setattr(config_reader, "project_dir", lambda: tmp_path)
    monkeypatch.setattr(
        config_reader, "get_firewalls", lambda config: [{"name": "fw-test", "api_key": "k"}]
    )

    startup = config_reader.validate_startup_config({})

    assert startup.retention_days is None


def test_startup_config_rejects_invalid_retention_days(tmp_path, monkeypatch):
    monkeypatch.setattr(config_reader, "project_dir", lambda: tmp_path)
    monkeypatch.setattr(
        config_reader, "get_firewalls", lambda config: [{"name": "fw-test", "api_key": "k"}]
    )

    with pytest.raises(ValueError, match="retention_days"):
        config_reader.validate_startup_config({"retention_days": 0})
