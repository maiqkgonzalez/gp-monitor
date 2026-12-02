import logging
import sqlite3
from datetime import datetime, timezone

import data_processor
import database
import db_reader
from api_connector import FirewallResponse

FIXED_NOW = datetime(2026, 1, 2, 3, 4, 5, tzinfo=timezone.utc)

SUCCESS_BODY = (
    '<response status="success">'
    "<result><entry><username>user1</username></entry></result>"
    "</response>"
)


def _records():
    return [
        {
            "firewall": "fw-test",
            "gateway": "gw-test",
            "users": 3,
            "timestamp": "2026-01-01 00:00:00",
            "status": "connected",
        },
        {
            "firewall": "fw-test",
            "gateway": "gw-test",
            "users": None,
            "timestamp": "2026-01-01 00:05:00",
            "status": "error",
        },
        {
            "firewall": "fw-test",
            "gateway": "gw-test",
            "users": None,
            "timestamp": "2026-01-01 00:10:00",
            "status": "disconnected",
        },
    ]


def test_valid_batch_is_saved_and_returns_true(tmp_path, monkeypatch):
    monkeypatch.setattr(database, "DB_PATH", str(tmp_path / "test.db"))
    database.create_table()

    saved = database.insert_batch_records(_records())

    assert saved is True


def test_error_and_disconnected_records_store_users_as_null(tmp_path, monkeypatch):
    db_path = tmp_path / "test.db"
    monkeypatch.setattr(database, "DB_PATH", str(db_path))
    database.create_table()

    database.insert_batch_records(_records())

    with sqlite3.connect(db_path) as conn:
        rows = conn.execute("SELECT status, users FROM records").fetchall()

    users_by_status = dict(rows)
    assert users_by_status["error"] is None
    assert users_by_status["disconnected"] is None
    assert users_by_status["connected"] == 3


def test_unwritable_database_returns_false_without_raising(tmp_path, monkeypatch):
    unwritable_path = tmp_path / "no-such-directory" / "test.db"
    monkeypatch.setattr(database, "DB_PATH", str(unwritable_path))

    saved = database.insert_batch_records(_records())

    assert saved is False


def test_unwritable_database_logs_only_the_exception_type(tmp_path, monkeypatch, caplog):
    unwritable_path = tmp_path / "no-such-directory" / "test.db"
    monkeypatch.setattr(database, "DB_PATH", str(unwritable_path))

    with caplog.at_level(logging.DEBUG):
        database.insert_batch_records(_records())

    assert "OperationalError" in caplog.text
    assert str(unwritable_path) not in caplog.text
    assert not any(r.levelno == logging.ERROR for r in caplog.records)


def test_db_reader_connection_error_logs_only_the_exception_type(
    tmp_path, monkeypatch, caplog
):
    monkeypatch.setattr(db_reader, "_DB_PATH", str(tmp_path / "test.db"))

    with caplog.at_level(logging.DEBUG):
        try:
            with db_reader.get_db_connection() as conn:
                conn.execute("SELECT * FROM nonexistent_table")
        except sqlite3.Error:
            pass

    assert "OperationalError" in caplog.text
    assert "no such table" not in caplog.text


def _point_db_reader_and_database_at(tmp_path, monkeypatch):
    db_path = tmp_path / "test.db"
    monkeypatch.setattr(database, "DB_PATH", str(db_path))
    monkeypatch.setattr(db_reader, "_DB_PATH", str(db_path))
    database.create_table()
    return db_path


def test_get_max_sum_per_firewall_ignores_error_and_disconnected_and_sums_gateways(
    tmp_path, monkeypatch
):
    _point_db_reader_and_database_at(tmp_path, monkeypatch)

    database.insert_batch_records(_records())
    database.insert_batch_records(
        [
            {
                "firewall": "fw-test",
                "gateway": "gw-test",
                "users": 9,
                "timestamp": "2026-01-01 00:15:00",
                "status": "connected",
            }
        ]
    )
    # Two gateways in the same reading (U-17): their sum (45) is the real
    # maximum, higher than any individual row (25).
    database.insert_batch_records(
        [
            {
                "firewall": "fw-test",
                "gateway": "gw-a",
                "users": 25,
                "timestamp": "2026-01-01 00:20:00",
                "status": "connected",
            },
            {
                "firewall": "fw-test",
                "gateway": "gw-b",
                "users": 20,
                "timestamp": "2026-01-01 00:20:00",
                "status": "connected",
            },
        ]
    )

    result = db_reader.get_max_sum_per_firewall(["fw-test"])

    assert result == [("fw-test", 45)]


def test_get_users_overtime_ignores_error_and_disconnected(tmp_path, monkeypatch):
    _point_db_reader_and_database_at(tmp_path, monkeypatch)

    database.insert_batch_records(_records())

    result = db_reader.get_users_overtime(
        ["fw-test"], "2026-01-01 00:00:00", "2026-01-01 23:59:59"
    )

    assert result == [("2026-01-01 00:00:00", "fw-test", 3)]


def test_disconnect_cause_is_saved_like_any_other_disconnected_record(tmp_path, monkeypatch):
    """RNF-2: `disconnect_cause` (spec 002) is dropped on save, same as
    `internal_error` since spec 001 — the saved row is unaffected by it."""
    monkeypatch.setattr(database, "DB_PATH", str(tmp_path / "test.db"))
    database.create_table()

    record = {
        "firewall": "fw-test",
        "gateway": "gw-test",
        "users": None,
        "timestamp": "2026-01-01 00:00:00",
        "status": "disconnected",
        "error_code": None,
        "error_message": None,
        "internal_error": None,
        "disconnect_cause": "tls_verification",
    }

    saved = database.insert_batch_records([record])
    assert saved is True

    with sqlite3.connect(tmp_path / "test.db") as conn:
        cols = [d[0] for d in conn.execute("SELECT * FROM records").description]
        row = dict(zip(cols, conn.execute("SELECT * FROM records").fetchone()))

    assert "disconnect_cause" not in cols
    assert row["status"] == "disconnected"
    assert row["users"] is None


