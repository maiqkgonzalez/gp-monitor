from config_reader import unverified_firewall_names
from response_parser import (
    format_blocked_redirect_line,
    format_tls_failure_line,
    format_unverified_firewalls_line,
)


# --- format_tls_failure_line (RF-15, RF-17) --------------------------------


def test_format_tls_failure_line_with_gateway():
    line = format_tls_failure_line("fw-test", "gw-test")
    assert line == "fw-test [gw-test]: certificate verification failed"


def test_format_tls_failure_line_without_gateway_uses_marker():
    line = format_tls_failure_line("fw-test", None)
    assert line == "fw-test [<all gateways>]: certificate verification failed"


def test_format_tls_failure_line_never_contains_literal_none():
    assert "None" not in format_tls_failure_line("fw-test", None)


# --- format_blocked_redirect_line (RF-4, RF-17) ----------------------------


def test_format_blocked_redirect_line_with_gateway():
    line = format_blocked_redirect_line("fw-test", "gw-test")
    assert line == "fw-test [gw-test]: firewall answered with a redirect, not followed"


def test_format_blocked_redirect_line_without_gateway_uses_marker():
    line = format_blocked_redirect_line("fw-test", None)
    assert (
        line
        == "fw-test [<all gateways>]: firewall answered with a redirect, not followed"
    )


def test_format_blocked_redirect_line_never_contains_literal_none():
    assert "None" not in format_blocked_redirect_line("fw-test", None)


def test_warning_lines_never_contain_url_or_exception_text():
    lines = [
        format_tls_failure_line("fw-test", "gw-test"),
        format_blocked_redirect_line("fw-test", "gw-test"),
    ]
    for line in lines:
        assert "http://" not in line
        assert "https://" not in line
        assert "Error" not in line
        assert "Exception" not in line


# --- format_unverified_firewalls_line (RF-13) ------------------------------


def test_format_unverified_firewalls_line_single_name():
    line = format_unverified_firewalls_line(["fw-test"])
    assert line == "Certificate verification disabled for: fw-test"


def test_format_unverified_firewalls_line_multiple_names():
    line = format_unverified_firewalls_line(["fw-a", "fw-b"])
    assert line == "Certificate verification disabled for: fw-a, fw-b"


# --- config_reader.unverified_firewall_names (RF-13, RF-14 data) ----------


def test_unverified_firewall_names_returns_only_false():
    firewalls = [
        {"name": "fw-a", "verify": True},
        {"name": "fw-b", "verify": False},
        {"name": "fw-c", "verify": "/path/to/ca.pem"},
    ]
    assert unverified_firewall_names(firewalls) == ["fw-b"]


def test_unverified_firewall_names_preserves_order():
    firewalls = [
        {"name": "fw-b", "verify": False},
        {"name": "fw-a", "verify": False},
    ]
    assert unverified_firewall_names(firewalls) == ["fw-b", "fw-a"]


def test_unverified_firewall_names_empty_when_none_disabled():
    firewalls = [{"name": "fw-a", "verify": True}, {"name": "fw-b"}]
    assert unverified_firewall_names(firewalls) == []


def test_unverified_firewall_names_uses_fallback_for_unnamed_firewall():
    firewalls = [{"verify": False}]
    assert unverified_firewall_names(firewalls) == ["<unnamed>"]
