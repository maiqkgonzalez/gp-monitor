import logging
import sqlite3
from datetime import datetime, timedelta, timezone

import config_reader
import database
import main

FIXED_NOW = datetime(2026, 1, 2, 3, 4, 5, tzinfo=timezone.utc)


def _seed(db_path, rows):
    with sqlite3.connect(db_path) as conn:
        conn.execute(
            """
            CREATE TABLE records (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                timestamp TEXT NOT NULL,
                users INTEGER,
                firewall TEXT NOT NULL,
                gateway TEXT,
                status TEXT NOT NULL
            );
            """
        )
        conn.executemany(
            "INSERT INTO records (timestamp, users, firewall, gateway, status) "
            "VALUES (?, 1, 'fw-test', 'gw-test', 'connected');",
            [(ts,) for ts in rows],
        )
        conn.commit()


# --- purge_if_due: unit-level ------------------------------------------


def test_without_retention_days_never_purges():
    assert main.purge_if_due(None, FIXED_NOW, None) is None
    old_attempt = FIXED_NOW - timedelta(days=5)
    assert main.purge_if_due(None, FIXED_NOW, old_attempt) == old_attempt


def test_first_call_with_no_previous_attempt_purges(tmp_path, monkeypatch, caplog):
    db_path = tmp_path / "test.db"
    monkeypatch.setattr(database, "DB_PATH", str(db_path))
    _seed(db_path, ["2025-01-01 00:00:00"])  # older than the retention_days=1 cutoff

    with caplog.at_level(logging.INFO):
        result = main.purge_if_due(1, FIXED_NOW, None)

    assert result == FIXED_NOW
    info_records = [r for r in caplog.records if r.levelno == logging.INFO]
    assert len(info_records) == 1
    assert "deleted 1 records" in info_records[0].getMessage()


def test_does_not_purge_again_before_24_hours(tmp_path, monkeypatch, caplog):
    db_path = tmp_path / "test.db"
    monkeypatch.setattr(database, "DB_PATH", str(db_path))
    _seed(db_path, ["2025-01-01 00:00:00"])
    last_attempt = FIXED_NOW - timedelta(hours=23, minutes=59)

    with caplog.at_level(logging.INFO):
        result = main.purge_if_due(1, FIXED_NOW, last_attempt)

    assert result == last_attempt  # unchanged: no attempt was made
    assert caplog.records == []


def test_purges_again_after_24_hours(tmp_path, monkeypatch, caplog):
    db_path = tmp_path / "test.db"
    monkeypatch.setattr(database, "DB_PATH", str(db_path))
    _seed(db_path, ["2025-01-01 00:00:00"])
    last_attempt = FIXED_NOW - timedelta(hours=24)

    with caplog.at_level(logging.INFO):
        result = main.purge_if_due(1, FIXED_NOW, last_attempt)

    assert result == FIXED_NOW
    info_records = [r for r in caplog.records if r.levelno == logging.INFO]
    assert len(info_records) == 1


def test_no_informational_line_when_nothing_is_deleted(tmp_path, monkeypatch, caplog):
    db_path = tmp_path / "test.db"
    monkeypatch.setattr(database, "DB_PATH", str(db_path))
    _seed(db_path, ["2026-06-01 00:00:00"])  # newer than any cutoff here

    with caplog.at_level(logging.INFO):
        result = main.purge_if_due(1, FIXED_NOW, None)

    assert result == FIXED_NOW
    assert caplog.records == []


def test_failed_purge_logs_exactly_one_error_line_without_exception_text(
    tmp_path, monkeypatch, caplog
):
    unwritable_path = tmp_path / "no-such-directory" / "test.db"
    monkeypatch.setattr(database, "DB_PATH", str(unwritable_path))

    with caplog.at_level(logging.DEBUG):
        result = main.purge_if_due(1, FIXED_NOW, None)

    assert result == FIXED_NOW  # the attempt still consumes its turn (RF-28)
    error_records = [r for r in caplog.records if r.levelno == logging.ERROR]
    assert len(error_records) == 1
    assert error_records[0].getMessage() == (
        "Retention: purge failed, records were not deleted"
    )
    assert "no-such-directory" not in error_records[0].getMessage()


