import logging
from datetime import datetime, timezone
from itertools import count

import data_processor
import database
import main
from api_connector import FirewallResponse
from response_parser import (
    format_blocked_redirect_line,
    format_error_line,
    format_internal_failure_line,
    format_tls_failure_line,
)


def _record(
    firewall="fw-test",
    gateway="gw-test",
    status="connected",
    users=None,
    error_code=None,
    error_message=None,
    internal_error=None,
    disconnect_cause=None,
):
    return {
        "firewall": firewall,
        "gateway": gateway,
        "users": users,
        "timestamp": "2026-01-01 00:00:00",
        "status": status,
        "error_code": error_code,
        "error_message": error_message,
        "internal_error": internal_error,
        "disconnect_cause": disconnect_cause,
    }


def test_round_reads_one_instant_per_firewall_gateways_share_it(monkeypatch, caplog):
    instants = (datetime(2026, 1, 1, 0, 0, n, tzinfo=timezone.utc) for n in count(0))
    monkeypatch.setattr(main.clock, "utc_now", lambda: next(instants))

    captured = {}

    def fake_process(firewall, secrets, now):
        captured[firewall["name"]] = now
        return [
            _record(firewall=firewall["name"], gateway="gw-a"),
            _record(firewall=firewall["name"], gateway="gw-b"),
        ]

    monkeypatch.setattr(main, "process_firewall_data", fake_process)
    monkeypatch.setattr(main, "insert_batch_records", lambda records: True)

    firewalls = [
        {"name": "fw-first", "host": "fw-first.example", "api_key": "TESTKEY123"},
        {"name": "fw-second", "host": "fw-second.example", "api_key": "TESTKEY456"},
    ]

    with caplog.at_level(logging.INFO):
        main.run_monitor_round(1, firewalls, {"TESTKEY123", "TESTKEY456"})

    assert captured["fw-first"] != captured["fw-second"]
    assert captured["fw-first"] == datetime(2026, 1, 1, 0, 0, 0, tzinfo=timezone.utc)
    assert captured["fw-second"] == datetime(2026, 1, 1, 0, 0, 1, tzinfo=timezone.utc)


def test_error_outcome_logs_exactly_one_error_line_with_details(monkeypatch, caplog):
    record = _record(status="error", error_code="3", error_message="Invalid gateway")
    monkeypatch.setattr(main, "process_firewall_data", lambda firewall, secrets, now: [record])
    monkeypatch.setattr(main, "insert_batch_records", lambda records: True)

    firewalls = [{"name": "fw-test", "host": "fw-test.example", "api_key": "TESTKEY123"}]

    with caplog.at_level(logging.INFO):
        main.run_monitor_round(1, firewalls, {"TESTKEY123"})

    error_records = [r for r in caplog.records if r.levelno == logging.ERROR]
    assert len(error_records) == 1

    message = error_records[0].getMessage()
    assert message == format_error_line("fw-test", "gw-test", "3", "Invalid gateway")


def test_error_outcome_with_failed_save_logs_exactly_two_error_lines(
    monkeypatch, caplog, tmp_path
):
    record = _record(status="error", error_code="3", error_message="Invalid gateway")
    monkeypatch.setattr(main, "process_firewall_data", lambda firewall, secrets, now: [record])
    unwritable_path = tmp_path / "no-such-directory" / "test.db"
    monkeypatch.setattr(database, "DB_PATH", str(unwritable_path))

    firewalls = [{"name": "fw-test", "host": "fw-test.example", "api_key": "TESTKEY123"}]

    with caplog.at_level(logging.DEBUG):
        main.run_monitor_round(1, firewalls, {"TESTKEY123"})

    error_records = [r for r in caplog.records if r.levelno == logging.ERROR]
    assert len(error_records) == 2
    assert error_records[0].getMessage() == format_error_line(
        "fw-test", "gw-test", "3", "Invalid gateway"
    )
    assert "discarded" in error_records[1].getMessage()


