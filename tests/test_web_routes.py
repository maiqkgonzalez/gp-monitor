import re
import sqlite3
from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient

import config_reader
import database
import db_reader
import web_app
from config_reader import IntervalSetting, WebConfig

FIXED_NOW = datetime(2026, 1, 1, 0, 3, 0, tzinfo=timezone.utc)


def _get_firewalls_must_not_be_called(config):
    raise AssertionError("get_firewalls must never be called from the web process")


def _web_config(names=("fw-test",), interval_minutes=5):
    return WebConfig(
        host="127.0.0.1",
        port=8501,
        firewall_names=list(names),
        interval=IntervalSetting(interval_minutes, None),
    )


def _seed(tmp_path, monkeypatch, records):
    db_path = tmp_path / "test.db"
    monkeypatch.setattr(database, "DB_PATH", str(db_path))
    monkeypatch.setattr(db_reader, "_DB_PATH", str(db_path))
    database.create_table()
    database.insert_batch_records(records)
    return db_path


def _client(web_config, monkeypatch, now=FIXED_NOW):
    monkeypatch.setattr(
        config_reader, "get_firewalls", _get_firewalls_must_not_be_called
    )
    monkeypatch.setattr(web_app.clock, "utc_now", lambda: now)
    return TestClient(web_app.create_app(web_config))


# --- the JSON matches a seeded history (RF-21, RF-23, RF-33) --------------


def test_dashboard_data_matches_seeded_history(tmp_path, monkeypatch):
    _seed(
        tmp_path,
        monkeypatch,
        [
            {
                "firewall": "fw-test",
                "gateway": "gw-test",
                "users": 5,
                "timestamp": "2026-01-01 00:00:00",
                "status": "connected",
            }
        ],
    )
    client = _client(_web_config(), monkeypatch)

    response = client.get("/api/dashboard")

    assert response.status_code == 200
    body = response.json()
    assert body["ok"] is True
    assert body["cards"] == [
        {
            "firewall": "fw-test",
            "state": "connected",
            "sessions": 5,
            "max_sessions": 5,
        }
    ]
    assert body["status_line"]["has_data"] is True
    assert body["chart"]["buckets"] == ["2026-01-01 00:00"]
    assert body["interval_minutes"] == 5


def test_interval_minutes_in_the_json_tracks_the_configured_interval(
    tmp_path, monkeypatch
):
    """Every other test in this file relies on _web_config's own default
    of interval_minutes=5; this one uses a different value so the field
    is shown to actually track the configured interval, not just echo
    back a number that happens to match the default everywhere else."""
    _seed(
        tmp_path,
        monkeypatch,
        [
            {
                "firewall": "fw-test",
                "gateway": "gw-test",
                "users": 5,
                "timestamp": "2026-01-01 00:00:00",
                "status": "connected",
            }
        ],
    )
    client = _client(_web_config(interval_minutes=20), monkeypatch)

    body = client.get("/api/dashboard").json()

    assert body["interval_minutes"] == 20


def test_json_no_longer_carries_sessions_at_or_overdue(tmp_path, monkeypatch):
    """RF-23: the data route does not expose anything the view itself no
    longer shows (revision 6 drops the card's timestamp and the next
    reading's overdue flag)."""
    _seed(
        tmp_path,
        monkeypatch,
        [
            {
                "firewall": "fw-test",
                "gateway": "gw-test",
                "users": 5,
                "timestamp": "2026-01-01 00:00:00",
                "status": "connected",
            }
        ],
    )
    client = _client(_web_config(), monkeypatch)

    response = client.get("/api/dashboard")
    body = response.json()

    assert "sessions_at" not in body["cards"][0]
    assert "overdue" not in body["status_line"]
    assert "sessions_at" not in response.text
    assert "overdue" not in response.text


def test_json_never_leaks_paths_hosts_or_config_fields(tmp_path, monkeypatch):
    db_path = _seed(
        tmp_path,
        monkeypatch,
        [
            {
                "firewall": "fw-test",
                "gateway": "gw-test",
                "users": 5,
                "timestamp": "2026-01-01 00:00:00",
                "status": "connected",
            }
        ],
    )
    client = _client(_web_config(), monkeypatch)

    response = client.get("/api/dashboard")

    text = response.text
    for forbidden in (str(db_path), "api_key_env", "verify", "web_host", "host"):
        assert forbidden not in text


