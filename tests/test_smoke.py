from pathlib import Path

import database


def test_imports_root_module_by_name():
    """A test under tests/ can import a root-level module by its plain name."""
    assert hasattr(database, "DB_NAME")


def test_create_table_writes_only_to_tmp_path(tmp_path, monkeypatch):
    """create_table() must honor database.DB_NAME and never touch the real DB."""
    db_path = tmp_path / "test_users_gp.db"
    monkeypatch.setattr(database, "DB_NAME", str(db_path))

    real_db = Path("users_gp.db")
    existed_before = real_db.exists()
    mtime_before = real_db.stat().st_mtime if existed_before else None

    database.create_table()

    assert db_path.exists()
    assert real_db.exists() == existed_before
    if existed_before:
        assert real_db.stat().st_mtime == mtime_before
