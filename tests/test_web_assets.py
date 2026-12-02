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


def test_js_has_no_external_origin_reference():
    text = _js_text()
    assert "http://" not in text
    assert "https://" not in text


def test_js_fetches_the_own_api_route_only():
    assert "/api/dashboard" in _js_text()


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
    """RNF-6: at most one fetch per action."""
    assert "AbortController" in _js_text()


def test_js_schedules_automatic_refresh_with_the_configured_interval():
    text = _js_text()
    assert "setInterval" in text
    assert "interval_minutes" in text


def test_js_has_a_manual_refresh_wired_to_the_refresh_button():
    assert "refresh-button" in _js_text()