# --- cards and the status line never depend on the range (U-18) ----------


def test_cards_and_status_line_do_not_change_with_the_range(tmp_path, monkeypatch):
    _seed(
        tmp_path,
        monkeypatch,
        [
            {
                "firewall": "fw-test",
                "gateway": "gw-test",
                "users": 5,
                "timestamp": "2026-01-01 00:00:00",
                "status": "connected",
            }
        ],
    )
    client = _client(_web_config(), monkeypatch)

    last_day = client.get("/api/dashboard?range=last_day").json()
    last_30 = client.get("/api/dashboard?range=last_30_days").json()

    assert last_day["cards"] == last_30["cards"]
    assert last_day["status_line"] == last_30["status_line"]


def test_an_inverted_custom_range_keeps_cards_and_status_line(tmp_path, monkeypatch):
    _seed(
        tmp_path,
        monkeypatch,
        [
            {
                "firewall": "fw-test",
                "gateway": "gw-test",
                "users": 5,
                "timestamp": "2026-01-01 00:00:00",
                "status": "connected",
            }
        ],
    )
    client = _client(_web_config(), monkeypatch)

    normal = client.get("/api/dashboard?range=last_day").json()
    inverted = client.get(
        "/api/dashboard?range=custom&start=2026-01-05&end=2026-01-01"
    ).json()

    assert inverted["ok"] is True
    assert inverted["chart"] is None
    assert "range_error" in inverted
    assert inverted["cards"] == normal["cards"]
    assert inverted["status_line"] == normal["status_line"]


# --- empty selection (RF-26) ------------------------------------------------


def test_empty_selection_returns_selection_empty(tmp_path, monkeypatch):
    _seed(tmp_path, monkeypatch, [])
    client = _client(_web_config(names=("fw-test",)), monkeypatch)

    response = client.get("/api/dashboard?firewall=fw-does-not-exist")

    assert response.json() == {"ok": True, "selection_empty": True}


# --- "no data": missing file or valid store without the table (RF-39) ----


def test_missing_history_file_is_no_data_and_is_not_created(tmp_path, monkeypatch):
    monkeypatch.setattr(config_reader, "get_firewalls", _get_firewalls_must_not_be_called)
    monkeypatch.setattr(web_app.clock, "utc_now", lambda: FIXED_NOW)
    monkeypatch.setattr(db_reader, "_DB_PATH", str(tmp_path / "missing.db"))
    client = TestClient(web_app.create_app(_web_config()))

    response = client.get("/api/dashboard")

    assert response.status_code == 200
    body = response.json()
    assert body["ok"] is True
    assert body["no_data"] is True
    assert body["cards"] == [
        {
            "firewall": "fw-test",
            "state": "no_data",
            "sessions": None,
            "max_sessions": None,
        }
    ]
    assert not (tmp_path / "missing.db").exists()


def test_store_without_the_records_table_is_no_data_and_is_not_altered(
    tmp_path, monkeypatch
):
    db_path = tmp_path / "empty.db"
    with sqlite3.connect(db_path) as conn:
        conn.execute("CREATE TABLE something_else (id INTEGER)")
    monkeypatch.setattr(config_reader, "get_firewalls", _get_firewalls_must_not_be_called)
    monkeypatch.setattr(web_app.clock, "utc_now", lambda: FIXED_NOW)
    monkeypatch.setattr(db_reader, "_DB_PATH", str(db_path))
    client = TestClient(web_app.create_app(_web_config()))

    response = client.get("/api/dashboard")

    body = response.json()
    assert body["ok"] is True
    assert body["no_data"] is True
    with sqlite3.connect(db_path) as conn:
        tables = conn.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table'"
        ).fetchall()
    assert tables == [("something_else",)]


# --- a corrupted file is a query failure, not "no data" (RF-24, RF-39) ---


