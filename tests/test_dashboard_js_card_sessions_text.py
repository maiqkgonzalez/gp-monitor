"""RF-12, U-25: each card's sessions text depends on card.state, not
just on whether card.sessions is known -- current sessions while
connected (capitalized: "Current sessions: "), last poll sessions
otherwise, and the unchanged "No sessions recorded" when there is no
reading at all. Executed through Node's vm
module (no npm packages) because this is dashboard.js's own runtime
behaviour, not something inferable from the server's static HTML."""

import json
import shutil
import subprocess

import pytest

import config_reader

HARNESS_PATH = (
    config_reader.project_dir()
    / "tests"
    / "dashboard_js_card_sessions_text_harness.js"
)
DASHBOARD_JS_PATH = config_reader.project_dir() / "static" / "js" / "dashboard.js"


def _run_harness():
    if shutil.which("node") is None:
        pytest.skip("node is not available in this environment")
    result = subprocess.run(
        ["node", str(HARNESS_PATH), str(DASHBOARD_JS_PATH)],
        capture_output=True,
        text=True,
        timeout=10,
    )
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)


def test_sessions_text_is_conditional_on_state():
    outcome = _run_harness()

    assert outcome["fw-connected"] == "Current sessions: 5"
    assert outcome["fw-connected-zero"] == "Current sessions: 0"
    assert outcome["fw-disconnected"] == "last poll sessions: 12"
    assert outcome["fw-error"] == "last poll sessions: 3"
    assert outcome["fw-no-data"] == "No sessions recorded"
