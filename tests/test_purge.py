import logging
import sqlite3

import pytest

import database

CUTOFF = "2026-01-10 00:00:00"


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


def _timestamps(db_path):
    with sqlite3.connect(db_path) as conn:
        return [row[0] for row in conn.execute("SELECT timestamp FROM records ORDER BY id")]


def test_purge_deletes_rows_older_than_cutoff_keeps_equal_and_newer(tmp_path, monkeypatch):
    db_path = tmp_path / "test.db"
    monkeypatch.setattr(database, "DB_PATH", str(db_path))
    rows = [
        "2026-01-09 23:59:59",  # older: deleted
        "2026-01-09 00:00:00",  # older: deleted
        CUTOFF,  # exactly at cutoff: kept (RF-25, "older than", not "or equal")
        "2026-01-10 00:00:01",  # newer: kept
        "2026-02-01 00:00:00",  # newer: kept
    ]
    _seed(db_path, rows)

    deleted = database.purge_older_than(CUTOFF)

    assert deleted == 2
    assert _timestamps(db_path) == [CUTOFF, "2026-01-10 00:00:01", "2026-02-01 00:00:00"]


def test_purge_on_empty_history_deletes_nothing(tmp_path, monkeypatch):
    db_path = tmp_path / "test.db"
    monkeypatch.setattr(database, "DB_PATH", str(db_path))
    _seed(db_path, [])

    deleted = database.purge_older_than(CUTOFF)

    assert deleted == 0


def test_purge_ignores_rows_with_a_malformed_timestamp_without_failing(
    tmp_path, monkeypatch
):
    db_path = tmp_path / "test.db"
    monkeypatch.setattr(database, "DB_PATH", str(db_path))
    rows = [
        "not-a-timestamp",
        "2026-01-01 00:00:00",  # older: deleted
        "2026-02-01 00:00:00",  # newer: kept
    ]
    _seed(db_path, rows)

    deleted = database.purge_older_than(CUTOFF)

    assert deleted is not None
    remaining = _timestamps(db_path)
    assert "2026-02-01 00:00:00" in remaining
    assert "2026-01-01 00:00:00" not in remaining


def test_purge_returns_none_and_logs_only_the_exception_type_on_failure(
    tmp_path, monkeypatch, caplog
):
    unwritable_path = tmp_path / "no-such-directory" / "test.db"
    monkeypatch.setattr(database, "DB_PATH", str(unwritable_path))

    with caplog.at_level(logging.DEBUG):
        deleted = database.purge_older_than(CUTOFF)

    assert deleted is None
    assert "OperationalError" in caplog.text
    assert not any(r.levelno >= logging.INFO for r in caplog.records)


def test_purge_does_not_modify_the_rows_it_keeps(tmp_path, monkeypatch):
    db_path = tmp_path / "test.db"
    monkeypatch.setattr(database, "DB_PATH", str(db_path))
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
        conn.execute(
            "INSERT INTO records (timestamp, users, firewall, gateway, status) "
            "VALUES ('2026-01-01 00:00:00', 7, 'fw-old', 'gw-old', 'connected');"
        )
        conn.execute(
            "INSERT INTO records (timestamp, users, firewall, gateway, status) "
            "VALUES ('2026-02-01 00:00:00', 9, 'fw-new', 'gw-new', 'error');"
        )
        conn.commit()

    database.purge_older_than(CUTOFF)

    with sqlite3.connect(db_path) as conn:
        cols = [d[0] for d in conn.execute("SELECT * FROM records").description]
        row = dict(zip(cols, conn.execute("SELECT * FROM records").fetchone()))

    assert row["timestamp"] == "2026-02-01 00:00:00"
    assert row["users"] == 9
    assert row["firewall"] == "fw-new"
    assert row["gateway"] == "gw-new"
    assert row["status"] == "error"


def test_purge_requires_db_path_to_be_set(monkeypatch):
    monkeypatch.setattr(database, "DB_PATH", None)

    with pytest.raises(RuntimeError):
        database.purge_older_than(CUTOFF)
