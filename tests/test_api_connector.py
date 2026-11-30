import logging

import requests
import urllib3

from api_connector import get_connected_users, silence_insecure_request_warning


class FakeResponse:
    def __init__(self, status_code, text, is_redirect=False):
        self.status_code = status_code
        self.text = text
        self.is_redirect = is_redirect


def test_error_status_code_with_body_returns_the_body(monkeypatch):
    body = '<response status="error" code="3"><msg><line>Invalid key</line></msg></response>'

    def fake_get(url, **kwargs):
        return FakeResponse(403, body)

    monkeypatch.setattr(requests, "get", fake_get)

    result = get_connected_users("fw-test.example", "TESTKEY123", "gw-test")

    assert result.body == body
    assert result.tls_failure is False
    assert result.redirected is False


def test_network_failure_returns_no_body(monkeypatch):
    def fake_get(url, **kwargs):
        raise requests.exceptions.ConnectionError("simulated network failure")

    monkeypatch.setattr(requests, "get", fake_get)

    result = get_connected_users("fw-test.example", "TESTKEY123", "gw-test")

    assert result.body is None
    assert result.tls_failure is False
    assert result.redirected is False


def test_no_error_level_log_is_emitted(monkeypatch, caplog):
    def fake_get(url, **kwargs):
        raise requests.exceptions.Timeout("simulated timeout")

    monkeypatch.setattr(requests, "get", fake_get)

    with caplog.at_level(logging.DEBUG):
        get_connected_users("fw-test.example", "TESTKEY123", "gw-test")

    assert not any(record.levelno >= logging.ERROR for record in caplog.records)


def test_api_key_never_appears_in_logs(monkeypatch, caplog):
    def fake_get(url, **kwargs):
        return FakeResponse(200, '<response status="success"><result></result></response>')

    monkeypatch.setattr(requests, "get", fake_get)

    with caplog.at_level(logging.DEBUG):
        get_connected_users("fw-test.example", "TESTKEY123", "gw-test")

    assert "TESTKEY123" not in caplog.text


def test_api_key_travels_only_in_the_x_pan_key_header(monkeypatch):
    captured = {}

    def fake_get(url, **kwargs):
        captured["url"] = url
        captured.update(kwargs)
        return FakeResponse(200, "")

    monkeypatch.setattr(requests, "get", fake_get)

    get_connected_users("fw-test.example", "TESTKEY123", "gw-test")

    assert captured["headers"]["X-PAN-KEY"] == "TESTKEY123"
    assert "TESTKEY123" not in captured["url"]
    assert "TESTKEY123" not in captured["params"].values()
    assert "key" not in captured["params"]


def test_params_keep_operation_type_and_command_without_gateway(monkeypatch):
    captured = {}

    def fake_get(url, **kwargs):
        captured.update(kwargs)
        return FakeResponse(200, "")

    monkeypatch.setattr(requests, "get", fake_get)

    get_connected_users("fw-test.example", "TESTKEY123")

    assert captured["params"]["type"] == "op"
    assert "cmd" in captured["params"]
    assert "gw-test" not in captured["params"]["cmd"]


def test_params_keep_operation_type_and_command_with_gateway(monkeypatch):
    captured = {}

    def fake_get(url, **kwargs):
        captured.update(kwargs)
        return FakeResponse(200, "")

    monkeypatch.setattr(requests, "get", fake_get)

    get_connected_users("fw-test.example", "TESTKEY123", "gw-test")

    assert captured["params"]["type"] == "op"
    assert "gw-test" in captured["params"]["cmd"]


def test_redirects_are_never_followed(monkeypatch):
    captured = {}

    def fake_get(url, **kwargs):
        captured.update(kwargs)
        return FakeResponse(200, "")

    monkeypatch.setattr(requests, "get", fake_get)

    get_connected_users("fw-test.example", "TESTKEY123", "gw-test")

    assert captured["allow_redirects"] is False


def test_verify_value_is_passed_through_as_is(monkeypatch):
    captured = {}

    def fake_get(url, **kwargs):
        captured.update(kwargs)
        return FakeResponse(200, "")

    monkeypatch.setattr(requests, "get", fake_get)

    get_connected_users("fw-test.example", "TESTKEY123", "gw-test", verify=False)
    assert captured["verify"] is False

    get_connected_users("fw-test.example", "TESTKEY123", "gw-test", verify=True)
    assert captured["verify"] is True

    get_connected_users(
        "fw-test.example", "TESTKEY123", "gw-test", verify="/tmp/ca.pem"
    )
    assert captured["verify"] == "/tmp/ca.pem"


def test_ssl_error_reports_tls_failure(monkeypatch):
    def fake_get(url, **kwargs):
        raise requests.exceptions.SSLError("simulated certificate failure")

    monkeypatch.setattr(requests, "get", fake_get)

    result = get_connected_users("fw-test.example", "TESTKEY123", "gw-test")

    assert result.body is None
    assert result.tls_failure is True
    assert result.redirected is False


def test_network_failure_does_not_report_tls_failure(monkeypatch):
    def fake_get(url, **kwargs):
        raise requests.exceptions.ConnectionError("simulated network failure")

    monkeypatch.setattr(requests, "get", fake_get)

    result = get_connected_users("fw-test.example", "TESTKEY123", "gw-test")

    assert result.tls_failure is False


def test_redirect_response_is_reported(monkeypatch):
    def fake_get(url, **kwargs):
        return FakeResponse(302, "", is_redirect=True)

    monkeypatch.setattr(requests, "get", fake_get)

    result = get_connected_users("fw-test.example", "TESTKEY123", "gw-test")

    assert result.redirected is True


def test_no_log_line_contains_headers_or_their_content(monkeypatch, caplog):
    def fake_get(url, **kwargs):
        return FakeResponse(200, '<response status="success"><result></result></response>')

    monkeypatch.setattr(requests, "get", fake_get)

    with caplog.at_level(logging.DEBUG):
        get_connected_users("fw-test.example", "TESTKEY123", "gw-test")

    assert "X-PAN-KEY" not in caplog.text
    assert "TESTKEY123" not in caplog.text


def test_ca_file_removed_after_config_load_reports_tls_failure(tmp_path, caplog):
    ca_path = tmp_path / "ca.pem"
    ca_path.write_text("placeholder")
    verify = str(ca_path)
    ca_path.unlink()  # simulates the CA being rotated/removed while the poller runs

    with caplog.at_level(logging.DEBUG):
        result = get_connected_users(
            "fw-test.example", "TESTKEY123", "gw-test", verify=verify
        )

    assert result.body is None
    assert result.tls_failure is True
    assert result.redirected is False
    assert not any(record.levelno >= logging.ERROR for record in caplog.records)


def test_silence_insecure_request_warning_silences_it(recwarn):
    silence_insecure_request_warning()

    import warnings

    warnings.warn("test", urllib3.exceptions.InsecureRequestWarning)

    assert len(recwarn) == 0