def test_corrupted_file_returns_503_without_a_traceback(tmp_path, monkeypatch):
    db_path = tmp_path / "corrupted.db"
    db_path.write_text("not a sqlite file at all")
    monkeypatch.setattr(config_reader, "get_firewalls", _get_firewalls_must_not_be_called)
    monkeypatch.setattr(web_app.clock, "utc_now", lambda: FIXED_NOW)
    monkeypatch.setattr(db_reader, "_DB_PATH", str(db_path))
    client = TestClient(web_app.create_app(_web_config()))

    response = client.get("/api/dashboard")

    assert response.status_code == 503
    body = response.json()
    assert body == {"ok": False, "error_type": "DatabaseError"}
    assert "Traceback" not in response.text
    assert "not a database" not in response.text


# --- an unknown range is 400 (RF-26) ---------------------------------------


def test_unknown_range_returns_400(tmp_path, monkeypatch):
    _seed(
        tmp_path,
        monkeypatch,
        [
            {
                "firewall": "fw-test",
                "gateway": "gw-test",
                "users": 5,
                "timestamp": "2026-01-01 00:00:00",
                "status": "connected",
            }
        ],
    )
    client = _client(_web_config(), monkeypatch)

    response = client.get("/api/dashboard?range=last_year")

    assert response.status_code == 400
    assert response.json() == {"ok": False, "error": "unknown_range"}


# --- no CORS headers, ever (RF-22) ------------------------------------------


def test_no_cors_headers_even_with_a_foreign_origin(tmp_path, monkeypatch):
    _seed(tmp_path, monkeypatch, [])
    client = _client(_web_config(), monkeypatch)

    response = client.get(
        "/api/dashboard", headers={"Origin": "http://evil.example"}
    )

    for header in response.headers:
        assert not header.lower().startswith("access-control-")


# --- a fresh instant per fetch (decision 36, RF-28, RF-33) -----------------


def test_two_fetches_with_different_instants_shift_the_window_and_the_elapsed(
    tmp_path, monkeypatch
):
    _seed(
        tmp_path,
        monkeypatch,
        [
            {
                "firewall": "fw-test",
                "gateway": "gw-test",
                "users": 5,
                "timestamp": "2026-01-01 00:00:00",
                "status": "connected",
            }
        ],
    )
    monkeypatch.setattr(config_reader, "get_firewalls", _get_firewalls_must_not_be_called)
    instants = iter(
        [
            datetime(2026, 1, 1, 0, 3, 0, tzinfo=timezone.utc),
            datetime(2026, 1, 1, 0, 30, 0, tzinfo=timezone.utc),
        ]
    )
    monkeypatch.setattr(web_app.clock, "utc_now", lambda: next(instants))
    client = TestClient(web_app.create_app(_web_config()))

    first = client.get("/api/dashboard?range=last_day").json()
    second = client.get("/api/dashboard?range=last_day").json()

    assert first["range"] != second["range"]
    assert first["status_line"]["text"] != second["status_line"]["text"]


# --- get_firewalls is never invoked from any of these paths (RF-2) -------


def test_get_firewalls_is_never_invoked(tmp_path, monkeypatch):
    _seed(
        tmp_path,
        monkeypatch,
        [
            {
                "firewall": "fw-test",
                "gateway": "gw-test",
                "users": 5,
                "timestamp": "2026-01-01 00:00:00",
                "status": "connected",
            }
        ],
    )
    client = _client(_web_config(), monkeypatch)

    client.get("/api/dashboard")
    client.get("/api/dashboard?firewall=fw-does-not-exist")
    client.get("/api/dashboard?range=unknown")
    client.get("/static/vendor/VENDOR.md")
    client.get("/")
    # Reaching here without AssertionError means get_firewalls was never called.


def test_testkey_never_appears_in_html_json_or_the_history(tmp_path, monkeypatch):
    """Cross-cutting check used since spec 001: a fake secret must never
    leak into the rendered HTML, the JSON response or the history file
    itself."""
    secret = "TESTKEY123"
    monkeypatch.setenv("GP_WEB_SMOKE_KEY", secret)
    db_path = _seed(
        tmp_path,
        monkeypatch,
        [
            {
                "firewall": "fw-test",
                "gateway": "gw-test",
                "users": 5,
                "timestamp": "2026-01-01 00:00:00",
                "status": "connected",
            }
        ],
    )
    client = _client(_web_config(), monkeypatch)

    html = client.get("/").text
    api_body = client.get("/api/dashboard").text

    assert secret not in html
    assert secret not in api_body
    assert secret.encode() not in db_path.read_bytes()


