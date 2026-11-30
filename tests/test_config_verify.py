import logging
import os

import pytest

import config_reader


# --- Valid forms (RF-6, RF-7, RF-8, RF-9) ---------------------------------


def test_verify_absent_defaults_to_true():
    assert config_reader.resolve_verify({"name": "fw-test"}) is True


def test_verify_explicit_null_defaults_to_true():
    assert config_reader.resolve_verify({"name": "fw-test", "verify": None}) is True


def test_verify_true_boolean_is_kept():
    assert config_reader.resolve_verify({"name": "fw-test", "verify": True}) is True


def test_verify_false_boolean_is_kept():
    assert config_reader.resolve_verify({"name": "fw-test", "verify": False}) is False


def test_verify_ca_path_to_existing_readable_file_is_kept(tmp_path):
    ca_file = tmp_path / "ca.pem"
    ca_file.write_text("fake-ca")

    result = config_reader.resolve_verify({"name": "fw-test", "verify": str(ca_file)})

    assert result == str(ca_file)


# --- Rejections (RF-11) ----------------------------------------------------


def test_verify_empty_string_is_rejected():
    with pytest.raises(ValueError):
        config_reader.resolve_verify({"name": "fw-test", "verify": ""})


def test_verify_whitespace_only_string_is_rejected():
    with pytest.raises(ValueError):
        config_reader.resolve_verify({"name": "fw-test", "verify": "   "})


def test_verify_number_is_rejected():
    with pytest.raises(ValueError):
        config_reader.resolve_verify({"name": "fw-test", "verify": 1})


def test_verify_list_is_rejected():
    with pytest.raises(ValueError):
        config_reader.resolve_verify({"name": "fw-test", "verify": ["a.pem"]})


def test_verify_dict_is_rejected():
    with pytest.raises(ValueError):
        config_reader.resolve_verify({"name": "fw-test", "verify": {"path": "a.pem"}})


def test_invalid_verify_error_names_firewall_and_field():
    with pytest.raises(ValueError) as exc_info:
        config_reader.resolve_verify({"name": "fw-test", "verify": 1})

    message = str(exc_info.value)
    assert "fw-test" in message
    assert "verify" in message


def test_invalid_verify_error_uses_fallback_name_for_unnamed_firewall():
    with pytest.raises(ValueError) as exc_info:
        config_reader.resolve_verify({"verify": 1})

    assert "<unnamed>" in str(exc_info.value)


# --- Rejections of the CA path (RF-12) -------------------------------------


def test_verify_nonexistent_path_is_rejected(tmp_path):
    missing = tmp_path / "missing.pem"

    with pytest.raises(ValueError) as exc_info:
        config_reader.resolve_verify({"name": "fw-test", "verify": str(missing)})

    message = str(exc_info.value)
    assert "fw-test" in message
    assert str(missing) in message


def test_verify_directory_path_is_rejected(tmp_path):
    with pytest.raises(ValueError) as exc_info:
        config_reader.resolve_verify({"name": "fw-test", "verify": str(tmp_path)})

    message = str(exc_info.value)
    assert "fw-test" in message
    assert str(tmp_path) in message


@pytest.mark.skipif(os.geteuid() == 0, reason="root ignores file permission bits")
def test_verify_unreadable_file_is_rejected(tmp_path):
    ca_file = tmp_path / "ca.pem"
    ca_file.write_text("fake-ca")
    ca_file.chmod(0o000)

    try:
        with pytest.raises(ValueError) as exc_info:
            config_reader.resolve_verify({"name": "fw-test", "verify": str(ca_file)})
    finally:
        ca_file.chmod(0o644)

    message = str(exc_info.value)
    assert "fw-test" in message
    assert str(ca_file) in message


# --- No logging (RF-11, RF-12: pure validation, no side effects) ----------


def test_resolve_verify_does_not_log_on_valid_input(caplog):
    with caplog.at_level(logging.DEBUG):
        config_reader.resolve_verify({"name": "fw-test", "verify": False})

    assert caplog.records == []


def test_resolve_verify_does_not_log_on_rejected_input(caplog):
    with caplog.at_level(logging.DEBUG):
        with pytest.raises(ValueError):
            config_reader.resolve_verify({"name": "fw-test", "verify": 1})

    assert caplog.records == []


# --- get_firewalls injects the resolved value (RF-11, RF-12 at load time) --


def test_get_firewalls_injects_resolved_verify(monkeypatch):
    monkeypatch.setenv("FW_TEST_KEY", "TESTKEY123")
    config = {
        "firewalls": [
            {"name": "fw-test", "api_key_env": "FW_TEST_KEY", "verify": False},
        ]
    }

    firewalls = config_reader.get_firewalls(config)

    assert firewalls[0]["verify"] is False


def test_get_firewalls_defaults_verify_to_true_when_absent(monkeypatch):
    monkeypatch.setenv("FW_TEST_KEY", "TESTKEY123")
    config = {
        "firewalls": [
            {"name": "fw-test", "api_key_env": "FW_TEST_KEY"},
        ]
    }

    firewalls = config_reader.get_firewalls(config)

    assert firewalls[0]["verify"] is True


def test_get_firewalls_rejects_config_with_invalid_verify(monkeypatch):
    monkeypatch.setenv("FW_TEST_KEY", "TESTKEY123")
    config = {
        "firewalls": [
            {"name": "fw-test", "api_key_env": "FW_TEST_KEY", "verify": 1},
        ]
    }

    with pytest.raises(ValueError):
        config_reader.get_firewalls(config)
