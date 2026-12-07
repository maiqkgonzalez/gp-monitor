import pytest

import config_reader
from config_reader import (
    DEFAULT_WEB_HOST,
    DEFAULT_WEB_PORT,
    IntervalSetting,
    WebConfig,
    firewall_names,
    resolve_web_host,
    resolve_web_port,
    validate_web_config,
)


def _get_firewalls_must_not_be_called(config):
    raise AssertionError("get_firewalls must never be called from the web process")


# --- firewall_names: the normal case (RF-25) ------------------------------


def test_firewall_names_returns_names_alphabetically():
    config = {"firewalls": [{"name": "fw-b"}, {"name": "fw-a"}]}
    assert firewall_names(config) == ["fw-a", "fw-b"]


def test_firewall_names_sorts_case_insensitively():
    config = {"firewalls": [{"name": "beta"}, {"name": "Alpha"}]}
    assert firewall_names(config) == ["Alpha", "beta"]


def test_firewall_names_does_not_reject_a_firewall_without_host_or_api_key_env():
    config = {"firewalls": [{"name": "fw-test"}]}
    assert firewall_names(config) == ["fw-test"]


# --- firewall_names: rejections (RF-5) ------------------------------------


@pytest.mark.parametrize(
    "config",
    [
        {},  # 'firewalls' absent
        {"firewalls": None},
        {"firewalls": "fw-test"},  # not a list
        {"firewalls": {}},  # not a list
        {"firewalls": []},  # empty list
    ],
)
def test_firewall_names_rejects_an_unusable_list(config):
    with pytest.raises(ValueError, match="firewalls"):
        firewall_names(config)


def test_firewall_names_rejects_an_entry_that_is_not_a_mapping():
    config = {"firewalls": ["fw-test"]}
    with pytest.raises(ValueError, match="must be a mapping"):
        firewall_names(config)


def test_firewall_names_rejects_a_missing_name():
    config = {"firewalls": [{"host": "fw-test.example"}]}
    with pytest.raises(ValueError, match="'name'"):
        firewall_names(config)


@pytest.mark.parametrize(
    "name",
    [42, None, ["a", "b"], "", "   "],
)
def test_firewall_names_rejects_a_name_that_is_not_a_non_empty_string(name):
    config = {"firewalls": [{"name": name}]}
    with pytest.raises(ValueError, match="'name'"):
        firewall_names(config)


def test_firewall_names_rejects_duplicate_names():
    config = {"firewalls": [{"name": "fw-test"}, {"name": "fw-test"}]}
    with pytest.raises(ValueError, match="duplicate"):
        firewall_names(config)


def test_firewall_names_rejection_names_the_offending_value():
    with pytest.raises(ValueError, match="42"):
        firewall_names({"firewalls": [{"name": 42}]})


# --- resolve_web_host (RF-8) ----------------------------------------------


def test_resolve_web_host_defaults_to_loopback():
    assert resolve_web_host({}) == DEFAULT_WEB_HOST
    assert resolve_web_host({"web_host": None}) == DEFAULT_WEB_HOST


def test_resolve_web_host_accepts_a_configured_value():
    assert resolve_web_host({"web_host": "0.0.0.0"}) == "0.0.0.0"


@pytest.mark.parametrize("value", [42, True, [], {}, "", "   "])
def test_resolve_web_host_rejects_non_string_or_empty_value(value):
    with pytest.raises(ValueError, match="web_host"):
        resolve_web_host({"web_host": value})


# --- resolve_web_port (RF-8, decision 38) ---------------------------------


def test_resolve_web_port_defaults_to_8501():
    assert resolve_web_port({}) == DEFAULT_WEB_PORT
    assert resolve_web_port({"web_port": None}) == DEFAULT_WEB_PORT


@pytest.mark.parametrize(
    "value,expected",
    [
        (9000, 9000),
        ("9000", 9000),
        (" 09000 ", 9000),
        (1, 1),
        (65535, 65535),
        ("1", 1),
        ("65535", 65535),
    ],
)
def test_resolve_web_port_accepted_values_resolve_to_the_integer(value, expected):
    assert resolve_web_port({"web_port": value}) == expected


@pytest.mark.parametrize(
    "value",
    [
        0,
        "0",
        -1,
        65536,
        "65536",
        9000.0,
        True,
        False,
        [],
        {},
        "",
        "   ",
        "9000 ports",
        "+9000",
        "9o00",
        "-9000",
    ],
)
def test_resolve_web_port_rejects_invalid_values(value):
    with pytest.raises(ValueError, match="web_port"):
        resolve_web_port({"web_port": value})


def test_resolve_web_port_rejection_names_the_offending_value():
    with pytest.raises(ValueError, match="9o00"):
        resolve_web_port({"web_port": "9o00"})


# --- validate_web_config: the single validation phase (RF-2, RF-4, RF-5) --


def test_validate_web_config_does_not_call_get_firewalls(monkeypatch):
    monkeypatch.setattr(
        config_reader, "get_firewalls", _get_firewalls_must_not_be_called
    )

    web = validate_web_config({"firewalls": [{"name": "fw-test"}]})

    assert web.firewall_names == ["fw-test"]


def test_validate_web_config_ignores_invalid_retention_log_path_and_verify(monkeypatch):
    monkeypatch.setattr(
        config_reader, "get_firewalls", _get_firewalls_must_not_be_called
    )
    config = {
        "firewalls": [{"name": "fw-test"}],
        "retention_days": "not-a-number",
        "log_path": 123,
        "verify": "not-a-recognized-form",
    }

    web = validate_web_config(config)

    assert web.firewall_names == ["fw-test"]


def test_validate_web_config_returns_host_port_names_and_interval(monkeypatch):
    monkeypatch.setattr(
        config_reader, "get_firewalls", _get_firewalls_must_not_be_called
    )
    config = {
        "firewalls": [{"name": "fw-a"}, {"name": "fw-b"}],
        "web_host": "0.0.0.0",
        "web_port": "9000",
        "interval": 10,
    }

    web = validate_web_config(config)

    assert web == WebConfig(
        host="0.0.0.0",
        port=9000,
        firewall_names=["fw-a", "fw-b"],
        interval=IntervalSetting(10, None),
    )


def test_validate_web_config_sorts_names_case_insensitively(monkeypatch):
    monkeypatch.setattr(
        config_reader, "get_firewalls", _get_firewalls_must_not_be_called
    )
    config = {"firewalls": [{"name": "beta"}, {"name": "Alpha"}]}

    web = validate_web_config(config)

    assert web.firewall_names == ["Alpha", "beta"]


def test_validate_web_config_rejects_an_invalid_firewall_list(monkeypatch):
    monkeypatch.setattr(
        config_reader, "get_firewalls", _get_firewalls_must_not_be_called
    )

    with pytest.raises(ValueError, match="firewalls"):
        validate_web_config({"firewalls": []})


def test_validate_web_config_rejects_an_invalid_web_port(monkeypatch):
    monkeypatch.setattr(
        config_reader, "get_firewalls", _get_firewalls_must_not_be_called
    )

    with pytest.raises(ValueError, match="web_port"):
        validate_web_config({"firewalls": [{"name": "fw-test"}], "web_port": -1})
