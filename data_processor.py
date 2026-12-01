import clock
from api_connector import get_connected_users
from response_parser import classify, disconnect_cause, redact, sanitize_message


def process_firewall_data(firewall: dict, secrets, now) -> list:
    """
    Processes information for each firewall. Returns a list of records to insert into the DB.

    `secrets` is the set of all configured API keys, used to redact any error
    message that might reproduce one (RF-8). `now` is the UTC reference
    instant for this query (spec 003, RF-4): it has no default, so the
    caller must always supply it instead of this function reading the clock.
    """
    db_records_list = []

    timestamp = clock.format_timestamp(now)

    name = firewall["name"]
    host = firewall["host"]
    api_key = firewall["api_key"]
    gateways = firewall.get("gateway")
    verify = firewall.get("verify", True)

    # Ensure gateways is an iterable list to avoid code repetition
    if not isinstance(gateways, list):
        gateways = [None] if gateways is None else [gateways]

    for gateway in gateways:
        try:
            response = get_connected_users(host, api_key, gateway, verify)
            outcome = classify(response.body)

            record_dict = {
                "firewall": name,
                "gateway": gateway,
                "users": outcome.sessions,
                "timestamp": timestamp,
                "status": outcome.status,
                "error_code": outcome.error_code,
                "error_message": redact(sanitize_message(outcome.error_message), secrets),
                "internal_error": None,
                "disconnect_cause": disconnect_cause(
                    outcome.status, response.tls_failure, response.redirected
                ),
            }
        except Exception as e:
            record_dict = {
                "firewall": name,
                "gateway": gateway,
                "users": None,
                "timestamp": timestamp,
                "status": "disconnected",
                "error_code": None,
                "error_message": None,
                "internal_error": type(e).__name__,
                "disconnect_cause": None,
            }
        db_records_list.append(record_dict)

    return db_records_list