# --- GET /: the shell, the view and the "loading" state (RF-9, RF-11, --
# --- RF-24, RF-25, RF-27, RF-35, RF-40) ------------------------------------


def test_index_serves_html_without_a_navigation_bar(tmp_path, monkeypatch):
    _seed(tmp_path, monkeypatch, [])
    client = _client(_web_config(), monkeypatch)

    response = client.get("/")

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/html")
    assert "<nav" not in response.text


def test_index_content_is_rendered_inside_the_base_layout(tmp_path, monkeypatch):
    _seed(tmp_path, monkeypatch, [])
    client = _client(_web_config(), monkeypatch)

    text = client.get("/").text

    assert text.index('id="app-brand"') < text.index('id="cards"')


def test_index_has_a_firewall_filter_selected_by_default_and_a_range_selector(
    tmp_path, monkeypatch
):
    _seed(tmp_path, monkeypatch, [])
    client = _client(_web_config(names=("fw-a", "fw-b")), monkeypatch)

    text = client.get("/").text

    assert 'name="firewall"' in text
    assert 'value="fw-a"' in text and 'value="fw-b"' in text
    assert text.count("checked") >= 2  # both selected by default (RF-25)
    assert 'name="range"' in text
    for value in ("last_day", "last_7_days", "last_30_days", "custom"):
        assert f'value="{value}"' in text


def test_index_has_a_chart_container_and_a_status_line(tmp_path, monkeypatch):
    _seed(tmp_path, monkeypatch, [])
    client = _client(_web_config(), monkeypatch)

    text = client.get("/").text

    assert 'id="chart"' in text
    assert 'id="status-line"' in text


def test_firewalls_are_sorted_alphabetically_in_filters_and_cards(
    tmp_path, monkeypatch
):
    _seed(tmp_path, monkeypatch, [])
    web_config = config_reader.validate_web_config(
        {"firewalls": [{"name": "fw-b"}, {"name": "fw-a"}, {"name": "fw-c"}]}
    )
    client = _client(web_config, monkeypatch)

    text = client.get("/").text
    positions = [text.find(f'value="{name}"') for name in ("fw-a", "fw-b", "fw-c")]
    assert all(position != -1 for position in positions)
    assert positions == sorted(positions)

    body = client.get("/api/dashboard").json()
    assert [card["firewall"] for card in body["cards"]] == ["fw-a", "fw-b", "fw-c"]


# --- the collapsible filters panel (RF-25, RF-27, RF-41) -----------------


def test_filters_toggle_button_has_an_accessible_name_and_aria_expanded(
    tmp_path, monkeypatch
):
    _seed(tmp_path, monkeypatch, [])
    client = _client(_web_config(), monkeypatch)

    text = client.get("/").text

    button_match = re.search(r'<button[^>]*id="filters-toggle"[^>]*>', text)
    assert button_match, "no button with id=\"filters-toggle\" found"
    button_tag = button_match.group(0)
    assert re.search(r'aria-label="[^"]+"', button_tag)
    assert 'aria-expanded="false"' in button_tag  # served collapsed
    assert 'aria-controls="filters-panel"' in button_tag


def test_app_brand_is_the_toggle_buttons_adjacent_sibling(tmp_path, monkeypatch):
    _seed(tmp_path, monkeypatch, [])
    client = _client(_web_config(), monkeypatch)

    text = client.get("/").text

    assert '<span id="app-brand">GP-Monitor 🌎</span>' in text

    button_end = text.index("</button>") + len("</button>")
    brand_start = text.index('<span id="app-brand">')
    assert text[button_end:brand_start].strip() == ""