def test_missing_gateway_uses_all_gateways_marker(monkeypatch, caplog):
    record = _record(gateway=None, status="error", error_code="3", error_message="Invalid key")
    monkeypatch.setattr(main, "process_firewall_data", lambda firewall, secrets, now: [record])
    monkeypatch.setattr(main, "insert_batch_records", lambda records: True)

    firewalls = [{"name": "fw-test", "host": "fw-test.example", "api_key": "TESTKEY123"}]

    with caplog.at_level(logging.INFO):
        main.run_monitor_round(1, firewalls, {"TESTKEY123"})

    error_records = [r for r in caplog.records if r.levelno == logging.ERROR]
    assert len(error_records) == 1
    assert error_records[0].getMessage() == format_error_line(
        "fw-test", None, "3", "Invalid key"
    )


def test_round_continues_after_a_firewall_raises(monkeypatch, caplog):
    good_record = _record(firewall="fw-ok", status="connected", users=2)

    def fake_process(firewall, secrets, now):
        if firewall["name"] == "fw-broken":
            raise RuntimeError("boom")
        return [good_record]

    monkeypatch.setattr(main, "process_firewall_data", fake_process)
    monkeypatch.setattr(main, "insert_batch_records", lambda records: True)

    firewalls = [
        {"name": "fw-broken", "host": "fw-broken.example", "api_key": "TESTKEY123"},
        {"name": "fw-ok", "host": "fw-ok.example", "api_key": "TESTKEY456"},
    ]

    with caplog.at_level(logging.INFO):
        main.run_monitor_round(1, firewalls, {"TESTKEY123", "TESTKEY456"})

    assert any(
        r.levelno == logging.INFO and "fw-ok" in r.getMessage() for r in caplog.records
    )
    assert any(r.levelno == logging.ERROR for r in caplog.records)


def test_round_continues_and_logs_discard_when_save_fails(monkeypatch, caplog):
    failing_record = _record(firewall="fw-fail", status="connected", users=5)
    ok_record = _record(firewall="fw-ok", status="connected", users=2)

    def fake_process(firewall, secrets, now):
        return [failing_record] if firewall["name"] == "fw-fail" else [ok_record]

    def fake_insert(records):
        return records[0]["firewall"] != "fw-fail"

    monkeypatch.setattr(main, "process_firewall_data", fake_process)
    monkeypatch.setattr(main, "insert_batch_records", fake_insert)

    firewalls = [
        {"name": "fw-fail", "host": "fw-fail.example", "api_key": "TESTKEY123"},
        {"name": "fw-ok", "host": "fw-ok.example", "api_key": "TESTKEY456"},
    ]

    with caplog.at_level(logging.INFO):
        main.run_monitor_round(1, firewalls, {"TESTKEY123", "TESTKEY456"})

    discard_records = [r for r in caplog.records if "discarded" in r.getMessage()]
    assert len(discard_records) == 1
    assert "fw-fail" in discard_records[0].getMessage()

    assert any(
        r.levelno == logging.INFO and "fw-ok" in r.getMessage() for r in caplog.records
    )


def test_internal_failure_on_third_of_four_gateways_saves_all_and_logs_once(
    monkeypatch, caplog
):
    def fake_get_connected_users(host, api_key, gateway, verify):
        if gateway == "gw-c":
            raise ValueError("boom")
        return FirewallResponse(None, False, False)

    monkeypatch.setattr(data_processor, "get_connected_users", fake_get_connected_users)

    saved_batches = []
    monkeypatch.setattr(
        main,
        "insert_batch_records",
        lambda records: saved_batches.append(records) or True,
    )

    firewalls = [
        {
            "name": "fw-test",
            "host": "fw-test.example",
            "api_key": "TESTKEY123",
            "gateway": ["gw-a", "gw-b", "gw-c", "gw-d"],
        }
    ]

    with caplog.at_level(logging.INFO):
        main.run_monitor_round(1, firewalls, {"TESTKEY123"})

    assert len(saved_batches) == 1
    assert len(saved_batches[0]) == 4
    assert saved_batches[0][2]["status"] == "disconnected"
    assert saved_batches[0][2]["internal_error"] == "ValueError"

    error_records = [r for r in caplog.records if r.levelno == logging.ERROR]
    assert len(error_records) == 1
    assert error_records[0].getMessage() == format_internal_failure_line(
        "fw-test", "gw-c", "ValueError"
    )


