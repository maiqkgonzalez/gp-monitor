import sys
import time
import yaml
import clock
import retention
from api_connector import silence_insecure_request_warning
from config_reader import read_config, unverified_firewall_names, validate_startup_config
from data_processor import process_firewall_data
from database import init_db, insert_batch_records, purge_older_than, set_db_path
from response_parser import (
    format_blocked_redirect_line,
    format_error_line,
    format_internal_failure_line,
    format_purge_failure_line,
    format_purge_line,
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


def purge_if_due(retention_days, now, last_attempt):
    """Decides and runs a retention purge, once per call (RF-23, RF-24,
    RF-26 to RF-28). Does nothing without a configured retention period
    (RF-20) or before 24 hours have passed since the last attempt. A
    failed attempt still consumes its turn (RF-28): it returns `now`
    exactly like a successful one, never retrying before the next 24
    hours. Returns the instant to remember as the new `last_attempt`."""
    if retention_days is None:
        return last_attempt
    if not retention.should_purge(now, last_attempt):
        return last_attempt

    cutoff = retention.cutoff(now, retention_days)
    deleted = purge_older_than(cutoff)
    if deleted is None:
        logging.error(format_purge_failure_line())
    elif deleted > 0:
        logging.info(format_purge_line(deleted, cutoff))
    return now


def build_log_formatter() -> logging.Formatter:
    """The log line format with the UTC marker (RF-3). The hour itself is
    also UTC: `converter = time.gmtime` makes `%(asctime)s` format the
    record's time with gmtime instead of the process's local time (RF-2)."""
    formatter = logging.Formatter("%(asctime)s UTC [%(levelname)s] %(message)s")
    formatter.converter = time.gmtime
    return formatter


def configure_logging(log_path) -> None:
    """Configures the log with the already-validated path (RF-2, RF-3,
    RF-13). Called only after the single validation phase (main()'s step 1)
    has succeeded, so the path is always one that can be opened."""
    formatter = build_log_formatter()
    handlers = [
        RotatingFileHandler(log_path, maxBytes=2097152, backupCount=5),
        logging.StreamHandler(),
    ]
    for handler in handlers:
        handler.setFormatter(formatter)
    logging.basicConfig(level=logging.INFO, handlers=handlers)


def main():
    """Main function that keeps the script running."""
    # 1. Single validation phase, before the log is configured and before
    # any file belonging to the tool is created (RF-13).
    try:
        config = read_config()
        startup = validate_startup_config(config)
    except (ValueError, FileNotFoundError, yaml.YAMLError, KeyError) as e:
        print(f"Configuration error: {e}", file=sys.stderr)  # RF-12
        raise SystemExit(1)

    # 2. Now the log, with the path already validated in step 1.
    configure_logging(startup.log_path)

    # 3. Warnings that don't block startup, written now that the log
    # exists (RF-13, decision N-9): same text and level as before.
    if startup.interval.warning:
        logging.warning(startup.interval.warning)
    unverified = unverified_firewall_names(startup.firewalls)
    if unverified:
        logging.warning(format_unverified_firewalls_line(unverified))
        silence_insecure_request_warning()

    set_db_path(startup.db_path)
    init_db()
    logging.info("Database initialized")

    logging.info("======= GlobalProtect Monitor Started =======")
    logging.info(f"==== Collection interval: {startup.interval.minutes} minutes ====")
    logging.info("Press Ctrl+C to stop....")

    secrets = {firewall["api_key"] for firewall in startup.firewalls}
    round_count = 0
    last_purge = None  # in-memory only (decision N-5): a restart purges again

    try:
        while True:
            # Purge at startup (last_purge is None) and then at most once
            # every 24 hours (RF-23), with its own instant, independent of
            # the per-firewall ones used inside the round.
            last_purge = purge_if_due(startup.retention_days, clock.utc_now(), last_purge)
            round_count += 1
            run_monitor_round(round_count, startup.firewalls, secrets)
            time.sleep(startup.interval.minutes * 60)
    except KeyboardInterrupt:
        logging.info("=== Monitor Stopped ===")


if __name__ == "__main__":
    main()
