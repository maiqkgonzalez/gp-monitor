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
