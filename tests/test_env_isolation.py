import os


def test_b_gp_monitor_config_is_unset_by_default():
    assert os.environ.get("GP_MONITOR_CONFIG") is None


def test_a_setting_gp_monitor_config_does_not_leak_to_other_tests(monkeypatch):
    monkeypatch.setenv("GP_MONITOR_CONFIG", "/tmp/should-not-leak.yaml")
    assert os.environ.get("GP_MONITOR_CONFIG") == "/tmp/should-not-leak.yaml"
