import os
import stat
from pathlib import Path

import pytest

import config_reader
from config_reader import (
    config_path,
    db_path_for_monitor,
    db_path_for_reader,
    project_dir,
    read_config,
    resolve_log_path,
)

NO_PERMISSION_CHECKS = pytest.mark.skipif(
    os.geteuid() == 0, reason="root ignores file permissions"
)


def _use_project_dir(monkeypatch, tmp_path):
    monkeypatch.setattr(config_reader, "project_dir", lambda: tmp_path)


# --- project_dir -------------------------------------------------------


def test_project_dir_is_the_code_directory_not_cwd(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    assert project_dir() == Path(__file__).resolve().parent.parent
    assert project_dir() != tmp_path


# --- db_path / log_path: resolution (RF-9, RF-10) -----------------------


def test_db_path_defaults_to_users_gp_db_in_project_dir(tmp_path, monkeypatch):
    _use_project_dir(monkeypatch, tmp_path)
    assert db_path_for_monitor({}) == tmp_path / "users_gp.db"


def test_log_path_defaults_to_gp_monitor_log_in_project_dir(tmp_path, monkeypatch):
    _use_project_dir(monkeypatch, tmp_path)
    assert resolve_log_path({}) == tmp_path / "gp_monitor.log"


def test_db_path_absent_when_written_without_a_value_is_treated_as_default(
    tmp_path, monkeypatch
):
    _use_project_dir(monkeypatch, tmp_path)
    assert db_path_for_monitor({"db_path": None}) == tmp_path / "users_gp.db"


def test_db_path_absolute_is_used_as_is(tmp_path, monkeypatch):
    _use_project_dir(monkeypatch, tmp_path)
    outside = tmp_path.parent / "outside.db"
    assert db_path_for_monitor({"db_path": str(outside)}) == outside


def test_db_path_relative_resolves_against_project_dir_not_cwd(
    tmp_path, monkeypatch
):
    _use_project_dir(monkeypatch, tmp_path)
    (tmp_path / "data").mkdir()
    other_cwd = tmp_path / "elsewhere"
    other_cwd.mkdir()
    monkeypatch.chdir(other_cwd)

    assert db_path_for_monitor({"db_path": "data/users_gp.db"}) == tmp_path / "data" / "users_gp.db"


def test_db_path_tilde_prefixed_value_is_not_expanded(tmp_path, monkeypatch):
    _use_project_dir(monkeypatch, tmp_path)
    with pytest.raises(ValueError, match="parent directory does not exist"):
        db_path_for_monitor({"db_path": "~/datos/users_gp.db"})


# --- db_path / log_path: rejections (RF-11) ------------------------------


@pytest.mark.parametrize("value", [1, 1.5, True, [], {}, ""])
def test_db_path_rejects_non_string_or_empty_value(tmp_path, monkeypatch, value):
    _use_project_dir(monkeypatch, tmp_path)
    with pytest.raises(ValueError, match="non-empty string"):
        db_path_for_monitor({"db_path": value})


def test_db_path_rejects_blank_string(tmp_path, monkeypatch):
    _use_project_dir(monkeypatch, tmp_path)
    with pytest.raises(ValueError, match="non-empty string"):
        db_path_for_monitor({"db_path": "   "})


def test_db_path_rejects_existing_directory(tmp_path, monkeypatch):
    _use_project_dir(monkeypatch, tmp_path)
    directory = tmp_path / "already-a-dir"
    directory.mkdir()
    with pytest.raises(ValueError, match="is a directory"):
        db_path_for_monitor({"db_path": "already-a-dir"})


def test_db_path_rejects_missing_parent_directory(tmp_path, monkeypatch):
    _use_project_dir(monkeypatch, tmp_path)
    with pytest.raises(ValueError, match="parent directory does not exist"):
        db_path_for_monitor({"db_path": "no-such-dir/users_gp.db"})


def test_db_path_rejects_parent_that_is_not_a_directory(tmp_path, monkeypatch):
    _use_project_dir(monkeypatch, tmp_path)
    not_a_dir = tmp_path / "not-a-dir"
    not_a_dir.write_text("placeholder")
    with pytest.raises(ValueError, match="parent is not a directory"):
        db_path_for_monitor({"db_path": "not-a-dir/users_gp.db"})


@NO_PERMISSION_CHECKS
def test_db_path_for_monitor_rejects_unwritable_parent_directory(tmp_path, monkeypatch):
    _use_project_dir(monkeypatch, tmp_path)
    readonly_dir = tmp_path / "readonly"
    readonly_dir.mkdir()
    readonly_dir.chmod(stat.S_IREAD | stat.S_IEXEC)
    try:
        with pytest.raises(ValueError, match="parent directory is not writable"):
            db_path_for_monitor({"db_path": "readonly/users_gp.db"})
    finally:
        readonly_dir.chmod(stat.S_IRWXU)


@NO_PERMISSION_CHECKS
def test_db_path_for_monitor_rejects_existing_file_without_write_permission(
    tmp_path, monkeypatch
):
    _use_project_dir(monkeypatch, tmp_path)
    existing = tmp_path / "users_gp.db"
    existing.write_text("placeholder")
    existing.chmod(stat.S_IREAD)
    try:
        with pytest.raises(ValueError, match="not writable"):
            db_path_for_monitor({"db_path": "users_gp.db"})
    finally:
        existing.chmod(stat.S_IRWXU)


def test_db_path_for_monitor_accepts_existing_writable_file(tmp_path, monkeypatch):
    _use_project_dir(monkeypatch, tmp_path)
    existing = tmp_path / "users_gp.db"
    existing.write_text("placeholder")
    assert db_path_for_monitor({"db_path": "users_gp.db"}) == existing


def test_db_path_for_monitor_accepts_new_file_in_writable_parent(tmp_path, monkeypatch):
    _use_project_dir(monkeypatch, tmp_path)
    resolved = db_path_for_monitor({"db_path": "users_gp.db"})
    assert resolved == tmp_path / "users_gp.db"
    assert not resolved.exists()


# --- db_path vs log_path coincidence (RF-11, decision N-4) --------------


def test_db_path_and_log_path_identical_value_is_rejected(tmp_path, monkeypatch):
    _use_project_dir(monkeypatch, tmp_path)
    config = {"db_path": "shared.db", "log_path": "shared.db"}
    with pytest.raises(ValueError, match="same file"):
        db_path_for_monitor(config)
    with pytest.raises(ValueError, match="same file"):
        resolve_log_path(config)


def test_db_path_and_log_path_equal_after_normalization_is_rejected(tmp_path, monkeypatch):
    _use_project_dir(monkeypatch, tmp_path)
    sub = tmp_path / "sub"
    sub.mkdir()
    config = {"db_path": "sub/store.db", "log_path": "./sub/../sub/store.db"}
    with pytest.raises(ValueError, match="same file"):
        db_path_for_monitor(config)


def test_db_path_and_log_path_coinciding_only_through_a_symlink_are_not_rejected(
    tmp_path, monkeypatch
):
    _use_project_dir(monkeypatch, tmp_path)
    actual_dir = tmp_path / "actual"
    actual_dir.mkdir()
    store = actual_dir / "store.db"
    store.write_text("placeholder")
    link_dir = tmp_path / "link"
    link_dir.symlink_to(actual_dir)

    config = {"db_path": "actual/store.db", "log_path": "link/store.db"}

    # Decision N-7: comparison is textual only, so this does not raise,
    # even though both paths point at the same file on disk.
    assert db_path_for_monitor(config) == actual_dir / "store.db"
    assert resolve_log_path(config) == link_dir / "store.db"


# --- no side effects on disk --------------------------------------------


def test_no_resolution_function_creates_files_or_directories(tmp_path, monkeypatch):
    _use_project_dir(monkeypatch, tmp_path)
    db_path_for_monitor({})
    resolve_log_path({})
    db_path_for_reader({})
    assert list(tmp_path.iterdir()) == []


# --- db_path_for_reader: read-only subset (decision N-11) ---------------


def test_db_path_for_reader_accepts_what_monitor_rejects_by_writability(
    tmp_path, monkeypatch
):
    _use_project_dir(monkeypatch, tmp_path)
    existing = tmp_path / "users_gp.db"
    existing.write_text("placeholder")
    if os.geteuid() != 0:
        existing.chmod(stat.S_IREAD)
    try:
        if os.geteuid() != 0:
            with pytest.raises(ValueError, match="not writable"):
                db_path_for_monitor({"db_path": "users_gp.db"})
        assert db_path_for_reader({"db_path": "users_gp.db"}) == existing
    finally:
        existing.chmod(stat.S_IRWXU)


def test_db_path_for_reader_does_not_check_log_path_coincidence(tmp_path, monkeypatch):
    _use_project_dir(monkeypatch, tmp_path)
    config = {"db_path": "shared.db", "log_path": "shared.db"}
    # The reader never loads log_path, so it never raises for this reason.
    assert db_path_for_reader(config) == tmp_path / "shared.db"


def test_db_path_for_reader_still_rejects_a_directory(tmp_path, monkeypatch):
    _use_project_dir(monkeypatch, tmp_path)
    directory = tmp_path / "already-a-dir"
    directory.mkdir()
    with pytest.raises(ValueError, match="is a directory"):
        db_path_for_reader({"db_path": "already-a-dir"})


def test_db_path_for_reader_still_rejects_missing_parent(tmp_path, monkeypatch):
    _use_project_dir(monkeypatch, tmp_path)
    with pytest.raises(ValueError, match="parent directory does not exist"):
        db_path_for_reader({"db_path": "no-such-dir/users_gp.db"})


# --- config_path / GP_MONITOR_CONFIG (RF-15 to RF-17) --------------------


def test_config_path_defaults_to_config_yaml_in_project_dir(
    tmp_path, monkeypatch
):
    _use_project_dir(monkeypatch, tmp_path)
    assert config_path() == tmp_path / "config.yaml"


def test_config_path_env_var_absolute_overrides_default(tmp_path, monkeypatch):
    _use_project_dir(monkeypatch, tmp_path)
    custom = tmp_path.parent / "custom-config.yaml"
    custom.write_text("firewalls: []")
    monkeypatch.setenv("GP_MONITOR_CONFIG", str(custom))

    assert config_path() == custom


def test_config_path_env_var_relative_resolves_against_project_dir(
    tmp_path, monkeypatch
):
    _use_project_dir(monkeypatch, tmp_path)
    custom = tmp_path / "custom-config.yaml"
    custom.write_text("firewalls: []")
    monkeypatch.setenv("GP_MONITOR_CONFIG", "custom-config.yaml")

    assert config_path() == custom


def test_config_path_env_var_empty_is_treated_as_unset(tmp_path, monkeypatch):
    _use_project_dir(monkeypatch, tmp_path)
    monkeypatch.setenv("GP_MONITOR_CONFIG", "")

    assert config_path() == tmp_path / "config.yaml"


def test_config_path_env_var_blank_is_treated_as_unset(tmp_path, monkeypatch):
    _use_project_dir(monkeypatch, tmp_path)
    monkeypatch.setenv("GP_MONITOR_CONFIG", "   ")

    assert config_path() == tmp_path / "config.yaml"


def test_config_path_env_var_nonexistent_is_rejected_without_fallback(
    tmp_path, monkeypatch
):
    _use_project_dir(monkeypatch, tmp_path)
    monkeypatch.setenv("GP_MONITOR_CONFIG", str(tmp_path / "missing.yaml"))

    with pytest.raises(ValueError, match="GP_MONITOR_CONFIG"):
        config_path()


def test_config_path_env_var_directory_is_rejected(tmp_path, monkeypatch):
    _use_project_dir(monkeypatch, tmp_path)
    directory = tmp_path / "a-directory"
    directory.mkdir()
    monkeypatch.setenv("GP_MONITOR_CONFIG", str(directory))

    with pytest.raises(ValueError, match="GP_MONITOR_CONFIG"):
        config_path()


@NO_PERMISSION_CHECKS
def test_config_path_env_var_unreadable_file_is_rejected(tmp_path, monkeypatch):
    _use_project_dir(monkeypatch, tmp_path)
    unreadable = tmp_path / "secret-config.yaml"
    unreadable.write_text("firewalls: []")
    unreadable.chmod(0)
    monkeypatch.setenv("GP_MONITOR_CONFIG", str(unreadable))
    try:
        with pytest.raises(ValueError, match="GP_MONITOR_CONFIG"):
            config_path()
    finally:
        unreadable.chmod(stat.S_IRWXU)


def test_config_path_env_var_does_not_inherit_write_rejections(tmp_path, monkeypatch):
    """A path whose parent does not exist is rejected by RF-17's own "does
    not exist" reason, not by any RF-11 write-related check (decision N-8)."""
    _use_project_dir(monkeypatch, tmp_path)
    monkeypatch.setenv(
        "GP_MONITOR_CONFIG", str(tmp_path / "no-such-dir" / "config.yaml")
    )

    with pytest.raises(ValueError, match="does not exist"):
        config_path()


# --- read_config (RF-18) -------------------------------------------------


def test_read_config_raises_naming_the_path_when_missing_at_default_location(
    tmp_path, monkeypatch
):
    _use_project_dir(monkeypatch, tmp_path)
    with pytest.raises(FileNotFoundError, match=str(tmp_path / "config.yaml")):
        read_config()


def test_read_config_reads_existing_yaml_at_default_location(tmp_path, monkeypatch):
    _use_project_dir(monkeypatch, tmp_path)
    (tmp_path / "config.yaml").write_text("interval: 10\n")

    assert read_config() == {"interval": 10}


def test_read_config_reads_existing_yaml_via_env_var(tmp_path, monkeypatch):
    _use_project_dir(monkeypatch, tmp_path)
    custom = tmp_path.parent / "custom-config.yaml"
    custom.write_text("interval: 7\n")
    monkeypatch.setenv("GP_MONITOR_CONFIG", str(custom))

    assert read_config() == {"interval": 7}


def test_read_config_rejects_an_empty_file(tmp_path, monkeypatch):
    """RF-12, RF-18: an empty file parses to None, not a dict. This must
    raise ValueError here, before any caller treats it as a mapping."""
    _use_project_dir(monkeypatch, tmp_path)
    (tmp_path / "config.yaml").write_text("")

    with pytest.raises(ValueError, match="empty"):
        read_config()


@pytest.mark.parametrize(
    "yaml_text",
    [
        "- a\n- b\n",  # a list at the root
        "just a string\n",  # a scalar at the root
    ],
)
def test_read_config_rejects_a_non_mapping_root(tmp_path, monkeypatch, yaml_text):
    """RF-12, RF-18: a root that isn't a mapping must raise ValueError
    here too, not an AttributeError the first time a caller does
    config.get(...)."""
    _use_project_dir(monkeypatch, tmp_path)
    (tmp_path / "config.yaml").write_text(yaml_text)

    with pytest.raises(ValueError, match="mapping"):
        read_config()


# --- no logging anywhere in this module (RF-12) --------------------------


def test_none_of_the_path_functions_write_to_the_log(tmp_path, monkeypatch, caplog):
    _use_project_dir(monkeypatch, tmp_path)
    monkeypatch.setenv("GP_MONITOR_CONFIG", str(tmp_path / "missing.yaml"))

    with caplog.at_level("DEBUG"):
        for attempt in (
            lambda: db_path_for_monitor({"db_path": 1}),
            lambda: db_path_for_monitor({"db_path": "also/missing/dir/db"}),
            lambda: resolve_log_path({}),
            lambda: db_path_for_reader({}),
            lambda: config_path(),
            lambda: read_config(),
        ):
            try:
                attempt()
            except (ValueError, FileNotFoundError):
                pass

    assert caplog.records == []