def test_disconnected_without_internal_error_logs_at_info_not_error(monkeypatch, caplog):
    record = _record(status="disconnected")
    monkeypatch.setattr(main, "process_firewall_data", lambda firewall, secrets, now: [record])
    monkeypatch.setattr(main, "insert_batch_records", lambda records: True)

    firewalls = [{"name": "fw-test", "host": "fw-test.example", "api_key": "TESTKEY123"}]

    with caplog.at_level(logging.INFO):
        main.run_monitor_round(1, firewalls, {"TESTKEY123"})

    assert not any(r.levelno == logging.ERROR for r in caplog.records)
    assert not any(r.levelno == logging.WARNING for r in caplog.records)
    assert any(
        r.levelno == logging.INFO and "disconnected" in r.getMessage()
        for r in caplog.records
    )


def test_firewall_without_name_key_does_not_abort_the_round(monkeypatch, caplog):
    def fake_get_connected_users(host, api_key, gateway, verify):
        return FirewallResponse(
            '<response status="success"><result><entry><username>u</username></entry></result></response>',
            False,
            False,
        )

    monkeypatch.setattr(data_processor, "get_connected_users", fake_get_connected_users)
    monkeypatch.setattr(main, "insert_batch_records", lambda records: True)

    firewalls = [
        {"host": "fw-broken.example", "api_key": "TESTKEY123", "gateway": "gw-test"},
        {"name": "fw-ok", "host": "fw-ok.example", "api_key": "TESTKEY456", "gateway": "gw-test"},
    ]

    with caplog.at_level(logging.INFO):
        main.run_monitor_round(1, firewalls, {"TESTKEY123", "TESTKEY456"})

    error_records = [r for r in caplog.records if r.levelno == logging.ERROR]
    assert len(error_records) == 1
    assert "<unnamed>" in error_records[0].getMessage()
    assert "KeyError" in error_records[0].getMessage()

    info_records = [r for r in caplog.records if r.levelno == logging.INFO]
    assert any("fw-ok" in r.getMessage() for r in info_records)


def test_tls_failure_cause_logs_exactly_one_warning_and_no_error_or_info_disconnect(
    monkeypatch, caplog
):
    record = _record(status="disconnected", disconnect_cause="tls_verification")
    monkeypatch.setattr(main, "process_firewall_data", lambda firewall, secrets, now: [record])
    monkeypatch.setattr(main, "insert_batch_records", lambda records: True)

    firewalls = [{"name": "fw-test", "host": "fw-test.example", "api_key": "TESTKEY123"}]

    with caplog.at_level(logging.DEBUG):
        main.run_monitor_round(1, firewalls, {"TESTKEY123"})

    assert not any(r.levelno == logging.ERROR for r in caplog.records)

    warning_records = [r for r in caplog.records if r.levelno == logging.WARNING]
    assert len(warning_records) == 1
    assert warning_records[0].getMessage() == format_tls_failure_line("fw-test", "gw-test")

    assert not any(
        r.levelno == logging.INFO and "disconnected" in r.getMessage()
        for r in caplog.records
    )


