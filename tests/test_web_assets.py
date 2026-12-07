import hashlib
import re

import config_reader

VENDOR_DIR = config_reader.project_dir() / "static" / "vendor"
STATIC_DIR = config_reader.project_dir() / "static"
CSS_PATH = STATIC_DIR / "css" / "dashboard.css"
JS_PATH = STATIC_DIR / "js" / "dashboard.js"


def test_echarts_vendor_file_exists():
    assert (VENDOR_DIR / "echarts.min.js").is_file()


def test_echarts_sha256_matches_vendor_md():
    recorded = re.search(
        r"SHA-256:\s*`([a-f0-9]{64})`", (VENDOR_DIR / "VENDOR.md").read_text()
    ).group(1)

    actual = hashlib.sha256((VENDOR_DIR / "echarts.min.js").read_bytes()).hexdigest()

    assert actual == recorded


# --- dashboard.css: the three measurable theme conditions (RF-32) --------


def _css_text():
    return CSS_PATH.read_text()


def _relative_luminance(hex_color: str) -> float:
    hex_color = hex_color.lstrip("#")
    r, g, b = (int(hex_color[i : i + 2], 16) / 255 for i in (0, 2, 4))
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def _css_variable(name: str) -> str:
    match = re.search(rf"{re.escape(name)}\s*:\s*(#[0-9a-fA-F]{{6}})", _css_text())
    assert match, f"{name} not found as a hex color in dashboard.css"
    return match.group(1)


def _css_rule_body(selector_pattern: str) -> str:
    """The `{ ... }` body of the first rule whose selector matches
    `selector_pattern`, a regex (already escaped by the caller where
    needed)."""
    match = re.search(selector_pattern + r"[^{]*\{([^}]*)\}", _css_text())
    assert match, f"no CSS rule found for selector matching {selector_pattern!r}"
    return match.group(1)


def test_background_is_not_pure_black_and_is_darker_than_the_surface():
    bg = _css_variable("--bg")
    surface = _css_variable("--surface")

    assert bg.lower() != "#000000"
    assert _relative_luminance(bg) < _relative_luminance(surface)


def test_cards_and_panels_use_a_1px_border():
    assert re.search(r"border:\s*1px\s+solid", _css_text())


def test_no_rule_applies_a_box_shadow_with_a_blur_radius_over_2px():
    text = _css_text()
    for match in re.finditer(r"box-shadow\s*:\s*([^;]+);", text):
        # 'offset-x offset-y blur-radius ...': the third length is the blur.
        numbers = re.findall(r"(-?\d+(?:\.\d+)?)px", match.group(1))
        if len(numbers) >= 3:
            assert abs(float(numbers[2])) <= 2


# --- navigation bar as a card (RF-40, U-21, decision 45) -----------------


def test_nav_bar_shares_the_cards_background_and_border_variables():
    nav_rule = _css_rule_body(r'nav\[aria-label="Views"\]')
    assert "var(--surface)" in nav_rule
    assert re.search(r"border\s*:\s*1px\s+solid\s+var\(--border\)", nav_rule)


def test_nav_active_entry_declares_its_own_size_weight_and_spacing():
    """Decision 45: the active entry's size, weight and spacing are
    declared on its own rule, not inherited from the surrounding text."""
    active_rule = _css_rule_body(r'nav\[aria-label="Views"\]\s+a\[aria-current="page"\]')
    assert "font-size" in active_rule
    assert "font-weight" in active_rule
    assert "letter-spacing" in active_rule


# --- the card's status text (RF-11, decision 44) --------------------------


def _rem_font_size(rule_body: str) -> float:
    match = re.search(r"font-size\s*:\s*([\d.]+)rem", rule_body)
    assert match, f"no rem font-size found in rule: {rule_body!r}"
    return float(match.group(1))


def test_card_status_text_declares_italic_normal_weight_and_a_smaller_size():
    status_text_rule = _css_rule_body(r"\.status-text")
    body_rule = _css_rule_body(r"\.sessions,\s*\n\s*\.max-sessions")

    assert re.search(r"font-style\s*:\s*italic", status_text_rule)
    assert re.search(r"font-weight\s*:\s*normal", status_text_rule)
    assert _rem_font_size(status_text_rule) < _rem_font_size(body_rule)


def test_font_family_uses_the_system_ui_stack():
    assert "system-ui" in _css_text()


def test_no_prefers_color_scheme_media_query():
    assert "prefers-color-scheme" not in _css_text()


def test_no_at_font_face_or_font_file_references():
    text = _css_text()
    assert "@font-face" not in text
    for extension in (".woff", ".woff2", ".ttf", ".otf", ".eot"):
        assert extension not in text


def test_css_has_no_external_origin_reference():
    text = _css_text()
    assert "http://" not in text
    assert "https://" not in text


# --- dashboard.js: structure, not behavior (RNF-2, RF-15, RF-16, RF-28) --


def _js_text():
    return JS_PATH.read_text()


def _extract_function_body(text: str, name: str) -> str:
    """Returns the body of `function name(...) { ... }`, found by
    counting braces instead of a naive regex that would stop at the
    function's first nested `}`. Used so these tests check that the
    right DOM element's event actually calls the right function -- not
    just that both substrings appear somewhere in the file."""
    match = re.search(rf"function\s+{re.escape(name)}\s*\([^)]*\)\s*\{{", text)
    assert match, f"no 'function {name}(...)' declaration found"
    depth = 1
    i = match.end()
    while depth > 0:
        if text[i] == "{":
            depth += 1
        elif text[i] == "}":
            depth -= 1
        i += 1
    return text[match.end() : i - 1]


