#!/usr/bin/env python3
"""
WhiteGamma Live — desktop application.

Starts the existing FastAPI server in the background and opens a native
window that embeds the UI (no separate browser needed).

Usage:
    python desktop_app.py
    python desktop_app.py --config config.json

All original logic, config, feeds, file watching and API endpoints stay exactly the same.
"""
from __future__ import annotations

import argparse
import logging
import os
import socket
import sys
import threading
import time
from pathlib import Path

# Make sure the package root is on the path when frozen by PyInstaller
_FROZEN = getattr(sys, "frozen", False)
_MEIPASS = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))
if str(_MEIPASS) not in sys.path:
    sys.path.insert(0, str(_MEIPASS))

# Writable base (config, marks, box) lives next to the .exe / script
_BASE = Path(sys.executable).resolve().parent if _FROZEN else Path(__file__).resolve().parent

import uvicorn
import webview

from server import build   # re-uses every existing route, engine, feed client, etc.


def _find_free_port(preferred: int = 8200) -> int:
    """Return preferred if free, otherwise an ephemeral port."""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        try:
            s.bind(("127.0.0.1", preferred))
            return preferred
        except OSError:
            s.bind(("127.0.0.1", 0))
            return s.getsockname()[1]


def main() -> None:
    ap = argparse.ArgumentParser(description="WhiteGamma Live desktop app")
    ap.add_argument("--config", default=str(_BASE / "config.json"),
                    help="Path to config.json (default: next to this script / .exe)")
    ap.add_argument("--port", type=int, default=None,
                    help="Force a specific local port (default: 8200 or free)")
    args = ap.parse_args()

    # A windowed EXE has no console (sys.stdout / sys.stderr are None), so log to a file next to it.
    fmt = "%(asctime)s %(name)s %(levelname)s %(message)s"
    if sys.stderr is None or sys.stdout is None:
        logf = open(_BASE / "whitegamma.log", "a", encoding="utf-8", buffering=1)
        sys.stdout = sys.stdout or logf
        sys.stderr = sys.stderr or logf
        logging.basicConfig(level=logging.INFO, format=fmt, stream=logf)
    else:
        logging.basicConfig(level=logging.INFO, format=fmt)
    log = logging.getLogger("whitegamma.desktop")

    # config.json next to the EXE wins; otherwise the copy bundled at build time
    if not Path(args.config).is_file() and (_MEIPASS / "config.json").is_file():
        log.warning("%s not found, using the config bundled in the EXE", args.config)
        args.config = str(_MEIPASS / "config.json")

    # Build the exact same FastAPI application the browser version uses
    app, cfg = build(args.config)

    # Always bind only to localhost for the embedded desktop case
    host = "127.0.0.1"
    port = args.port or cfg.get("http_port", 8200)
    port = _find_free_port(port)

    def run_server() -> None:
        uvicorn.run(app, host=host, port=port, log_level="warning", access_log=False)

    server_thread = threading.Thread(target=run_server, name="uvicorn", daemon=True)
    server_thread.start()

    # Wait until the port is accepting connections
    deadline = time.time() + 15
    while time.time() < deadline:
        try:
            with socket.create_connection((host, port), timeout=0.3):
                break
        except OSError:
            time.sleep(0.1)
    else:
        log.error("Server failed to start on %s:%s", host, port)
        sys.exit(1)

    url = f"http://{host}:{port}/"
    log.info("WhiteGamma Live desktop ready at %s (config %s)", url, args.config)

    # Native window that embeds the web UI
    window = webview.create_window(
        title="WhiteGamma Live",
        url=url,
        width=1600,
        height=1000,
        min_size=(1100, 700),
        text_select=True,
        confirm_close=False,
    )

    # Blocks until the user closes the window
    webview.start(debug=False)

    # Window closed → process exits (daemon thread dies with it)
    log.info("Window closed, shutting down")
    sys.exit(0)


if __name__ == "__main__":
    main()
