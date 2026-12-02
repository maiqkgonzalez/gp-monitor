"""RF-35, validation finding (blocking 1): the UTC marker next to the
chart must stay visible in the state the user actually sees after data
has rendered -- not only in the placeholder text that used to live
inside #chart and that renderChart() erases on every paint, including
the "no data" shape. Executes the real static/js/dashboard.js under
Node (vm module, no npm packages), going through real fetch -> render
cycles, not just the server's initial HTML."""

import json
import shutil
import subprocess

import pytest

import config_reader

HARNESS_PATH = (
    config_reader.project_dir() / "tests" / "dashboard_js_chart_utc_marker_harness.js"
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


def test_utc_marker_survives_a_real_render_with_data():
    outcome = _run_harness()

    assert outcome["chartHasContentAfterRealData"] is True
    assert outcome["markerTextAfterRealData"] == "Sessions over time (UTC)"


def test_utc_marker_survives_an_empty_selection_and_the_no_data_shape():
    outcome = _run_harness()

    assert outcome["markerTextWithEmptySelection"] == "Sessions over time (UTC)"
    assert outcome["markerTextAfterNoData"] == "Sessions over time (UTC)"
