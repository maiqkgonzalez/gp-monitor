from dashboard import ChartData, firewall_series


def test_sums_gateways_of_the_same_reading():
    rows = [
        ("2026-01-01 00:00:00", "fw-test", 10),
        ("2026-01-01 00:00:00", "fw-test", 30),  # a second gateway, same reading
    ]
    chart = firewall_series(rows, 10, ["fw-test"])
    assert chart == ChartData(
        ["2026-01-01 00:00"], [{"firewall": "fw-test", "values": [40]}]
    )


def test_takes_the_maximum_between_readings_sharing_a_bucket():
    """U-16: 40 and 10, in the same 10-minute bucket, give 40 -- the
    maximum of the readings, never their average."""
    rows = [
        ("2026-01-01 00:00:00", "fw-test", 40),
        ("2026-01-01 00:05:00", "fw-test", 10),
    ]
    chart = firewall_series(rows, 10, ["fw-test"])
    assert chart.buckets == ["2026-01-01 00:00"]
    assert chart.series == [{"firewall": "fw-test", "values": [40]}]


def test_single_gateway_single_reading_per_bucket_is_just_the_row_value():
    rows = [("2026-01-01 00:00:00", "fw-test", 7)]
    chart = firewall_series(rows, 10, ["fw-test"])
    assert chart.series == [{"firewall": "fw-test", "values": [7]}]


def test_bucket_without_any_row_is_none_not_zero():
    rows = [
        ("2026-01-01 00:00:00", "fw-a", 5),
        ("2026-01-01 00:10:00", "fw-a", 6),
    ]
    chart = firewall_series(rows, 10, ["fw-a", "fw-b"])
    assert chart.buckets == ["2026-01-01 00:00", "2026-01-01 00:10"]
    series_by_firewall = {s["firewall"]: s["values"] for s in chart.series}
    assert series_by_firewall["fw-a"] == [5, 6]
    assert series_by_firewall["fw-b"] == [None, None]


def test_series_order_follows_the_given_names_not_the_rows():
    rows = [
        ("2026-01-01 00:00:00", "fw-b", 1),
        ("2026-01-01 00:00:00", "fw-a", 2),
    ]
    chart = firewall_series(rows, 10, ["fw-a", "fw-b"])
    assert [s["firewall"] for s in chart.series] == ["fw-a", "fw-b"]


def test_rows_with_a_malformed_timestamp_are_ignored_not_fatal():
    rows = [
        ("2026-01-01 00:00:00", "fw-test", 5),
        ("not-a-timestamp", "fw-test", 999),
    ]
    chart = firewall_series(rows, 10, ["fw-test"])
    assert chart.buckets == ["2026-01-01 00:00"]
    assert chart.series == [{"firewall": "fw-test", "values": [5]}]


def test_rows_with_users_none_are_skipped():
    rows = [
        ("2026-01-01 00:00:00", "fw-test", None),
        ("2026-01-01 00:00:00", "fw-test", 5),
    ]
    chart = firewall_series(rows, 10, ["fw-test"])
    assert chart.series == [{"firewall": "fw-test", "values": [5]}]


def test_no_rows_at_all_gives_empty_buckets_and_all_gaps():
    chart = firewall_series([], 10, ["fw-test"])
    assert chart == ChartData([], [{"firewall": "fw-test", "values": []}])
