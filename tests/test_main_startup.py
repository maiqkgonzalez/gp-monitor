import logging

import pytest

import config_reader
import main
from response_parser import format_unverified_firewalls_line


def _firewalls(verify):
    return [{"name": "fw-test", "host": "fw-test.example", "api_key": "TESTKEY123", "verify": verify}]


def _stub_main_startup(monkeypatch, tmp_path, firewalls, config=None):
    """Stub everything around the RF-13 single validation phase so main()
    runs its startup, skips the infinite loop and never touches a real
    file. project_dir() is redirected to tmp_path so db_path and log_path
    resolve there instead of the real repo (RNF-4).

    main() still runs one full monitor round before time.sleep() is reached
    (run_monitor_round(1, ...) happens first), so the round itself must be
    stubbed too: otherwise it would make a real HTTP request and write to
    the real users_gp.db."""
    monkeypatch.setattr(config_reader, "project_dir", lambda: tmp_path)
    monkeypatch.setattr(main, "RotatingFileHandler", lambda *a, **k: logging.NullHandler())
    monkeypatch.setattr(main, "read_config", lambda: config or {"interval": 1})
    monkeypatch.setattr(config_reader, "get_firewalls", lambda cfg: firewalls)
    monkeypatch.setattr(main, "init_db", lambda: None)
    monkeypatch.setattr(main, "process_firewall_data", lambda firewall, secrets, now: [])
    monkeypatch.setattr(main, "insert_batch_records", lambda records: True)
    monkeypatch.setattr(
        main.time, "sleep", lambda seconds: (_ for _ in ()).throw(KeyboardInterrupt)
    )


def test_unverified_firewall_warns_and_silences(monkeypatch, tmp_path, caplog):
    silenced_calls = []
    monkeypatch.setattr(
        main, "silence_insecure_request_warning", lambda: silenced_calls.append(True)
    )
    _stub_main_startup(monkeypatch, tmp_path, _firewalls(verify=False))

    with caplog.at_level(logging.WARNING):
        main.main()

    warning_records = [r for r in caplog.records if r.levelno == logging.WARNING]
    assert len(warning_records) == 1
    assert warning_records[0].getMessage() == format_unverified_firewalls_line(["fw-test"])
    assert len(silenced_calls) == 1


def test_no_unverified_firewall_does_not_warn_or_silence(monkeypatch, tmp_path, caplog):
    silenced_calls = []
    monkeypatch.setattr(
        main, "silence_insecure_request_warning", lambda: silenced_calls.append(True)
    )
    _stub_main_startup(monkeypatch, tmp_path, _firewalls(verify=True))

    with caplog.at_level(logging.WARNING):
        main.main()

    assert not any(r.levelno == logging.WARNING for r in caplog.records)
    assert silenced_calls == []


def test_invalid_interval_warning_appears_in_the_log_after_it_is_configured(
    monkeypatch, tmp_path, caplog
):
    monkeypatch.setattr(main, "silence_insecure_request_warning", lambda: None)
    _stub_main_startup(
        monkeypatch, tmp_path, _firewalls(verify=True), config={"interval": "oops"}
    )

    with caplog.at_level(logging.WARNING):
        main.main()

    warning_records = [r for r in caplog.records if r.levelno == logging.WARNING]
    assert len(warning_records) == 1
    assert warning_records[0].getMessage() == (
        "Invalid interval value. Seted to 5 minutes by default"
    )


def test_both_startup_warnings_appear_together_in_the_configured_log(
    monkeypatch, tmp_path, caplog
):
    silenced_calls = []
    monkeypatch.setattr(
        main, "silence_insecure_request_warning", lambda: silenced_calls.append(True)
    )
    _stub_main_startup(
        monkeypatch, tmp_path, _firewalls(verify=False), config={"interval": "oops"}
    )

    with caplog.at_level(logging.WARNING):
        main.main()

    warning_messages = {r.getMessage() for r in caplog.records if r.levelno == logging.WARNING}
    assert warning_messages == {
        "Invalid interval value. Seted to 5 minutes by default",
        format_unverified_firewalls_line(["fw-test"]),
    }
    assert len(silenced_calls) == 1


