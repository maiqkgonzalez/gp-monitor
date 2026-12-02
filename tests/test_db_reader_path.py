import os
import sqlite3
import stat

import pytest

import config_reader
import db_reader

NO_PERMISSION_CHECKS = pytest.mark.skipif(
    os.geteuid() == 0, reason="root ignores file permissions"
)


@pytest.fixture(autouse=True)
def _reset_db_reader_cache(monkeypatch):
    monkeypatch.setattr(db_reader, "_DB_PATH", None)


def _use_project_dir(monkeypatch, tmp_path):
    monkeypatch.setattr(config_reader, "project_dir", lambda: tmp_path)


def _write_config(tmp_path, text):
    (tmp_path / "config.yaml").write_text(text)


def test_get_db_path_resolves_once_and_caches_for_two_queries(tmp_path, monkeypatch):
    _use_project_dir(monkeypatch, tmp_path)
    _write_config(tmp_path, "db_path: history.db\n")
    (tmp_path / "history.db").write_text("placeholder")

    read_calls = []
    original_read_config = config_reader.read_config

    def counting_read_config():
        read_calls.append(True)
        return original_read_config()

    monkeypatch.setattr(config_reader, "read_config", counting_read_config)

    first = db_reader.get_db_path()
    second = db_reader.get_db_path()

    assert first == second == str(tmp_path / "history.db")
    assert len(read_calls) == 1


def test_get_db_connection_uses_the_resolved_path(tmp_path, monkeypatch):
    """The connection is read-only (RF-1, RNF-3), so the file is seeded
    with a plain connection first; this only checks get_db_connection()
    reads from the path db_path resolves to."""
    _use_project_dir(monkeypatch, tmp_path)
    _write_config(tmp_path, "db_path: history.db\n")
    with sqlite3.connect(tmp_path / "history.db") as conn:
        conn.execute("CREATE TABLE records (id INTEGER)")

    with db_reader.get_db_connection() as conn:
        tables = conn.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table'"
        ).fetchall()

    assert tables == [("records",)]


def test_reads_without_any_api_key_env_var_or_dotenv_file(tmp_path, monkeypatch):
    _use_project_dir(monkeypatch, tmp_path)
    _write_config(
        tmp_path,
        "db_path: history.db\n"
        "firewalls:\n"
        "  - name: fw-test\n"
        "    host: fw-test.example\n"
        "    api_key_env: GP_MONITOR_TEST_KEY\n",
    )
    # No GP_MONITOR_TEST_KEY in the environment and no .env file anywhere:
    # reading the history must not need either (RF-14, decision U-6).
    monkeypatch.delenv("GP_MONITOR_TEST_KEY", raising=False)

    with sqlite3.connect(tmp_path / "history.db") as conn:
        conn.execute(
            "CREATE TABLE records (firewall TEXT, gateway TEXT, users INTEGER, "
            "timestamp TEXT, status TEXT)"
        )
        conn.execute(
            "INSERT INTO records VALUES "
            "('fw-test', 'gw-test', 3, '2026-01-01 00:00:00', 'connected')"
        )

    result = db_reader.get_users_overtime(
        ["fw-test"], "2026-01-01 00:00:00", "2026-01-01 23:59:59"
    )
    assert result == [("2026-01-01 00:00:00", "fw-test", 3)]


def test_works_with_invalid_log_path_and_retention_days_in_the_same_config(
    tmp_path, monkeypatch
):
    _use_project_dir(monkeypatch, tmp_path)
    _write_config(
        tmp_path,
        'db_path: history.db\nlog_path: ""\nretention_days: -1\n',
    )
    with sqlite3.connect(tmp_path / "history.db") as conn:
        conn.execute("CREATE TABLE records (id INTEGER)")

    with db_reader.get_db_connection() as conn:
        tables = conn.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table'"
        ).fetchall()

    assert tables == [("records",)]


@NO_PERMISSION_CHECKS
def test_works_with_a_read_only_history_file(tmp_path, monkeypatch):
    _use_project_dir(monkeypatch, tmp_path)
    db_path = tmp_path / "history.db"
    with sqlite3.connect(db_path) as conn:
        conn.execute(
            "CREATE TABLE records (firewall TEXT, gateway TEXT, users INTEGER, "
            "timestamp TEXT, status TEXT)"
        )
        conn.execute(
            "INSERT INTO records VALUES "
            "('fw-test', 'gw-test', 5, '2026-01-01 00:00:00', 'connected')"
        )
    _write_config(tmp_path, "db_path: history.db\n")

    db_path.chmod(stat.S_IREAD)
    try:
        result = db_reader.get_users_overtime(
            ["fw-test"], "2026-01-01 00:00:00", "2026-01-01 23:59:59"
        )
        assert result == [("2026-01-01 00:00:00", "fw-test", 5)]
    finally:
        db_path.chmod(stat.S_IRWXU)


def test_missing_config_fails_naming_the_path(tmp_path, monkeypatch):
    _use_project_dir(monkeypatch, tmp_path)

    with pytest.raises(FileNotFoundError, match=str(tmp_path / "config.yaml")):
        db_reader.get_db_path()


def test_get_db_path_rejects_an_empty_config_file(tmp_path, monkeypatch):
    """RF-14, RF-18: an empty config.yaml must raise a clear ValueError
    here too, not an AttributeError the first time something calls
    config.get()."""
    _use_project_dir(monkeypatch, tmp_path)
    _write_config(tmp_path, "")
    before = set(tmp_path.iterdir())

    with pytest.raises(ValueError, match="empty"):
        db_reader.get_db_path()

    assert set(tmp_path.iterdir()) == before


def test_get_db_path_rejects_a_config_file_with_a_list_root(tmp_path, monkeypatch):
    """RF-14, RF-18: same for a config.yaml whose root isn't a mapping."""
    _use_project_dir(monkeypatch, tmp_path)
    _write_config(tmp_path, "- a\n- b\n")
    before = set(tmp_path.iterdir())

    with pytest.raises(ValueError, match="mapping"):
        db_reader.get_db_path()

    assert set(tmp_path.iterdir()) == before


def test_db_reader_does_not_import_get_firewalls_or_api_connector():
    assert "get_firewalls" not in vars(db_reader)
    assert "resolve_verify" not in vars(db_reader)
    assert "api_connector" not in vars(db_reader)


def test_reading_never_purges_rows_no_matter_how_old(tmp_path, monkeypatch):
    """RF-24: only the monitor process purges. Querying through db_reader
    with retention_days configured must never delete anything, however
    old the rows are."""
    _use_project_dir(monkeypatch, tmp_path)
    db_path = tmp_path / "history.db"
    with sqlite3.connect(db_path) as conn:
        conn.execute(
            "CREATE TABLE records (firewall TEXT, gateway TEXT, users INTEGER, "
            "timestamp TEXT, status TEXT)"
        )
        conn.execute(
            "INSERT INTO records VALUES "
            "('fw-test', 'gw-test', 1, '2000-01-01 00:00:00', 'connected')"
        )
    _write_config(tmp_path, "db_path: history.db\nretention_days: 1\n")

    db_reader.get_users_overtime(["fw-test"], "2000-01-01 00:00:00", "2000-01-01 23:59:59")
    db_reader.get_users_overtime(["fw-test"], "1999-01-01 00:00:00", "2100-01-01 00:00:00")

    with sqlite3.connect(db_path) as conn:
        remaining = conn.execute("SELECT COUNT(*) FROM records").fetchone()[0]
    assert remaining == 1
    assert "retention" not in vars(db_reader)
    assert "purge_older_than" not in vars(db_reader)
