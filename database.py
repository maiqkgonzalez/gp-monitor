import sqlite3
import logging
from typing import Optional

DB_PATH = None  # injected once via set_db_path() (RF-8); no relative fallback


def set_db_path(path) -> None:
    """Injects the history's resolved absolute path once, at startup
    (RF-8). A relative fallback here would reintroduce exactly the silent
    failure this spec corrects: a history created in the wrong directory."""
    global DB_PATH
    DB_PATH = str(path)


def _db_path() -> str:
    if DB_PATH is None:
        raise RuntimeError("database path not configured: call set_db_path() first")
    return DB_PATH


def create_table():
    """Creates the records table."""
    with sqlite3.connect(_db_path()) as conn:
        cursor = conn.cursor()
        create_table_query = """
            CREATE TABLE IF NOT EXISTS records (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            timestamp TEXT NOT NULL,
            users INTEGER,
            firewall TEXT NOT NULL,
            gateway TEXT,
            status TEXT NOT NULL
        );
        """
        cursor.execute(create_table_query)
        conn.commit()


def create_index():
    """Create an INDEX with columns firewall and timestamp"""
    with sqlite3.connect(_db_path()) as conn:
        cursor = conn.cursor()
        create_index_query = """
        CREATE INDEX IF NOT EXISTS index_firewall
        ON records (firewall, timestamp);
        """

        cursor.execute(create_index_query)
        conn.commit()


def init_db():
    """Initializes the database (creates table and index if they don't exist)."""
    create_table()
    create_index()


def insert_batch_records(records_list: list) -> bool:
    """Inserts all records from the firewall list into the DB using a single connection.

    Returns True if the batch was saved, False otherwise (RF-10): the caller
    decides what to log and whether the round continues.
    """
    try:
        with sqlite3.connect(_db_path()) as conn:
            cursor = conn.cursor()
            insert_query = """
            INSERT INTO records (firewall, gateway, users, timestamp, status)
            VALUES (?, ?, ?, ?, ?);
            """

            # Prepare a list of tuples for executemany
            values = [
                (r["firewall"], r["gateway"], r["users"], r["timestamp"], r["status"])
                for r in records_list
            ]

            cursor.executemany(insert_query, values)
            conn.commit()
        return True
    except sqlite3.Error as e:
        logging.debug(f"Database error: {type(e).__name__}")
        return False


def purge_older_than(cutoff: str) -> Optional[int]:
    """Deletes history rows whose timestamp is strictly before `cutoff`
    (RF-25): a row that matches it exactly is kept, since "older than" is
    not "older than or equal to". Returns the number of rows deleted, or
    None if the purge failed (RF-27): the caller (main) decides what to
    log, same pattern as insert_batch_records.
    """
    try:
        with sqlite3.connect(_db_path()) as conn:
            cursor = conn.cursor()
            cursor.execute("DELETE FROM records WHERE timestamp < ?;", (cutoff,))
            conn.commit()
            return cursor.rowcount
    except sqlite3.Error as e:
        logging.debug(f"Database error: {type(e).__name__}")
        return None


if __name__ == "__main__":
    from config_reader import db_path_for_monitor, read_config

    set_db_path(db_path_for_monitor(read_config()))
    init_db()