def test_blocked_redirect_cause_logs_exactly_one_warning_and_no_error_or_info_disconnect(
    monkeypatch, caplog
):
    record = _record(status="disconnected", disconnect_cause="blocked_redirect")
    monkeypatch.setattr(main, "process_firewall_data", lambda firewall, secrets, now: [record])
    monkeypatch.setattr(main, "insert_batch_records", lambda records: True)

    firewalls = [{"name": "fw-test", "host": "fw-test.example", "api_key": "TESTKEY123"}]

    with caplog.at_level(logging.DEBUG):
        main.run_monitor_round(1, firewalls, {"TESTKEY123"})

    assert not any(r.levelno == logging.ERROR for r in caplog.records)

    warning_records = [r for r in caplog.records if r.levelno == logging.WARNING]
    assert len(warning_records) == 1
    assert warning_records[0].getMessage() == format_blocked_redirect_line(
        "fw-test", "gw-test"
    )

    assert not any(
        r.levelno == logging.INFO and "disconnected" in r.getMessage()
        for r in caplog.records
    )


def test_tls_failure_with_failed_save_logs_one_warning_and_exactly_one_error(
    monkeypatch, caplog
):
    record = _record(status="disconnected", disconnect_cause="tls_verification")
    monkeypatch.setattr(main, "process_firewall_data", lambda firewall, secrets, now: [record])
    monkeypatch.setattr(main, "insert_batch_records", lambda records: False)

    firewalls = [{"name": "fw-test", "host": "fw-test.example", "api_key": "TESTKEY123"}]

    with caplog.at_level(logging.DEBUG):
        main.run_monitor_round(1, firewalls, {"TESTKEY123"})

    warning_records = [r for r in caplog.records if r.levelno == logging.WARNING]
    assert len(warning_records) == 1
    assert warning_records[0].getMessage() == format_tls_failure_line("fw-test", "gw-test")

    error_records = [r for r in caplog.records if r.levelno == logging.ERROR]
    assert len(error_records) == 1
    assert "discarded" in error_records[0].getMessage()


def test_legible_redirect_error_body_logs_error_line_and_no_warning(monkeypatch, caplog):
    record = _record(
        status="error",
        error_code="3",
        error_message="Invalid gateway",
        disconnect_cause=None,
    )
    monkeypatch.setattr(main, "process_firewall_data", lambda firewall, secrets, now: [record])
    monkeypatch.setattr(main, "insert_batch_records", lambda records: True)

    firewalls = [{"name": "fw-test", "host": "fw-test.example", "api_key": "TESTKEY123"}]

    with caplog.at_level(logging.DEBUG):
        main.run_monitor_round(1, firewalls, {"TESTKEY123"})

    error_records = [r for r in caplog.records if r.levelno == logging.ERROR]
    assert len(error_records) == 1
    assert error_records[0].getMessage() == format_error_line(
        "fw-test", "gw-test", "3", "Invalid gateway"
    )

    assert not any(r.levelno == logging.WARNING for r in caplog.records)


def test_save_that_raises_is_treated_as_discarded_not_as_round_failure(monkeypatch, caplog):
    failing_record = _record(firewall="fw-fail", status="connected", users=5)
    ok_record = _record(firewall="fw-ok", status="connected", users=2)

    def fake_process(firewall, secrets, now):
        return [failing_record] if firewall["name"] == "fw-fail" else [ok_record]

    def fake_insert(records):
        if records[0]["firewall"] == "fw-fail":
            raise Exception("boom")
        return True

    monkeypatch.setattr(main, "process_firewall_data", fake_process)
    monkeypatch.setattr(main, "insert_batch_records", fake_insert)

    firewalls = [
        {"name": "fw-fail", "host": "fw-fail.example", "api_key": "TESTKEY123"},
        {"name": "fw-ok", "host": "fw-ok.example", "api_key": "TESTKEY456"},
    ]

    with caplog.at_level(logging.INFO):
        main.run_monitor_round(1, firewalls, {"TESTKEY123", "TESTKEY456"})

    discard_records = [r for r in caplog.records if "discarded" in r.getMessage()]
    assert len(discard_records) == 1
    assert "fw-fail" in discard_records[0].getMessage()

    assert any(
        r.levelno == logging.INFO and "fw-ok" in r.getMessage() for r in caplog.records
    )