def test_the_filter_controls_live_inside_the_panel(tmp_path, monkeypatch):
    _seed(tmp_path, monkeypatch, [])
    client = _client(_web_config(names=("fw-a", "fw-b")), monkeypatch)

    text = client.get("/").text

    panel_match = re.search(
        r'<aside[^>]*id="filters-panel"[^>]*>(.*?)</aside>', text, re.DOTALL
    )
    assert panel_match, 'no <aside id="filters-panel"> found'
    panel_html = panel_match.group(1)

    assert 'name="firewall"' in panel_html
    assert 'id="range-select"' in panel_html
    assert 'id="range-start"' in panel_html
    assert 'id="range-end"' in panel_html


def test_filters_panel_has_its_title_as_a_heading(
    tmp_path, monkeypatch
):
    _seed(tmp_path, monkeypatch, [])
    client = _client(_web_config(), monkeypatch)

    text = client.get("/").text

    panel_match = re.search(
        r'<aside[^>]*id="filters-panel"[^>]*>(.*?)</aside>', text, re.DOTALL
    )
    assert panel_match, 'no <aside id="filters-panel"> found'
    panel_html = panel_match.group(1)

    heading_match = re.search(
        r'<h2[^>]*id="filters-title"[^>]*>(.*?)</h2>', panel_html, re.DOTALL
    )
    assert heading_match, 'no <h2 id="filters-title"> found'

    button_match = re.search(
        r'<button[^>]*id="filters-section-toggle"[^>]*>(.*?)</button>',
        heading_match.group(1),
        re.DOTALL,
    )
    assert button_match, 'no button with id="filters-section-toggle" found'
    assert 'class="disclosure panel-title"' in button_match.group(0)
    assert 'aria-expanded="true"' in button_match.group(0)
    assert 'aria-controls="filters-sections"' in button_match.group(0)
    assert "Filters" in button_match.group(1)


def test_filters_sections_contains_firewalls_and_range_and_is_served_expanded(
    tmp_path, monkeypatch
):
    _seed(tmp_path, monkeypatch, [])
    client = _client(_web_config(), monkeypatch)

    text = client.get("/").text

    opening_match = re.search(r'<div[^>]*id="filters-sections"[^>]*>', text)
    assert opening_match, 'no div with id="filters-sections" found'
    assert "collapsed" not in opening_match.group(0)

    # #filters-sections nests exactly two <div ...> of its own
    # (#firewall-list, #range-fields), so its own closing </div> is the
    # third one after the opening tag.
    cursor = opening_match.end()
    for _ in range(3):
        closing_index = text.index("</div>", cursor)
        cursor = closing_index + len("</div>")
    sections_html = text[opening_match.end() : closing_index]

    assert 'aria-label="Firewalls"' in sections_html
    assert 'aria-label="Range"' in sections_html
    assert 'id="status-line"' not in sections_html
    assert text.index('id="status-line"') > cursor


def test_filters_card_wraps_the_title_and_sections_but_not_the_status_line(
    tmp_path, monkeypatch
):
    _seed(tmp_path, monkeypatch, [])
    client = _client(_web_config(), monkeypatch)

    text = client.get("/").text

    card_match = re.search(r'<div\s+class="filters-card">', text)
    assert card_match, 'no <div class="filters-card"> found'

    # .filters-card nests exactly two <div ...> of its own
    # (#filters-sections, which in turn nests #firewall-list and
    # #range-fields), so its own closing </div> is the fourth one after
    # the opening tag.
    cursor = card_match.end()
    for _ in range(4):
        closing_index = text.index("</div>", cursor)
        cursor = closing_index + len("</div>")
    card_html = text[card_match.end() : closing_index]

    assert 'id="filters-title"' in card_html
    assert 'id="filters-sections"' in card_html
    assert 'id="status-line"' not in card_html
    assert text.index('id="status-line"') > cursor


def test_filters_panel_is_served_collapsed_not_expanded(tmp_path, monkeypatch):
    _seed(tmp_path, monkeypatch, [])
    client = _client(_web_config(), monkeypatch)

    text = client.get("/").text

    panel_match = re.search(r'<aside[^>]*id="filters-panel"[^>]*>', text)
    assert panel_match, 'no <aside id="filters-panel"> found'
    assert "collapsed" in panel_match.group(0)


