import pytest

from dashboard import build_cards, worst_status


# --- worst_status: the full precedence table (RF-10) ----------------------


@pytest.mark.parametrize(
    "statuses,expected",
    [
        (["connected"], "connected"),
        (["disconnected"], "disconnected"),
        (["error"], "error"),
        (["connected", "disconnected"], "disconnected"),
        (["connected", "error"], "error"),
        (["disconnected", "error"], "error"),
        (["connected", "disconnected", "error"], "error"),
        ([], "no_data"),
    ],
)
def test_worst_status_precedence(statuses, expected):
    assert worst_status(statuses) == expected


# --- build_cards: the five cases of tasks.md -------------------------------


def test_build_cards_firewall_with_no_rows_is_no_data():
    cards = build_cards(["fw-test"], [], [], [])
    assert cards == [
        {
            "firewall": "fw-test",
            "state": "no_data",
            "sessions": None,
            "sessions_at": None,
            "max_sessions": None,
        }
    ]


def test_build_cards_firewall_with_rows_but_none_connected():
    last_reading_rows = [("fw-test", "2026-01-01 00:00:00", "disconnected")]
    cards = build_cards(["fw-test"], last_reading_rows, [], [])
    assert cards == [
        {
            "firewall": "fw-test",
            "state": "disconnected",
            "sessions": None,
            "sessions_at": None,
            "max_sessions": None,
        }
    ]


def test_build_cards_zero_connected_sessions_is_not_absent():
    last_reading_rows = [("fw-test", "2026-01-01 00:00:00", "connected")]
    latest_connected_rows = [("fw-test", "2026-01-01 00:00:00", 0)]
    max_rows = [("fw-test", 0)]
    cards = build_cards(["fw-test"], last_reading_rows, latest_connected_rows, max_rows)
    assert cards[0]["sessions"] == 0
    assert cards[0]["max_sessions"] == 0


def test_build_cards_sessions_come_from_the_latest_connected_reading_with_its_mark():
    """U-12/U-18: the last reading overall may not be the connected one;
    the card's session count and its own timestamp always come from the
    latest *connected* reading, even if a more recent disconnected one
    exists."""
    last_reading_rows = [("fw-test", "2026-01-02 00:00:00", "disconnected")]
    latest_connected_rows = [("fw-test", "2026-01-01 00:00:00", 12)]
    max_rows = [("fw-test", 12)]
    cards = build_cards(["fw-test"], last_reading_rows, latest_connected_rows, max_rows)
    assert cards[0]["state"] == "disconnected"
    assert cards[0]["sessions"] == 12
    assert cards[0]["sessions_at"] == "2026-01-01 00:00:00"


def test_build_cards_max_is_the_max_of_per_reading_sums_not_of_any_row():
    """U-17: 60, the max of per-reading sums, not 40, the max of any
    single row."""
    last_reading_rows = [("fw-test", "2026-01-01 00:00:00", "connected")]
    latest_connected_rows = [("fw-test", "2026-01-01 00:00:00", 60)]
    max_rows = [("fw-test", 60)]
    cards = build_cards(["fw-test"], last_reading_rows, latest_connected_rows, max_rows)
    assert cards[0]["max_sessions"] == 60


def test_build_cards_follows_the_order_of_names():
    last_reading_rows = [
        ("fw-b", "2026-01-01 00:00:00", "connected"),
        ("fw-a", "2026-01-01 00:00:00", "connected"),
    ]
    cards = build_cards(["fw-a", "fw-b"], last_reading_rows, [], [])
    assert [c["firewall"] for c in cards] == ["fw-a", "fw-b"]


def test_build_cards_precedence_across_gateways_of_the_same_reading():
    last_reading_rows = [
        ("fw-test", "2026-01-01 00:00:00", "connected"),
        ("fw-test", "2026-01-01 00:00:00", "error"),
    ]
    cards = build_cards(["fw-test"], last_reading_rows, [], [])
    assert cards[0]["state"] == "error"


def test_build_cards_with_empty_selection_returns_empty_list():
    assert build_cards([], [], [], []) == []