def test_failed_purge_still_consumes_its_turn_no_retry_before_24h(
    tmp_path, monkeypatch, caplog
):
    unwritable_path = tmp_path / "no-such-directory" / "test.db"
    monkeypatch.setattr(database, "DB_PATH", str(unwritable_path))

    with caplog.at_level(logging.DEBUG):
        first_attempt = main.purge_if_due(1, FIXED_NOW, None)
    assert first_attempt == FIXED_NOW
    caplog.clear()

    soon_after = FIXED_NOW + timedelta(hours=1)
    with caplog.at_level(logging.DEBUG):
        second_attempt = main.purge_if_due(1, soon_after, first_attempt)

    assert second_attempt == first_attempt  # unchanged: no second attempt yet
    assert caplog.records == []  # no second attempt means no second error line


def test_a_new_process_purges_again_since_state_is_in_memory_only(tmp_path, monkeypatch):
    """decision N-5: a restart loses last_attempt and purges immediately,
    exactly like the very first call with last_attempt=None."""
    db_path = tmp_path / "test.db"
    monkeypatch.setattr(database, "DB_PATH", str(db_path))
    _seed(db_path, [])

    first_process_attempt = main.purge_if_due(1, FIXED_NOW, None)
    new_process_attempt = main.purge_if_due(1, FIXED_NOW, None)

    assert first_process_attempt == new_process_attempt == FIXED_NOW


# --- main(): integration with the startup/round sequence ----------------


def _stub_main_for_purge(monkeypatch, tmp_path, config):
    monkeypatch.setattr(config_reader, "project_dir", lambda: tmp_path)
    monkeypatch.setattr(main, "RotatingFileHandler", lambda *a, **k: logging.NullHandler())
    monkeypatch.setattr(main, "read_config", lambda: config)
    monkeypatch.setattr(
        config_reader,
        "get_firewalls",
        lambda cfg: [
            {
                "name": "fw-test",
                "host": "fw-test.example",
                "api_key": "TESTKEY123",
                "verify": True,
            }
        ],
    )
    monkeypatch.setattr(main, "silence_insecure_request_warning", lambda: None)
    monkeypatch.setattr(main, "insert_batch_records", lambda records: True)
    monkeypatch.setattr(
        main.time, "sleep", lambda seconds: (_ for _ in ()).throw(KeyboardInterrupt)
    )


def test_main_purges_after_init_db_with_no_error_on_a_brand_new_database(
    monkeypatch, tmp_path, caplog
):
    _stub_main_for_purge(monkeypatch, tmp_path, {"interval": 1, "retention_days": 1})
    monkeypatch.setattr(main, "process_firewall_data", lambda firewall, secrets, now: [])

    with caplog.at_level(logging.DEBUG):
        main.main()

    assert not any(r.levelno == logging.ERROR for r in caplog.records)
    assert not any("Retention" in r.getMessage() for r in caplog.records)
    assert (tmp_path / "users_gp.db").exists()


def test_purge_instant_is_independent_from_the_per_firewall_instant(
    monkeypatch, tmp_path
):
    _stub_main_for_purge(monkeypatch, tmp_path, {"interval": 1, "retention_days": 1})

    captured_firewall_now = []

    def fake_process(firewall, secrets, now):
        captured_firewall_now.append(now)
        return []

    monkeypatch.setattr(main, "process_firewall_data", fake_process)

    instants = iter(
        [
            datetime(2026, 1, 1, 0, 0, 0, tzinfo=timezone.utc),  # purge's own instant
            datetime(2026, 1, 1, 0, 0, 1, tzinfo=timezone.utc),  # per-firewall instant
        ]
    )
    monkeypatch.setattr(main.clock, "utc_now", lambda: next(instants))

    main.main()

    assert captured_firewall_now == [datetime(2026, 1, 1, 0, 0, 1, tzinfo=timezone.utc)]