# --- the expandable firewall list and Select all (RF-25, RF-42) ---------


def test_firewall_list_toggle_has_aria_expanded_and_is_served_expanded(
    tmp_path, monkeypatch
):
    _seed(tmp_path, monkeypatch, [])
    client = _client(_web_config(), monkeypatch)

    text = client.get("/").text

    button_match = re.search(r'<button[^>]*id="firewall-list-toggle"[^>]*>', text)
    assert button_match, 'no button with id="firewall-list-toggle" found'
    assert 'aria-expanded="true"' in button_match.group(0)
    assert 'aria-controls="firewall-list"' in button_match.group(0)

    button_start = button_match.end()
    button_end = text.index("</button>", button_start)
    assert "Firewalls" in text[button_start:button_end]
    assert "<legend>Firewalls</legend>" not in text

    list_match = re.search(r'<div[^>]*id="firewall-list"[^>]*>', text)
    assert list_match, 'no div with id="firewall-list" found'
    assert "collapsed" not in list_match.group(0)


def test_select_all_is_the_last_checkbox_and_is_checked_by_default(
    tmp_path, monkeypatch
):
    _seed(tmp_path, monkeypatch, [])
    client = _client(_web_config(names=("fw-a", "fw-b")), monkeypatch)

    text = client.get("/").text

    list_match = re.search(
        r'<div[^>]*id="firewall-list"[^>]*>(.*?)</div>', text, re.DOTALL
    )
    assert list_match, 'no div with id="firewall-list" found'
    list_html = list_match.group(1)

    select_all_index = list_html.find('id="select-all-firewalls"')
    first_firewall_index = list_html.find('name="firewall"')
    assert select_all_index != -1
    assert first_firewall_index != -1
    assert select_all_index > first_firewall_index  # Select all comes last

    select_all_tag = re.search(
        r'<input[^>]*id="select-all-firewalls"[^>]*>', list_html
    ).group(0)
    assert "checked" in select_all_tag  # every firewall is checked by default


# --- the expandable range section (RF-25, RF-42) --------------------------


def test_range_toggle_has_aria_expanded_and_is_served_expanded(
    tmp_path, monkeypatch
):
    _seed(tmp_path, monkeypatch, [])
    client = _client(_web_config(), monkeypatch)

    text = client.get("/").text

    button_match = re.search(r'<button[^>]*id="range-toggle"[^>]*>', text)
    assert button_match, 'no button with id="range-toggle" found'
    assert 'aria-expanded="true"' in button_match.group(0)
    assert 'aria-controls="range-fields"' in button_match.group(0)

    fields_match = re.search(r'<div[^>]*id="range-fields"[^>]*>', text)
    assert fields_match, 'no div with id="range-fields" found'
    assert "collapsed" not in fields_match.group(0)


def test_the_range_controls_live_inside_the_range_fields_block(
    tmp_path, monkeypatch
):
    _seed(tmp_path, monkeypatch, [])
    client = _client(_web_config(), monkeypatch)

    text = client.get("/").text

    fields_match = re.search(
        r'<div[^>]*id="range-fields"[^>]*>(.*?)</div>', text, re.DOTALL
    )
    assert fields_match, 'no div with id="range-fields" found'
    fields_html = fields_match.group(1)

    assert 'id="range-select"' in fields_html
    assert 'id="range-start"' in fields_html
    assert 'id="range-end"' in fields_html


def test_status_line_lives_at_the_end_of_the_filters_panel(tmp_path, monkeypatch):
    """The status text lives at the end of the filters panel, pinned to
    its bottom-right corner."""
    _seed(tmp_path, monkeypatch, [])
    client = _client(_web_config(), monkeypatch)

    text = client.get("/").text

    panel_start = text.index('id="filters-panel"')
    panel_end = text.index("</aside>")
    panel_html = text[panel_start:panel_end]
    assert 'id="status-line"' in panel_html

    last_fieldset_end = panel_html.rindex("</fieldset>")
    status_line_index = panel_html.index('id="status-line"')
    assert status_line_index > last_fieldset_end


