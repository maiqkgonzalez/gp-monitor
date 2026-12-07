import os
import yaml
from pathlib import Path
from typing import List, NamedTuple, Optional, Union
from dotenv import load_dotenv


def project_dir() -> Path:
    """The installed tool's own code directory: the anchor for every
    default path and every relative path configured by the user (RF-8,
    RF-9, RF-10, RF-15). Never the process working directory."""
    return Path(__file__).resolve().parent


def _resolve_path(value: str) -> Path:
    """The one resolution rule shared by db_path, log_path and
    GP_MONITOR_CONFIG (RF-9, RF-16): an absolute value is used as-is, a
    relative one resolves against project_dir(), never the working
    directory. '~' is never expanded: a value starting with it is just a
    regular path component (RF-9)."""
    path = Path(value)
    return path if path.is_absolute() else project_dir() / path


def _normalize(path: Path) -> Path:
    """Normalized text form of a path, without resolving symlinks or
    touching the filesystem (decision N-7): '.', '..' and repeated
    separators collapse, but two paths that only coincide through a
    symlink are not detected as the same file."""
    return Path(os.path.normpath(str(path)))


def config_path() -> Path:
    """Where the config file lives (RF-15, RF-16). When GP_MONITOR_CONFIG
    is set to a non-blank value it overrides the default location inside
    project_dir(); a relative value in it resolves with the same rule as
    db_path and log_path, but it inherits none of RF-11's write-related
    rejections, since this path is only ever read (decision N-8). Raises
    ValueError naming the variable, the path and the reason (RF-17) and
    never falls back to the default when the variable is set and invalid.
    Never logs (RF-12)."""
    raw = os.environ.get("GP_MONITOR_CONFIG")
    if raw is None or raw.strip() == "":
        return project_dir() / "config.yaml"

    path = _normalize(_resolve_path(raw))
    if not path.exists():
        raise ValueError(f"GP_MONITOR_CONFIG path '{path}' does not exist")
    if not path.is_file():
        raise ValueError(f"GP_MONITOR_CONFIG path '{path}' is not a regular file")
    try:
        with open(path, "rb"):
            pass
    except OSError:
        raise ValueError(f"GP_MONITOR_CONFIG path '{path}' is not readable")
    return path


def read_config() -> dict:
    """Reads the config file at config_path() and returns the full
    dictionary (RF-18). Never logs (RF-12): the caller decides what to do
    with a missing file or invalid YAML. Raises ValueError, not whatever
    the first `.get()` downstream would raise, when the file is empty or
    its root isn't a mapping (RF-12, RF-18): both the monitor process and
    the read-only layer call this function before treating the result as
    a dict, so the check lives here once instead of in each of them."""
    path = config_path()
    try:
        with open(path, "r") as file:
            loaded = yaml.safe_load(file)
    except FileNotFoundError:
        raise FileNotFoundError(f"Configuration file not found: {path}")

    if loaded is None:
        raise ValueError(f"Config file is empty: {path}")
    if not isinstance(loaded, dict):
        raise ValueError(
            f"Config file must be a mapping, got {type(loaded).__name__}: {path}"
        )
    return loaded


def _configured_path(config: dict, field: str, default_name: str, *, writable: bool) -> Path:
    """Shared resolution and validation for db_path and log_path (RF-9,
    RF-10, RF-11). `writable` selects the full rejection list for whoever
    writes the file (the monitor process), or only the subset that does
    not depend on write permission for whoever just reads it (decision
    N-11). Never creates a file or a directory, and never logs (RF-12)."""
    value = config.get(field)
    if value is None:
        path = project_dir() / default_name
    else:
        if not isinstance(value, str) or value.strip() == "":
            raise ValueError(f"'{field}' must be a non-empty string, got {value!r}")
        path = _resolve_path(value)
    path = _normalize(path)

    if path.is_dir():
        raise ValueError(f"'{field}' path '{path}' is a directory, expected a file")
    parent = path.parent
    if not parent.exists():
        raise ValueError(f"'{field}' path '{path}': parent directory does not exist")
    if not parent.is_dir():
        raise ValueError(f"'{field}' path '{path}': parent is not a directory")
    if writable:
        if not os.access(parent, os.W_OK):
            raise ValueError(f"'{field}' path '{path}': parent directory is not writable")
        if path.exists() and not os.access(path, os.W_OK):
            raise ValueError(f"'{field}' path '{path}': file exists and is not writable")
    return path


