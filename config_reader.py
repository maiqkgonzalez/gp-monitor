import os
import yaml
import logging
from typing import List, Union
from dotenv import load_dotenv


def read_config() -> dict:
    """Reads the config.yaml file and returns the full dictionary."""
    try:
        with open("config.yaml", "r") as file:
            return yaml.safe_load(file)

    except FileNotFoundError:
        logging.error(f"Configuration file not found")
        raise
    except yaml.YAMLError as e:
        logging.error(f"Error parsing YAML: {e}")
        raise


def get_firewalls(config: dict) -> List[dict]:
    """Returns the list of firewall dicts with api_key resolved from .env.

    config.yaml must define `api_key_env` (env var name) per firewall.
    Secrets are never stored in YAML, only referenced. Values are loaded
    from `.env` / process environment via python-dotenv.
    """
    
    firewalls_config = config

    if firewalls_config is None:
        raise ValueError("Config file is empty")

    try:
        firewalls = firewalls_config["firewalls"]

        if not isinstance(firewalls, list) or len(firewalls) == 0:
            raise ValueError("No firewalls defined in config")
    except KeyError:
        logging.error("The key 'firewalls' was not found in the YAML file..")
        raise
    except Exception as e:
        logging.error(f"Unexpected error: {e}")
        raise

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


def get_interval(config: dict) -> int:
    """Return the interval time for each monitor cycle. If was not found on config.yaml returns 5 by default"""
    interval_config = config.get("interval", 5)

    try:
        interval = int(interval_config)

        if interval <= 0:
            logging.warning("Invalid interval value. Seted to 5 minutes by default")
            return 5

        return interval

    except (ValueError, TypeError):
        logging.warning("Invalid interval value. Seted to 5 minutes by default")
        return 5