def test_status_line_is_absent_from_the_json_with_an_empty_selection(
    tmp_path, monkeypatch
):
    """RF-26, decision 35: with no firewall selected, the status line has
    nothing to say and is not part of the response at all."""
    _seed(tmp_path, monkeypatch, [])
    client = _client(_web_config(names=("fw-test",)), monkeypatch)

    body = client.get("/api/dashboard?firewall=fw-does-not-exist").json()

    assert "status_line" not in body


# --- the firewall card's section title and figure (RF-9, RF-11, RF-12) ---


def test_cards_title_is_served_before_the_grid(tmp_path, monkeypatch):
    _seed(tmp_path, monkeypatch, [])
    client = _client(_web_config(), monkeypatch)

    text = client.get("/").text

    title_match = re.search(r'<h2[^>]*id="cards-title"[^>]*>Summary</h2>', text)
    assert title_match, 'no <h2 id="cards-title">Summary</h2> found'
    assert title_match.start() < text.index('id="cards"')


def test_cards_and_chart_live_in_their_own_section_card(tmp_path, monkeypatch):
    _seed(tmp_path, monkeypatch, [])
    client = _client(_web_config(), monkeypatch)

    text = client.get("/").text

    sections = re.findall(
        r'<section class="section-card"[^>]*>(.*?)</section>', text, re.DOTALL
    )
    assert len(sections) == 2, "expected exactly two .section-card sections"

    cards_section, chart_section = sections
    assert 'id="cards-title"' in cards_section
    assert 'id="cards"' in cards_section
    assert 'id="chart-title"' in chart_section
    assert 'id="chart"' in chart_section


def test_no_card_field_contains_a_timestamp_string(tmp_path, monkeypatch):
    """RF-12, U-25: the card dropped its timestamp for good -- not just
    the sessions_at key (already covered elsewhere), but any value that
    looks like one, in any field of any card."""
    _seed(
        tmp_path,
        monkeypatch,
        [
            {
                "firewall": "fw-test",
                "gateway": "gw-test",
                "users": 5,
                "timestamp": "2026-01-01 00:00:00",
                "status": "connected",
            }
        ],
    )
    client = _client(_web_config(), monkeypatch)

    body = client.get("/api/dashboard").json()

    timestamp_pattern = re.compile(r"\d{4}-\d{2}-\d{2} \d{2}:\d{2}")
    for card in body["cards"]:
        for value in card.values():
            assert not timestamp_pattern.search(str(value))


def test_index_shows_loading_not_no_data(tmp_path, monkeypatch):
    """RF-24, decision 42: 'loading' and 'no data' are two distinct texts;
    before the first fetch the view never shows the 'no data' text."""
    _seed(tmp_path, monkeypatch, [])
    client = _client(_web_config(), monkeypatch)

    text = client.get("/").text

    assert "Loading" in text
    assert "no data" not in text.lower()


def test_index_shows_utc_markers_next_to_date_controls_and_the_chart_title(
    tmp_path, monkeypatch
):
    """RF-35: since revision 6, only two places ever carry a time -- the
    date controls and the chart's own axis -- and the chart's own marker
    is a permanent heading, never inside #chart, so renderChart()'s own
    clearing of that element (chartEl.textContent = "") can never erase
    it. The dynamic half of this guarantee -- that it is still there
    after a real fetch/render cycle, including the "no data" shape, not
    just in the server's initial HTML -- is covered by
    test_dashboard_js_chart_utc_marker.py, which actually runs
    dashboard.js instead of only reading what the server serves before
    any JavaScript executes."""
    _seed(tmp_path, monkeypatch, [])
    client = _client(_web_config(), monkeypatch)

    text = client.get("/").text

    assert "Start (UTC)" in text
    assert "End (UTC)" in text

    title_match = re.search(r"<h2[^>]*>Historical \(UTC\)</h2>", text)
    assert title_match, 'no "Historical (UTC)" heading found'
    assert title_match.end() < text.index('id="chart"')


def test_index_has_no_reference_to_an_external_origin(tmp_path, monkeypatch):
    _seed(tmp_path, monkeypatch, [])
    client = _client(_web_config(), monkeypatch)

    text = client.get("/").text

    assert "http://" not in text
    assert "https://" not in text
