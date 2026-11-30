from response_parser import (
    classify,
    format_error_line,
    format_internal_failure_line,
    gateway_label,
    redact,
    sanitize_message,
)


def test_gateway_label_returns_gateway_when_present():
    assert gateway_label("gw-test") == "gw-test"


def test_gateway_label_marks_missing_gateway():
    assert gateway_label(None) == "<all gateways>"
    assert gateway_label("") == "<all gateways>"


def test_format_error_line_with_code_and_message():
    line = format_error_line("fw-test", "gw-test", "3", "Invalid gateway")
    assert line == "fw-test [gw-test]: error 3: Invalid gateway"


def test_format_error_line_with_only_code():
    line = format_error_line("fw-test", "gw-test", "3", None)
    assert line == "fw-test [gw-test]: error 3"


def test_format_error_line_with_only_message():
    line = format_error_line("fw-test", "gw-test", None, "Invalid gateway")
    assert line == "fw-test [gw-test]: Invalid gateway"


def test_format_error_line_with_neither_code_nor_message():
    line = format_error_line("fw-test", "gw-test", None, None)
    assert line == "fw-test [gw-test]: unspecified error"


def test_format_error_line_empty_message_after_sanitizing_counts_as_absent():
    sanitized = sanitize_message("\x01\x02\x03")
    assert sanitized == ""

    with_empty = format_error_line("fw-test", "gw-test", None, sanitized)
    with_none = format_error_line("fw-test", "gw-test", None, None)
    assert with_empty == with_none == "fw-test [gw-test]: unspecified error"


def test_format_error_line_message_discarded_by_redact_counts_as_absent():
    body = (
        '<response status="error" code="3">'
        "<msg><line>Error for key TESTKEY123</line></msg>"
        "</response>"
    )
    outcome = classify(body)
    sanitized = sanitize_message(outcome.error_message)
    redacted = redact(sanitized, {"TESTKEY123"})
    assert redacted is None

    discarded = format_error_line("fw-test", "gw-test", outcome.error_code, redacted)
    never_sent = format_error_line("fw-test", "gw-test", "3", None)
    assert discarded == never_sent == "fw-test [gw-test]: error 3"


def test_format_error_line_strips_surrounding_whitespace_from_code():
    line = format_error_line("fw-test", "gw-test", "  7  ", None)
    assert line == "fw-test [gw-test]: error 7"


def test_format_error_line_without_gateway_uses_marker():
    line = format_error_line("fw-test", None, "3", "Invalid key")
    assert "<all gateways>" in line
    assert line == "fw-test [<all gateways>]: error 3: Invalid key"


def test_format_error_line_never_contains_literal_none():
    cases = [
        format_error_line("fw-test", "gw-test", "3", "Invalid gateway"),
        format_error_line("fw-test", "gw-test", "3", None),
        format_error_line("fw-test", "gw-test", None, "Invalid gateway"),
        format_error_line("fw-test", "gw-test", None, None),
        format_error_line("fw-test", None, None, None),
    ]
    for line in cases:
        assert "None" not in line
        assert not line.endswith(":")


def test_format_internal_failure_line_carries_type_not_text():
    line = format_internal_failure_line("fw-test", "gw-test", "RuntimeError")
    assert "RuntimeError" in line
    assert "fw-test" in line
    assert "gw-test" in line
    assert "None" not in line
    assert not line.endswith(":")


def test_format_internal_failure_line_without_gateway_uses_marker():
    line = format_internal_failure_line("fw-test", None, "RuntimeError")
    assert "<all gateways>" in line