def _reject_if_same_path(db_path: Path, log_path: Path) -> None:
    """db_path and log_path must not resolve to the same normalized text,
    or the log writer would silently corrupt the history (RF-11, decision
    N-4). The comparison is purely textual: a coincidence that only exists
    through a symlink, a hard link or a mount point is not detected
    (decision N-7)."""
    if str(db_path) == str(log_path):
        raise ValueError(
            f"'db_path' and 'log_path' resolve to the same file: '{db_path}'"
        )


def db_path_for_monitor(config: dict) -> Path:
    """The history's path for whoever writes it (the monitor process): the
    full RF-11 rejection list, including the db_path/log_path coincidence
    (RF-8, RF-9, RF-10, RF-11)."""
    db_path = _configured_path(config, "db_path", "users_gp.db", writable=True)
    log_path = _configured_path(config, "log_path", "gp_monitor.log", writable=True)
    _reject_if_same_path(db_path, log_path)
    return db_path


def db_path_for_reader(config: dict) -> Path:
    """The history's path for whoever only reads it: the read-only subset
    of RF-11, with no comparison against log_path, which the reader never
    loads (RF-14, decision N-11)."""
    return _configured_path(config, "db_path", "users_gp.db", writable=False)


def resolve_log_path(config: dict) -> Path:
    """The log file's path for the monitor process: the full RF-11
    rejection list, including the db_path/log_path coincidence."""
    db_path = _configured_path(config, "db_path", "users_gp.db", writable=True)
    log_path = _configured_path(config, "log_path", "gp_monitor.log", writable=True)
    _reject_if_same_path(db_path, log_path)
    return log_path


def get_firewalls(config: dict) -> List[dict]:
    """Returns the list of firewall dicts with api_key resolved from .env.

    config.yaml must define `api_key_env` (env var name) per firewall.
    Secrets are never stored in YAML, only referenced. Values are loaded
    from `.env` / process environment via python-dotenv. Never logs
    (RF-12): the caller decides what to do with a malformed config.
    """

    firewalls_config = config

    if firewalls_config is None:
        raise ValueError("Config file is empty")

    firewalls = firewalls_config["firewalls"]

    if not isinstance(firewalls, list) or len(firewalls) == 0:
        raise ValueError("No firewalls defined in config")

    # Load secrets from .env (no-op if file is missing; systemd can
    # provide them via EnvironmentFile instead).
    load_dotenv()

    for firewall in firewalls:
        name = firewall.get("name", "<unnamed>")
        env_var = firewall.get("api_key_env")

        if not env_var:
            raise ValueError(
                f"Firewall '{name}' is missing required key 'api_key_env' in config.yaml"
            )

        api_key = os.getenv(env_var)
        if not api_key:
            raise ValueError(
                f"Missing env var {env_var} for firewall '{name}'. "
                f"Define it in .env (see .env.example)."
            )

        # Inject resolved secret in memory only; never write back to YAML.
        firewall["api_key"] = api_key
        firewall["verify"] = resolve_verify(firewall)

    return firewalls


