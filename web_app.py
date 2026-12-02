"""The web process (RF-1 to RF-8, RF-21 to RF-24, RF-26, RF-28, RF-39):
serves the dashboard's data and static assets, never consults a
firewall, never writes to the history and never loads a secret."""

import socket
import sqlite3
import sys
from typing import List, Optional

import uvicorn
import yaml
from fastapi import FastAPI, Query, Request
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

import clock
import config_reader
import dashboard
import db_reader


def _no_data_payload(names: list, now, interval: int) -> dict:
    """The "no data" shape of RF-39: structurally the same payload as a
    normal fetch, with every card "no_data" and an empty chart, so the
    view renders instead of treating it as a failure of RF-24."""
    cards = dashboard.build_cards(names, [], [], [])
    line = dashboard.status_line(now, None, interval)
    chart = dashboard.firewall_series([], interval, names)
    return {
        "ok": True,
        "no_data": True,
        "generated_at": clock.format_timestamp(now),
        "interval_minutes": interval,
        "cards": cards,
        "status_line": line._asdict(),
        "chart": chart._asdict(),
    }


def create_app(web_config) -> FastAPI:
    """Builds the FastAPI app for the given, already-validated
    `WebConfig` (RF-2, RF-4, RF-5): no CORS middleware is installed
    (RF-22), and static assets are mounted against `project_dir()`, not
    the working directory (RF-7, RF-29)."""
    app = FastAPI()
    app.mount(
        "/static",
        StaticFiles(directory=str(config_reader.project_dir() / "static")),
        name="static",
    )
    templates = Jinja2Templates(
        directory=str(config_reader.project_dir() / "templates")
    )

    @app.get("/")
    def index(request: Request):
        """The Dashboard view, rendered inside the persistent navigation
        shell (RF-40), with every part in the 'loading' state until the
        page's own JavaScript makes its first fetch (RF-24)."""
        return templates.TemplateResponse(
            request,
            "dashboard.html",
            {"firewall_names": web_config.firewall_names},
        )

    @app.get("/api/dashboard")
    def dashboard_data(
        firewall: Optional[List[str]] = Query(default=None),
        range: str = "last_day",
        start: Optional[str] = None,
        end: Optional[str] = None,
    ):
        names = [
            name
            for name in web_config.firewall_names
            if firewall is None or name in firewall
        ]
        if not names:  # RF-26
            return {"ok": True, "selection_empty": True}

        now = clock.utc_now()  # a fresh instant per fetch (decision 36)
        interval = web_config.interval.minutes

        try:
            if db_reader.history_status() != "ready":  # RF-39
                return _no_data_payload(names, now, interval)

            cards = dashboard.build_cards(
                names,
                db_reader.get_last_reading_states(names),
                db_reader.get_latest_connected_per_firewall(names),
                db_reader.get_max_sum_per_firewall(names),
            )
            line = dashboard.status_line(
                now, db_reader.get_latest_timestamp(names), interval
            )
        except sqlite3.Error as e:  # RF-24: no traceback, no query text
            return JSONResponse(
                status_code=503, content={"ok": False, "error_type": type(e).__name__}
            )

        if range == "custom" and (not start or not end):
            return {
                "ok": True,
                "cards": cards,
                "status_line": line._asdict(),
                "chart": None,
                "range_error": "custom range requires both start and end dates",
            }

        try:  # the range only ever affects the chart (U-18)
            window = (
                dashboard.custom_window(start, end)
                if range == "custom"
                else dashboard.preset_window(now, range)
            )
        except KeyError:
            return JSONResponse(
                status_code=400, content={"ok": False, "error": "unknown_range"}
            )
        except ValueError as e:  # RF-26: an inverted custom range
            return {
                "ok": True,
                "cards": cards,
                "status_line": line._asdict(),
                "chart": None,
                "range_error": str(e),
            }

        try:
            rows = db_reader.get_users_overtime(names, window.start, window.end)
        except sqlite3.Error as e:
            return JSONResponse(
                status_code=503, content={"ok": False, "error_type": type(e).__name__}
            )
        chart = dashboard.firewall_series(rows, interval, names)

        return {
            "ok": True,
            "generated_at": clock.format_timestamp(now),
            "interval_minutes": interval,
            "range": {"start": window.start, "end": window.end},
            "cards": cards,
            "status_line": line._asdict(),
            "chart": chart._asdict(),
        }

    return app


def bind_socket(host: str, port: int) -> socket.socket:
    """Binds the listening socket ourselves, instead of letting uvicorn do
    it: on failure this lets `main()` give its own message (RF-8) instead
    of uvicorn's own and a process uvicorn kills by itself. Also the seam
    tests replace to provoke that failure without opening a real port."""
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    sock.bind((host, port))
    sock.listen()
    return sock


def main() -> None:
    """Validates the configuration, serves on success, and on any
    rejection writes to stderr and exits with a non-zero status (RF-5,
    RF-6, RF-8) -- never the tool's log file, which this process never
    opens (RF-6)."""
    try:
        config = config_reader.read_config()
        web = config_reader.validate_web_config(config)
        db_reader.get_db_path()  # validates db_path through the read channel (RF-5)
    except (ValueError, FileNotFoundError, yaml.YAMLError, KeyError) as e:
        print(f"Configuration error: {e}", file=sys.stderr)
        raise SystemExit(1)

    if web.interval.warning:  # RF-6, decision 31: stderr, never the log file
        print(f"Warning: {web.interval.warning}", file=sys.stderr)

    try:
        sock = bind_socket(web.host, web.port)
    except OSError as e:
        print(
            f"Cannot serve on {web.host}:{web.port}: {type(e).__name__}",
            file=sys.stderr,
        )
        raise SystemExit(1)

    uvicorn.Server(uvicorn.Config(create_app(web), log_level="info")).run(
        sockets=[sock]
    )


if __name__ == "__main__":
    main()
