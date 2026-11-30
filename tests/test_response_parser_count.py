from response_parser import classify


def test_empty_result_list_is_zero_sessions():
    body = '<response status="success"><result></result></response>'

    outcome = classify(body)

    assert outcome.status == "connected"
    assert outcome.sessions == 0


def test_entries_without_username_do_not_count():
    body = (
        '<response status="success">'
        "<result><entry><uid>1</uid></entry></result>"
        "</response>"
    )

    outcome = classify(body)

    assert outcome.status == "connected"
    assert outcome.sessions == 0


def test_entry_with_empty_username_does_not_count():
    body = (
        '<response status="success">'
        "<result><entry><username></username></entry></result>"
        "</response>"
    )

    outcome = classify(body)

    assert outcome.status == "connected"
    assert outcome.sessions == 0


def test_duplicate_username_entries_count_twice():
    body = (
        '<response status="success">'
        "<result>"
        "<entry><username>user1</username></entry>"
        "<entry><username>user1</username></entry>"
        "</result>"
        "</response>"
    )

    outcome = classify(body)

    assert outcome.status == "connected"
    assert outcome.sessions == 2


def test_multiple_result_nodes_sum_their_entries():
    body = (
        '<response status="success">'
        "<result><entry><username>user1</username></entry></result>"
        "<result><entry><username>user2</username></entry></result>"
        "</response>"
    )

    outcome = classify(body)

    assert outcome.status == "connected"
    assert outcome.sessions == 2


def test_declared_total_is_ignored_in_favor_of_actual_entry_count():
    body = (
        '<response status="success">'
        '<result total="99"><entry><username>user1</username></entry></result>'
        "</response>"
    )

    outcome = classify(body)

    assert outcome.status == "connected"
    assert outcome.sessions == 1


def test_large_session_count_has_no_cap():
    entries = "".join(
        f"<entry><username>user{i}</username></entry>" for i in range(5000)
    )
    body = f'<response status="success"><result>{entries}</result></response>'

    outcome = classify(body)

    assert outcome.status == "connected"
    assert outcome.sessions == 5000


def test_entries_outside_result_are_not_counted():
    body = (
        '<response status="success">'
        "<entry><username>user1</username></entry>"
        "<result><entry><username>user2</username></entry></result>"
        "</response>"
    )

    outcome = classify(body)

    assert outcome.status == "connected"
    assert outcome.sessions == 1
