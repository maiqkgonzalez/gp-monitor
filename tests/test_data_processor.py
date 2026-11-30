import data_processor
from api_connector import FirewallResponse
from data_processor import process_firewall_data

SUCCESS_BODY = (
    '<response status="success">'
    "<result><entry><username>user1</username></entry></result>"
    "</response>"
)
ERROR_BODY = (
    '<response status="error" code="3">'
    "<msg><line>Invalid gateway</line></msg>"
    "</response>"
)


def _firewall(gateway, verify=True):
    return {
        "name": "fw-test",
        "host": "fw-test.example",
        "api_key": "TESTKEY123",
        "gateway": gateway,
        "verify": verify,
    }


def test_null_gateway_produces_one_record(monkeypatch):
    monkeypatch.setattr(
        data_processor,
        "get_connected_users",
        lambda host, api_key, gateway, verify: FirewallResponse(SUCCESS_BODY, False, False),
    )

    records = process_firewall_data(_firewall(None), secrets=set())

    assert len(records) == 1
    assert records[0]["gateway"] is None
    assert records[0]["status"] == "connected"
    assert records[0]["users"] == 1


def test_string_gateway_produces_one_record(monkeypatch):
    monkeypatch.setattr(
        data_processor,
        "get_connected_users",
        lambda host, api_key, gateway, verify: FirewallResponse(SUCCESS_BODY, False, False),
    )

    records = process_firewall_data(_firewall("gw-test"), secrets=set())

    assert len(records) == 1
    assert records[0]["gateway"] == "gw-test"


def test_list_of_gateways_produces_one_record_per_gateway(monkeypatch):
    monkeypatch.setattr(
        data_processor,
        "get_connected_users",
        lambda host, api_key, gateway, verify: FirewallResponse(SUCCESS_BODY, False, False),
    )

    records = process_firewall_data(_firewall(["gw-a", "gw-b"]), secrets=set())

    assert [r["gateway"] for r in records] == ["gw-a", "gw-b"]


def test_error_outcome_never_reports_zero_users(monkeypatch):
    monkeypatch.setattr(
        data_processor,
        "get_connected_users",
        lambda host, api_key, gateway, verify: FirewallResponse(ERROR_BODY, False, False),
    )

    records = process_firewall_data(_firewall("gw-test"), secrets=set())

    assert records[0]["status"] == "error"
    assert records[0]["users"] is None


def test_disconnected_outcome_never_reports_zero_users(monkeypatch):
    monkeypatch.setattr(
        data_processor,
        "get_connected_users",
        lambda host, api_key, gateway, verify: FirewallResponse(None, False, False),
    )

    records = process_firewall_data(_firewall("gw-test"), secrets=set())

    assert records[0]["status"] == "disconnected"
    assert records[0]["users"] is None


def test_multiple_gateways_with_different_outcomes_get_their_own_status(monkeypatch):
    def fake_get_connected_users(host, api_key, gateway, verify):
        body = SUCCESS_BODY if gateway == "gw-ok" else None
        return FirewallResponse(body, False, False)

    monkeypatch.setattr(data_processor, "get_connected_users", fake_get_connected_users)

    records = process_firewall_data(_firewall(["gw-ok", "gw-down"]), secrets=set())

    by_gateway = {r["gateway"]: r["status"] for r in records}
    assert by_gateway == {"gw-ok": "connected", "gw-down": "disconnected"}


def test_error_message_is_redacted_when_it_contains_a_configured_key(monkeypatch):
    body = (
        '<response status="error" code="3">'
        "<msg><line>Key TESTKEY123 rejected</line></msg>"
        "</response>"
    )
    monkeypatch.setattr(
        data_processor,
        "get_connected_users",
        lambda host, api_key, gateway, verify: FirewallResponse(body, False, False),
    )

    records = process_firewall_data(_firewall("gw-test"), secrets={"TESTKEY123"})

    assert records[0]["error_message"] is None


def test_error_message_is_sanitized_when_it_has_no_configured_key(monkeypatch):
    body = (
        '<response status="error" code="3">'
        "<msg><line>Invalid\tgateway\nname</line></msg>"
        "</response>"
    )
    monkeypatch.setattr(
        data_processor,
        "get_connected_users",
        lambda host, api_key, gateway, verify: FirewallResponse(body, False, False),
    )

    records = process_firewall_data(_firewall("gw-test"), secrets=set())

    assert records[0]["error_message"] == "Invalid gateway name"


def test_internal_failure_in_one_gateway_does_not_drop_the_others(monkeypatch):
    queried = []

    def fake_get_connected_users(host, api_key, gateway, verify):
        queried.append(gateway)
        if gateway == "gw-c":
            raise ValueError("boom")
        body = SUCCESS_BODY if gateway == "gw-a" else ERROR_BODY if gateway == "gw-b" else None
        return FirewallResponse(body, False, False)

    monkeypatch.setattr(data_processor, "get_connected_users", fake_get_connected_users)

    records = process_firewall_data(
        _firewall(["gw-a", "gw-b", "gw-c", "gw-d"]), secrets=set()
    )

    assert queried == ["gw-a", "gw-b", "gw-c", "gw-d"]
    assert [r["gateway"] for r in records] == ["gw-a", "gw-b", "gw-c", "gw-d"]

    assert records[0]["status"] == "connected"
    assert records[1]["status"] == "error"

    assert records[2]["status"] == "disconnected"
    assert records[2]["users"] is None
    assert records[2]["internal_error"] == "ValueError"
    assert records[2]["disconnect_cause"] is None

    assert records[3]["status"] == "disconnected"
    assert records[3]["internal_error"] is None


