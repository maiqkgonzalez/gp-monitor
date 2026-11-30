import xml.etree.ElementTree as ET

from response_parser import extract_error, redact, sanitize_message


def test_extract_error_returns_first_of_several_declared_lines():
    body = (
        '<response status="error" code="20">'
        "<msg><line>First problem</line><line>Second problem</line></msg>"
        "</response>"
    )
    root = ET.fromstring(body)

    code, message = extract_error(root)

    assert code == "20"
    assert message == "First problem"


def test_extract_error_without_message_returns_none():
    body = '<response status="error" code="7"><msg></msg></response>'
    root = ET.fromstring(body)

    code, message = extract_error(root)

    assert code == "7"
    assert message is None


def test_sanitize_replaces_control_characters_with_space():
    message = "Invalid\tkey\r\nfor gateway\x07test"

    sanitized = sanitize_message(message)

    assert "\t" not in sanitized
    assert "\r" not in sanitized
    assert "\n" not in sanitized
    assert "\x07" not in sanitized


def test_sanitize_collapses_repeated_spaces():
    message = "Invalid    key     for   gateway"

    assert sanitize_message(message) == "Invalid key for gateway"


def test_sanitize_truncates_to_200_after_sanitizing_a_multiline_message():
    line = "Session expired on gateway because the certificate could not be validated.\n"
    message = line * 10

    assert len(message) > 500

    sanitized = sanitize_message(message)

    assert "\n" not in sanitized
    assert len(sanitized) == 200


def test_sanitize_none_is_none():
    assert sanitize_message(None) is None


def test_redact_discards_message_containing_a_configured_key():
    secrets = {"TESTKEY123"}
    message = "Authentication failed for key TESTKEY123"

    assert redact(message, secrets) is None


def test_redact_keeps_message_without_any_configured_key():
    secrets = {"TESTKEY123"}
    message = "Gateway not found"

    assert redact(message, secrets) == "Gateway not found"


def test_redact_none_message_is_none():
    assert redact(None, {"TESTKEY123"}) is None
