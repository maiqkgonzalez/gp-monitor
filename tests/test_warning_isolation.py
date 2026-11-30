import warnings

import urllib3

INSECURE_REQUEST_WARNING = urllib3.exceptions.InsecureRequestWarning


def _is_insecure_request_warning_silenced():
    return any(
        action == "ignore" and category is INSECURE_REQUEST_WARNING
        for action, _, category, _, _ in warnings.filters
    )


def test_silencing_insecure_request_warning():
    assert not _is_insecure_request_warning_silenced()
    urllib3.disable_warnings(INSECURE_REQUEST_WARNING)
    assert _is_insecure_request_warning_silenced()


def test_insecure_request_warning_is_not_silenced_by_default():
    assert not _is_insecure_request_warning_silenced()
