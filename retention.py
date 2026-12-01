"""Pure retention-window logic (spec 003, RF-22, RF-23, RF-25).

No database, no configuration, no logging, and the only clock it ever
sees is the instant a caller passes in: everything here is a parameter.
"""

from datetime import datetime, timedelta
from typing import Optional

import clock

PURGE_INTERVAL = timedelta(hours=24)


def cutoff(now: datetime, retention_days: int) -> str:
    """The retention cutoff as history-comparable text (RF-22, RF-25): a
    moving window of `retention_days` 24-hour periods back from `now`, not
    a calendar-day boundary. Returns text, not a datetime, because RF-25's
    comparison is against the history's fixed-width timestamp text."""
    return clock.format_timestamp(now - timedelta(days=retention_days))


def should_purge(now: datetime, last_attempt: Optional[datetime]) -> bool:
    """True when there is no previous attempt (startup, RF-23) or when at
    least 24 hours have passed since the last one, successful or not
    (RF-28)."""
    return last_attempt is None or (now - last_attempt) >= PURGE_INTERVAL
