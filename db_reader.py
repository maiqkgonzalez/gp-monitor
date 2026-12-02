import os
import sqlite3
from contextlib import contextmanager
import logging

import config_reader

_DB_PATH = None  # cached per process, resolved lazily (RNF-5)


def get_db_path() -> str:
    """Resolves db_path the first time it's needed and caches it for the
    rest of the process (RNF-5, decision 7): importing this module must
    not read any file, and every later query reuses the same value instead
    of reloading the YAML. Loads only `db_path` from the configuration:
    no API keys, no `verify`, no `log_path`, no `retention_days` (RF-14,
    decision U-6) — this layer works with no `api_key_env` defined
    anywhere and no `.env` file."""
    global _DB_PATH
    if _DB_PATH is None:
        _DB_PATH = str(config_reader.db_path_for_reader(config_reader.read_config()))
    return _DB_PATH


@contextmanager
def get_db_connection():
    """Read-only connection (RF-1, RF-39, RNF-3): `mode=ro` makes a write
    impossible at the engine level, not just by convention of this
    module's own queries, and it cannot create the database file either
    -- opening a missing one raises sqlite3.OperationalError instead."""
    conn = None
    try:
        conn = sqlite3.connect(f"file:{get_db_path()}?mode=ro", uri=True)
        yield conn
        conn.commit()
    except sqlite3.Error as e:
        if conn is not None:
            conn.rollback()
        logging.error(f"Database error: {type(e).__name__}")
        raise
    finally:
        if conn is not None:
            conn.close()


def history_status() -> str:
    """The RF-39 boundary between "no data" and a query failure (decisions
    23 and 37 of the spec): 'missing' when the history file does not
    exist, 'no_table' when it opens as a valid store but has no `records`
    table, 'ready' when it can be queried. Any other failure (a file that
    is not a database, corrupted, truncated, unreadable or locked) is
    **not** classified here: it raises sqlite3.Error, same as any other
    query failure (RF-24). Decides by checking `sqlite_master`, never by
    matching the text of an error message, and never creates the file."""
    if not os.path.exists(get_db_path()):
        return "missing"
    with get_db_connection() as conn:
        row = conn.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table' AND name = ?;",
            ("records",),
        ).fetchone()
    return "ready" if row else "no_table"


def get_max_sum_per_firewall(firewall_list: list) -> list:
    """
    Returns a list of tuples with each firewall and the all-time maximum
    of its per-reading sums of connected sessions (U-17): first the
    gateways that share a firewall and timestamp are summed, then the
    maximum of those sums is taken. A firewall with no `connected` record
    at all is simply absent from the result (RF-14), never zero. Not
    bounded by any date range (U-18).

    Example: [('firewall_1', 100), ('firewall_2', 77)]
    """
    with get_db_connection() as conn:
        placeholders = ",".join("?" * len(firewall_list))
        query = f"""
        SELECT firewall, MAX(total) FROM (
            SELECT firewall, timestamp, SUM(users) AS total
            FROM records
            WHERE firewall IN ({placeholders}) AND status = ?
            GROUP BY firewall, timestamp
        )
        GROUP BY firewall;
        """
        query_values = firewall_list + ["connected"]
        return conn.execute(query, query_values).fetchall()


def get_latest_connected_per_firewall(firewall_list: list) -> list:
    """
    Returns a list of (firewall, timestamp, total) for each firewall's
    most recent `connected` reading: the sum of its gateways' sessions,
    with the timestamp of that reading (RF-12, U-16, U-18). A firewall
    with no `connected` record at all is absent, never zero. Not bounded
    by any date range.
    """
    with get_db_connection() as conn:
        placeholders = ",".join("?" * len(firewall_list))
        query = f"""
        SELECT r.firewall, r.timestamp, SUM(r.users)
        FROM records AS r
        JOIN (
            SELECT firewall, MAX(timestamp) AS ts
            FROM records
            WHERE firewall IN ({placeholders}) AND status = ?
            GROUP BY firewall
        ) AS m
          ON r.firewall = m.firewall AND r.timestamp = m.ts
        WHERE r.status = ?
        GROUP BY r.firewall, r.timestamp;
        """
        query_values = firewall_list + ["connected", "connected"]
        return conn.execute(query, query_values).fetchall()


def get_last_reading_states(firewall_list: list) -> list:
    """
    Returns a list of (firewall, timestamp, status) for every record of
    each firewall's single most recent reading, with records of any
    status -- not only `connected` (RF-10): a firewall with several
    gateways can come back as several rows sharing the same timestamp.
    The precedence between them is decided by the caller (dashboard.py),
    not by this query. Not bounded by any date range.
    """
    with get_db_connection() as conn:
        placeholders = ",".join("?" * len(firewall_list))
        query = f"""
        SELECT r.firewall, r.timestamp, r.status
        FROM records AS r
        JOIN (
            SELECT firewall, MAX(timestamp) AS ts
            FROM records
            WHERE firewall IN ({placeholders})
            GROUP BY firewall
        ) AS m
          ON r.firewall = m.firewall AND r.timestamp = m.ts;
        """
        return conn.execute(query, firewall_list).fetchall()


def get_latest_timestamp(firewall_list: list):
    """
    Returns the single most recent timestamp across the given firewalls,
    with records of any status (RF-33), or None if none of them has any
    record. Not bounded by any date range.
    """
    with get_db_connection() as conn:
        placeholders = ",".join("?" * len(firewall_list))
        query = f"SELECT MAX(timestamp) FROM records WHERE firewall IN ({placeholders});"
        return conn.execute(query, firewall_list).fetchone()[0]


def get_users_overtime(firewall_list: list, start_date: str, end_date: str) -> list:
    """
    Returns the records fon the given firewall list and date range.

    Example: [('2026-03-24 11:57:04', 'firewall_peru', 0), ('2026-03-24 11:57:07', 'firewall_arg', 28), ('2026-03-24 11:57:08', 'firewall_esp', 54)]
    """
    with get_db_connection() as conn:
        cursor = conn.cursor()

        # Format dynamic placeholders for the 'WHERE firewall IN ...' clause
        placeholders = ",".join("?" * len(firewall_list))

        query = f"""
        SELECT timestamp, firewall, users
        FROM records
        WHERE firewall in ({placeholders}) 
        AND status = ?
        AND timestamp BETWEEN ? AND ?
        ORDER BY timestamp;
        """

        # Concatenete lists to pass a single list to 'execute'
        query_values = firewall_list + ["connected", start_date, end_date]

        cursor.execute(query, query_values)

        return cursor.fetchall()
