"""RF-9, RF-26, validation finding (minor 6b): the cards-title heading
("Firewall status") must hide along with the cards grid when the
selection is emptied, and reappear once it isn't -- a transition that
only exists in dashboard.js's own runtime behaviour, so it is executed
here (Node's vm module, no npm packages) rather than inferred from the
server's static HTML."""

import json
import shutil
import subprocess

import pytest

import config_reader

HARNESS_PATH = (
    config_reader.project_dir() / "tests" / "dashboard_js_cards_title_harness.js"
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


def test_cards_title_hides_with_an_empty_selection_and_returns():
    outcome = _run_harness()

    assert outcome["hiddenWithASelection"] is False
    assert outcome["hiddenWithAnEmptySelection"] is True
    assert outcome["hiddenAfterReselecting"] is False