def test_verify_is_passed_through_to_the_transport_in_its_three_forms(monkeypatch):
    received_verify = []

    def fake_get_connected_users(host, api_key, gateway, verify):
        received_verify.append(verify)
        return FirewallResponse(SUCCESS_BODY, False, False)

    monkeypatch.setattr(data_processor, "get_connected_users", fake_get_connected_users)

    process_firewall_data(_firewall("gw-test", verify=False), secrets=set())
    process_firewall_data(_firewall("gw-test", verify="/etc/ssl/ca-test.pem"), secrets=set())
    process_firewall_data(_firewall("gw-test", verify=True), secrets=set())

    assert received_verify == [False, "/etc/ssl/ca-test.pem", True]


def test_firewall_without_verify_field_requests_verification_enabled(monkeypatch):
    received_verify = []

    def fake_get_connected_users(host, api_key, gateway, verify):
        received_verify.append(verify)
        return FirewallResponse(SUCCESS_BODY, False, False)

    monkeypatch.setattr(data_processor, "get_connected_users", fake_get_connected_users)

    firewall = {
        "name": "fw-test",
        "host": "fw-test.example",
        "api_key": "TESTKEY123",
        "gateway": "gw-test",
    }
    process_firewall_data(firewall, secrets=set())

    assert received_verify == [True]


def test_two_firewalls_with_different_verify_do_not_influence_each_other(monkeypatch):
    received_verify = []

    def fake_get_connected_users(host, api_key, gateway, verify):
        received_verify.append((host, verify))
        return FirewallResponse(SUCCESS_BODY, False, False)

    monkeypatch.setattr(data_processor, "get_connected_users", fake_get_connected_users)

    fw_secure = {
        "name": "fw-secure",
        "host": "fw-secure.example",
        "api_key": "TESTKEY123",
        "gateway": None,
        "verify": True,
    }
    fw_insecure = {
        "name": "fw-insecure",
        "host": "fw-insecure.example",
        "api_key": "TESTKEY123",
        "gateway": None,
        "verify": False,
    }

    process_firewall_data(fw_secure, secrets=set())
    process_firewall_data(fw_insecure, secrets=set())

    assert received_verify == [
        ("fw-secure.example", True),
        ("fw-insecure.example", False),
    ]


def test_tls_failure_produces_disconnected_with_tls_cause_and_no_internal_error(monkeypatch):
    monkeypatch.setattr(
        data_processor,
        "get_connected_users",
        lambda host, api_key, gateway, verify: FirewallResponse(None, True, False),
    )

    records = process_firewall_data(_firewall("gw-test"), secrets=set())

    assert records[0]["status"] == "disconnected"
    assert records[0]["users"] is None
    assert records[0]["disconnect_cause"] == "tls_verification"
    assert records[0]["internal_error"] is None


def test_ca_file_removed_after_config_load_is_a_tls_failure_not_an_internal_error(tmp_path):
    ca_path = tmp_path / "ca.pem"
    ca_path.write_text("placeholder")
    verify = str(ca_path)
    ca_path.unlink()  # simulates the CA being rotated/removed while the poller runs

    # Deliberately not monkeypatching get_connected_users: the real
    # api_connector call fails at cert_verify before any socket activity, so
    # this still never touches the network (see test_api_connector.py).
    records = process_firewall_data(_firewall("gw-test", verify=verify), secrets=set())

    assert records[0]["status"] == "disconnected"
    assert records[0]["users"] is None
    assert records[0]["disconnect_cause"] == "tls_verification"
    assert records[0]["internal_error"] is None


def test_unreadable_redirect_body_produces_disconnected_with_redirect_cause(monkeypatch):
    monkeypatch.setattr(
        data_processor,
        "get_connected_users",
        lambda host, api_key, gateway, verify: FirewallResponse(
            "<html>portal</html>", False, True
        ),
    )

    records = process_firewall_data(_firewall("gw-test"), secrets=set())

    assert records[0]["status"] == "disconnected"
    assert records[0]["users"] is None
    assert records[0]["disconnect_cause"] == "blocked_redirect"


def test_redirect_with_readable_success_body_produces_connected_without_cause(monkeypatch):
    monkeypatch.setattr(
        data_processor,
        "get_connected_users",
        lambda host, api_key, gateway, verify: FirewallResponse(SUCCESS_BODY, False, True),
    )

    records = process_firewall_data(_firewall("gw-test"), secrets=set())

    assert records[0]["status"] == "connected"
    assert records[0]["users"] == 1
    assert records[0]["disconnect_cause"] is None
