"""Pure classification of GlobalProtect API responses (spec 001).

No network, no database, no configuration and no logging: every function
takes what it needs as a parameter and never raises.
"""

import re
import xml.etree.ElementTree as ET
from typing import Iterable, NamedTuple, Optional

_CONTROL_CHARS = re.compile(r"[\x00-\x1f\x7f]")
_REPEATED_SPACES = re.compile(r" +")
_MAX_MESSAGE_LENGTH = 200


class Outcome(NamedTuple):
    status: str
    sessions: Optional[int]
    error_code: Optional[str]
    error_message: Optional[str]


def classify(body: Optional[str]) -> Outcome:
    """Classifies a firewall response body as connected, error or disconnected."""
    if body is None:
        return Outcome("disconnected", None, None, None)

    try:
        root = ET.fromstring(body)
    except ET.ParseError:
        return Outcome("disconnected", None, None, None)

    if root.tag != "response":
        return Outcome("disconnected", None, None, None)

    if root.get("status") != "success":
        code, message = extract_error(root)
        return Outcome("error", None, code, message)

    results = root.findall("result")
    if not results:
        code, message = extract_error(root)
        return Outcome("error", None, code, message)

    return Outcome("connected", count_sessions(results), None, None)


def count_sessions(results) -> int:
    """Counts <entry> elements with a non-empty <username> under any <result>."""
    count = 0
    for result in results:
        for entry in result.iter("entry"):
            username = entry.find("username")
            if username is not None and username.text and username.text.strip():
                count += 1
    return count


def extract_error(root) -> tuple[Optional[str], Optional[str]]:
    """Extracts the error code and the first declared error message, if any."""
    code = root.get("code")

    msg = root.find("msg")
    if msg is None:
        return code, None

    line = msg.find("line")
    if line is not None and line.text:
        return code, line.text

    return code, msg.text


def sanitize_message(message: Optional[str]) -> Optional[str]:
    """Reduces a firewall message to a single line, capped at 200 characters."""
    if message is None:
        return None

    sanitized = _CONTROL_CHARS.sub(" ", message)
    sanitized = _REPEATED_SPACES.sub(" ", sanitized).strip()
    return sanitized[:_MAX_MESSAGE_LENGTH]


def redact(message: Optional[str], secrets: Iterable[str]) -> Optional[str]:
    """Discards a message that reproduces any of the configured API keys."""
    if message is None:
        return None

    if any(secret in message for secret in secrets):
        return None

    return message


def gateway_label(gateway: Optional[str]) -> str:
    """Returns the gateway name, or the fixed marker when none was queried."""
    return gateway if gateway else "<all gateways>"


def format_error_line(
    firewall: str,
    gateway: Optional[str],
    error_code: Optional[str],
    error_message: Optional[str],
) -> str:
    """Builds the exact RF-6 log line for a query recorded with status "error".

    A missing code or message, one left empty by sanitize_message, and one
    discarded by redact all count as "not brought" and produce the same line.
    """
    head = f"{firewall} [{gateway_label(gateway)}]"
    code = str(error_code).strip() if error_code is not None else ""
    has_code = code != ""
    has_message = error_message is not None and error_message.strip() != ""

    if has_code and has_message:
        return f"{head}: error {code}: {error_message}"
    if has_code:
        return f"{head}: error {code}"
    if has_message:
        return f"{head}: {error_message}"
    return f"{head}: unspecified error"


def format_internal_failure_line(
    firewall: str, gateway: Optional[str], failure_type: str
) -> str:
    """Builds the RF-11 log line for a query that failed with an internal error."""
    return f"{firewall} [{gateway_label(gateway)}]: internal failure: {failure_type}"


def disconnect_cause(
    status: str, tls_failure: bool, redirected: bool
) -> Optional[str]:
    """Resolves the RF-4 precedence for why a query ended up "disconnected".

    The body always classifies first (spec 001): a cause is only returned
    when the resulting status is "disconnected". A TLS failure outranks a
    blocked redirect when both are true (RF-15 before RF-4).
    """
    if status != "disconnected":
        return None
    if tls_failure:
        return "tls_verification"
    if redirected:
        return "blocked_redirect"
    return None


def format_tls_failure_line(firewall: str, gateway: Optional[str]) -> str:
    """Builds the RF-15 log line for a query that failed certificate verification."""
    return f"{firewall} [{gateway_label(gateway)}]: certificate verification failed"


def format_blocked_redirect_line(firewall: str, gateway: Optional[str]) -> str:
    """Builds the RF-4 log line for a query whose redirect was not followed."""
    return (
        f"{firewall} [{gateway_label(gateway)}]: "
        "firewall answered with a redirect, not followed"
    )


def format_unverified_firewalls_line(names: Iterable[str]) -> str:
    """Builds the RF-13 startup log line naming unverified firewalls."""
    return f"Certificate verification disabled for: {', '.join(names)}"


def format_purge_line(deleted: int, cutoff: str) -> str:
    """Builds the RF-26 log line for a purge that deleted at least one row."""
    return f"Retention: deleted {deleted} records older than {cutoff} UTC"


def format_purge_failure_line() -> str:
    """Builds the RF-27 log line for a failed purge. Carries no exception
    text, same rule as the rest of the project: the type already lives in
    database.purge_older_than's own DEBUG line."""
    return "Retention: purge failed, records were not deleted"
