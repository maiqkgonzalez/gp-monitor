"""Executes the real static/js/dashboard.js under Node (vm module, no npm
packages) with a minimal DOM and a mock ECharts, to catch a bug that pure
text/regex assertions on the source (see test_web_assets.py) cannot see:
whether the chart's DOM node survives a second render after a filter
change, not just whether the right functions get called."""

import json
import shutil
import subprocess

import pytest

import config_reader

HARNESS_PATH = config_reader.project_dir() / "tests" / "dashboard_js_chart_lifecycle_harness.js"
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


def test_chart_container_keeps_its_node_across_a_filter_change():
    outcome = _run_harness()

    assert outcome["fetchCalls"] == 3
    assert outcome["childrenAfterFirst"] == 1

    # The bug: renderChart() unconditionally cleared the chart container's
    # DOM content on every call, even when an ECharts instance already
    # owned it, detaching the chart from the page on every render after the
    # first. A real request still fires (fetchCalls keeps growing) and
    # nothing throws, matching exactly what was observed in a real browser.
    assert outcome["childrenAfterSecond"] == 1
    assert outcome["firstNodeStillAttachedAfterSecond"] is True
    assert outcome["childrenAfterThird"] == 1
