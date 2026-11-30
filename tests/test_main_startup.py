import logging

import main
from response_parser import format_unverified_firewalls_line


def _firewalls(verify):
    return [{"name": "fw-test", "host": "fw-test.example", "api_key": "TESTKEY123", "verify": verify}]


def _stub_main_startup(monkeypatch, firewalls):
    """Stub everything around the RF-13/RF-14 decision so main() runs its
    startup, skips the infinite loop and never touches a real file.

    main() still runs one full monitor round before time.sleep() is reached
    (run_monitor_round(1, ...) happens first), so the round itself must be
    stubbed too: otherwise it would make a real HTTP request and write to the
    real users_gp.db."""
    monkeypatch.setattr(main, "RotatingFileHandler", lambda *a, **k: logging.NullHandler())
    monkeypatch.setattr(main, "read_config", lambda: {"interval": 1})
    monkeypatch.setattr(main, "init_db", lambda: None)
    monkeypatch.setattr(main, "get_firewalls", lambda config: firewalls)
    monkeypatch.setattr(main, "process_firewall_data", lambda firewall, secrets, now: [])
    monkeypatch.setattr(main, "insert_batch_records", lambda records: True)
    monkeypatch.setattr(main.time, "sleep", lambda seconds: (_ for _ in ()).throw(KeyboardInterrupt))


def test_unverified_firewall_warns_and_silences(monkeypatch, caplog):
    silenced_calls = []
    monkeypatch.setattr(
        main, "silence_insecure_request_warning", lambda: silenced_calls.append(True)
    )
    _stub_main_startup(monkeypatch, _firewalls(verify=False))

    with caplog.at_level(logging.WARNING):
        main.main()

    warning_records = [r for r in caplog.records if r.levelno == logging.WARNING]
    assert len(warning_records) == 1
    assert warning_records[0].getMessage() == format_unverified_firewalls_line(["fw-test"])
    assert len(silenced_calls) == 1


def test_no_unverified_firewall_does_not_warn_or_silence(monkeypatch, caplog):
    silenced_calls = []
    monkeypatch.setattr(
        main, "silence_insecure_request_warning", lambda: silenced_calls.append(True)
    )
    _stub_main_startup(monkeypatch, _firewalls(verify=True))

    with caplog.at_level(logging.WARNING):
        main.main()

    assert not any(r.levelno == logging.WARNING for r in caplog.records)
    assert silenced_calls == []
