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
    """Returns DB connection"""
    conn = sqlite3.connect(get_db_path())

    try:
        yield conn
        conn.commit()
    except sqlite3.Error as e:
        conn.rollback()
        logging.error(f"Database error: {type(e).__name__}")
        raise
    finally:
        conn.close()


def get_max_users_per_firewall(firewall_list: list) -> list:
    """
    Returns a list of tuples with each firewall and its all-time maximum
    number of connected users across all records in the database.

    Example: [('firewall_1', 100), ('firewall_2', 77)]
    """
    with get_db_connection() as conn:
        cursor = conn.cursor()

        # Format dynamic placeholders for the 'WHERE firewall IN ....' clause
        placeholders = ",".join("?" * len(firewall_list))

        query = f"""
        SELECT firewall, MAX(users)
        FROM records
        WHERE firewall IN ({placeholders})
        AND status = ?
        GROUP BY firewall;
        """

        query_values = firewall_list + ["connected"]

        cursor.execute(query, query_values)

        return cursor.fetchall()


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


# def get_users_overtime_byday(firewall_name, days)

if __name__ == "__main__":
    print(
        get_max_users_per_firewall(
            firewall_list=["firewall_esp", "firewall_arg", "firewall_peru"],
        )
    )
    print(" ")
    print(
        get_users_overtime(
            firewall_list=["firewall_arg", "firewall_esp", "firewall_peru"],
            start_date="2026-03-24 11:56:49",
            end_date="2026-03-25 16:06:19",
        )
    )
