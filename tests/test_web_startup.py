import pytest

import config_reader
import db_reader
import web_app


@pytest.fixture(autouse=True)
def _reset_db_reader_cache(monkeypatch):
    monkeypatch.setattr(db_reader, "_DB_PATH", None)


def _use_project_dir(monkeypatch, tmp_path):
    monkeypatch.setattr(config_reader, "project_dir", lambda: tmp_path)


def _write_config(tmp_path, text):
    (tmp_path / "config.yaml").write_text(text)


class _FakeServer:
    """Replaces uvicorn.Server so main() never starts a real event loop
    (RNF-4): .run() just records the sockets it would have served on."""

    instances = []

    def __init__(self, config):
        self.config = config
        self.sockets = None
        _FakeServer.instances.append(self)

    def run(self, sockets=None):
        self.sockets = sockets


@pytest.fixture(autouse=True)
def _reset_fake_server_instances(monkeypatch):
    monkeypatch.setattr(_FakeServer, "instances", [])


def _allow_serving(monkeypatch, tmp_path):
    """create_app() mounts /static against project_dir(); the directory
    must exist for the happy path to reach uvicorn.Server at all."""
    (tmp_path / "static").mkdir(exist_ok=True)
    monkeypatch.setattr(web_app.uvicorn, "Server", _FakeServer)


def _never_bind(*args, **kwargs):
    raise AssertionError("bind_socket must never be called when startup is rejected")


# --- rejections: stderr + SystemExit(1), no socket opened (RF-5) ---------


def test_missing_config_file_is_rejected(tmp_path, monkeypatch, capsys):
    _use_project_dir(monkeypatch, tmp_path)
    monkeypatch.setattr(web_app, "bind_socket", _never_bind)

    with pytest.raises(SystemExit) as exc_info:
        web_app.main()

    assert exc_info.value.code == 1
    captured = capsys.readouterr()
    assert captured.err.startswith("Configuration error:")
    assert captured.out == ""


def test_empty_config_file_is_rejected(tmp_path, monkeypatch, capsys):
    _use_project_dir(monkeypatch, tmp_path)
    _write_config(tmp_path, "")
    monkeypatch.setattr(web_app, "bind_socket", _never_bind)

    with pytest.raises(SystemExit) as exc_info:
        web_app.main()

    assert exc_info.value.code == 1
    assert "empty" in capsys.readouterr().err


def test_non_mapping_config_root_is_rejected(tmp_path, monkeypatch, capsys):
    _use_project_dir(monkeypatch, tmp_path)
    _write_config(tmp_path, "- a\n- b\n")
    monkeypatch.setattr(web_app, "bind_socket", _never_bind)

    with pytest.raises(SystemExit) as exc_info:
        web_app.main()

    assert exc_info.value.code == 1
    assert "mapping" in capsys.readouterr().err


def test_invalid_db_path_is_rejected(tmp_path, monkeypatch, capsys):
    _use_project_dir(monkeypatch, tmp_path)
    _write_config(
        tmp_path,
        'db_path: "no-such-dir/history.db"\nfirewalls:\n  - name: fw-test\n',
    )
    monkeypatch.setattr(web_app, "bind_socket", _never_bind)

    with pytest.raises(SystemExit) as exc_info:
        web_app.main()

    assert exc_info.value.code == 1
    assert "db_path" in capsys.readouterr().err


def test_unusable_firewall_list_is_rejected(tmp_path, monkeypatch, capsys):
    _use_project_dir(monkeypatch, tmp_path)
    _write_config(tmp_path, "firewalls: []\n")
    monkeypatch.setattr(web_app, "bind_socket", _never_bind)

    with pytest.raises(SystemExit) as exc_info:
        web_app.main()

    assert exc_info.value.code == 1
    assert "firewalls" in capsys.readouterr().err


def test_invalid_web_port_is_rejected(tmp_path, monkeypatch, capsys):
    _use_project_dir(monkeypatch, tmp_path)
    _write_config(
        tmp_path, "web_port: -1\nfirewalls:\n  - name: fw-test\n"
    )
    monkeypatch.setattr(web_app, "bind_socket", _never_bind)

    with pytest.raises(SystemExit) as exc_info:
        web_app.main()

    assert exc_info.value.code == 1
    assert "web_port" in capsys.readouterr().err


