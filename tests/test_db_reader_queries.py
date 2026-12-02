import sqlite3

import pytest

import config_reader
import database
import db_reader


@pytest.fixture(autouse=True)
def _reset_db_reader_cache(monkeypatch):
    monkeypatch.setattr(db_reader, "_DB_PATH", None)


def _use_project_dir(monkeypatch, tmp_path):
    monkeypatch.setattr(config_reader, "project_dir", lambda: tmp_path)


def _write_config(tmp_path, text):
    (tmp_path / "config.yaml").write_text(text)


def _seed(tmp_path, monkeypatch, records):
    """Points both database.py (writer) and db_reader.py (reader) at the
    same tmp_path file and inserts the given records (RNF-4: never the
    real users_gp.db)."""
    db_path = tmp_path / "test.db"
    monkeypatch.setattr(database, "DB_PATH", str(db_path))
    monkeypatch.setattr(db_reader, "_DB_PATH", str(db_path))
    database.create_table()
    database.insert_batch_records(records)
    return db_path


# --- The four new queries over a seeded history (RF-10, RF-12, RF-33) ----


def test_four_new_queries_over_a_seeded_history(tmp_path, monkeypatch):
    _seed(
        tmp_path,
        monkeypatch,
        [
            # Earlier reading: a single gateway, sum 40.
            {
                "firewall": "fw-test",
                "gateway": "gw-a",
                "users": 40,
                "timestamp": "2026-01-01 00:00:00",
                "status": "connected",
            },
            # Later reading: two gateways, sum 60 -- the real maximum,
            # higher than any individual row (40, U-17).
            {
                "firewall": "fw-test",
                "gateway": "gw-a",
                "users": 30,
                "timestamp": "2026-01-02 00:00:00",
                "status": "connected",
            },
            {
                "firewall": "fw-test",
                "gateway": "gw-b",
                "users": 30,
                "timestamp": "2026-01-02 00:00:00",
                "status": "connected",
            },
            # Most recent reading of all: disconnected, no sessions.
            {
                "firewall": "fw-test",
                "gateway": "gw-a",
                "users": None,
                "timestamp": "2026-01-03 00:00:00",
                "status": "disconnected",
            },
        ],
    )

    assert db_reader.get_max_sum_per_firewall(["fw-test"]) == [("fw-test", 60)]
    assert db_reader.get_latest_connected_per_firewall(["fw-test"]) == [
        ("fw-test", "2026-01-02 00:00:00", 60)
    ]
    assert db_reader.get_last_reading_states(["fw-test"]) == [
        ("fw-test", "2026-01-03 00:00:00", "disconnected")
    ]
    assert db_reader.get_latest_timestamp(["fw-test"]) == "2026-01-03 00:00:00"


def test_get_last_reading_states_returns_every_gateway_of_the_latest_reading(
    tmp_path, monkeypatch
):
    _seed(
        tmp_path,
        monkeypatch,
        [
            {
                "firewall": "fw-test",
                "gateway": "gw-a",
                "users": 5,
                "timestamp": "2026-01-01 00:00:00",
                "status": "connected",
            },
            {
                "firewall": "fw-test",
                "gateway": "gw-b",
                "users": None,
                "timestamp": "2026-01-01 00:00:00",
                "status": "error",
            },
        ],
    )

    result = db_reader.get_last_reading_states(["fw-test"])

    assert sorted(result) == sorted(
        [
            ("fw-test", "2026-01-01 00:00:00", "connected"),
            ("fw-test", "2026-01-01 00:00:00", "error"),
        ]
    )


def test_latest_connected_and_max_sum_are_absent_when_never_connected(
    tmp_path, monkeypatch
):
    """RF-14: a firewall with records but none connected yields no row
    from either query, not a zero."""
    _seed(
        tmp_path,
        monkeypatch,
        [
            {
                "firewall": "fw-test",
                "gateway": "gw-test",
                "users": None,
                "timestamp": "2026-01-01 00:00:00",
                "status": "disconnected",
            }
        ],
    )

    assert db_reader.get_latest_connected_per_firewall(["fw-test"]) == []
    assert db_reader.get_max_sum_per_firewall(["fw-test"]) == []


def test_queries_only_return_the_requested_firewalls(tmp_path, monkeypatch):
    _seed(
        tmp_path,
        monkeypatch,
        [
            {
                "firewall": "fw-a",
                "gateway": "gw-test",
                "users": 5,
                "timestamp": "2026-01-01 00:00:00",
                "status": "connected",
            },
            {
                "firewall": "fw-b",
                "gateway": "gw-test",
                "users": 9,
                "timestamp": "2026-01-01 00:00:00",
                "status": "connected",
            },
        ],
    )

    assert db_reader.get_max_sum_per_firewall(["fw-a"]) == [("fw-a", 5)]
    assert db_reader.get_latest_timestamp(["fw-a"]) == "2026-01-01 00:00:00"


