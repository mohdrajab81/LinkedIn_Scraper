from __future__ import annotations

import socket
import subprocess
import sys
import time
import webbrowser
from pathlib import Path

from .text_utils import short_error_message


def is_port_open(port: int, host: str = "127.0.0.1", timeout: float = 0.4) -> bool:
    try:
        with socket.create_connection((host, int(port)), timeout=timeout):
            return True
    except Exception:
        return False


def start_dashboard_and_open_browser(dashboard_file: str, port: int) -> None:
    url = f"http://localhost:{int(port)}"
    dashboard_path = Path(dashboard_file)
    if not dashboard_path.exists():
        print(f"Dashboard file not found: {dashboard_file}")
        return

    if not is_port_open(port):
        try:
            subprocess.Popen(
                [
                    sys.executable,
                    "-m",
                    "streamlit",
                    "run",
                    str(dashboard_path),
                    "--server.headless",
                    "true",
                    "--server.port",
                    str(int(port)),
                ],
                cwd=str(Path.cwd()),
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            time.sleep(2.0)
        except Exception as exc:
            print(f"Could not start dashboard automatically: {short_error_message(exc)}")
            return

    try:
        webbrowser.open(url, new=2)
        print(f"Dashboard opened: {url}")
    except Exception as exc:
        print(f"Dashboard started at {url}, but browser could not be opened: {short_error_message(exc)}")