def test_successful_query_saves_the_same_record_regardless_of_verify_form(
    tmp_path, monkeypatch
):
    """RNF-2: a query that ends in `connected` saves the same record whether
    `verify` is absent, `False`, or a CA path that validates — none of this
    spec's changes affect it."""
    monkeypatch.setattr(
        data_processor,
        "get_connected_users",
        lambda host, api_key, gateway, verify: FirewallResponse(SUCCESS_BODY, False, False),
    )

    ca_path = tmp_path / "ca-test.pem"
    ca_path.write_text("fake-ca-for-test")

    def _record(firewall):
        return data_processor.process_firewall_data(firewall, secrets=set(), now=FIXED_NOW)[0]

    firewall_without_verify = {
        "name": "fw-test",
        "host": "fw-test.example",
        "api_key": "TESTKEY123",
        "gateway": "gw-test",
    }
    firewall_verify_false = {**firewall_without_verify, "verify": False}
    firewall_verify_ca = {**firewall_without_verify, "verify": str(ca_path)}

    record_absent = _record(firewall_without_verify)
    record_false = _record(firewall_verify_false)
    record_ca = _record(firewall_verify_ca)

    for record in (record_absent, record_false, record_ca):
        assert record["status"] == "connected"
        assert record["users"] == 1

    db_path = tmp_path / "test.db"
    monkeypatch.setattr(database, "DB_PATH", str(db_path))
    database.create_table()

    saved = database.insert_batch_records([record_absent, record_false, record_ca])
    assert saved is True

    with sqlite3.connect(db_path) as conn:
        rows = conn.execute("SELECT status, users FROM records").fetchall()

    assert rows == [("connected", 1), ("connected", 1), ("connected", 1)]


def test_history_columns_are_unchanged_by_this_spec(tmp_path, monkeypatch):
    """RNF-2: the schema is untouched by spec 003 — same five user-facing
    columns as before, no zone column added (RF-6)."""
    monkeypatch.setattr(database, "DB_PATH", str(tmp_path / "test.db"))
    database.create_table()

    with sqlite3.connect(tmp_path / "test.db") as conn:
        cols = [d[0] for d in conn.execute("SELECT * FROM records").description]

    assert cols == ["id", "timestamp", "users", "firewall", "gateway", "status"]


def test_saved_timestamp_is_utc_and_keeps_the_fixed_width_format(tmp_path, monkeypatch):
    """RNF-2: the text format of the saved mark doesn't change (RF-1,
    RF-6) — only the zone it represents does, end-to-end through
    data_processor and database."""
    monkeypatch.setattr(
        data_processor,
        "get_connected_users",
        lambda host, api_key, gateway, verify: FirewallResponse(SUCCESS_BODY, False, False),
    )
    firewall = {
        "name": "fw-test",
        "host": "fw-test.example",
        "api_key": "TESTKEY123",
        "gateway": "gw-test",
    }
    record = data_processor.process_firewall_data(firewall, secrets=set(), now=FIXED_NOW)[0]

    db_path = tmp_path / "test.db"
    monkeypatch.setattr(database, "DB_PATH", str(db_path))
    database.create_table()
    database.insert_batch_records([record])

    with sqlite3.connect(db_path) as conn:
        saved_timestamp = conn.execute("SELECT timestamp FROM records").fetchone()[0]

    assert saved_timestamp == "2026-01-02 03:04:05"
    datetime.strptime(saved_timestamp, "%Y-%m-%d %H:%M:%S")  # fixed-width, no zone suffix


def test_a_record_with_every_spec_001_and_002_field_saves_the_same_row_as_before(
    tmp_path, monkeypatch
):
    """RNF-2: none of this spec's changes alter which fields make it into
    the row — internal_error, error_code, error_message and
    disconnect_cause are still dropped on save, exactly as before."""
    monkeypatch.setattr(database, "DB_PATH", str(tmp_path / "test.db"))
    database.create_table()

    record = {
        "firewall": "fw-test",
        "gateway": "gw-test",
        "users": None,
        "timestamp": "2026-01-01 00:00:00",
        "status": "error",
        "error_code": "3",
        "error_message": "Invalid gateway",
        "internal_error": None,
        "disconnect_cause": None,
    }

    saved = database.insert_batch_records([record])
    assert saved is True

    with sqlite3.connect(tmp_path / "test.db") as conn:
        cols = [d[0] for d in conn.execute("SELECT * FROM records").description]
        row = dict(zip(cols, conn.execute("SELECT * FROM records").fetchone()))

    assert cols == ["id", "timestamp", "users", "firewall", "gateway", "status"]
    assert row["timestamp"] == "2026-01-01 00:00:00"
    assert row["status"] == "error"
    assert row["users"] is None
    assert row["firewall"] == "fw-test"
    assert row["gateway"] == "gw-test"


def test_api_key_is_never_persisted_or_logged(tmp_path, monkeypatch, caplog):
    db_path = _point_db_reader_and_database_at(tmp_path, monkeypatch)
    secret = "TESTKEY123"

    with caplog.at_level(logging.DEBUG):
        database.insert_batch_records(_records())
        db_reader.get_max_sum_per_firewall(["fw-test"])

    assert secret.encode() not in db_path.read_bytes()
    assert secret not in caplog.text
