from pathlib import Path

import pytest

import database


def test_imports_root_module_by_name():
    """A test under tests/ can import a root-level module by its plain name."""
    assert hasattr(database, "DB_PATH")


def test_functions_raise_if_nobody_injected_the_path(monkeypatch):
    """database.DB_PATH starts at None and stays there unless set_db_path()
    is called; a relative fallback would reintroduce the silent-history
    failure this spec corrects (decision 6)."""
    monkeypatch.setattr(database, "DB_PATH", None)

    with pytest.raises(RuntimeError):
        database.create_table()


def test_set_db_path_injects_the_given_path(monkeypatch, tmp_path):
    monkeypatch.setattr(database, "DB_PATH", None)
    db_path = tmp_path / "injected.db"

    database.set_db_path(db_path)

    assert database.DB_PATH == str(db_path)


def test_create_table_writes_only_to_tmp_path(tmp_path, monkeypatch):
    """create_table() must honor database.DB_PATH and never touch the
    real DB."""
    db_path = tmp_path / "test_users_gp.db"
    monkeypatch.setattr(database, "DB_PATH", str(db_path))

    real_db = Path("users_gp.db")
    existed_before = real_db.exists()
    mtime_before = real_db.stat().st_mtime if existed_before else None

    database.create_table()

    assert db_path.exists()
    assert real_db.exists() == existed_before
    if existed_before:
        assert real_db.stat().st_mtime == mtime_before
