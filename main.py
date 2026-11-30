import time
import clock
from api_connector import silence_insecure_request_warning
from config_reader import get_firewalls, get_interval, read_config, unverified_firewall_names
from data_processor import process_firewall_data
from database import init_db, insert_batch_records
from response_parser import (
    format_blocked_redirect_line,
    format_error_line,
    format_internal_failure_line,
    format_tls_failure_line,
    format_unverified_firewalls_line,
    gateway_label,
)
import logging
from logging.handlers import RotatingFileHandler


def run_monitor_round(round_count: int, firewalls: list, secrets: set):
    """
    Executes a complete monitoring round: queries every firewall, classifies
    each response and inserts the resulting records into the DB. A failure in
    any single firewall or in a save never stops the round (RF-10).
    """
    logging.info(f"Round {round_count}")

    for firewall in firewalls:
        try:
            now = clock.utc_now()  # one instant per firewall (RF-7)
            records = process_firewall_data(firewall, secrets, now)
        except Exception as e:
            # Last-resort net: nothing before a query exists yet, so there are
            # no per-gateway records to lose here (RF-10).
            logging.error(
                f"Error processing {firewall.get('name', '<unnamed>')}: {type(e).__name__}"
            )
            continue

        try:
            saved = insert_batch_records(records)
        except Exception:
            saved = False

        for record in records:
            gateway = gateway_label(record["gateway"])

            if record["status"] == "connected":
                logging.info(
                    f"✅ {record['firewall']} [{gateway}]: {record['users']} users"
                )
            elif record["internal_error"] is not None:
                logging.error(
                    format_internal_failure_line(
                        record["firewall"], record["gateway"], record["internal_error"]
                    )
                )
            elif record["disconnect_cause"] == "tls_verification":
                logging.warning(
                    format_tls_failure_line(record["firewall"], record["gateway"])
                )
            elif record["disconnect_cause"] == "blocked_redirect":
                logging.warning(
                    format_blocked_redirect_line(record["firewall"], record["gateway"])
                )
            elif record["status"] == "disconnected":
                logging.info(f"❌ {record['firewall']} [{gateway}] disconnected")
            elif record["status"] == "error":
                logging.error(
                    format_error_line(
                        record["firewall"],
                        record["gateway"],
                        record["error_code"],
                        record["error_message"],
                    )
                )

            if not saved:
                logging.error(f"{record['firewall']} [{gateway}]: record discarded")


def main():
    """Main function that keeps the script running."""
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(message)s",
        handlers=[
            RotatingFileHandler("gp_monitor.log", maxBytes=2097152, backupCount=5),
            logging.StreamHandler(),
        ],
    )
    config = read_config()
    interval_minutes = get_interval(config)

    init_db()
    logging.info("Database initialized")

    logging.info("======= GlobalProtect Monitor Started =======")
    logging.info(f"==== Collection interval: {interval_minutes} minutes ====")
    logging.info("Press Ctrl+C to stop....")

    firewalls = get_firewalls(config)

    unverified = unverified_firewall_names(firewalls)
    if unverified:
        logging.warning(format_unverified_firewalls_line(unverified))
        silence_insecure_request_warning()

    secrets = {firewall["api_key"] for firewall in firewalls}
    round_count = 0

    try:
        while True:
            round_count += 1
            run_monitor_round(round_count, firewalls, secrets)
            time.sleep(interval_minutes * 60)
    except KeyboardInterrupt:
        logging.info("=== Monitor Stopped ===")


if __name__ == "__main__":
    main()