def resolve_verify(firewall: dict) -> Union[bool, str]:
    """Validate and resolve the per-firewall `verify` field (RF-6).

    Returns True/False for the boolean forms, or the CA file path as-is for
    the path form (RNF-4). Raises ValueError naming the firewall, the field
    and the reason when the value is not one of the three admitted forms
    (RF-11) or the CA path cannot be used (RF-12). Never logs and never
    touches the network: callers decide what to do with the error, exactly
    like a missing API key env var.
    """
    name = firewall.get("name", "<unnamed>")
    value = firewall.get("verify")

    if value is None:
        return True

    # A bool is also an int in Python, so this check must come before any
    # numeric check.
    if isinstance(value, bool):
        return value

    if isinstance(value, str) and value.strip() != "":
        if os.path.isdir(value):
            raise ValueError(
                f"Firewall '{name}': 'verify' path '{value}' is a directory, expected a file"
            )
        if not os.path.exists(value):
            raise ValueError(
                f"Firewall '{name}': 'verify' path '{value}' does not exist"
            )
        if not os.path.isfile(value):
            raise ValueError(
                f"Firewall '{name}': 'verify' path '{value}' is not a regular file"
            )
        try:
            with open(value, "rb"):
                pass
        except OSError:
            raise ValueError(
                f"Firewall '{name}': 'verify' path '{value}' is not readable"
            )
        return value

    raise ValueError(
        f"Firewall '{name}': invalid 'verify' value (got {type(value).__name__}); "
        f"expected true, false or a path to a CA file"
    )


def unverified_firewall_names(firewalls: List[dict]) -> List[str]:
    """Returns the names of firewalls with `verify` set to False (RF-13, RF-14).

    Pure: takes the already-resolved firewall list and never touches the
    network, the filesystem or the log.
    """
    return [
        fw.get("name", "<unnamed>") for fw in firewalls if fw.get("verify", True) is False
    ]


class IntervalSetting(NamedTuple):
    minutes: int
    warning: Optional[str]


class StartupConfig(NamedTuple):
    db_path: Path
    log_path: Path
    retention_days: Optional[int]
    interval: IntervalSetting
    firewalls: List[dict]


MAX_RETENTION_DAYS = 36500


def resolve_retention_days(config: dict) -> Optional[int]:
    """Validates and resolves the optional `retention_days` field (RF-19 to
    RF-21). None means the field is absent or null: never purge (RF-20).
    Raises ValueError naming the field, the value and the reason when the
    value fails either of RF-19's two independent conditions: form (an
    integer, or a string that is made up of only digits once stripped,
    leading zeros allowed) and range (1 to MAX_RETENTION_DAYS, applied
    identically to both forms). Never logs (RF-12)."""
    value = config.get("retention_days")
    if value is None:
        return None

    # A bool is also an int in Python, so this check must come before the
    # int check (same reasoning as resolve_verify).
    if isinstance(value, bool):
        raise ValueError(
            f"'retention_days' must be an integer or a digits-only string, got {value!r}"
        )
    if isinstance(value, int):
        days = value
    elif isinstance(value, str) and value.strip().isdigit():
        days = int(value.strip())
    else:
        raise ValueError(
            f"'retention_days' must be an integer or a digits-only string, got {value!r}"
        )

    if not (1 <= days <= MAX_RETENTION_DAYS):
        raise ValueError(
            f"'retention_days' must be between 1 and {MAX_RETENTION_DAYS}, got {value!r}"
        )
    return days


def resolve_interval(config: dict) -> IntervalSetting:
    """Resolves the monitor cycle length, in minutes. An invalid value
    falls back to 5 minutes, same as before this spec; the warning text is
    returned as data instead of logged here (RF-12): this layer never
    writes to the log, so whoever calls it logs it once the log file is
    configured (RF-13, decision N-9)."""
    raw = config.get("interval", 5)
    try:
        minutes = int(raw)
        if minutes <= 0:
            raise ValueError
        return IntervalSetting(minutes, None)
    except (ValueError, TypeError):
        return IntervalSetting(5, "Invalid interval value. Seted to 5 minutes by default")


def validate_startup_config(config: dict) -> StartupConfig:
    """The monitor process's single validation phase (RF-13): resolves and
    validates every field it needs before the log is configured and before
    any file is created. Raises on the first rejection, naming the
    field/path/reason; never logs (RF-12)."""
    return StartupConfig(
        db_path=db_path_for_monitor(config),
        log_path=resolve_log_path(config),
        retention_days=resolve_retention_days(config),
        interval=resolve_interval(config),
        firewalls=get_firewalls(config),
    )


