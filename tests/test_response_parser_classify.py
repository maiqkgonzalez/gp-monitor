from response_parser import classify


def test_empty_body_is_disconnected():
    outcome = classify("")

    assert outcome.status == "disconnected"
    assert outcome.sessions is None


def test_html_body_is_disconnected():
    body = "<html><body>Service Unavailable</body></html>"

    outcome = classify(body)

    assert outcome.status == "disconnected"
    assert outcome.sessions is None


def test_truncated_xml_is_disconnected():
    body = '<response status="success"><result><entry><username>user1</username>'

    outcome = classify(body)

    assert outcome.status == "disconnected"
    assert outcome.sessions is None


def test_status_error_is_error():
    body = (
        '<response status="error" code="13">'
        "<msg><line>Invalid gateway</line></msg>"
        "</response>"
    )

    outcome = classify(body)

    assert outcome.status == "error"
    assert outcome.sessions is None


def test_status_unauth_is_error():
    body = (
        '<response status="unauth">'
        "<msg><line>Invalid credentials</line></msg>"
        "</response>"
    )

    outcome = classify(body)

    assert outcome.status == "error"
    assert outcome.sessions is None


def test_missing_status_attribute_is_error():
    body = "<response><msg><line>Unknown state</line></msg></response>"

    outcome = classify(body)

    assert outcome.status == "error"
    assert outcome.sessions is None


def test_success_without_result_is_error():
    body = '<response status="success"></response>'

    outcome = classify(body)

    assert outcome.status == "error"
    assert outcome.sessions is None


def test_failure_with_session_list_is_error_not_connected():
    body = (
        '<response status="error" code="13">'
        "<msg><line>Invalid gateway</line></msg>"
        "<result><entry><username>user1</username></entry></result>"
        "</response>"
    )

    outcome = classify(body)

    assert outcome.status == "error"
    assert outcome.sessions is None
