import requests
import urllib3
from typing import NamedTuple, Optional, Union
import logging


class FirewallResponse(NamedTuple):
    body: Optional[str]
    tls_failure: bool
    redirected: bool


def get_connected_users(
    host: str,
    api_key: str,
    gateway: Optional[str] = None,
    verify: Union[bool, str] = True,
) -> FirewallResponse:
    """
    Fetches the complete list of users via API (executes 'show global protect current user').
    """
    url = f"https://{host}/api/"

    headers = {"X-PAN-KEY": api_key}
    params = {"type": "op"}
    # SECURITY: never log the full URL, `params` or `headers` — they contain
    # or lead to the API key (RF-5, RF-9 of spec 001).

    if gateway:
        params["cmd"] = (
            f"<show><global-protect-gateway><current-user><gateway>{gateway}</gateway></current-user></global-protect-gateway></show>"
        )
    else:
        params["cmd"] = (
            "<show><global-protect-gateway><current-user></current-user></global-protect-gateway></show>"
        )

    try:
        response = requests.get(
            url,
            params=params,
            headers=headers,
            verify=verify,
            timeout=5,
            allow_redirects=False,
        )
    except requests.exceptions.SSLError as e:
        # Certificate verification failure (RF-15). Caught before
        # RequestException: SSLError inherits from ConnectionError, which
        # inherits from RequestException, so the order matters.
        logging.debug(f"TLS verification failed on {host}: {type(e).__name__}")
        return FirewallResponse(None, True, False)
    except requests.exceptions.RequestException as e:
        logging.debug(f"Connection error on {host}: {type(e).__name__}")
        return FirewallResponse(None, False, False)
    except OSError as e:
        # requests.exceptions.RequestException itself inherits from OSError,
        # so this branch only ever catches a *bare* OSError that slipped past
        # both clauses above. The one source of those in requests is
        # HTTPAdapter.cert_verify raising plain OSError when the configured
        # CA path no longer exists or can't be read — e.g. it was valid when
        # the config loaded but got rotated or deleted while the poller is
        # running (RF-15). Same treatment as SSLError, never the message.
        logging.debug(f"TLS verification failed on {host}: {type(e).__name__}")
        return FirewallResponse(None, True, False)

    # The body is returned as-is regardless of the HTTP status code:
    # response_parser.classify() decides connected/error/disconnected
    # by reading it, not by the status code (spec 001, decision 17).
    logging.debug(f"Received HTTP {response.status_code} from {host}")
    return FirewallResponse(response.text, False, response.is_redirect)


def silence_insecure_request_warning() -> None:
    """Silences the insecure request warning (RF-14). Called by main() only
    when at least one firewall has verification disabled."""
    urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)