DEFAULT_WEB_HOST = "127.0.0.1"
DEFAULT_WEB_PORT = 8501


class WebConfig(NamedTuple):
    host: str
    port: int
    firewall_names: List[str]
    interval: IntervalSetting


def firewall_names(config: dict) -> List[str]:
    """The web process's own minimal validation of the firewall list, with
    no secrets involved (RF-2, RF-5, RF-25): it only ever looks at `name`,
    never at `host`, `api_key_env` or `verify`. Raises ValueError naming the
    offending entry and value for a list that is absent, not a list, empty,
    has an entry that is not a mapping, has a `name` that is missing or is
    not a non-empty string, or has a name repeated by an earlier entry
    (U-20, decision 39). Returns the names sorted alphabetically,
    case-insensitively. Never logs."""
    firewalls = config.get("firewalls")
    if not isinstance(firewalls, list) or len(firewalls) == 0:
        raise ValueError(f"'firewalls' must be a non-empty list, got {firewalls!r}")

    names: List[str] = []
    for index, firewall in enumerate(firewalls):
        if not isinstance(firewall, dict):
            raise ValueError(
                f"firewall #{index + 1} must be a mapping, got {type(firewall).__name__}"
            )
        name = firewall.get("name")
        if not isinstance(name, str) or name.strip() == "":
            raise ValueError(
                f"firewall #{index + 1}: 'name' must be a non-empty string, got {name!r}"
            )
        if name in names:
            raise ValueError(
                f"duplicate firewall name '{name}': names must be unique"
            )
        names.append(name)
    return sorted(names, key=lambda name: (name.casefold(), name))


def resolve_web_host(config: dict) -> str:
    """Validates and resolves the optional `web_host` field (RF-8). None
    means the field is absent or null: the web process listens only on
    127.0.0.1 unless a non-empty string says otherwise. Never logs."""
    value = config.get("web_host")
    if value is None:
        return DEFAULT_WEB_HOST
    if not isinstance(value, str) or value.strip() == "":
        raise ValueError(f"'web_host' must be a non-empty string, got {value!r}")
    return value


def resolve_web_port(config: dict) -> int:
    """Validates and resolves the optional `web_port` field (RF-8, decision
    38 of the plan): an integer, or a string that is made up of only digits
    once stripped (leading zeros allowed), between 1 and 65535. None means
    the field is absent or null: the default port, 8501, same as today's
    interface. Raises ValueError naming the field, the value and the
    reason. Never logs."""
    value = config.get("web_port")
    if value is None:
        return DEFAULT_WEB_PORT

    # A bool is also an int in Python, so this check must come before the
    # int check (same reasoning as resolve_verify and resolve_retention_days).
    if isinstance(value, bool):
        raise ValueError(
            f"'web_port' must be an integer or a digits-only string, got {value!r}"
        )
    if isinstance(value, int):
        port = value
    elif isinstance(value, str) and value.strip().isdigit():
        port = int(value.strip())
    else:
        raise ValueError(
            f"'web_port' must be an integer or a digits-only string, got {value!r}"
        )

    if not (1 <= port <= 65535):
        raise ValueError(f"'web_port' must be between 1 and 65535, got {value!r}")
    return port


def validate_web_config(config: dict) -> WebConfig:
    """The web process's single validation phase (RF-5): resolves and
    validates only the four things the web process needs, and nothing
    else (RF-2, RF-4). Never calls `get_firewalls`, `resolve_retention_days`,
    `resolve_log_path` or `resolve_verify`: an invalid `retention_days`,
    `log_path` or `verify`, or a missing API key, never stop the web
    process. Raises on the first rejection, naming the field/value/reason;
    never logs."""
    return WebConfig(
        host=resolve_web_host(config),
        port=resolve_web_port(config),
        firewall_names=firewall_names(config),
        interval=resolve_interval(config),
    )