def test_new_queries_are_not_bounded_by_any_date_range(tmp_path, monkeypatch):
    """RF-38, U-17, U-18: none of the four new queries takes a date range,
    so a very old reading is still picked up with no filter to lift."""
    _seed(
        tmp_path,
        monkeypatch,
        [
            {
                "firewall": "fw-test",
                "gateway": "gw-test",
                "users": 7,
                "timestamp": "2000-01-01 00:00:00",
                "status": "connected",
            }
        ],
    )

    assert db_reader.get_max_sum_per_firewall(["fw-test"]) == [("fw-test", 7)]
    assert db_reader.get_latest_connected_per_firewall(["fw-test"]) == [
        ("fw-test", "2000-01-01 00:00:00", 7)
    ]
    assert db_reader.get_last_reading_states(["fw-test"]) == [
        ("fw-test", "2000-01-01 00:00:00", "connected")
    ]
    assert db_reader.get_latest_timestamp(["fw-test"]) == "2000-01-01 00:00:00"


def test_latest_timestamp_is_none_when_the_firewall_has_no_records(tmp_path, monkeypatch):
    _seed(tmp_path, monkeypatch, [])

    assert db_reader.get_latest_timestamp(["fw-test"]) is None


# --- history_status: the RF-39 boundary -----------------------------------


def test_history_status_missing_when_file_does_not_exist(tmp_path, monkeypatch):
    _use_project_dir(monkeypatch, tmp_path)
    _write_config(tmp_path, "db_path: history.db\n")

    assert db_reader.history_status() == "missing"
    assert not (tmp_path / "history.db").exists()


def test_history_status_no_table_when_store_is_valid_but_empty(tmp_path, monkeypatch):
    _use_project_dir(monkeypatch, tmp_path)
    db_path = tmp_path / "history.db"
    with sqlite3.connect(db_path) as conn:
        conn.execute("CREATE TABLE something_else (id INTEGER)")
    _write_config(tmp_path, "db_path: history.db\n")

    assert db_reader.history_status() == "no_table"


def test_history_status_ready_when_the_table_exists(tmp_path, monkeypatch):
    _use_project_dir(monkeypatch, tmp_path)
    db_path = tmp_path / "history.db"
    with sqlite3.connect(db_path) as conn:
        conn.execute(
            "CREATE TABLE records (firewall TEXT, gateway TEXT, users INTEGER, "
            "timestamp TEXT, status TEXT)"
        )
    _write_config(tmp_path, "db_path: history.db\n")

    assert db_reader.history_status() == "ready"


def test_history_status_does_not_classify_a_file_that_is_not_a_database(
    tmp_path, monkeypatch
):
    """decision 37 of the spec: corruption is a query failure (RF-24), not
    'no data' (RF-39)."""
    _use_project_dir(monkeypatch, tmp_path)
    (tmp_path / "history.db").write_text("not a sqlite file at all")
    _write_config(tmp_path, "db_path: history.db\n")

    with pytest.raises(sqlite3.Error):
        db_reader.history_status()


# --- The connection itself: read-only, never creates the file (RNF-3) ----


def test_get_db_connection_rejects_writes(tmp_path, monkeypatch):
    _use_project_dir(monkeypatch, tmp_path)
    db_path = tmp_path / "history.db"
    with sqlite3.connect(db_path) as conn:
        conn.execute(
            "CREATE TABLE records (firewall TEXT, gateway TEXT, users INTEGER, "
            "timestamp TEXT, status TEXT)"
        )
    _write_config(tmp_path, "db_path: history.db\n")

    with pytest.raises(sqlite3.Error):
        with db_reader.get_db_connection() as conn:
            conn.execute(
                "INSERT INTO records VALUES ('fw-test', 'gw-test', 1, "
                "'2026-01-01 00:00:00', 'connected')"
            )

    with sqlite3.connect(db_path) as conn:
        count = conn.execute("SELECT COUNT(*) FROM records").fetchone()[0]
    assert count == 0


def test_get_db_connection_does_not_create_a_missing_file(tmp_path, monkeypatch):
    _use_project_dir(monkeypatch, tmp_path)
    _write_config(tmp_path, "db_path: history.db\n")

    with pytest.raises(sqlite3.Error):
        with db_reader.get_db_connection() as conn:
            conn.execute("SELECT 1")

    assert not (tmp_path / "history.db").exists()


def test_querying_a_missing_db_path_raises_without_creating_the_file(
    tmp_path, monkeypatch
):
    _use_project_dir(monkeypatch, tmp_path)
    _write_config(tmp_path, "db_path: history.db\n")

    with pytest.raises(sqlite3.Error):
        db_reader.get_latest_timestamp(["fw-test"])

    assert not (tmp_path / "history.db").exists()


# --- The retired query is gone, not just unused (decision 41) ------------


def test_get_max_users_per_firewall_no_longer_exists():
    assert not hasattr(db_reader, "get_max_users_per_firewall")