def test_invalid_web_host_is_rejected(tmp_path, monkeypatch, capsys):
    _use_project_dir(monkeypatch, tmp_path)
    _write_config(
        tmp_path, 'web_host: ""\nfirewalls:\n  - name: fw-test\n'
    )
    monkeypatch.setattr(web_app, "bind_socket", _never_bind)

    with pytest.raises(SystemExit) as exc_info:
        web_app.main()

    assert exc_info.value.code == 1
    assert "web_host" in capsys.readouterr().err


# --- invalid fields the web process does not use never block it (RF-4) --


def test_invalid_retention_days_log_path_and_verify_do_not_block_startup(
    tmp_path, monkeypatch
):
    _use_project_dir(monkeypatch, tmp_path)
    _write_config(
        tmp_path,
        "retention_days: -1\n"
        'log_path: ""\n'
        "firewalls:\n"
        "  - name: fw-test\n"
        "    verify: not-a-recognized-form\n",
    )
    _allow_serving(monkeypatch, tmp_path)

    web_app.main()  # must not raise SystemExit

    assert len(_FakeServer.instances) == 1


# --- default host and port (RF-8) ------------------------------------------


def test_defaults_to_loopback_and_8501_when_unconfigured(tmp_path, monkeypatch):
    _use_project_dir(monkeypatch, tmp_path)
    _write_config(tmp_path, "firewalls:\n  - name: fw-test\n")
    _allow_serving(monkeypatch, tmp_path)
    bind_calls = []
    monkeypatch.setattr(
        web_app,
        "bind_socket",
        lambda host, port: bind_calls.append((host, port)) or object(),
    )

    web_app.main()

    assert bind_calls == [("127.0.0.1", 8501)]


# --- interval warning goes to stderr, never the log file (RF-6) ----------


def test_invalid_interval_warning_goes_to_stderr(tmp_path, monkeypatch, capsys):
    _use_project_dir(monkeypatch, tmp_path)
    _write_config(
        tmp_path, 'interval: "oops"\nfirewalls:\n  - name: fw-test\n'
    )
    _allow_serving(monkeypatch, tmp_path)

    web_app.main()

    captured = capsys.readouterr()
    assert captured.err.strip() == "Warning: Invalid interval value. Seted to 5 minutes by default"


def test_valid_interval_prints_no_warning(tmp_path, monkeypatch, capsys):
    _use_project_dir(monkeypatch, tmp_path)
    _write_config(tmp_path, "interval: 10\nfirewalls:\n  - name: fw-test\n")
    _allow_serving(monkeypatch, tmp_path)

    web_app.main()

    assert capsys.readouterr().err == ""


# --- the web process never opens or writes the tool's log file (RF-6) ----


def test_the_web_process_never_creates_the_log_file(tmp_path, monkeypatch):
    _use_project_dir(monkeypatch, tmp_path)
    _write_config(tmp_path, "firewalls:\n  - name: fw-test\n")
    _allow_serving(monkeypatch, tmp_path)

    web_app.main()

    assert not (tmp_path / "gp_monitor.log").exists()


# --- bind_socket failure (RF-8) --------------------------------------------


def test_bind_socket_failure_is_reported_and_exits(tmp_path, monkeypatch, capsys):
    _use_project_dir(monkeypatch, tmp_path)
    _write_config(
        tmp_path, "web_host: 0.0.0.0\nweb_port: 9000\nfirewalls:\n  - name: fw-test\n"
    )
    monkeypatch.setattr(
        web_app,
        "bind_socket",
        lambda host, port: (_ for _ in ()).throw(OSError("address in use")),
    )

    with pytest.raises(SystemExit) as exc_info:
        web_app.main()

    assert exc_info.value.code == 1
    captured = capsys.readouterr()
    assert "0.0.0.0" in captured.err
    assert "9000" in captured.err
    assert "OSError" in captured.err
    assert "address in use" not in captured.err


# --- working directory independence (RF-7) ---------------------------------


def test_reads_the_same_config_and_history_regardless_of_the_working_directory(
    tmp_path, monkeypatch
):
    _use_project_dir(monkeypatch, tmp_path)
    _write_config(tmp_path, "firewalls:\n  - name: fw-test\n")
    _allow_serving(monkeypatch, tmp_path)
    other_cwd = tmp_path.parent / "elsewhere"
    other_cwd.mkdir(exist_ok=True)
    monkeypatch.chdir(other_cwd)
    bind_calls = []
    monkeypatch.setattr(
        web_app,
        "bind_socket",
        lambda host, port: bind_calls.append((host, port)) or object(),
    )

    web_app.main()

    assert bind_calls == [("127.0.0.1", 8501)]
