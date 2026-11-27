"""The launcher of the standalone build: BMS SILS as one folder with ``bms_sils.exe``, for a Windows PC without MATLAB,
MSVC or Python (a PyInstaller bundle of tools/standalone/bms_sils.spec; added 2026-11-22).

    bms_sils.exe [--port N] [--no-browser]   the app on http://127.0.0.1:<port> (8501, or the next free port) in the
                                             browser; the console window keeps the server, closing it stops the app
    bms_sils.exe [-P] -m <module> ARGS       one of the platform's child processes (CHILD_MODULES): bms_core starts
                                             them with sys.executable, which in the bundle is this program

The app runs with the Python engine and the bundled clang (BMS_SILS_ENGINE=python, BMS_SILS_TOOLCHAIN=clang; see
app/streamlit_app.py): page ② builds firmware with clang, page ⑤ queues closed-loop runs without MATLAB. A value set
in the environment is kept. The server listens on 127.0.0.1 only, as app/run_app.ps1 starts it. Run folders, builds and
the app's files go to the bundle folder (runs/, build/); matplotlib keeps its cache in runs/.matplotlib.

The same module runs from a working tree too (``py -3.12 -P -m bms_core.standalone``), which is how its tests run it.
"""

from __future__ import annotations

import argparse
import os
import socket
import sys
import threading
import time
import webbrowser
from pathlib import Path
from typing import Optional

ROOT = Path(__file__).resolve().parents[1]
APP = ROOT / "app" / "streamlit_app.py"
DEFAULT_PORT = 8501
SETTINGS = {"BMS_SILS_STANDALONE": "1", "BMS_SILS_ENGINE": "python", "BMS_SILS_TOOLCHAIN": "clang"}
# the child processes bms_core starts with sys.executable (-m <module>); child_main names their entries
CHILD_MODULES = ("bms_core.harness_a.worker", "bms_core.long_run", "bms_core.pyengine", "bms_core.dut_build_clang",
                 "bms_core.adapter_rules", "bms_core")
INTERPRETER_FLAGS = ("-P", "-B", "-u", "-E", "-s")      # options of python.exe that bms_core passes; meaningless here


def child_main(name: str):
    """The ``main(argv)`` of the module a child process runs (CHILD_MODULES), imported by name so that the bundle's
    analysis and the module scan see every edge; None for another module."""
    if name == "bms_core.harness_a.worker":
        from bms_core.harness_a.worker import main as entry
    elif name == "bms_core.long_run":
        from bms_core.long_run import main as entry
    elif name == "bms_core.pyengine":
        from bms_core.pyengine.__main__ import main as entry
    elif name == "bms_core.dut_build_clang":
        from bms_core.dut_build_clang import main as entry
    elif name == "bms_core.adapter_rules":         # the probes of a draft from the tables (2026-11-27)
        from bms_core.adapter_rules import main as entry
    elif name == "bms_core":
        from bms_core.cli import main as entry
    else:
        return None
    return entry


def child(argv: list) -> Optional[int]:
    """The exit code of the child process ``argv`` asks for (``[-P] -m <module> ARGS``), or None when it asks for the
    app. A module the bundle does not run ends with 2 and starts nothing, so a child can never open a second app."""
    i = 0
    while i < len(argv) and argv[i] in INTERPRETER_FLAGS:
        i += 1
    if i == len(argv) and i == 0:
        return None
    if i == len(argv) or argv[i] != "-m":
        if i == 0:
            return None                                     # app options (--port, --no-browser)
        print(f"bms_sils: expected -m <module> after {' '.join(argv[:i])}", file=sys.stderr)
        return 2
    if i + 1 == len(argv):
        print("bms_sils: -m needs a module", file=sys.stderr)
        return 2
    name, rest = argv[i + 1], list(argv[i + 2:])
    entry = child_main(name)
    if entry is None:
        print(f"bms_sils: this program does not run -m {name} (it runs {', '.join(CHILD_MODULES)})", file=sys.stderr)
        return 2
    sys.argv = [name, *rest]
    return int(entry(rest) or 0)


def free_port(start: int = DEFAULT_PORT, tries: int = 50) -> int:
    """The first port from ``start`` on that nothing listens on at 127.0.0.1."""
    for port in range(start, start + tries):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            try:
                s.bind(("127.0.0.1", port))
            except OSError:
                continue
            return port
    raise RuntimeError(f"no free port in {start}..{start + tries - 1} on 127.0.0.1")


def _open_when_ready(port: int, url: str, timeout_s: float = 120.0) -> None:
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        try:
            with socket.create_connection(("127.0.0.1", port), timeout=1.0):
                webbrowser.open(url)
                return
        except OSError:
            time.sleep(0.5)


def run_app(port: int, open_browser: bool) -> int:
    for key, value in SETTINGS.items():
        os.environ.setdefault(key, value)
    os.environ.setdefault("MPLCONFIGDIR", str(ROOT / "runs" / ".matplotlib"))
    os.chdir(ROOT)
    url = f"http://127.0.0.1:{port}"
    print(f"BMS SILS (standalone): {url} - this window keeps the app running; close it to stop the app.", flush=True)
    if open_browser:
        threading.Thread(target=_open_when_ready, args=(port, url), daemon=True).start()
    from streamlit.web import cli as stcli
    sys.argv = ["streamlit", "run", str(APP), "--server.address", "127.0.0.1", "--server.port", str(port),
                "--server.headless", "true", "--global.developmentMode", "false", "--browser.gatherUsageStats", "false",
                "--server.fileWatcherType", "none"]
    try:
        return int(stcli.main() or 0)
    except SystemExit as e:                                  # click ends the server with SystemExit
        return int(e.code or 0) if isinstance(e.code, int) else 0


def main(argv: Optional[list] = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    code = child(argv)
    if code is not None:
        return code
    ap = argparse.ArgumentParser(prog="bms_sils", description="BMS SILS without MATLAB and MSVC (standalone build)")
    ap.add_argument("--port", type=int, default=None, help=f"the port of the app (default {DEFAULT_PORT} or the next free one)")
    ap.add_argument("--no-browser", action="store_true", help="do not open the browser")
    a = ap.parse_args(argv)
    return run_app(a.port if a.port else free_port(), not a.no_browser)


if __name__ == "__main__":
    sys.exit(main())