def test_invalid_config_does_not_start_message_goes_to_stderr_and_creates_no_files(
    monkeypatch, tmp_path, capsys
):
    monkeypatch.setattr(config_reader, "project_dir", lambda: tmp_path)
    monkeypatch.setattr(
        main, "read_config", lambda: {"db_path": "no-such-dir/users_gp.db"}
    )
    handler_calls = []
    monkeypatch.setattr(
        main, "RotatingFileHandler", lambda *a, **k: handler_calls.append((a, k))
    )

    with pytest.raises(SystemExit) as exc_info:
        main.main()

    assert exc_info.value.code == 1
    captured = capsys.readouterr()
    assert "db_path" in captured.err
    assert captured.out == ""
    assert handler_calls == []
    assert list(tmp_path.iterdir()) == []


def test_empty_config_file_does_not_start_and_creates_no_other_files(
    monkeypatch, tmp_path, capsys
):
    """RF-12, RF-18: an empty config.yaml must be rejected through the same
    stderr/SystemExit channel as every other startup error, not an
    AttributeError traceback the first time something calls config.get()."""
    monkeypatch.setattr(config_reader, "project_dir", lambda: tmp_path)
    (tmp_path / "config.yaml").write_text("")
    before = set(tmp_path.iterdir())

    with pytest.raises(SystemExit) as exc_info:
        main.main()

    assert exc_info.value.code == 1
    captured = capsys.readouterr()
    assert captured.err.startswith("Configuration error:")
    assert "empty" in captured.err
    assert captured.out == ""
    assert set(tmp_path.iterdir()) == before


def test_config_file_with_a_list_root_does_not_start_and_creates_no_other_files(
    monkeypatch, tmp_path, capsys
):
    """RF-12, RF-18: a config.yaml whose root isn't a mapping (a list
    here) must be rejected the same way, not with an AttributeError."""
    monkeypatch.setattr(config_reader, "project_dir", lambda: tmp_path)
    (tmp_path / "config.yaml").write_text("- a\n- b\n")
    before = set(tmp_path.iterdir())

    with pytest.raises(SystemExit) as exc_info:
        main.main()

    assert exc_info.value.code == 1
    captured = capsys.readouterr()
    assert captured.err.startswith("Configuration error:")
    assert "mapping" in captured.err
    assert captured.out == ""
    assert set(tmp_path.iterdir()) == before


def test_missing_firewalls_key_does_not_start_and_names_no_particular_file(
    monkeypatch, tmp_path, capsys
):
    """A config that fails spec 002's firewall validation (RF-13) is caught
    by the same single phase, before the log exists."""
    monkeypatch.setattr(config_reader, "project_dir", lambda: tmp_path)
    monkeypatch.setattr(main, "read_config", lambda: {"interval": 1})

    with pytest.raises(SystemExit) as exc_info:
        main.main()

    assert exc_info.value.code == 1
    captured = capsys.readouterr()
    assert captured.err.startswith("Configuration error:")
    assert list(tmp_path.iterdir()) == []


def test_set_db_path_is_called_with_the_resolved_path_before_init_db(
    monkeypatch, tmp_path
):
    calls = []
    monkeypatch.setattr(config_reader, "project_dir", lambda: tmp_path)
    monkeypatch.setattr(main, "RotatingFileHandler", lambda *a, **k: logging.NullHandler())
    monkeypatch.setattr(main, "read_config", lambda: {"interval": 1})
    monkeypatch.setattr(config_reader, "get_firewalls", lambda cfg: _firewalls(verify=True))
    monkeypatch.setattr(main, "silence_insecure_request_warning", lambda: None)
    monkeypatch.setattr(main, "set_db_path", lambda path: calls.append(("set_db_path", path)))
    monkeypatch.setattr(main, "init_db", lambda: calls.append(("init_db",)))
    monkeypatch.setattr(main, "process_firewall_data", lambda firewall, secrets, now: [])
    monkeypatch.setattr(main, "insert_batch_records", lambda records: True)
    monkeypatch.setattr(
        main.time, "sleep", lambda seconds: (_ for _ in ()).throw(KeyboardInterrupt)
    )

    main.main()

    assert [c[0] for c in calls] == ["set_db_path", "init_db"]
    assert calls[0][1] == tmp_path / "users_gp.db"
