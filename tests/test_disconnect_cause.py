from response_parser import disconnect_cause


def test_connected_with_redirect_has_no_cause():
    assert disconnect_cause("connected", False, True) is None


def test_error_with_redirect_has_no_cause():
    assert disconnect_cause("error", False, True) is None


def test_disconnected_with_redirect_has_blocked_redirect_cause():
    assert disconnect_cause("disconnected", False, True) == "blocked_redirect"


def test_disconnected_with_tls_failure_has_tls_cause():
    assert disconnect_cause("disconnected", True, False) == "tls_verification"


def test_disconnected_with_tls_failure_and_redirect_prefers_tls():
    assert disconnect_cause("disconnected", True, True) == "tls_verification"


def test_disconnected_with_neither_has_no_cause():
    assert disconnect_cause("disconnected", False, False) is None
