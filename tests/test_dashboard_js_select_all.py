"""Executes the real static/js/dashboard.js under Node (vm module, no npm
packages) to check Select all's own contract: one fetch for the whole
action -- not one per firewall checkbox (RNF-6) -- and, when it leaves
the selection empty, that single call still ends in zero actual network
requests, through fetchDashboard's own RF-26 guard."""

import json
import shutil
import subprocess

import pytest

import config_reader

HARNESS_PATH = config_reader.project_dir() / "tests" / "dashboard_js_select_all_harness.js"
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


def test_select_all_checks_every_box_with_exactly_one_fetch():
    outcome = _run_harness()

    assert outcome["allCheckedAfterSelectAll"] is True
    assert outcome["fetchCallsFromCheckingAll"] == 1


def test_select_all_leaving_the_selection_empty_makes_zero_requests():
    """RF-26: unchecking Select all with everything checked clears every
    box, and that must not cost a single network request, even though
    the orchestrator function itself still runs once."""
    outcome = _run_harness()

    assert outcome["allUncheckedAfterClearingAll"] is True
    assert outcome["fetchCallsFromClearingAll"] == 0
