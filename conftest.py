import sys
import warnings
from pathlib import Path

import pytest

# Root-level scripts are imported by plain module name (see AGENTS.md), so
# tests under tests/ need the repo root on sys.path.
sys.path.insert(0, str(Path(__file__).parent))


@pytest.fixture(autouse=True)
def isolate_warnings_filters():
    """Save and restore warnings.filters around every test, so a test that
    silences a warning (e.g. via urllib3.disable_warnings) never leaks that
    into another test regardless of execution order."""
    with warnings.catch_warnings():
        yield


@pytest.fixture(autouse=True)
def isolate_gp_monitor_config(monkeypatch):
    """Remove GP_MONITOR_CONFIG from the environment before every test, so the
    suite never resolves the real config.yaml of whoever runs it (spec 003,
    RNF-4). Tests that need the variable set it explicitly via monkeypatch."""
    monkeypatch.delenv("GP_MONITOR_CONFIG", raising=False)