def _element_variable(text: str, element_id: str) -> str:
    match = re.search(
        rf'var\s+(\w+)\s*=\s*document\.getElementById\(\s*["\']{re.escape(element_id)}["\']\s*\)',
        text,
    )
    assert match, f"no variable assigned from getElementById('{element_id}')"
    return match.group(1)


def test_js_has_no_external_origin_reference():
    text = _js_text()
    assert "http://" not in text
    assert "https://" not in text


def test_js_fetches_the_own_api_route_only():
    assert "/api/dashboard" in _js_text()


def test_fetch_dashboard_function_calls_fetch_against_the_api_route():
    """The substring check above only proves the text appears
    somewhere; this proves it is inside fetchDashboard's own call to
    the global fetch()."""
    body = _extract_function_body(_js_text(), "fetchDashboard")
    assert re.search(r"\bfetch\(", body)
    assert "/api/dashboard" in body


def test_render_function_updates_cards_and_the_status_line():
    body = _extract_function_body(_js_text(), "render")
    assert "renderCards(" in body
    assert "renderStatusLine(" in body


def test_render_cards_paints_x_sessions_without_a_timestamp():
    """RF-12, U-25: the card shows 'X sessions' and nothing else next to
    it -- no sessions_at and no leftover reference to one."""
    body = _extract_function_body(_js_text(), "renderCards")
    assert '" sessions"' in body
    assert "sessions_at" not in body
    assert "UTC" not in body


def test_refresh_button_click_is_wired_to_fetch_dashboard():
    text = _js_text()
    var_name = _element_variable(text, "refresh-button")
    assert re.search(
        rf"{re.escape(var_name)}\.addEventListener\(\s*[\"']click[\"']\s*,\s*fetchDashboard\s*\)",
        text,
    ), f"{var_name}.addEventListener('click', fetchDashboard) not found"


def test_range_start_and_end_date_changes_are_wired_to_fetch_dashboard():
    text = _js_text()
    for element_id in ("range-start", "range-end"):
        var_name = _element_variable(text, element_id)
        assert re.search(
            rf"{re.escape(var_name)}\.addEventListener\(\s*[\"']change[\"']\s*,\s*fetchDashboard\s*\)",
            text,
        ), f"{var_name}.addEventListener('change', fetchDashboard) not found"


def test_range_select_change_handler_calls_fetch_dashboard():
    text = _js_text()
    var_name = _element_variable(text, "range-select")
    handler_start = re.search(
        rf"{re.escape(var_name)}\.addEventListener\(\s*[\"']change[\"']\s*,\s*function\s*\([^)]*\)\s*\{{",
        text,
    )
    assert handler_start, f"{var_name}.addEventListener('change', function...) not found"
    depth = 1
    i = handler_start.end()
    while depth > 0:
        if text[i] == "{":
            depth += 1
        elif text[i] == "}":
            depth -= 1
        i += 1
    handler_body = text[handler_start.end() : i - 1]
    assert "fetchDashboard()" in handler_body


def test_firewall_checkbox_changes_are_wired_to_fetch_dashboard():
    text = _js_text()
    assert re.search(
        r'querySelectorAll\(\s*[\'"]input\[name="firewall"\][\'"]\s*\)'
        r"\.forEach\(\s*function\s*\(\s*(\w+)\s*\)\s*\{\s*"
        r'\1\.addEventListener\(\s*["\']change["\']\s*,\s*fetchDashboard\s*\)',
        text,
    ), "firewall checkboxes are not wired to call fetchDashboard on change"


def test_initial_load_calls_fetch_dashboard():
    """fetchDashboard() must run once on its own at the bottom of the
    file, not only in response to an event -- otherwise the first
    render would never happen."""
    text = _js_text()
    assert re.search(r"^\s*fetchDashboard\(\);\s*$", text, re.MULTILINE)


def test_js_uses_connect_nulls_false_so_gaps_show():
    assert re.search(r"connectNulls\s*:\s*false", _js_text())


def test_js_wires_up_emphasis_and_blur_for_hover_highlighting():
    """RF-16: ECharts resolves the hover/legend highlight on its own once
    a series carries emphasis.focus and a blur style; this just checks
    dashboard.js sets them, not the resulting pixels."""
    text = _js_text()
    assert re.search(r"emphasis\s*:\s*\{[^}]*focus\s*:\s*['\"]series['\"]", text)
    assert "blur" in text


def test_js_has_an_in_flight_guard():
    """RNF-6: at most one fetch per action. fetchDashboard must create
    and use its own AbortController, not just mention the name."""
    body = _extract_function_body(_js_text(), "fetchDashboard")
    assert re.search(r"new\s+AbortController\(\)", body)
    assert re.search(r"signal\s*:", body)


def test_auto_refresh_schedules_fetch_dashboard_itself():
    """setInterval must be called with fetchDashboard, not some other
    function, and render() must be the one deciding the interval
    (RF-28)."""
    schedule_body = _extract_function_body(_js_text(), "scheduleAutoRefresh")
    assert re.search(r"setInterval\(\s*fetchDashboard\s*,", schedule_body)
    render_body = _extract_function_body(_js_text(), "render")
    assert "scheduleAutoRefresh(" in render_body
    assert "interval_minutes" in render_body
