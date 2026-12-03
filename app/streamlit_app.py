"""BMS SILS - Streamlit front end.

Pages follow the demo flow: pack -> firmware (DUT) -> requirements & DUT thresholds ->
scenarios -> run -> results -> report. All verification logic lives in bms_core; this
file only collects inputs, starts runs and shows evidence. MATLAB (Tier B) runs in a
background worker through ``matlab -batch``; Tier A runs in-process.

Team firmware (page 2): a folder path or a zip upload. Only .c and .h files are copied, into
runs/ui/fw/<first 12 hex of the content SHA-256>/src, and bms_core.dut_build.build_dut builds them
for Tier A (platform flags plus /FI dut/interface/bms_dut_v2.h /W4 /WX, export checked after
linking). The interface status the page shows is that build result, never a text search. A DUT
whose build or interface check failed is never judged PASS or FAIL: a Tier A suite of it is
recorded with every scenario INCONCLUSIVE (DUT_* reason) and closed-loop runs of it are not started.

Network: the app compiles the C sources it is given and loads the DLL into this process, and it reads folders of this PC
by path, so it serves browsers on this PC only. app/run_app.ps1 and app/.streamlit/config.toml make the server listen on
127.0.0.1, and the app itself refuses a browser that connects from another address (section "who may use this UI").
LAN access is the explicit opt-in app/run_app.ps1 -Lan (BMS_SILS_ALLOW_LAN=1); even then only a browser on this PC can
attach or build firmware or open a folder by path.

    .\\app\\run_app.ps1                                  (http://localhost:8501, this PC only)
    py -3.12 -m streamlit run app/streamlit_app.py      (the same: app/.streamlit/config.toml sets 127.0.0.1)
"""

from __future__ import annotations

import hashlib
import io
import ipaddress
import json
import os
import re
import shutil
import stat
import subprocess
import sys
import threading
import time
import uuid
import zipfile
import zlib
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd
import streamlit as st
import streamlit.components.v1 as components

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from bms_core import run_ids, tier_b  # noqa: E402  (module attributes: the worker looks them up at call time)
from bms_core import pack_thermal  # noqa: E402
from bms_core.dut_config import derive_dut_config  # noqa: E402
from bms_core.evidence import run_suite  # noqa: E402
from bms_core.evidence.suite import latest_suite_file  # noqa: E402
from bms_core.generator import generate  # noqa: E402
from bms_core.generator_b import available_stages, default_stage, load_spread, load_stage_plant, shipped_stage  # noqa: E402
from bms_core.oracle.applicability import STARTUP_S_DEFAULT  # noqa: E402
from bms_core.oracle.responses import MAX_RULES as RESPONSE_MAX_RULES  # noqa: E402
from bms_core.oracle.responses import OPERATORS as RESPONSE_OPERATORS  # noqa: E402
from bms_core.oracle.responses import SIGNALS as RESPONSE_SIGNALS  # noqa: E402
from bms_core.oracle.responses import response_rules, trigger_text  # noqa: E402
from bms_core.oracle.plant_validity import validity_text  # noqa: E402
from bms_core.harness_a import DutConfig  # noqa: E402
from bms_core.harness_a.dll_runner import CHANNELS_V2, DEFAULT_DLL_V1_AS_V2, DEFAULT_DLL_V2  # noqa: E402
from bms_core.report import build_report  # noqa: E402
from bms_core.report.render import plot_run, reqset_context  # noqa: E402
from bms_core.requirements import load_requirement_set, oracle_view  # noqa: E402
from bms_core.report.circuit import circuit_svg, first_change, live_view, load_run_view, state_at  # noqa: E402
from bms_core.scenarios import (LOAD_COMMANDS, LOAD_SHAPES, ScenarioSpec, load_commands, load_request,  # noqa: E402
                                load_scenario)

st.set_page_config(page_title="BMS SILS", page_icon="🔋", layout="wide")


# ----------------------------------------------------------------------------- who may use this UI (network guard)
# The app compiles the C sources it is given (page ②) and loads the DLL into this process, and it reads folders of this PC
# by path. So it serves browsers on this PC only: app/run_app.ps1 and app/.streamlit/config.toml make the server listen on
# 127.0.0.1, and, in case it was started some other way, the app itself refuses a browser that connects from another
# address. LAN access is an explicit opt-in (app/run_app.ps1 -Lan sets BMS_SILS_ALLOW_LAN=1); even then a browser on
# another computer cannot attach or build firmware or open a folder by path.
LAN_ENV = "BMS_SILS_ALLOW_LAN"
LOOPBACK_NAMES = {"localhost", "127.0.0.1", "::1"}
_NO_IP_API = object()          # a Streamlit without st.context.ip_address (older than 1.45)


def _is_loopback(addr) -> bool:
    try:
        ip = ipaddress.ip_address(str(addr).strip().strip("[]").split("%")[0])
    except ValueError:
        return False
    if ip.version == 6 and ip.ipv4_mapped is not None:
        ip = ip.ipv4_mapped
    return ip.is_loopback


def _host_name(host) -> str | None:
    """The name in a Host header, lower case, without the port ('localhost:8501' -> 'localhost', '[::1]:8501' -> '::1')."""
    h = str(host or "").strip().lower()
    if not h:
        return None
    if h.startswith("["):
        return h[1:h.index("]")] if "]" in h else h[1:]
    if h.count(":") == 1:
        h = h.split(":", 1)[0]
    return h.rstrip(".") or None


def _classify_client(ip, host) -> dict:
    """Where one browser connection comes from: {"where": "local" | "remote" | "none", "ip", "host", "why"}.

    ip is the peer address as st.context.ip_address gives it (None for a loopback peer; no address at all when the script
    runs without a browser connection, as in AppTest), host the Host header of the connection. "local" needs a loopback
    peer and a loopback host name, so a page of another site whose name was made to resolve to 127.0.0.1 (DNS rebinding)
    is not local."""
    ip = ip if isinstance(ip, str) and ip.strip() else None
    name = _host_name(host)
    if ip is None and name is None:
        return {"where": "none", "ip": None, "host": None, "why": "no browser connection (the script runs inside this process)"}
    if ip is not None and not _is_loopback(ip):
        return {"where": "remote", "ip": ip, "host": name, "why": f"this browser connects from {ip}, not from this PC"}
    if name is not None and name not in LOOPBACK_NAMES and not _is_loopback(name):
        return {"where": "remote", "ip": ip or "loopback", "host": name,
                "why": f"this page was opened as '{name}', not as localhost or 127.0.0.1"}
    return {"where": "local", "ip": ip or "loopback", "host": name, "why": ""}


def _client() -> dict:
    """_classify_client for the browser of this session; "unknown" when this Streamlit cannot tell the peer address."""
    try:
        ip = st.context.ip_address
    except Exception:  # noqa: BLE001 - no st.context or no ip_address in this Streamlit
        ip = _NO_IP_API
    try:
        host = next((v for k, v in st.context.headers.items() if str(k).lower() == "host"), None)
    except Exception:  # noqa: BLE001
        host = None
    if ip is _NO_IP_API:
        c = _classify_client(None, host)
        if c["where"] == "local":           # a Host header names the server; it proves nothing about the peer
            c = {**c, "where": "unknown", "why": "this Streamlit does not tell where a browser connects from"}
        return c
    return _classify_client(ip, host)


def _server_local_only() -> bool:
    """True when the server listens on a loopback address (or a Unix socket) only."""
    addr = str(st.get_option("server.address") or "").strip()
    return addr.lower().startswith("unix://") or addr.lower() in LOOPBACK_NAMES or _is_loopback(addr)


def _lan_allowed() -> bool:
    return os.environ.get(LAN_ENV, "").strip() == "1"


def _local_url() -> str:
    return f"http://localhost:{st.get_option('server.port') or 8501}"


def _host_actions() -> tuple[bool, str]:
    """(allowed, why not) for what compiles code or reads files of this PC: attaching or building firmware, building the
    built-in DLLs, opening a run folder by path. Only a browser on this PC may do it, whatever the LAN opt-in says."""
    c = CLIENT
    if c["where"] in ("local", "none") or (c["where"] == "unknown" and _server_local_only()):
        return True, ""
    return False, (f"attaching and building firmware and opening folders by path work only in a browser on the PC that runs "
                   f"the app ({_local_url()}), because they compile code and read files of that PC; {c['why']}")


CLIENT = _client()
if (CLIENT["where"] == "remote" or (CLIENT["where"] == "unknown" and not _server_local_only())) and not _lan_allowed():
    st.error(f"This UI serves only browsers on the PC it runs on: {CLIENT['why']}. It compiles C sources and reads folders "
             f"of that PC, so it is not offered on the network. On that PC, open {_local_url()}. LAN access is an explicit "
             "opt-in: start the UI with .\\app\\run_app.ps1 -Lan (read its warning first).")
    st.stop()

# BMS_SILS_UI_DIR moves the app's own outputs (UI suites, saved DUT configuration, team firmware copies); the tests point
# it to a temporary folder. Default: runs/ui of the repository.
UI_DIR = Path(os.environ.get("BMS_SILS_UI_DIR") or ROOT / "runs" / "ui")
UI_DIR.mkdir(parents=True, exist_ok=True)
PAGES = ["① Pack & cell", "② Firmware (DUT)", "③ Requirements & thresholds", "④ Scenarios", "⑤ Run", "⑥ Results", "⑦ Report"]
# The engine of closed-loop runs and the compiler of DUT DLLs (2026-11-22). The defaults keep every page as it was:
# closed-loop runs on MATLAB, DLLs built with MSVC. The standalone build (bms_core/standalone.py) sets
# BMS_SILS_ENGINE=python and BMS_SILS_TOOLCHAIN=clang for a PC without MATLAB and MSVC; page ⑤ offers both engines.
APP_ENGINE = "python" if os.environ.get("BMS_SILS_ENGINE", "").strip().lower() == "python" else "matlab"
APP_TOOLCHAIN = "clang" if os.environ.get("BMS_SILS_TOOLCHAIN", "").strip().lower() == "clang" else "msvc"


def _example_dll(dll: Path) -> Path:
    """The DLL of a built-in example: tools/build_dut_dll.ps1 (MSVC) writes build/<target>/<name>.dll; with APP_TOOLCHAIN
    "clang", bms_core.dut_build_clang writes the same layout under build/clang."""
    return ROOT / "build" / "clang" / Path(dll).parent.name / Path(dll).name if APP_TOOLCHAIN == "clang" else Path(dll)


DUT_CHOICES = {
    "native v2 example (dut/examples/protection_v2)": {"desc": ROOT / "dut" / "dut_v2_example.json",
                                                       "dll": _example_dll(DEFAULT_DLL_V2)},
    "v1 example behind the v2 adapter (dut/Core)": {"desc": ROOT / "dut" / "dut_v1_as_v2.json",
                                                    "dll": _example_dll(DEFAULT_DLL_V1_AS_V2)},
    # the two host examples: host MCU firmware with internal state behind a simulated bus (built by tools/build_dut_dll.ps1)
    "AFE IC + host MCU example (dut/examples/afe_host_i2c: a virtual TI BQ76952 over I2C, the host decides every "
    "protection and estimates the state of charge)": {
        "desc": ROOT / "dut" / "dut_afe_host_i2c_example.json",
        "dll": _example_dll(ROOT / "build" / "dut_afe_host_i2c" / "bms_dut_v2.dll")},
    "gauge IC + host MCU example (dut/examples/gauge_host_smbus: a virtual TI BQ41Z50 over SMBus, the gauge protects "
    "and reports the state of charge, the host adds its policy)": {
        "desc": ROOT / "dut" / "dut_gauge_host_smbus_example.json",
        "dll": _example_dll(ROOT / "build" / "dut_gauge_host_smbus" / "bms_dut_v2.dll")},
}
TEAM_DUT = "team firmware (your C sources and headers)"
#: the second option of the choice of page ②: it opens the list of the shipped examples (DUT_CHOICES). The examples are
#: for a first try and as a reference; the DUT a person brings is team firmware, which is the choice a session starts
#: with (asked for by the lead on 2026-11-24)
SHIPPED_DUT = "a shipped example (for a first try, and as a reference)"
DUT_OPTIONS = [TEAM_DUT] + list(DUT_CHOICES)       # every value the DUT choice of a session can have; the first is its start
BADGE = {"PASS": "🟢 PASS", "FAIL": "🔴 FAIL", "INCONCLUSIVE": "🟡 INCONCLUSIVE"}
ENTRY = "bms_dut_step_v2"
INTERFACE_HEADER = "dut/interface/bms_dut_v2.h"
INTERFACE_DIR = "dut/interface"

# team firmware intake (page 2)
FW_DIR = UI_DIR / "fw"
FW_EXTENSIONS = (".c", ".h")
FW_MAX_TOTAL_BYTES = 16 * 1024 * 1024        # .c and .h together, uncompressed: the files that are copied
FW_MAX_FILES = 2000                           # the files that are copied
FW_MAX_ZIP_BYTES = 64 * 1024 * 1024
FW_MAX_ENTRIES = 20000                        # folder entries scanned / zip members listed
FW_MAX_READ_BYTES = 256 * 1024 * 1024         # .c and .h read to find the vendor library of a whole workspace (2026-11-30)
# build status of bms_core.dut_build.build_dut -> reason code of the runs of such a DUT
DUT_REASON = {"build_failed": "DUT_BUILD_FAILED", "toolchain_missing": "DUT_BUILD_FAILED", "interface_failed": "DUT_INTERFACE"}
# where a host MCU adapter is drafted (bms_core.adapter_ai.backend_by_name)
ADAPTER_BACKENDS = {"Claude on this PC (the command line tool that is logged in here; no API key)": "cli",
                    "Claude API (an API key in ANTHROPIC_API_KEY)": "api"}
#: page ②, "Simulation slots" (2026-11-27): the team tables of this PC (bms_core.adapter_rules), and what each slot of the
#: MCU library does in the simulation
ADAPTER_ROWS_DIR = UI_DIR / "adapter_rows"
LIBRARY_SLOT_TEXT = {
    "Virtual_gpio_write": "a pin the firmware drives; the board reads its level",
    "Virtual_gpio_read": "a pin the board drives, from the board logic below",
    "Virtual_pin_config": "the direction and the edges of a pin",
    "Virtual_i2c_read": "a read of the gauge over the bus: the bytes of the virtual gauge",
    "Virtual_i2c_write": "a write to the gauge over the bus",
    "Virtual_tick": "the time of the MCU in ms: one control period per step",
    "Virtual_delay": "a wait: takes no simulated time",
    "Virtual_timer_callback": "a periodic timer: its callback runs as the time moves on",
    "Virtual_pin_event": "an edge of a pin: the callback the firmware set up for it",
    "Body of the team": "a function whose C body a person gave or marked right",
    "No effect": "set-up, clocks and interrupts: success, and nothing changes",
    "Not in the table": "a name without a row of the tables",
}
BUILD_STEPS = {   # status -> (build: compile + link, interface: signature + export)
    "ok": ("passed", "passed"),
    "build_failed": ("failed", "not reached"),
    "interface_failed": ("stopped by the interface check", "failed"),
    "toolchain_missing": ("not run: MSVC was not found", "not reached"),
}
# status of a failed build -> (title, the words the builder's reason starts with, what to do, why the closed loop waits)
BUILD_FAILURE = {
    "build_failed": ("Build failed", "build failed:",
                     "fix the sources and copy them again, or change the selection of sources and include folders, then "
                     "build again",
                     "the closed loop compiles the same sources"),
    "interface_failed": ("Interface check failed", "interface check failed:",
                         f"make the entry match {INTERFACE_HEADER} (name, signature, export), copy the sources again and "
                         "build again",
                         "the closed loop calls the same entry"),
    "toolchain_missing": ("No C compiler found", "",
                          "install Visual Studio 2022 Build Tools with 'Desktop development with C++' (MSVC x64), or set "
                          "BMS_VCVARS64 to the full path of vcvars64.bat, then build again; the sources were not compiled, "
                          "so nothing is known about them yet",
                          "only this host build checks the entry signature against the contract header, and Simulink "
                          "compiles the sources with its own settings without that check, so a closed-loop run starts only "
                          "after a passed build"),
}
if APP_TOOLCHAIN == "clang":       # the standalone build compiles with the bundled clang of llvm-mingw (bms_core.dut_build_clang)
    BUILD_STEPS["toolchain_missing"] = ("not run: the bundled clang (llvm-mingw) was not found", "not reached")
    BUILD_FAILURE["toolchain_missing"] = (
        "No C compiler found", "",
        "put the llvm-mingw release that tools/standalone/toolchain.json names where that file says, or set BMS_CLANG_ROOT "
        "to its folder, then build again; the sources were not compiled, so nothing is known about them yet",
        "only this host build checks the entry signature against the contract header, so a closed-loop run starts only "
        "after a passed build")


def _build_failure(b: dict) -> tuple[str, str, str, str]:
    """(title, reason without a repeat of the title, what to do, why closed-loop runs are not started) of a failed build."""
    title, lead, advice, tier_b = BUILD_FAILURE.get(b["status"], (f"Build result {b['status']}", "", "build again",
                                                                  "the closed loop would compile the same sources"))
    reason = str(b.get("reason") or "").strip()
    if lead and reason.lower().startswith(lead):
        reason = reason[len(lead):].strip()
    return title, reason or "no reason given", advice, tier_b


# ----------------------------------------------------------------------------- background Tier B worker
class JobRunner:
    """One worker thread, one MATLAB at a time; the UI only reads the job dicts."""

    def __init__(self):
        self.jobs: list[dict] = []
        self.lock = threading.Lock()
        self.thread: threading.Thread | None = None

    def submit(self, spec: ScenarioSpec, reqset_path: Path, dut_desc: dict, dut_params: dict, out_root: Path,
               live: dict | None = None, engine: dict | None = None) -> dict:
        """``live`` ({"chunk_s", "pace"}, bms_core/adapters/live.py) runs the job in pieces: the run folder gets live.csv
        while it runs and stop() ends it at the end of its piece, with everything up to there recorded and judged.
        ``engine`` ({"adapter": "python", "toolchain": ...}, page ⑤) goes to tier_b.run_tier_b as it is; None, the default
        engine (MATLAB), passes nothing, so such a job starts exactly as before."""
        job = {"id": f"{spec.id}@{datetime.now().strftime('%H%M%S')}", "spec": spec, "reqset": Path(reqset_path),
               "dut_desc": dut_desc, "dut_params": dut_params, "out_root": Path(out_root), "status": "QUEUED",
               "cancel": threading.Event(), "record": None, "out_dir": None, "error": "", "submitted": time.time(),
               "live": live, "stop": threading.Event(), "engine_kw": dict(engine or {})}
        with self.lock:
            self.jobs.append(job)
            if self.thread is None or not self.thread.is_alive():
                self.thread = threading.Thread(target=self._worker, daemon=True)
                self.thread.start()
        return job

    def cancel(self, job_id: str) -> None:
        with self.lock:
            for j in self.jobs:
                if j["id"] == job_id and j["status"] in ("QUEUED", "RUNNING"):
                    j["cancel"].set()
                    if j["status"] == "QUEUED":
                        j["status"] = "CANCELLED"

    def clear_finished(self) -> int:
        """Takes the jobs that have ended out of the list page ⑤ shows (asked for by the lead on 2026-12-02: the rows of
        earlier runs stayed until the app was closed, also after the page was loaded again). The jobs themselves stay:
        page ⑥ needs the scenario, the DUT and the requirement set of a run of this session for a trial of another
        recovery level. Returns how many rows went."""
        with self.lock:
            gone = [j for j in self.jobs if j["status"] not in ("QUEUED", "RUNNING") and not j.get("cleared")]
            for j in gone:
                j["cleared"] = True
        return len(gone)

    def stop(self, job_id: str) -> None:
        """Ends a running job in pieces at the end of its piece (the run is kept and judged up to there); a queued job
        in pieces is taken out of the queue. A job that does not run in pieces is left alone: cancel() is for it."""
        with self.lock:
            for j in self.jobs:
                if j["id"] != job_id or not j.get("live"):
                    continue
                if j["status"] == "RUNNING":
                    j["stop"].set()
                elif j["status"] == "QUEUED":
                    j["status"] = "CANCELLED"

    def change(self, job_id: str, change: dict) -> int | None:
        """Asks the running job in pieces for a change while it goes on (bms_core.adapters.live.request_change):
        ``{"source": {...}}``, what asks the pack for current from the next tick the engine reaches. The job keeps what
        was asked (``changes``: [{"seq", "source"}]); the engine answers in the run folder. Returns the number of the
        request, or None when no such job runs in pieces with a run folder."""
        from bms_core.adapters.live import request_change

        with self.lock:
            for j in self.jobs:
                if j["id"] == job_id and j["status"] == "RUNNING" and j.get("live") and j.get("out_dir") is not None:
                    asked = j.setdefault("changes", [])
                    seq = len(asked) + 1
                    request_change(j["out_dir"], seq, change)
                    asked.append({"seq": seq, **change})
                    return seq
        return None

    def _worker(self) -> None:
        while True:
            with self.lock:
                job = next((j for j in self.jobs if j["status"] == "QUEUED"), None)
                if job is None:
                    # Give up the place under the lock: a thread that has decided to end is still alive for a moment,
                    # and submit() would start no new worker for a job that arrives in that moment.
                    self.thread = None
                    return
                job["status"] = "RUNNING"
            try:
                rs = load_requirement_set(job["reqset"])
                out_dir = run_ids.new_run_dir(job["out_root"])      # never reuses an id (bms_core/run_ids.py), as the CLI
                job["out_dir"] = out_dir
                in_pieces = {}
                if job.get("live"):
                    in_pieces = {"live": job["live"], "stop": job["stop"], "timeout_s": _live_timeout_s(job["spec"], job["live"])}
                rec = tier_b.run_tier_b(job["spec"], rs, job["dut_desc"], job["dut_params"], out_dir=out_dir, cancel=job["cancel"],
                                        **in_pieces, **job.get("engine_kw", {}))
                job["record"] = rec
                job["status"] = "CANCELLED" if rec["engine"].get("engine_status") == "cancelled" else "DONE"
            except Exception as e:  # noqa: BLE001 - surfaced in the UI
                job["status"] = "FAILED"
                job["error"] = f"{type(e).__name__}: {e}"


def _live_timeout_s(spec: ScenarioSpec, live: dict) -> int:
    """How long a run in pieces may take on the clock: its simulated length at its pace (at real time when it runs as
    fast as it can, which no pack so far was slower than), and a quarter of an hour for MATLAB to start and to end."""
    try:
        stop = float((spec.stimulus or {}).get("stop_time_s") or 0.0)
    except (TypeError, ValueError):
        stop = 0.0
    pace = float((live or {}).get("pace") or 0.0)
    return int(max(1200.0, stop / (pace if pace > 0 else 1.0) * 1.2 + 900.0))


@st.cache_resource
def get_runner() -> JobRunner:
    return JobRunner()


# ----------------------------------------------------------------------------- helpers
#: pages ④ and ⑤ of a session that had faults applied with the form page ④ had until 2026-11-24 ({what}: their names)
FORM_FAULTS_NOTE = ("This session had sensor faults applied with the form that page ④ had until 2026-11-24 ({what}). The "
                    "form is removed, and those faults are in no run that is queued from now on. A scenario carries its "
                    "sensor faults in its file (`faults`).")


def _drop_form_faults(s) -> None:
    """A session that still holds faults of the form page ④ had until 2026-11-24 lets them go, because no page could
    show or remove them any more, and keeps their names for the note of pages ④ and ⑤ (_form_faults_note). The
    values of the fields of the form that such a session may hold are left alone: nothing reads them."""
    gone = s.pop("ui_faults", None)
    if isinstance(gone, dict) and gone:
        s["form_faults_gone"] = sorted(f"{f.get('type')}@{f.get('signal')}" if isinstance(f, dict) else str(key)
                                       for key, f in gone.items())


def _form_faults_note() -> None:
    gone = st.session_state.get("form_faults_gone")
    if gone:
        st.warning(FORM_FAULTS_NOTE.format(what=", ".join(str(g) for g in gone)))


def _init_state() -> None:
    s = st.session_state
    s.setdefault("reqset_path", ROOT / "requirements" / "REQSET-M50T-3S4P-V0.yaml")
    if "pack" not in s:
        spread = load_spread()
        s["pack"] = {"ns": 3, "np": 4, "temperature_c": 25.0, "initial_soc": [0.99, 0.93, 0.90], "cell_stage": default_stage(),
                     "seed": 1, "capacity_spread_pct": spread["capacity_pct_std"], "r0_spread_pct": spread["r0_pct_std"],
                     "rc_spread_pct": spread["rc_pct_std"], "tau_spread_pct": spread["tau_pct_std"],
                     # the initial state of charge (page ①): a value of the pack with a random difference between the
                     # groups, and the groups that have a value of their own. The three groups of the first pack keep
                     # the values this page always started with, so a run queued without a change starts as before.
                     "soc_base": 0.93, "soc_spread_mv": SOC_SPREAD_MV, "soc_seed": 1, "soc_set": {0: 0.99, 1: 0.93, 2: 0.90}}
    s.setdefault("dut_choice", DUT_OPTIONS[0])
    if s["dut_choice"] not in DUT_OPTIONS:
        s["dut_choice"] = DUT_OPTIONS[0]
    s.setdefault("dut_params", None)
    s.setdefault("dut_params_for", None)       # (reqset sha256, temperature, Np) the current dut_params (or its absence) is for
    s.setdefault("dut_params_note", "")        # why the configuration was last re-derived or cleared
    s.setdefault("selected_specs", [])
    s.setdefault("suite_results", [])
    _drop_form_faults(s)                       # what a session still holds of the fault form page ④ had until 2026-11-24
    s.setdefault("team_fw", None)              # the attached team firmware copy and its last build
    s.setdefault("gauge_flash", None)          # the gauge export whose data flash the builds with a virtual gauge use (page ③)


# ----------------------------------------------------------------------------- the settings of one cycle are kept
# Streamlit keeps the value of a widget only while the widget is drawn. At the end of every run it forgets the widgets
# that the run did not draw (another page was shown, or a part of this page was not), and such a widget starts from
# its default when it is drawn again: the notes typed on page ②, a load of page ④ or the engine chosen on page ⑤ were
# gone after a look at another page. _keep_settings and _hand_back_settings keep them, for every text, number, choice
# and tick widget that has a key, in two steps. Both use st.session_state as its documentation describes it; nothing
# inside Streamlit is read.
#
#   1. At the end of a run _keep_settings assigns every such value to itself (st.session_state[key] = value). For a
#      widget that the run drew, Streamlit refuses the assignment, because the value is the widget's own: this is how
#      the keys of widgets are told from the other entries of the session. For a widget that the run did not draw,
#      the assignment makes the value an entry of the session like any other, and the clean-up at the end of the run
#      takes only what belongs to widgets. The key is noted as absent.
#   2. At the top of a run, before the page draws anything, _hand_back_settings assigns the absent values of that
#      page to themselves once more. A widget that is drawn in a run in which its key was assigned takes that value
#      and tells the browser to show it; without this step the script could get the kept value while the browser
#      showed the default. A widget that stays on the page is handed nothing, so nothing is written over what is
#      being typed, and what belongs to another page waits in the session until that page is shown.
#
# Left alone on purpose:
#   - buttons, uploads and table editors (KEPT_NEVER). Streamlit refuses a value for them, a button that looked
#     pressed again would be wrong, and a browser upload is gone with its field: the pages say that the file has to be
#     chosen again (_upload_note) and do not pretend to hold it;
#   - the folds of a page (_fold, keys "fold_..."): a fold is closed again when its page is shown again;
#   - widgets that are drawn from a model of the session (KEPT_BY_MODEL): the pack of page ① (with the fold of page ⑤
#     that is drawn from it: the body diodes and the regeneration), the DUT choice and the
#     form of page ②, the requirement set of page ③. The model brings their value back already, and a kept widget
#     value would win over a model that another page or a file changed meanwhile.
# A new session has nothing to hand back, so it starts with the defaults, and a run that is queued without a change
# gets what it got before. When a page fails in a run in which values were handed back to it, those of the widgets it
# had not drawn yet are dropped and not handed back again in this session: a value that a widget no longer takes must
# not stop the page for good. The kept values of the other pages are not touched by that.
KEPT_NEVER = ("pack_layout_file", "pack_thermal_network_file", "fw_zip", "adapter_docs_", "gauge_file",       # uploads
              "dut_editor_", "ex_editor",                                                                       # table editors
              "adapter_refresh_parts_", "response_add", "response_remove_", "response_download",
              "gauge_flash_stop", "gauge_use", "gauge_draft_use", "load_add", "live_stop_", "run_take_out_",
              "charge_add", "source_apply_", "recovery_trial_run_", "recovery_keep_", "source_board_apply_",
              "switch_", "adapter_use_approved_", "adapter_rules_", "redkeep_", "redask_", "reddeclkeep_",      # buttons
              "ft_ask_", "scn_remove_", "jobs_clear", "runview_",
              "fold_")                                                                                          # folds of a page
KEPT_BY_MODEL = ("pack_", "dut_radio", "dut_example", "fw_structure", "fw_form_", "fw_sort_", "reqset_select", "picture_",
                 "run_board_ma")
KEPT_STATE = "_kept"            # session entry of this mechanism: "known" {key of a widget: the page that drew it last},
#                                 "absent", "back" and "refused", sets of keys
RUN_NUMBER = "_run_number"      # session entry: the number of this run of the whole script (not of a part drawn again)


def _kept_value(key, value) -> bool:
    """True for an entry of the session that _keep_settings may keep: a text, a number or a tick, or a list of them
    (the choices of a multiselect), under a key that is neither one of this mechanism nor in KEPT_NEVER or
    KEPT_BY_MODEL. An upload, the edits of a table and "nothing chosen" (None) are no such value."""
    if not isinstance(key, str) or key.startswith("_") or key.startswith(KEPT_NEVER) or key.startswith(KEPT_BY_MODEL):
        return False
    if isinstance(value, (list, tuple)):
        return all(isinstance(x, (str, int, float, bool)) for x in value)
    return isinstance(value, (str, int, float, bool))


def _hand_back_settings(page: str) -> None:
    """Step 2 of the comment above, at the top of a run, when the page is known and before it draws anything: hand the
    values of the widgets of this page that the last run did not draw back to their keys, so that a widget that is
    drawn in this run takes its value and shows it. Only this page's: what belongs to another page waits in the
    session until that page is shown."""
    s = st.session_state
    s[RUN_NUMBER] = int(s.get(RUN_NUMBER, 0)) + 1
    kept = s.setdefault(KEPT_STATE, {"known": {}, "absent": set(), "back": set(), "refused": set()})
    back = set()
    for key in sorted(kept["absent"] - kept["refused"]):
        if kept["known"].get(key) != page:
            continue
        try:
            s[key] = s[key]
            back.add(key)
        except (KeyError, st.errors.StreamlitAPIException):
            pass                                    # the entry is gone, or a part of the page holds the widget already
    kept["back"] = back


def _keep_settings(page: str, failed: bool = False) -> None:
    """Step 1 of the comment above, at the end of a run of ``page`` (``failed``: the page raised an error): save the
    values of the widgets that this run did not draw from the clean-up, note their keys for _hand_back_settings, and
    note for every widget that was drawn that it belongs to this page."""
    s = st.session_state
    kept = s.get(KEPT_STATE)
    if not isinstance(kept, dict):
        return
    drawn = st.errors.StreamlitAPIException            # what an assignment to the key of a drawn widget raises
    try:
        if failed:
            for key in sorted(kept["back"]):
                try:
                    s[key] = s[key]
                except drawn:
                    continue                            # drawn before the page failed: the value is the widget's again
                except KeyError:
                    pass
                else:
                    del s[key]
                kept["refused"].add(key)
        absent = set()
        for key in list(s.keys()):
            if key in kept["refused"]:
                continue
            try:
                value = s[key]
            except KeyError:
                continue
            if not _kept_value(key, value):
                continue
            try:
                s[key] = value
            except drawn:
                kept["known"][key] = page
                continue
            if key in kept["known"]:
                absent.add(key)
        kept["absent"] = absent
    except Exception:  # noqa: BLE001 - keeping a setting must never be what stops a page
        kept["absent"] = set()


def _upload_note(key: str, files, also: str = "", kept_as: str | None = None) -> None:
    """One line under an upload field that is empty now and held a file when it was last drawn, unless that was in the
    run before this one (the person took the file out then). A browser upload is not kept while its field is not
    drawn, and nothing else keeps it, so the page says that it has to be chosen again. ``also`` is what follows from
    it on this page. ``kept_as`` is the name of a file the app holds itself by now (the copy made of a zip, the gauge
    file in use): an upload of that name needs no choosing again, and nothing is said."""
    seen = st.session_state.setdefault("uploads_seen", {})
    run = int(st.session_state.get(RUN_NUMBER, 0))
    held = files if isinstance(files, (list, tuple)) else ([] if files is None else [files])
    if held:
        seen[key] = {"names": [str(f.name) for f in held], "run": run}
        return
    last = seen.get(key)
    if last is None:
        return
    if last["run"] >= run - 1 or last["names"] == [kept_as]:
        del seen[key]                                   # taken out by hand one run ago, or held by the app itself
        return
    names = ", ".join(last["names"])
    st.caption(f"Choose {names} again to use {'it' if len(last['names']) == 1 else 'them'}: an uploaded file is not kept "
               f"while its field is not shown.{' ' + also if also else ''}")


@st.cache_resource(show_spinner=False)
def _load_reqset(path: str, mtime_ns: int, size: int):
    """The requirement set, loaded once per file version (loading and validating takes about 0.2 s)."""
    return load_requirement_set(Path(path))


def _reqset():
    p = Path(st.session_state.reqset_path)
    info = p.stat()
    return _load_reqset(str(p), info.st_mtime_ns, info.st_size)


def _rel(p) -> str:
    """Repository-relative POSIX path when inside the repository, else the absolute path."""
    q = Path(p)
    try:
        return q.resolve().relative_to(ROOT.resolve()).as_posix()
    except ValueError:
        return str(q)


def _sha256_file(p: Path) -> str:
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def _deviation_matrices(pack: dict) -> dict:
    import numpy as np
    rng = np.random.default_rng(int(pack["seed"]))
    ns, np_ = int(pack["ns"]), int(pack["np"])
    draw = lambda sigma: np.round(rng.normal(0.0, float(sigma), (ns, np_)), 2).tolist()
    # same draw order as the generator (capacity, R0, RC resistance, RC time constant)
    cap, r0 = draw(pack["capacity_spread_pct"]), draw(pack["r0_spread_pct"])
    rc, tau = draw(pack.get("rc_spread_pct", 0.0)), draw(pack.get("tau_spread_pct", 0.0))
    return {"capacity_pct": cap, "r0_pct": r0, "ocv_pct": 0, "rc_pct": rc, "tau_pct": tau}


SOC_SPREAD_MV = 15.0     # the difference between the rested voltages of the groups that the fill of page ① starts with


def _filled_socs(pack: dict) -> list[float]:
    """The initial SOC that every series group gets from the value of the pack: the state of charge whose rested voltage
    lies a random amount within +/- soc_spread_mv from that of soc_base (the stage's OCV with the pack's hysteresis
    state). The draw depends on soc_seed and the number of the group only, so the same settings give the same pack and
    a larger Ns keeps the values of the first groups. A difference of 0 gives every group soc_base."""
    import numpy as np
    ns = int(pack["ns"])
    base = float(pack.get("soc_base", 0.5))
    spread = float(pack.get("soc_spread_mv", 0.0))
    if not spread > 0:
        return [base] * ns
    plant = load_stage_plant(pack["cell_stage"], temperature_c=float(pack["temperature_c"]))
    h = pack.get("initial_hysteresis_state")
    grid = np.linspace(0.0, 1.0, 2001)
    volts = np.maximum.accumulate(np.asarray(plant.ocv(grid, h), float))        # rises with the state of charge
    target = float(plant.ocv(base, h)) + np.random.default_rng(int(pack.get("soc_seed", 1))).uniform(-spread, spread, ns) / 1000.0
    return [round(float(s), 4) for s in np.clip(np.interp(target, volts, grid), 0.0, 1.0)]


def _soc_values(pack: dict) -> list[float]:
    """The initial SOC of each of the Ns series groups, as every closed-loop run of the app gets it: the value a group
    has of its own (soc_set, page ①'s Override), else the value of the fill (_filled_socs). A pack without soc_set (made
    before the table of page ①) has a list of values that is cycled over Ns (_group_socs)."""
    ns = int(pack["ns"])
    own = pack.get("soc_set")
    if not isinstance(own, dict):
        return _group_socs(pack["initial_soc"], ns)
    filled = _filled_socs(pack)
    return [float(own[k]) if k in own else filled[k] for k in range(ns)]


def _rest_voltage(pack: dict, soc: float) -> float:
    """The rested voltage of a cell at this state of charge: the OCV of the stage plus its hysteresis term at the
    pack's initial hysteresis state (bms_core.generator_b.StagePlant.ocv)."""
    plant = load_stage_plant(pack["cell_stage"], temperature_c=float(pack["temperature_c"]))
    return float(plant.ocv(float(soc), pack.get("initial_hysteresis_state")))


def _group_socs(values, ns: int) -> list[float]:
    """The initial SOC of each of the ns series groups from the per-group values of page ①: group k (from 0) gets value
    k mod the number of values, so a shorter list repeats from its first value and the values after the first ns of a
    longer list are not used. The only place of this rule: _pack_section builds the pack of every queued closed-loop run
    with it, and _initial_soc_warning lists its result on pages ① and ⑤."""
    vals = [float(x) for x in values]
    return [vals[k % len(vals)] for k in range(int(ns))]


def _soc_value_text(v) -> str:
    """One SOC value as the initial SOC warning and error show it: as :g writes it (0.99, 1, 1e-05) when that text reads
    back as the same number, else the shortest text that does (0.9999999, which :g would round to 1). So these lists are
    exactly the values a job gets, and look like the rest of the page for all usual values."""
    x = float(v)
    s = f"{x:g}"
    return s if float(s) == x else repr(x)


def _socs_text(values) -> str:
    """SOC values as the initial SOC warning and error show them: '0.99, 0.93, 0.9' (_soc_value_text)."""
    return ", ".join(_soc_value_text(x) for x in values)


def _n_values(n: int) -> str:
    return f"{n} value" + ("" if n == 1 else "s")


def _initial_soc_warning(pack: dict) -> str:
    """The warning of pages ① and ⑤ when the number of initial SOC values differs from Ns ("" when it equals Ns): what
    happens to the list and the initial SOC every series group of a closed-loop (Tier B) run gets (_group_socs, written
    by _soc_value_text). Only the closed-loop runs use the pack of page ①; Tier A runs do not use the initial SOC. Both
    pages show the same text, so it says where the values are entered."""
    if isinstance(pack.get("soc_set"), dict):
        return ""                   # the table of page ① has a value for every group
    values = [float(x) for x in pack["initial_soc"]]
    ns, n = int(pack["ns"]), len(values)
    if not values or n == ns:
        return ""
    groups = ", ".join(f"G{k + 1} {_soc_value_text(v)}" for k, v in enumerate(_group_socs(values, ns)))
    if n < ns:
        what = "the values repeat from the first one" if n > 1 else "the value repeats for every group"
    elif n - ns == 1:
        what = f"the last value is not used ({_socs_text(values[ns:])})"
    else:
        what = f"the last {n - ns} values are not used ({_socs_text(values[ns:])})"
    return (f"Initial SOC per group: {_n_values(n)} for Ns {ns}, so {what}. Closed-loop (Tier B) runs, which use the pack "
            f"of page ①, start the series {'groups' if ns > 1 else 'group'} at {groups}. Tier A runs do not use the initial "
            f"SOC. Enter {_n_values(ns)} on page ① to set {'each group' if ns > 1 else 'the group'}.")


def _pack_section(pack: dict) -> dict:
    ns, np_ = int(pack["ns"]), int(pack["np"])
    soc = [[g] * np_ for g in _soc_values(pack)]
    sec = {"ns": ns, "np": np_, "cell_stage": pack["cell_stage"], "initial_soc": soc,
           "temperature_c": float(pack["temperature_c"]), "deviation": _deviation_matrices(pack)}
    # initial hysteresis state: only for a stage with the hysteresis model (elsewhere the engine would ignore it with a
    # warning); None = the plant file's hysteresis.initial_state
    h0 = pack.get("initial_hysteresis_state")
    if h0 is not None and load_stage_plant(pack["cell_stage"]).has_hysteresis:
        sec["initial_hysteresis_state"] = float(h0)
    # the heat model of the pack: its options go into the section only when it is on, so that a run without it keeps
    # the pack section (and with it the evidence key of its scenario) it had
    thermal = _thermal_options(pack)
    if thermal["thermal_model"] in ("lumped", "network"):
        sec["thermal"] = thermal
    # the state of the FETs at the start: in the section only for a pack that starts with its FETs off, for the same reason
    sec.update(_start_state(pack))
    # the response rules of the pack (page ③): in the section only when there are some, for the same reason
    if _response_rules(pack):
        sec["responses"] = _response_rules(pack)
    # the body diode limit of a pack whose FETs are back to back (page ⑤): in the section only when it is declared
    if _body_diode(pack):
        sec["body_diode"] = _body_diode(pack)
    # separate charge and discharge paths (page ⑤): the section says so, and the run then names no body diode
    if _fet_arrangement(pack) == "parallel":
        sec["fet_arrangement"] = "parallel"
    # a load that regenerates and does not stop by itself (page ⑤): in the section only when it is declared, and
    # never for a pack with separate paths (_regeneration)
    if _regeneration(pack):
        sec["regeneration"] = _regeneration(pack)
    return sec


def _response_rules(pack: dict) -> list:
    """The response rules of the pack as page ③ holds them (bms_core/oracle/responses.py), checked when they were added."""
    rules = pack.get("responses")
    return [dict(r) for r in rules] if isinstance(rules, list) else []


def _response_text(rule: dict) -> str:
    then = rule["then"]
    fets = ", ".join(f"{label} {then[name]}" for name, label in (("charge_enable", "charge FET"), ("discharge_enable", "discharge FET"))
                     if name in then)
    return (f"{rule['id']}: when {trigger_text(rule)}, then {fets} within {rule['within_s']:g} s"
            + ("; the pack shuts down" if then.get("shut_down") else ""))


START_STATES = {"on": "On: the pack is connected from the first tick",
                "off": "Off: the pack connects by itself"}


def _start_state(pack: dict) -> dict:
    """The start condition of the FETs as page ① holds it, in the keys of a pack section and of the run conditions:
    {} for a pack that starts connected, else {"initial_fets": "off", "startup_s": the time by which it has connected}."""
    if pack.get("initial_fets") != "off":
        return {}
    return {"initial_fets": "off", "startup_s": float(pack.get("startup_s", STARTUP_S_DEFAULT))}


def _start_line(pack: dict) -> str:
    """The state of the FETs at the start in one line: for the title of its fold on page ①."""
    start = _start_state(pack)
    return f"off, connected by {start['startup_s']:g} s" if start else "on from the first tick"


def _start_state_input(p: dict) -> None:
    """Page ①: the state of the FETs when a run starts, and for a pack that starts with its FETs off the time by which
    it has connected. Both go to every run of the app: the closed loop through the pack section, Tier A through the
    run conditions (_start_state)."""
    c1, c2 = st.columns([3, 2])
    states = list(START_STATES)
    current = p.get("initial_fets") if p.get("initial_fets") in START_STATES else "on"
    p["initial_fets"] = c1.radio("FETs when a run starts", states, index=states.index(current), key="pack_initial_fets",
                                 format_func=START_STATES.get, horizontal=True)
    off = p["initial_fets"] == "off"
    p["startup_s"] = c2.number_input("Connected by [s]", 0.0, 600.0, float(p.get("startup_s", STARTUP_S_DEFAULT)), step=0.5,
                                     key="pack_startup_s", disabled=not off,
                                     help="For a pack that starts with its FETs off: the time after the start by which the "
                                          "firmware has turned its FETs on when no protection holds them off.")
    if off:
        st.caption(f"Both FETs are open when a run starts, and the firmware turns them on by itself. An enable that is still "
                   f"off is not held against the firmware before it has connected, at most for {p['startup_s']:g} s; "
                   "from then on every tick is judged as usual, and CHK-STARTUP-CONNECT says whether the pack connected in "
                   "time. In the closed loop no current flows before the firmware has connected. A Tier A run holds the "
                   f"inputs of a healthy pack at rest for {p['startup_s']:g} s in front of every scenario, so that the pack "
                   "has connected when the scenario begins.")
    else:
        st.caption("Both FETs conduct from the first tick, and every tick of a run is judged against that. Choose Off for "
                   "firmware that keeps its FETs off after a reset until it has decided to connect.")


# what the three inputs of the body diode limit hold before a person has typed the values of the FET: placeholders, no
# data of any FET
BODY_DIODE_DEFAULTS = {"forward_voltage_v": 1.0, "max_power_w": 2.5, "for_s": 0.0}


#: the two arrangements of the charge FET and the discharge FET a person chooses between on page ⑤ (the value of
#: pack.fet_arrangement of a job, bms_core/oracle/body_diode.py), with the words of the choice. A pack starts with
#: neither chosen: nothing is declared and nothing is checked until a person chooses
FET_ARRANGEMENT_LABELS = {
    "series": "In series, back to back: one path with both FETs (their body diodes are checked)",
    "parallel": "In parallel: a charge path and a discharge path of their own (no body diode carries the pack current)"}


def _fet_arrangement(pack: dict) -> str | None:
    """How the two FETs of the pack are arranged (chosen on page ⑤): "series", "parallel", or None while nobody has chosen. A
    pack that was kept before the choice existed had a box "back to back": ticked is "series", not ticked is not
    chosen (it never said that the paths are parallel)."""
    chosen = pack.get("fet_arrangement")
    if chosen in FET_ARRANGEMENT_LABELS:
        return chosen
    return "series" if pack.get("back_to_back") else None


def _body_diode(pack: dict) -> dict:
    """The body diode limit as page ⑤ holds it, in the form of a pack section (bms_core/oracle/body_diode.py): {} for a
    pack whose arrangement is not chosen, and for one with separate charge and discharge paths, which has no body
    diode in the path of its current."""
    if _fet_arrangement(pack) != "series":
        return {}
    return {key: float(pack.get(f"body_diode_{key}", default)) for key, default in BODY_DIODE_DEFAULTS.items()}


def _body_diode_check_text(pack: dict) -> str:
    """Whether the closed-loop runs of this pack get the body diode check, in a few words: for the box of page ⑤."""
    limit = _body_diode(pack)
    if _fet_arrangement(pack) == "parallel":
        return "off (separate charge and discharge paths in parallel: no body diode carries the pack current)"
    if not limit:
        return "not chosen (nothing is checked)"
    return (f"on, limit {limit['max_power_w']:g} W at {limit['forward_voltage_v']:g} V"
            + (f" for longer than {limit['for_s']:g} s" if limit["for_s"] > 0 else "")
            + " (FETs in series, back to back)")


def _body_diode_input(p: dict) -> None:
    """Page ⑤ (page ① until 2026-11-29): how the charge FET and the discharge FET of the pack are arranged, a choice of two, and for FETs in
    series what a body diode takes, typed by the person from the data sheet of the FET. It goes to every closed-loop
    run of the app through the pack section: FETs in series declare the limit (_body_diode) and the judge adds
    CHK-BODY-DIODE; separate paths declare pack.fet_arrangement "parallel", and the run names no body diode."""
    st.markdown("**Body diodes of the FETs**")
    st.caption("Choose how the charge FET and the discharge FET of the pack are arranged. In series, back to back: their "
               "body diodes are checked against the limit below. In parallel: no body diode carries the pack current, "
               "nothing is checked and the picture of a run shows none. Until one is chosen nothing is checked.")
    labels = list(FET_ARRANGEMENT_LABELS.values())
    before = _fet_arrangement(p)
    chosen = st.radio("How the charge FET and the discharge FET are arranged", labels,
                      index=None if before is None else list(FET_ARRANGEMENT_LABELS).index(before), key="pack_fet_arrangement",
                      help="In series, back to back: with one FET off and the other one on, the current in the direction "
                           "the open FET does not block passes that FET through its body diode (a discharge after an "
                           "over-voltage trip, a charge after an under-voltage trip), and a run FAILs when that takes more "
                           "than the limit below. In parallel: each direction has a path of its own, no body diode "
                           "carries the pack current, and nothing about one is drawn, said or checked.")
    p["fet_arrangement"] = next((key for key, label in FET_ARRANGEMENT_LABELS.items() if label == chosen), None)
    p.pop("back_to_back", None)                 # the box of before the choice: read once (_fet_arrangement), then gone
    on = p["fet_arrangement"] == "series"
    c1, c2, c3 = st.columns(3)
    p["body_diode_forward_voltage_v"] = c1.number_input(
        "Forward voltage of the body diode [V]", 0.05, 5.0, float(p.get("body_diode_forward_voltage_v", BODY_DIODE_DEFAULTS["forward_voltage_v"])),
        step=0.05, key="pack_body_diode_forward_voltage_v", disabled=not on,
        help="From the data sheet of the FET: the forward voltage of its source-drain diode (often written V_SD).")
    p["body_diode_max_power_w"] = c2.number_input(
        "Largest power in a body diode [W]", 0.01, 2000.0, float(p.get("body_diode_max_power_w", BODY_DIODE_DEFAULTS["max_power_w"])),
        step=0.5, key="pack_body_diode_max_power_w", disabled=not on,
        help="Your limit from the data sheet of the FET: the power its package takes with the cooling it has on your board.")
    p["body_diode_for_s"] = c3.number_input(
        "May be above it for [s]", 0.0, 3600.0, float(p.get("body_diode_for_s", BODY_DIODE_DEFAULTS["for_s"])), step=0.5,
        key="pack_body_diode_for_s", disabled=not on, help="0: no tick may be above the limit.")
    if on:
        limit = _body_diode(p)
        st.caption(f"The power in a body diode is taken as forward voltage times current: at {limit['forward_voltage_v']:g} V the "
                   f"limit of {limit['max_power_w']:g} W is {limit['max_power_w'] / limit['forward_voltage_v']:.2f} A. A "
                   "closed-loop run then gets CHK-BODY-DIODE: FAIL when a FET that is off carried more than that through its "
                   "body diode" + (f" for longer than {limit['for_s']:g} s" if limit["for_s"] > 0 else "")
                   + ", and its reason names the current and for how long it flowed. The three numbers are yours: the fields "
                   "start with placeholders, not with data of a FET. The pack model has no diode, so the forward voltage is the "
                   "number typed here and no heat of a FET is simulated. Tier A runs have no pack current of their own and are "
                   "not checked.")
    elif p["fet_arrangement"] == "parallel":
        st.caption("Not checked: with a charge path and a discharge path of their own no body diode carries the pack "
                   "current. The pictures and the results of a run then name no body diode, and no run gets "
                   "CHK-BODY-DIODE.")
    else:
        st.caption("Not chosen: nothing is checked. A run still names a current that passes a body diode, without its "
                   "heat.")


# what the two inputs of a load that regenerates hold before a person has typed the values: placeholders, no data of
# any load or FET
REGENERATION_DEFAULTS = {"bus_capacitance_uf": 1000.0, "max_fet_voltage_v": 40.0}


def _regeneration(pack: dict) -> dict:
    """What page ⑤ declares about a load that regenerates, in the form of a pack section
    (bms_core/oracle/refused_charge.py; the capacitance in farads): {} for a pack that does not declare it, and for a
    pack with separate charge and discharge paths. There every path has one FET and a load returns its current through
    the discharge path, which does not block it: the open charge FET refuses nothing, so there is nothing to declare
    (decided by the lead on 2026-11-29; bms_core.oracle.applicability.regeneration_of holds the same rule for a
    scenario file)."""
    if not pack.get("regenerates") or _fet_arrangement(pack) == "parallel":
        return {}
    cap_uf = float(pack.get("regeneration_bus_capacitance_uf", REGENERATION_DEFAULTS["bus_capacitance_uf"]))
    return {"bus_capacitance_f": cap_uf / 1e6,
            "max_fet_voltage_v": float(pack.get("regeneration_max_fet_voltage_v", REGENERATION_DEFAULTS["max_fet_voltage_v"]))}


def _refused_charge_notes(pack: dict, specs: list) -> tuple[str, list]:
    """Page ⑤, the box of what the queue will run: (the line of the refused charge check, notes). The line is there
    when the fold of this page declares a load that regenerates, and says its limit. A note is there for every
    selected scenario whose load returns current (its request has a discharge part and a charge part, and it declares
    no charger) while nothing is declared: the run is then not checked for what a charge current does that the open
    charge FET refuses, and the note says so before the run starts (asked for by the lead on 2026-11-29). For a pack
    with separate charge and discharge paths the note says instead what the pack model does not simulate there. A
    queue with neither reads as before."""
    from bms_core.oracle.refused_charge import returns_current
    regen = _regeneration(pack)
    if regen:
        return (f"on, limit {regen['max_fet_voltage_v']:g} V across the open charge FET with "
                f"{regen['bus_capacitance_f'] * 1e6:g} µF at the terminals (a load that regenerates)"), []
    separate = _fet_arrangement(pack) == "parallel"
    notes = []
    for spec in specs:
        stimulus = spec.stimulus or {}
        if stimulus.get("charger") is None and returns_current((stimulus.get("request") or {}).get("i_a")):
            if separate:
                notes.append(f"`{spec.id}` returns current to the pack in a part of the run. With separate charge and "
                             "discharge paths that current comes back through the discharge path and charges the pack "
                             "whatever the charge FET does. The pack model blocks it while the charge FET is off, and "
                             "nothing checks it.")
            else:
                notes.append(f"`{spec.id}` returns current to the pack in a part of the run, and nothing says that the "
                             "load regenerates: what that current does when the charge FET is off is not checked. To have "
                             "it checked, tick the box under Body diodes and regeneration below.")
    return "", notes


def _diode_line(pack: dict) -> str:
    """What page ⑤ checks about the body diodes and a load that regenerates, in one line: for the title of their fold."""
    arrangement, limit, regen = _fet_arrangement(pack), _body_diode(pack), _regeneration(pack)
    if arrangement is None and not regen:
        return "not checked"
    diode = ("not chosen" if arrangement is None else "none in the current (separate paths)" if arrangement == "parallel"
             else f"limit {limit['max_power_w']:g} W")
    return f"body diodes: {diode} · regeneration: " + (f"limit {regen['max_fet_voltage_v']:g} V" if regen else "not checked")


def _regeneration_input(p: dict) -> None:
    """Page ⑤ (page ① until 2026-11-29): whether the load of the pack can push current back without stopping by itself, and if so the capacitance
    at the pack terminals and the voltage the open charge FET takes, typed by the person. It goes to every closed-loop
    run of the app through the pack section (_regeneration); the judge then adds CHK-REFUSED-CHARGE. With separate
    charge and discharge paths the box cannot be ticked, and one line says why."""
    st.markdown("**Regeneration into an open charge FET**")
    label = "The load regenerates and does not stop by itself: check what a refused charge current does"
    separate = _fet_arrangement(p) == "parallel"
    if separate:
        # separate paths: the current a load returns does not pass the charge FET, so there is nothing to tick. The box
        # is drawn empty and cannot be ticked (under a key of its own: the box of the other arrangements keeps no state)
        st.checkbox(label, value=False, key="pack_regenerates_separate", disabled=True)
        p["regenerates"] = False
    else:
        p["regenerates"] = st.checkbox(label, value=bool(p.get("regenerates", False)), key="pack_regenerates",
                                       help="With the charge FET off, a current in the charge direction has no way into "
                                            "the pack. A charger then holds its voltage. A motor drive that brakes goes "
                                            "on: its current charges the capacitance at the pack terminals, and the "
                                            "voltage across the open charge FET climbs. Leave the box empty for a run "
                                            "with a charger: then nothing is checked.")
    on = p["regenerates"]
    c1, c2 = st.columns(2)
    p["regeneration_bus_capacitance_uf"] = c1.number_input(
        "Capacitance at the pack terminals [µF]", 0.001, 10_000_000.0,
        float(p.get("regeneration_bus_capacitance_uf", REGENERATION_DEFAULTS["bus_capacitance_uf"])), step=100.0,
        key="pack_regeneration_bus_capacitance_uf", disabled=not on,
        help="On the load side of the FETs: the input capacitors of the load (the DC link of a motor drive).")
    p["regeneration_max_fet_voltage_v"] = c2.number_input(
        "Largest voltage across the open charge FET [V]", 0.1, 2000.0,
        float(p.get("regeneration_max_fet_voltage_v", REGENERATION_DEFAULTS["max_fet_voltage_v"])), step=1.0,
        key="pack_regeneration_max_fet_voltage_v", disabled=not on,
        help="Your limit from the data sheet of the FET: its drain-source voltage (often written V_DSS).")
    if on:
        limit = _regeneration(p)
        cap_uf, volt = limit["bus_capacitance_f"] * 1e6, limit["max_fet_voltage_v"]
        st.caption(f"A refused charge current I raises the voltage at the terminals with dV/dt = I / C: at {cap_uf:g} µF a "
                   f"refused 10 A is {volt:g} V above the pack after {limit['bus_capacitance_f'] * volt / 10.0 * 1000.0:.3g} ms. "
                   "A closed-loop run then gets CHK-REFUSED-CHARGE: FAIL when the scenario asks to charge while the charge "
                   "FET is off and that current would take the terminals above the limit, and its reason names the current, "
                   "for how long it was refused and how soon the limit is reached. The two numbers are yours: the fields "
                   "start with placeholders, not with data of a load or a FET. The pack model has no bus, so this is an "
                   "estimate of the case in which nothing else takes the current: no voltage limit of the source, no brake "
                   "resistor, no suppressor diode. Tier A runs have no requested pack current and are not checked.")
    elif separate:
        st.caption("Not checked with a charge path and a discharge path of their own: a load returns its current through "
                   "the discharge path, so the open charge FET refuses nothing. The pack model has one path and does not "
                   "simulate that.")
    else:
        st.caption("Not checked. Tick the box for a load that can push current back into the pack and does not stop by "
                   "itself (a motor drive that brakes), and type the two numbers.")


def _thermal_options(pack: dict) -> dict:
    """The options of the heat model as page ① holds them: every key of bms_core.pack_thermal.OPTION_DEFAULTS, and
    with the model "network" (the thermal network file of the layout file section) also its file options."""
    stored = pack.get("thermal") if isinstance(pack.get("thermal"), dict) else {}
    out = {k: stored.get(k, default) for k, default in pack_thermal.OPTION_DEFAULTS.items()}
    if out["thermal_model"] == "network":
        out.update({k: stored.get(k, default) for k, default in pack_thermal.NETWORK_OPTION_DEFAULTS.items()})
    if out["thermal_model"] in ("lumped", "network"):
        # the sensors and the air: in the options only when they are set, so that a run without them keeps its section
        out.update({k: stored[k] for k in pack_thermal.SENSING_OPTION_DEFAULTS if stored.get(k) is not None})
    return out


def _plant_model_text(stage: str, thermal: dict | None) -> tuple[str, str]:
    """The model of a closed-loop run in words: (title, detail). ``thermal`` is the heat model as page ① holds it
    (options, key thermal_model), as a job has it (key model) or as result.json has it (pack_thermal, key model); None or
    the model "none": the existing model at a fixed temperature. The cell model is the same either way: the cell
    tables do not depend on temperature, so the heat model changes cell temperatures only."""
    cell = ("the M50T datasheet baseline (stage S0)" if stage == "S0"
            else f"the M50T cell model identified from measured data (stage {stage})")
    model = (thermal or {}).get("thermal_model", (thermal or {}).get("model", "none"))
    if model not in ("lumped", "network"):
        return ("Existing model (fixed temperature)",
                f"{cell[0].upper()}{cell[1:]}; every cell at the cell temperature of the pack. The voltages and currents are "
                "those of the cell model alone.")
    if model == "network":
        name = Path(str(thermal.get("network_file") or "")).name
        what = f"heat model from the thermal network file {name}" if name else "heat model from a thermal network file"
        origin = "the pack repository's estimate for comparing layouts"
    else:
        what = "heat model from the layout by numbers"
        origin = "the layout exposure model of this project"
    gets = _gets_text(thermal)
    return (f"Existing model + {what}",
            f"The same cell model with the same voltages and currents ({cell}); every cell also gets a temperature of its "
            f"own from {origin}, an estimate that was not compared with a measured pack. The firmware gets {gets}.")


def _gets_text(thermal: dict | None) -> str:
    """What the firmware gets as its temperature, in words, from heat options, a job section or result.json."""
    source = (thermal or {}).get("temperature_source")
    if source == "sensor":
        cells = (thermal or {}).get("sensor_cells") or (thermal or {}).get("temperature_cells")
        if cells:
            names = ", ".join(c if isinstance(c, str) else f"{c[0]}-{c[1]}" for c in cells)
            return (f"the temperature sensors on cell{'s' if len(cells) > 1 else ''} {names} (the hottest of them for "
                    "over-temperature, the coldest for under-temperature)")
        sensor = (thermal or {}).get("temperature_sensor")
        if sensor:
            return f"the temperature of the cell its sensor {sensor} sits on (layout file)"
        return "the temperature sensors (the hottest for over-temperature, the coldest for under-temperature)"
    return next((k for k, v in TEMPERATURE_SOURCE_LABELS.items() if v == source), "")


#: page 1: how the air over a run is written, "time [s] = temperature [degC]" pairs separated by commas
PROFILE_EXAMPLE = "0=60, 420=60, 421=30"


def _profile_text(profile: dict | None) -> str:
    if not profile:
        return ""
    return ", ".join(f"{float(a):g}={float(b):g}" for a, b in zip(profile["t"], profile["c"]))


def _parse_profile(text: str) -> tuple[dict | None, str]:
    """(profile, problem) of an air temperature written as "t=c, t=c, ...": the profile for
    bms_core.pack_thermal (checked there) and "" when it can be used, else None and the reason."""
    times, temps = [], []
    for part in [x for x in text.replace(";", ",").split(",") if x.strip()]:
        if "=" not in part:
            return None, f"'{part.strip()}' is no pair time=temperature (for example {PROFILE_EXAMPLE})"
        a, b = part.split("=", 1)
        try:
            times.append(float(a)); temps.append(float(b))
        except ValueError:
            return None, f"'{part.strip()}' has no numbers (for example {PROFILE_EXAMPLE})"
    profile = {"t": times, "c": temps}
    problem = pack_thermal.profile_problem(profile)
    return (None, problem) if problem else (profile, "")


TEMPERATURE_SOURCE_LABELS = {"the temperature of the scenario (as before)": "stimulus",
                             "the hottest cell of the pack": "pack_max", "the coldest cell of the pack": "pack_min",
                             "the temperature sensors below (hottest for OT, coldest for UT)": "sensor"}


@st.cache_data(show_spinner=False)
def _layout_picture(ns: int, np_: int, options_json: str, temperatures_json: str = "") -> bytes | None:
    """The picture of the cell layout (bms_core.pack_thermal.layout_png), by group or by cell temperature."""
    temperatures = json.loads(temperatures_json) if temperatures_json else None
    try:
        return pack_thermal.layout_png(ns, np_, json.loads(options_json), temperatures_c=temperatures)
    except ValueError:
        return None


#: what the layout and the heat model of page ① are, in the words the page always had
HEAT_MODEL_TEXT = ("Series group k is row k of the layout, the parallel position the place in the row. The heat model gives "
                   "every cell a temperature of its own: its losses warm it, it gives heat to the air through the part of its "
                   "side surface that no neighbour blocks, and it exchanges heat with its neighbours. The cell tables do not "
                   "depend on temperature, so voltages and currents are the same with and without it. The numbers come from a "
                   "layout exposure model that is an assumption of this project and was not compared with a measured pack "
                   "(bms_core/pack_thermal.py, engine/thermal/m50t_thermal.json).")


def _layout_line(pack: dict) -> str:
    """The layout of the cells by numbers in one line: for the title of its fold on page ① (heat model off)."""
    t = pack.get("thermal") or {}
    return f"{t.get('topology', 'square')}, gap {float(t.get('cell_spacing_mm', 0.0)):g} mm"


def _thermal_line(pack: dict) -> str:
    """What stands behind the fold of the heat model on page ①, in one line: the heat transfer and the air."""
    t = pack.get("thermal") or {}
    h = t.get("h_w_per_m2k")
    if h is None:
        try:
            h = float(pack_thermal.load_thermal_parameters()["h_w_per_m2k"][t.get("cooling")])
        except (ValueError, KeyError):
            h = None
    parts = [f"h {float(h):g} W/(m²·K)" if h is not None else "h not known"]
    if t.get("ambient_profile") is not None:
        parts.append("air temperature changes during the run")
    else:
        ambient = t.get("ambient_c") if t.get("ambient_c") is not None else pack.get("temperature_c", 25.0)
        parts.append(f"ambient {float(ambient):g} °C")
    return " · ".join(parts)


def _thermal_inputs(p: dict, folds: list):
    """Page ①: the layout of the cells by numbers and the heat model. One box switches the model on. On: the layout,
    the gap, the cooling and the temperature the firmware gets in one row, the picture of the layout, and behind a
    fold the rest (an h and an ambient of one's own, air that changes during the run, the numbers the model works
    with). Off: the layout and its picture stand behind a fold, since they change nothing then. ``folds`` takes the
    lines of the folds (_stale_folds). Returns the place for the choice of the sensor cells, which runs after the
    layout file section because that one gives its default (_sensor_inputs); None while the model is off."""
    st.subheader("Cell layout and heat model")
    ns, np_ = int(p["ns"]), int(p["np"])
    t = p.setdefault("thermal", dict(pack_thermal.OPTION_DEFAULTS))
    for key, default in pack_thermal.OPTION_DEFAULTS.items():
        t.setdefault(key, default)
    on = st.checkbox("Heat model: a temperature for every cell", value=t["thermal_model"] in ("lumped", "network"),
                     key="pack_thermal_on",
                     help="Off: the existing model, every cell at the cell temperature above. On: the same cell model (the "
                          "same voltages and currents) and every cell with a temperature of its own, an estimate.")
    t["thermal_model"] = "lumped" if on else "none"        # the layout file section below may choose "network"
    layouts = list(pack_thermal.TOPOLOGIES)

    def layout_inputs(c1, c2) -> None:
        t["topology"] = c1.selectbox("Layout of the cells", layouts, index=layouts.index(t["topology"]) if t["topology"] in layouts else 0,
                                     key="pack_topology", help="square: every row straight above the next; hexagonal: every second "
                                                               "row shifted by half a cell, the rows closer together")
        t["cell_spacing_mm"] = c2.number_input("Gap between two cells [mm]", 0.0, 50.0, float(t["cell_spacing_mm"]), step=0.5,
                                               key="pack_spacing")

    def picture(where) -> dict | None:
        """The layout of the options of the page, drawn into ``where``; None when the options cannot be used."""
        # the sensors are chosen further down (_sensor_inputs, after the layout file): the layout preview here is the same
        options = {k: v for k, v in _thermal_options(p).items() if k != "sensor_cells"}
        if options.get("temperature_source") == "sensor":
            options["temperature_source"] = "stimulus"
        problems = pack_thermal.option_problems(options, ns, np_)
        for msg in problems:
            where.error(f"Heat model: {msg}.")
        if problems:
            return None
        png = _layout_picture(ns, np_, json.dumps(options, sort_keys=True))
        if png:
            where.image(png, caption=f"{ns}S{np_}P, {options['topology']} layout, gap {options['cell_spacing_mm']:g} mm "
                                     "(one colour per series group)")
        return options

    if not on:
        t["temperature_source"] = "stimulus"
        t.pop("ambient_profile", None)
        shown = _layout_line(p)
        folds.append((lambda: _layout_line(p), shown))
        with _fold("Layout of the cells", shown, "fold_pack_layout"):
            c1, c2 = st.columns(2)
            layout_inputs(c1, c2)
            picture(st)
            st.caption("Heat model off: every cell stays at the cell temperature above, as before; the layout then changes nothing.")
            st.caption(HEAT_MODEL_TEXT)
        return None

    c1, c2, c3, c4 = st.columns(4)
    layout_inputs(c1, c2)
    coolings = list(pack_thermal.COOLING)
    t["cooling"] = c3.selectbox("Cooling", coolings, index=coolings.index(t["cooling"]) if t["cooling"] in coolings else 0,
                                key="pack_cooling", help="natural: still air; forced: a fan. Each has a heat transfer "
                                                         "coefficient h in engine/thermal/m50t_thermal.json")
    labels = list(TEMPERATURE_SOURCE_LABELS)
    now = next((k for k, v in TEMPERATURE_SOURCE_LABELS.items() if v == t["temperature_source"]), labels[0])
    t["temperature_source"] = TEMPERATURE_SOURCE_LABELS[c4.selectbox(
        "Temperature the firmware gets", labels, index=labels.index(now), key="pack_temperature_source",
        help="The sensor faults of a scenario act on this signal either way.")]
    sensors = st.container()            # the sensor cells: filled after the layout file section
    seen = st.container()               # what must not hide in the fold: the problems, and the picture of the layout
    shown = _thermal_line(p)
    folds.append((lambda: _thermal_line(p), shown))
    more = _fold("More of the heat model", shown, "fold_pack_heat")
    with more:
        st.caption(HEAT_MODEL_TEXT)
        c1, c2 = st.columns(2)
        try:
            file_h = float(pack_thermal.load_thermal_parameters()["h_w_per_m2k"][t["cooling"]])
        except ValueError as e:
            seen.error(f"Heat model: {e}.")
            file_h = 8.0
        own_h = c1.checkbox("Set h myself", value=t["h_w_per_m2k"] is not None, key="pack_h_own")
        if own_h:
            t["h_w_per_m2k"] = c1.number_input("h [W/(m²·K)]", 1.0, 500.0, float(t["h_w_per_m2k"] or file_h), step=1.0,
                                               key="pack_h")
        else:
            t["h_w_per_m2k"] = None
            c1.caption(f"h = {file_h:g} W/(m²·K) ({t['cooling']})")
        same = c2.checkbox("Ambient at the cell temperature", value=t["ambient_c"] is None, key="pack_ambient_same")
        if same:
            t["ambient_c"] = None
            c2.caption(f"ambient = {float(p['temperature_c']):g} °C")
        else:
            start = float(t["ambient_c"]) if t["ambient_c"] is not None else float(p["temperature_c"])
            t["ambient_c"] = c2.number_input("Ambient temperature [°C]", -40.0, 85.0, start, step=1.0, key="pack_ambient")
        varying = st.checkbox("Air temperature changes during the run", value=t.get("ambient_profile") is not None,
                              key="pack_ambient_profile_on")
        if varying:
            text = st.text_input("Air temperature over the run: time [s] = temperature [°C], ...",
                                 value=_profile_text(t.get("ambient_profile")) or PROFILE_EXAMPLE, key="pack_ambient_profile",
                                 help="Linear between the points and held after the last; it replaces the ambient "
                                      "temperature above (the base plate of a thermal network follows it too). Hot air "
                                      "followed by cool air shows a trip and then its recovery.")
            profile, problem = _parse_profile(text)
            t["ambient_c"] = None
            t["ambient_profile"] = profile
            if problem:
                seen.error(f"Air temperature: {problem}.")
            else:
                st.caption(f"The air starts at {profile['c'][0]:g} °C and ends at {profile['c'][-1]:g} °C "
                           f"(from {profile['t'][-1]:g} s on).")
        else:
            t.pop("ambient_profile", None)
    options = picture(seen)
    if options is None:
        return sensors
    try:
        section = pack_thermal.job_thermal_section(options, ns, np_, float(p["temperature_c"]))
    except ValueError as e:
        seen.error(f"Heat model: {e}.")
        return sensors
    with more:
        st.dataframe(pd.DataFrame(section["r_ambient_k_per_w"], index=[f"group {k + 1}" for k in range(ns)],
                                  columns=[f"cell {j + 1} to air [K/W]" for j in range(np_)]).round(1), width="stretch")
        if st.session_state.get("pack_use_network"):
            st.caption("Closed-loop runs take the numbers of the thermal network file below (Use this thermal network in "
                       "closed-loop runs); the table shows the numbers of the layout options above, which they then do not use. "
                       "The ambient above holds for both; the temperature the firmware gets is the one chosen above unless a "
                       "temperature sensor of the layout file is chosen below.")
        st.caption(f"Thermal mass {section['thermal_mass_j_per_k']:g} J/K per cell; between two neighbouring cells "
                   f"{section['r_intercell_k_per_w']:.1f} K/W; h {section['h_w_per_m2k']:g} W/(m²·K); ambient "
                   f"{section['ambient_c']:g} °C; every cell starts at {section['initial_temperature_c']:g} °C; "
                   f"{len(section['intergroup_paths'])} heat path(s) between groups. A larger number in the table is a cell "
                   "that gives its heat to the air worse (more neighbours around it).")
        if np_ == 1:
            st.caption("One cell per group: this model has no heat path between the cells of such a pack; each cell exchanges "
                       "heat with the air only.")
    return sensors


@st.cache_data(show_spinner=False)
def _layout_file_picture(header_json: str, temperatures_json: str = "") -> bytes | None:
    """The picture of an uploaded layout file (bms_core.pack_thermal.layout_file_png), by group or by cell temperature."""
    temperatures = json.loads(temperatures_json) if temperatures_json else None
    try:
        return pack_thermal.layout_file_png(json.loads(header_json), temperatures_c=temperatures)
    except (ValueError, KeyError, TypeError):
        return None


def _layout_file_section(p: dict) -> None:
    """Page ①: a layout file of the layout editor of the pack repository (drag and drop) and, optionally, its thermal
    network file. Both are read and checked against the pack of this page (bms_core.pack_host.layout_problems,
    bms_core.pack_thermal.thermal_network_problems) and shown. With the heat model on, the closed-loop runs can take
    the numbers of the network file (_use_network): the heat model "network"."""
    from bms_core.pack_host import LayoutError, layout_problems, read_layout

    st.markdown("**Layout file of the layout editor (pack repository)**")
    st.caption("The layout editor of the pack repository (tools/layout_editor/index.html) places the cells and the sensors by "
               "drag and drop and saves a layout file (.layout.json, contract bms-sils/layout/1); a thermal network file "
               "(.thermal.json) holds the numbers of the pack repository's heat model for that layout. This page reads and "
               "checks both and shows them. A run does not use them yet unless you choose it below: with the heat model on, "
               "the closed-loop runs can then take the numbers of the network file instead of those of the layout and "
               "spacing above.")
    c1, c2 = st.columns(2)
    up = c1.file_uploader("Layout file (.layout.json)", type=["json"], key="pack_layout_file")
    up_net = c2.file_uploader("Thermal network file (.thermal.json, optional)", type=["json"], key="pack_thermal_network_file")
    with c1:
        _upload_note("pack_layout_file", up)
    with c2:
        _upload_note("pack_thermal_network_file", up_net)
    st.session_state.pop("pack_layout_upload", None)
    if up is None:
        if up_net is not None:
            st.caption("A thermal network file is read together with the layout file it was computed for: choose that one too.")
        return
    ns, np_ = int(p["ns"]), int(p["np"])
    try:
        layout = read_layout(up.getvalue(), up.name)
    except LayoutError as e:
        st.error(f"Not read: {e}.")
        return
    problems = layout_problems(layout["header"], ns, np_)
    for msg in problems:
        st.error(f"Layout file: {msg}.")
    if problems:
        st.caption(f"{up.name}: SHA-256 {layout['sha256'][:12]}... The layout must be one of this page's pack ({ns}S{np_}P).")
        return
    header = layout["header"]
    st.success(f"{up.name}: {ns}S{np_}P, {len(header['cells'])} cells, {len(header['sensors'])} sensor(s); every rule of the "
               f"layout contract holds. SHA-256 {layout['sha256'][:12]}...")
    upload = {"layout": {"file": up.name, "sha256": layout["sha256"]}, "network": None}
    temperatures = None
    if up_net is not None:
        try:
            net = pack_thermal.read_thermal_network(up_net.getvalue(), up_net.name)
        except ValueError as e:
            st.error(f"Not read: {e}.")
            net = None
        net_problems = [] if net is None else pack_thermal.thermal_network_problems(
            net["network"], ns, np_, layout_header=header, layout_sha256=layout["sha256"])
        for msg in net_problems:
            st.error(f"Thermal network file: {msg}.")
        if net is not None and not net_problems:
            n = net["network"]
            c1, c2 = st.columns(2)
            heat = c1.number_input("Heat per cell [W] (preview only)", 0.0, 20.0, 1.0, step=0.5, key="pack_layout_heat")
            ambient = c2.number_input("Ambient [°C] (preview only)", -40.0, 85.0, float(p["temperature_c"]), step=1.0,
                                      key="pack_layout_ambient")
            temperatures = pack_thermal.network_steady_state(n, heat, ambient)
            low, high = min(min(r) for r in temperatures), max(max(r) for r in temperatures)
            st.caption(f"{up_net.name}: thermal mass {n['thermal_mass_j_per_k']:g} J/K per cell, {len(n['paths'])} heat path(s) "
                       f"between cells, base plate {'yes' if n['r_plate_k_per_w'] is not None else 'no'}, parameters "
                       f"{n['parameters']['active']}. Steady state with {heat:g} W in every cell at {ambient:g} °C: "
                       f"{low:.1f} to {high:.1f} °C. {n['assumptions']}")
            upload["network"] = {"file": up_net.name, "sha256": net["sha256"]}
            # its temperature sensors on cells: the default of "Cells with a temperature sensor" (_sensor_inputs)
            st.session_state["pack_layout_sensors"] = pack_thermal.temperature_sensors(n)
            _use_network(p, up.name, up.getvalue(), up_net.name, up_net.getvalue(), net)
    st.session_state["pack_layout_upload"] = upload
    picture = _layout_file_picture(json.dumps(header, sort_keys=True), json.dumps(temperatures) if temperatures else "")
    if picture:
        st.image(picture, caption=f"{up.name}: the positions of the file" + (", cells coloured by the steady state of the "
                                                                          "thermal network" if temperatures else ""))


def _pack_files_dir() -> Path:
    """Where page ① keeps the uploaded files that runs name: runs/_pack_files under the repository root (git-ignored),
    or the folder the environment variable BMS_SILS_PACK_FILES names."""
    env = os.environ.get("BMS_SILS_PACK_FILES")
    return Path(env) if env else ROOT / "runs" / "_pack_files"


def _kept_file(sub: str, name: str, data: bytes) -> str:
    """Writes ``data`` as ``<pack files>/sub/name`` (when it is not there with these bytes) and returns the path a job
    names: relative to the repository root with forward slashes when it lies inside it, else absolute."""
    target = _pack_files_dir() / sub / Path(name).name
    target.parent.mkdir(parents=True, exist_ok=True)
    if not target.is_file() or target.read_bytes() != data:
        target.write_bytes(data)
    try:
        return target.resolve().relative_to(ROOT.resolve()).as_posix()
    except ValueError:
        return target.resolve().as_posix()


def _use_network(p: dict, layout_name: str, layout_bytes: bytes, network_name: str, network_bytes: bytes, net: dict) -> None:
    """Page ①: the choice to give the closed-loop runs the numbers of a checked thermal network file (heat model
    "network"). Both files are kept under runs/_pack_files/<first 12 hex of the network's SHA-256>/ with their names,
    and the options of the pack name them; the job takes the numbers from there (bms_core.pack_thermal)."""
    t = p.setdefault("thermal", dict(pack_thermal.OPTION_DEFAULTS))
    use = st.checkbox("Use this thermal network in closed-loop runs", key="pack_use_network",
                      help="The heat model of the closed-loop runs then joins the cells with the paths of this file, with "
                           "its resistances to the air and, when it has one, to the base plate, which is held at the "
                           "ambient temperature. Its numbers are the pack repository's estimate for comparing layouts.")
    if not use:
        return
    if t.get("thermal_model") not in ("lumped", "network"):
        st.caption("Turn the heat model on above (Heat model: a temperature for every cell) to use the thermal network.")
        return
    folder = net["sha256"][:12]
    t["thermal_model"] = "network"
    t["layout_file"] = _kept_file(folder, layout_name, layout_bytes)
    t["network_file"] = _kept_file(folder, network_name, network_bytes)
    n = net["network"]
    st.success(f"Closed-loop runs use {network_name}: {len(n['paths'])} heat path(s) between cells, base plate "
               f"{'yes' if n['r_plate_k_per_w'] is not None else 'no'}; the ambient is the one above. Kept as "
               f"{t['network_file']}.")
    t["temperature_sensor"] = None


def _split_text() -> str:
    """The split temperature of the temperature sensors for the DUT configuration of page ③, as text."""
    from bms_core.tier_b import _temperature_split_c

    split = _temperature_split_c(_dut_params())
    return f"{(pack_thermal.DEFAULT_SPLIT_C if split is None else split):g} °C"


def _sensor_inputs(p: dict) -> None:
    """Page ①: with the heat model and the temperature source "sensor", the cells that carry a temperature sensor. A
    real pack has sensors on a few cells only; the firmware gets the hottest of them for over-temperature and the
    coldest for under-temperature (bms_core.pack_thermal: one temperature input, split at the middle of the OT and UT
    trip thresholds). With a thermal network in use the temperature sensors of its layout file are the default."""
    t = p.get("thermal") or {}
    if t.get("thermal_model") not in ("lumped", "network") or t.get("temperature_source") != "sensor":
        t.pop("sensor_cells", None)
        return
    ns, np_ = int(p["ns"]), int(p["np"])
    cells = [f"{k}-{j}" for k in range(1, ns + 1) for j in range(1, np_ + 1)]
    layout = st.session_state.get("pack_layout_sensors") or [] if t.get("thermal_model") == "network" else []
    default = [f"{s['cell'][0]}-{s['cell'][1]}" for s in layout if f"{s['cell'][0]}-{s['cell'][1]}" in cells]
    st.markdown("**Temperature sensors**")
    chosen = st.multiselect("Cells with a temperature sensor (k-j: group k, place j)", cells, default=default,
                            key="pack_sensor_cells",
                            help="A pack carries temperature sensors on a few cells only. The firmware gets the hottest "
                                 "of these cells for over-temperature and the coldest for under-temperature.")
    if not chosen:
        t.pop("sensor_cells", None)
        st.error("Temperature sensors: choose at least one cell, or another temperature the firmware gets above.")
        return
    t["sensor_cells"] = list(chosen)
    named = {f"{s['cell'][0]}-{s['cell'][1]}": s["id"] for s in layout}
    shown = ", ".join(f"{c} ({named[c]})" if c in named else c for c in chosen)
    st.caption(f"The firmware has one temperature input: it gets the hottest of {shown} while that is at or above "
               f"{_split_text()} (the middle of the OT and UT trip thresholds of the DUT configuration), else the coldest. "
               "So over-temperature follows the hottest sensor and under-temperature the coldest; the verdicts are taken on "
               "what the firmware got.")


HYST_CHOICES = {"plant file default": None, "+1: charge branch": 1.0, "0: central OCV": 0.0, "-1: discharge branch": -1.0}


def _hysteresis_input(p: dict, stage_plant) -> None:
    """Initial hysteresis state of every cell (stages with the one-state hysteresis model only), shown with what it means."""
    if not stage_plant.has_hysteresis:
        p["initial_hysteresis_state"] = None
        return
    labels = list(HYST_CHOICES)
    cur = p.get("initial_hysteresis_state")
    idx = next((k for k, v in enumerate(HYST_CHOICES.values()) if v == cur), 0)
    choice = st.selectbox("Initial hysteresis state of every cell", labels, index=idx, key="pack_hysteresis",
                          help="h in [-1, 1]: the rested cell voltage is OCV + h x Mmax(SOC); h moves towards +1 while charging "
                               "and towards -1 while discharging, and holds at rest")
    p["initial_hysteresis_state"] = HYST_CHOICES[choice]
    h = stage_plant.hyst_initial_state if p["initial_hysteresis_state"] is None else p["initial_hysteresis_state"]
    mmax = stage_plant.hyst_max_v
    st.caption(f"Stage {stage_plant.stage} has the one-state OCV hysteresis ({stage_plant.hyst_model}, Mmax "
               f"{1e3 * float(min(mmax)):.0f}..{1e3 * float(max(mmax)):.0f} mV over SOC). Closed-loop runs queued here start every "
               f"cell at h0 = {h:+g}" + (" (the plant file's hysteresis.initial_state)" if p["initial_hysteresis_state"] is None else "")
               + ", whatever the SOC history; the generated scenarios (generate-b) set it per scenario to the branch of their "
                 "current, but this page's pack section replaces their pack.")


# ----------------------------------------------------------------------------- DUT configuration follows the pack
def _conditions_of(params) -> tuple | None:
    """(requirement set sha256, temperature, Np) a DUT configuration was derived for; None when it does not say."""
    d = (params or {}).get("derived_from") or {}
    try:
        return str(d["reqset_sha256"]), float(d["temperature_c"]), int(d["np"])
    except (KeyError, TypeError, ValueError):
        return None


def _cond_text(c: tuple) -> str:
    return f"Np {c[2]} at {c[1]:g} °C"


def _sync_dut_params(rs=None) -> None:
    """Keep the DUT configuration on the conditions of the pack: when Np, the temperature or the requirement set changes,
    re-derive it from the requirement set, or clear it and record why. Edited values belong to the conditions they were
    edited for, so they are replaced too (the saved copy in runs/ui/dut_params_ui.json stays)."""
    s = st.session_state
    rs = rs or _reqset()
    want = (rs.sha256, float(s.pack["temperature_c"]), int(s.pack["np"]))
    params = s.dut_params
    have = _conditions_of(params)
    if params is not None and have == want:
        s.dut_params_for = want
        return
    if params is None and s.dut_params_for == want:
        return
    edited = bool(params) and "edited_in_ui" in params
    first = params is None and s.dut_params_for is None
    try:
        new, err = derive_dut_config(rs, temperature_c=want[1], np_cells=want[2]), ""
    except ValueError as e:
        new, err = None, str(e)
    was = ""
    if params is not None:
        was = (f"the previous one{' (edited in the UI)' if edited else ''} was for "
               + (_cond_text(have) + ("" if have[0] == want[0] else " of another requirement set") if have else "other conditions"))
    if new is not None:
        note = "" if first else (f"DUT configuration re-derived from {rs.id} for {_cond_text(want)}" + (f"; {was}" if was else "") + ".")
    else:
        note = (f"No DUT configuration: none can be derived from {rs.id} for {_cond_text(want)} ({err})"
                + (f"; {was} and was cleared" if was else "") + ".")
    s.dut_params, s.dut_params_for, s.dut_params_note = new, want, note
    if note and not first:
        st.toast(note)


def _dut_params() -> dict | None:
    _sync_dut_params()
    return st.session_state.dut_params


def _app_text(r) -> str:
    app = r.data.get("applicability") or {}
    parts = []
    if "np" in app:
        parts.append(f"Np {app['np'].get('min')}..{app['np'].get('max')}")
    if "temperature_c" in app:
        parts.append(f"{float(app['temperature_c'].get('min')):g}..{float(app['temperature_c'].get('max')):g} °C")
    return " at ".join(parts) or "any pack"


def _requirement_gaps(rs, pack: dict) -> list[str]:
    """Channels for which the requirement set has no single applicable trip requirement at the pack's Np and temperature;
    the DUT takes exactly one threshold pair per channel, so no DUT configuration exists for such a pack."""
    temp, n = float(pack["temperature_c"]), int(pack["np"])
    applicable = rs.applicable_trips(temperature_c=temp, np_cells=n, tier="A")
    gaps = []
    for ch in CHANNELS_V2:
        cands = [r for r in applicable if r.channel == ch and r.usable]
        if len(cands) == 1:
            continue
        if cands:
            gaps.append(f"{len(cands)} {ch} trip requirements apply ({', '.join(r.id for r in cands)}), but the DUT takes one "
                        f"{ch} threshold")
            continue
        known = [f"{r.id} ({_app_text(r)})" for r in rs.trips() if r.channel == ch]
        gaps.append(f"no {ch} trip requirement applies at Np {n}, {temp:g} °C"
                    + (f" ({rs.id} has {', '.join(known)})" if known else f" ({rs.id} has none)"))
    return gaps


def _uncovered_channels(rs, pack: dict) -> list[str]:
    """The channels of _requirement_gaps by name: those without exactly one applicable trip requirement at the pack's
    Np and temperature. With a DUT configuration from a gauge file such a channel is run and not judged."""
    temp, n = float(pack["temperature_c"]), int(pack["np"])
    applicable = rs.applicable_trips(temperature_c=temp, np_cells=n, tier="A")
    return [ch for ch in CHANNELS_V2 if len([r for r in applicable if r.channel == ch and r.usable]) != 1]


def _blocked_text(rs, gaps: list[str]) -> str:
    why = "; ".join(gaps) if gaps else (st.session_state.dut_params_note or "no DUT configuration").rstrip(".")
    return (f"Runs are blocked: there is no DUT configuration for this pack: {why}. The DUT needs exactly one threshold pair "
            f"per channel from {rs.id}, so choose Np and a temperature the requirement set covers on page ①, or add "
            "requirements for these conditions. A pack with a gauge IC can take its configuration from the settings file "
            "of the gauge instead (page ③, \"Gauge IC settings (.gg.csv)\"): a gauge has its settings whatever the "
            "requirement set covers, and a channel without a requirement is then run and not judged.")


def _params_caption(params) -> str:
    if params is None:
        return "DUT config: none for this pack"
    c = _conditions_of(params)
    base = f"for {_cond_text(c)}" if c else "(conditions not recorded)"
    if "edited_in_ui" in params:
        return f"DUT config: edited in UI ({params['edited_in_ui']}), {base}"
    return f"DUT config: recommended {base}"


# ----------------------------------------------------------------------------- team firmware intake
class FirmwareRejected(ValueError):
    """A folder or zip refused as a whole: unsafe entry, over a cap, or nothing to build."""


_WIN_RESERVED = {"con", "prn", "aux", "nul", *(f"com{i}" for i in range(1, 10)), *(f"lpt{i}" for i in range(1, 10))}
_BAD_CHARS = set('<>:"|?*') | {chr(c) for c in range(32)}


def _safe_relpath(name: str) -> tuple[str | None, str]:
    """(normalised relative POSIX path, "") for a safe zip member name, else (None, why)."""
    raw = name.replace("\\", "/")
    if raw.startswith("/"):
        return None, "absolute path"
    if re.match(r"^[A-Za-z]:", raw):
        return None, "drive letter"
    parts = [p for p in raw.split("/") if p not in ("", ".")]
    if not parts:
        return None, "empty name"
    for p in parts:
        if p == "..":
            return None, "'..' in the path"
        if any(ch in _BAD_CHARS for ch in p):
            return None, "a character Windows does not allow in file names"
        if p != p.rstrip(" ."):
            return None, "a name ending with a dot or a space"
        if p.split(".")[0].lower() in _WIN_RESERVED:
            return None, "a reserved Windows device name"
    return "/".join(parts), ""


def _cap_text() -> str:
    return f"at most {FW_MAX_FILES} .c/.h files and {FW_MAX_TOTAL_BYTES // 2 ** 20} MB"


def _without_vendor_library(files: dict[str, bytes], skipped: list[dict], kind: str) -> tuple[dict[str, bytes], list[dict]]:
    """The .c/.h files that are copied and the entries that are not, once the vendor library that a whole workspace
    brings is left out (bms_core.dut_build.vendor_library, 2026-11-30): its folders come first in the list of what is
    not copied, one row each. The caps of a copy (FW_MAX_FILES, FW_MAX_TOTAL_BYTES) count the files that are copied."""
    from bms_core.dut_build import vendor_library
    found = vendor_library(files)
    kept = {p: b for p, b in files.items() if p not in found["files"]}
    rows = []
    for r in found["folders"]:
        if "vendor library" in r["why"]:
            rows.append({"path": r["path"], "why": f"{r['why']}, {r['files']} file(s)", "files": r["files"]})
        else:
            rows.append({"path": r["path"], "why": r["why"]})
    if len(kept) > FW_MAX_FILES or sum(len(b) for b in kept.values()) > FW_MAX_TOTAL_BYTES:
        if found["files"]:
            after = f" after {len(found['files'])} file(s) of a vendor library were left out"
        elif found["libraries"]:
            after = (f" (headers of {', '.join(found['libraries'])} are in it, but nothing was left out: "
                     f"{found['kept_because'] or 'no folder holds only the library'})")
        else:
            after = " (no header of a known vendor library was found in it, so nothing was left out as one)"
        raise FirmwareRejected(f"the {kind} holds more C sources and headers than the cap ({_cap_text()}){after}: give the "
                               "folder of the firmware's own files")
    return kept, rows + skipped


def _zip_files(data: bytes) -> tuple[dict[str, bytes], list[dict]]:
    """.c/.h members of an uploaded zip {relative path: bytes} and the members left out [{path, why}]. The whole zip is
    refused for an absolute path, '..', a drive letter, a symbolic link, an encrypted or unreadable member, names that clash
    on Windows, or more than the caps. A whole workspace is read up to FW_MAX_READ_BYTES of C sources and headers, and
    its vendor library is left out before the caps of a copy are counted (_without_vendor_library)."""
    if len(data) > FW_MAX_ZIP_BYTES:
        raise FirmwareRejected(f"the zip is larger than {FW_MAX_ZIP_BYTES // 2 ** 20} MB")
    try:
        zf = zipfile.ZipFile(io.BytesIO(data))
    except (zipfile.BadZipFile, OSError, ValueError) as e:
        raise FirmwareRejected(f"not a readable zip archive ({e})") from None
    with zf:
        infos = zf.infolist()
        if sum(1 for i in infos if not i.is_dir()) > FW_MAX_ENTRIES:     # files, as a listing of a folder counts them
            raise FirmwareRejected(f"the zip holds more than {FW_MAX_ENTRIES} files, more than a listing reads: give the "
                                   "folder of one firmware project")
        unsafe: list[str] = []
        skipped: list[dict] = []
        accepted: list[tuple[str, zipfile.ZipInfo]] = []
        names: dict[str, str] = {}
        for info in infos:
            rel, why = _safe_relpath(info.filename)
            if rel is None:
                unsafe.append(f"{info.filename!r} ({why})")
                continue
            if stat.S_ISLNK((info.external_attr >> 16) & 0xFFFF) or info.external_attr & 0x400:   # Unix link / Windows reparse point
                unsafe.append(f"{info.filename!r} (symbolic link)")
                continue
            if info.is_dir():
                continue
            if Path(rel).suffix.lower() not in FW_EXTENSIONS:
                skipped.append({"path": rel, "why": "not a .c or .h file"})
                continue
            if info.flag_bits & 0x1:
                unsafe.append(f"{info.filename!r} (encrypted)")
                continue
            low = rel.lower()
            if low in names:
                unsafe.append(f"{info.filename!r} (same name as {names[low]!r} on Windows)")
                continue
            names[low] = rel
            accepted.append((rel, info))
        folders = {"/".join(r.lower().split("/")[:k]) for r, _ in accepted for k in range(1, r.count("/") + 1)}
        unsafe += [f"{r!r} (also used as a folder name)" for r, _ in accepted if r.lower() in folders]
        if unsafe:
            more = f" and {len(unsafe) - 10} more" if len(unsafe) > 10 else ""
            raise FirmwareRejected("the zip was refused as a whole because of " + "; ".join(unsafe[:10]) + more)
        if sum(i.file_size for _, i in accepted) > FW_MAX_READ_BYTES:
            raise FirmwareRejected(f"the zip holds more C sources and headers than can be read "
                                   f"({FW_MAX_READ_BYTES // 2 ** 20} MB)")
        files: dict[str, bytes] = {}
        budget = FW_MAX_READ_BYTES
        for rel, info in accepted:
            try:
                with zf.open(info) as fh:
                    blob = fh.read(budget + 1)
            except (zipfile.BadZipFile, RuntimeError, NotImplementedError, OSError, EOFError, zlib.error) as e:
                raise FirmwareRejected(f"{rel} cannot be read from the zip ({e})") from None
            if len(blob) > budget:
                raise FirmwareRejected(f"the zip expands to more C sources and headers than can be read "
                                       f"({FW_MAX_READ_BYTES // 2 ** 20} MB)")
            budget -= len(blob)
            files[rel] = blob
    return _without_vendor_library(files, skipped, "zip")


def _folder_files(text: str) -> tuple[dict[str, bytes], list[dict]]:
    """.c/.h files under a folder {relative path: bytes} and the entries left out [{path, why}]; links and junctions are
    not followed, hidden folders not searched. A whole workspace is read up to FW_MAX_READ_BYTES of C sources and
    headers, and its vendor library is left out before the caps of a copy are counted (_without_vendor_library)."""
    raw = text.strip().strip('"').strip("'").strip()
    if not raw:
        raise FirmwareRejected("enter the folder of the firmware sources")
    folder = Path(os.path.expandvars(raw)).expanduser()
    if not folder.is_absolute():
        folder = ROOT / folder
    if not folder.is_dir():
        raise FirmwareRejected(f"not a folder: {folder}")
    files: dict[str, bytes] = {}
    skipped: list[dict] = []
    budget, seen = FW_MAX_READ_BYTES, 0
    stack = [(folder, "")]
    while stack:
        here, prefix = stack.pop()
        try:
            with os.scandir(here) as it:
                entries = sorted(it, key=lambda e: e.name)
        except OSError as e:
            skipped.append({"path": prefix or ".", "why": f"not readable ({e.strerror or e})"})
            continue
        for e in entries:
            rel = prefix + e.name
            if e.is_dir(follow_symlinks=False) and not (hasattr(e, "is_junction") and e.is_junction()):
                if e.name.startswith("."):
                    skipped.append({"path": rel + "/", "why": "hidden folder (not searched)"})
                else:
                    stack.append((Path(e.path), rel + "/"))
                continue
            seen += 1                               # files, as a listing of a folder counts them
            if seen > FW_MAX_ENTRIES:
                raise FirmwareRejected(f"the folder holds more than {FW_MAX_ENTRIES} files, more than a listing reads: "
                                       "give the folder of one firmware project")
            if e.is_symlink() or (hasattr(e, "is_junction") and e.is_junction()):
                skipped.append({"path": rel, "why": "symbolic link or junction (not followed)"})
                continue
            if Path(e.name).suffix.lower() not in FW_EXTENSIONS:
                skipped.append({"path": rel, "why": "not a .c or .h file"})
                continue
            if not e.is_file(follow_symlinks=False):
                skipped.append({"path": rel, "why": "not a regular file"})
                continue
            with open(e.path, "rb") as fh:
                blob = fh.read(budget + 1)
            if len(blob) > budget:
                raise FirmwareRejected(f"the folder holds more C sources and headers than can be read "
                                       f"({FW_MAX_READ_BYTES // 2 ** 20} MB)")
            budget -= len(blob)
            files[rel] = blob
    return _without_vendor_library(files, skipped, "folder")


def _copy_intact(folder: Path, content: str, listing: list[dict]) -> bool:
    """True when folder holds exactly this content (manifest and every file, nothing added). Paths are compared as this
    file system compares them (os.path.normcase: case-insensitive on Windows)."""
    try:
        man = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
        if man.get("content_sha256") != content:
            return False
        src = folder / "src"
        on_disk = sorted(os.path.normcase(p.relative_to(src).as_posix()) for p in src.rglob("*") if p.is_file())
        if on_disk != sorted(os.path.normcase(f["path"]) for f in listing):
            return False
        return all(_sha256_file(src / f["path"]) == f["sha256"] for f in listing)
    except (OSError, ValueError):
        return False


def _store_firmware(files: dict[str, bytes], skipped: list[dict], origin: dict) -> dict:
    """Copy the accepted files to FW_DIR/<first 12 hex of the content SHA-256>/src (written once; the same content gives
    the same folder) with a manifest; returns the session's firmware record.

    Every file is created new ("xb"), so two names that this file system takes for one file (Windows ignores case and
    also answers to the 8.3 short name of a long name, e.g. PROTEC~1.C for PROTECTION_MAIN.c) refuse the copy as a whole
    instead of one file overwriting the other; and the incoming folder is checked against the listing before it gets its
    name, so the manifest never lists a file the copy does not hold."""
    if not any(p.lower().endswith(".c") for p in files):
        raise FirmwareRejected("no .c source file found" + ("" if files else " (no .c or .h file at all)"))
    listing = [{"path": p, "size": len(b), "sha256": hashlib.sha256(b).hexdigest()} for p, b in sorted(files.items())]
    content = hashlib.sha256("".join(f"{f['path']}\t{f['sha256']}\n" for f in listing).encode("utf-8")).hexdigest()
    folder = FW_DIR / content[:12]
    if not _copy_intact(folder, content, listing):
        tmp = FW_DIR / f".incoming-{content[:12]}-{uuid.uuid4().hex[:8]}"
        try:
            for f in listing:
                target = tmp / "src" / f["path"]
                target.parent.mkdir(parents=True, exist_ok=True)
                try:
                    with open(target, "xb") as fh:
                        fh.write(files[f["path"]])
                except FileExistsError:
                    raise FirmwareRejected(
                        f"the copy was refused as a whole because {f['path']!r} names the same file on this PC as another "
                        "file of it (Windows ignores case and also answers to the 8.3 short name of a long name, such as "
                        "PROTEC~1.C for PROTECTION_MAIN.c)") from None
            manifest = {"content_sha256": content,
                        "content_rule": "SHA-256 over the lines '<relative path><TAB><file SHA-256>', sorted by path",
                        "created_utc": datetime.now(timezone.utc).isoformat(), "origin": origin, "files": listing,
                        "not_copied": skipped[:500], "not_copied_count": len(skipped)}
            (tmp / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
            if not _copy_intact(tmp, content, listing):
                raise FirmwareRejected("the copy was refused as a whole because the files written to disk do not match the "
                                       "listing (two names of it may name one file on this PC)")
            if folder.exists():     # a copy that was changed after it was made: kept under another name, never deleted
                folder.rename(FW_DIR / f"{content[:12]}.changed-{datetime.now().strftime('%Y%m%d-%H%M%S')}")
            tmp.rename(folder)
        except FirmwareRejected:
            raise
        except OSError as e:
            if not _copy_intact(folder, content, listing):
                raise FirmwareRejected(f"the copy could not be stored in {_rel(folder)} ({e.strerror or e})") from None
        finally:
            shutil.rmtree(tmp, ignore_errors=True)      # our own incoming folder (gone after a successful rename)
    return {"folder": str(folder), "src": str(folder / "src"), "content_sha256": content, "files": listing,
            "skipped": skipped[:500], "n_skipped": len(skipped), "origin": origin, "proposal": None, "build": None,
            "attached_local": datetime.now().isoformat(timespec="seconds")}


def _proposal(src: Path) -> dict:
    """Descriptor proposal of bms_core.dut_build.describe_folder, with its paths made relative to the copy's src folder."""
    try:
        from bms_core.dut_build import describe_folder
    except ImportError as e:
        return {"error": f"the DUT builder bms_core.dut_build is not available ({e})"}
    try:
        raw = describe_folder(Path(src))
    except Exception as e:  # noqa: BLE001 - shown on the page
        return {"error": f"describe_folder stopped with {type(e).__name__}: {e}"}
    desc = raw.get("descriptor") if isinstance(raw.get("descriptor"), dict) else raw

    def _src_rel(p) -> str | None:
        q = Path(str(p))
        for cand in ([q] if q.is_absolute() else [Path(src) / q, ROOT / q]):
            try:
                return cand.resolve().relative_to(Path(src).resolve()).as_posix() or "."
            except (ValueError, OSError):
                continue
        return None

    entry_defined = next((raw[k] for k in ("entry_defined", "entry_found", "has_entry") if k in raw), None)
    if entry_defined is None and isinstance(raw.get("entry"), dict):
        entry_defined = raw["entry"].get("defined")
    return {"raw": raw, "entry_defined": entry_defined,
            "sources": [r for r in (_src_rel(p) for p in desc.get("sources") or []) if r],
            "include_dirs": [r for r in (_src_rel(p) for p in desc.get("include_dirs") or []) if r]}


def _attach_firmware(read, origin: dict) -> str | None:
    """Copy the sources ``read`` gives and say what was copied; returns that sentence (None when nothing was copied)."""
    allowed, why = _host_actions()
    if not allowed:                     # the page offers no intake to such a browser; this guards the action itself too
        st.error(f"Not copied: {why}.")
        return
    try:
        files, skipped = read()
        info = _store_firmware(files, skipped, origin)
    except FirmwareRejected as e:
        st.error(f"Not copied: {e}.")
        return
    prev = st.session_state.team_fw
    if prev is not None and prev.get("content_sha256") == info["content_sha256"]:
        info["build"] = prev.get("build")           # same content, same copy folder: the last build still belongs to it
    info["proposal"] = _proposal(Path(info["src"]))
    st.session_state.team_fw = info
    library_rows = [r for r in info["skipped"] if r.get("files")]
    library_files = sum(r["files"] for r in library_rows)
    others = info["n_skipped"] - len(library_rows)
    said = (f"Copied {len(info['files'])} file(s) to {_rel(info['folder'])}/src"
            + (f"; {library_files} file(s) of a vendor library left out" if library_files else "")
            + (f"; {others} entr{'y' if others == 1 else 'ies'} not copied" if others else ""))
    st.success(said)
    return said


def _source_flags(fw: dict) -> list | None:
    """The compiler flags the builds of a copy need because of the encoding of its files
    (bms_core.dut_build.utf8_source_flags over its .c and .h files): the default flags plus /utf-8 for files saved as
    UTF-8 with characters outside ASCII, None when the builder's default flags fit. Worked out once per copy."""
    if "source_flags" not in fw:
        try:
            from bms_core.dut_build import utf8_source_flags
            fw["source_flags"] = utf8_source_flags([Path(fw["src"]) / f["path"] for f in fw["files"]])
        except Exception:  # noqa: BLE001 - a builder module without the function, or a copy that cannot be read: the defaults
            fw["source_flags"] = None
    return fw["source_flags"]


def _team_descriptor(fw: dict, sources: list[str], include_dirs: list[str]) -> dict:
    """Descriptor of the selected sources of a copy (repository-relative paths). The platform's interface folder comes
    last, as the Tier A build appends it, so both tiers search the same include folders. A copy whose files need
    compiler flags for their encoding (_source_flags) names them, and both tiers build with them."""
    src = Path(fw["src"])
    origin = fw.get("origin") or {}
    where = origin.get("name") or Path(str(origin.get("path", ""))).name
    desc = {"name": f"team firmware {fw['content_sha256'][:12]}" + (f" ({where})" if where else ""), "entry": ENTRY,
            "sources": [_rel(src / s) for s in sources],
            "include_dirs": [_rel(src / i) for i in include_dirs] + [INTERFACE_DIR]}
    flags = _source_flags(fw)
    if flags:
        desc["flags"] = list(flags)
    return desc


def _build_team(desc: dict, fw: dict) -> dict:
    """bms_core.dut_build.build_dut on the copy (with APP_TOOLCHAIN "clang": bms_core.dut_build_clang.build_dut_clang, in a
    folder of its own); returns what the run page needs (never raises)."""
    dsha = hashlib.sha256(json.dumps(desc, sort_keys=True).encode("utf-8")).hexdigest()
    out_dir = Path(fw["folder"]) / "build" / (f"clang_{dsha[:12]}" if APP_TOOLCHAIN == "clang" else dsha[:12])
    base = {"descriptor": desc, "descriptor_sha256": dsha, "build_dir": str(out_dir), "dll": None, "record_path": None,
            "record": {}, "log_tail": "", "reason_code": "DUT_BUILD_FAILED",
            "built_local": datetime.now().isoformat(timespec="seconds")}
    builder = "bms_core.dut_build_clang" if APP_TOOLCHAIN == "clang" else "bms_core.dut_build"
    try:
        if APP_TOOLCHAIN == "clang":
            from bms_core.dut_build_clang import build_dut_clang as build_dut
        else:
            from bms_core.dut_build import build_dut
    except ImportError as e:
        return {**base, "status": "build_failed", "reason": f"the DUT builder {builder} is not available ({e})"}
    try:
        with_flags = {"flags": list(desc["flags"])} if desc.get("flags") else {}
        r = build_dut([ROOT / s for s in desc["sources"]], [ROOT / i for i in desc["include_dirs"]], out_dir, entry=desc["entry"],
                      **with_flags)
    except Exception as e:  # noqa: BLE001 - a builder that stops is a build problem of this DUT, shown as such
        return {**base, "status": "build_failed", "reason": f"the builder stopped with {type(e).__name__}: {e}"}
    status = str(r.status)
    out = {**base, "status": status, "reason": str(r.reason or ""), "log_tail": str(r.log_tail or ""),
           "reason_code": None if status == "ok" else (getattr(r, "reason_code", None) or DUT_REASON.get(status, "DUT_BUILD_FAILED")),
           "dll": str(r.dll) if getattr(r, "dll", None) else None,
           "record_path": str(r.record_path) if getattr(r, "record_path", None) else None, "record": dict(r.record or {})}
    try:
        out_dir.mkdir(parents=True, exist_ok=True)
        (out_dir / "descriptor.json").write_text(json.dumps(
            {"_comment": "Tier B descriptor of a team firmware copy, written by the UI (page 2) with this build; paths are "
                         "relative to the repository root.", **desc}, indent=2), encoding="utf-8")
    except OSError:
        pass
    return out


def _tier_a_precheck(dll: Path) -> tuple[bool, str, str]:
    """(judged, reason code, why): what the DUT check of run_suite (bms_core.evidence.suite.open_dut) will decide for
    this DLL, read from the file and its build record without loading the DLL (cheap enough for every page rerun; the
    loader itself works on a shadow copy named by the SHA-256, so loading would not lock the build folder either).
    Display only: run_suite applies the check itself."""
    dll = Path(dll)
    try:
        from bms_core.evidence.suite import check_build_record
        status, _rec, problem = check_build_record(dll)
    except Exception:  # noqa: BLE001 - older suite module: fall back to the build contract's own check
        status, problem = None, None
        try:
            from bms_core.dut_build import verify_build_record
            ok, why = verify_build_record(dll) if dll.is_file() else (False, f"no DLL at {_rel(dll)}")
        except Exception as e:  # noqa: BLE001
            ok, why = False, f"the build-record check is not available ({type(e).__name__}: {e})"
        if not ok:
            return False, "DUT_BUILD_FAILED" if not dll.is_file() else "DUT_RECORD_MISMATCH", why
        return True, "", why
    if problem is not None:
        return False, str(problem.reason_code), str(problem.reason)
    if not dll.is_file():
        return False, "DUT_BUILD_FAILED", f"no DLL at {_rel(dll)} (no build product)"
    if dll.stat().st_size == 0:
        return False, "DUT_BUILD_FAILED", f"{_rel(dll)} is empty (0 bytes)"
    return True, "", {"ok": "build record verified (status ok, DLL SHA-256 matches)",
                      "legacy": "build record of the older build script (its artifact SHA-256 matches the DLL)",
                      "absent": "no build record next to the DLL: judged, but its provenance is not recorded"}.get(status, str(status))


def _copy_changes(fw: dict) -> tuple[list[str], list[str]]:
    """(missing, changed) files of a team copy (sources and headers) against the hashes it was made with."""
    src = Path(fw["src"])
    missing, changed = [], []
    for f in fw["files"]:
        p = src / f["path"]
        if not p.is_file():
            missing.append(f["path"])
        elif _sha256_file(p) != f["sha256"]:
            changed.append(f["path"])
    return missing, changed


def _active_dut() -> dict:
    """The chosen DUT and what each tier does with it. tier_a: "run" (the DLL will be judged), "inconclusive" (run_suite
    records every scenario INCONCLUSIVE with the DUT_* reason ``code``, never PASS or FAIL) or "blocked" (no DLL to try:
    nothing attached or built). tier_b: "run" or "blocked" (a closed-loop run is started only for a DUT whose build and
    interface check passed and whose sources are unchanged)."""
    s = st.session_state
    if s.dut_choice in DUT_CHOICES:
        d = DUT_CHOICES[s.dut_choice]
        desc = json.loads(d["desc"].read_text(encoding="utf-8"))
        dll = Path(d["dll"])
        judged, code, why = _tier_a_precheck(dll)
        info = {"label": s.dut_choice.split(" (")[0], "kind": "builtin", "dll": dll, "desc": desc, "build": None,
                "tier_a": "run" if judged else "inconclusive", "code": code, "why": why, "tier_b": "run", "tier_b_why": ""}
        missing = [x for x in desc["sources"] if not (ROOT / x).exists()]
        if missing:
            info.update(tier_b="blocked", tier_b_why=f"source(s) missing: {', '.join(missing)} (DUT_MISSING_SOURCE)")
        return info
    fw = s.team_fw
    if fw is None:
        why = "no team firmware is attached: attach and build it on page ②"
        return {"label": "team firmware (none attached)", "kind": "team", "dll": None, "desc": None, "build": None,
                "tier_a": "blocked", "tier_b": "blocked", "code": "", "why": why, "tier_b_why": why}
    label = f"team firmware {fw['content_sha256'][:12]}"
    b = fw.get("build")
    if b is None:
        why = "the team firmware is not built yet: build it on page ②"
        return {"label": label, "kind": "team", "dll": None, "desc": None, "build": None, "tier_a": "blocked",
                "tier_b": "blocked", "code": "", "why": why, "tier_b_why": why}
    desc = b["descriptor"]
    # the DLL the build writes (or would have written): run_suite reads the build record next to it
    dll = Path(b["dll"]) if b.get("dll") else Path(b["build_dir"]) / "bms_dut_v2.dll"
    info = {"label": label, "kind": "team", "dll": dll, "desc": desc, "build": b}
    if b["status"] != "ok":
        code = b.get("reason_code") or DUT_REASON.get(b["status"], "DUT_BUILD_FAILED")
        title, reason, advice, tier_b_reason = _build_failure(b)
        why = f"{title[:1].lower()}{title[1:]}: {reason}"
        info.update(tier_a="inconclusive", tier_b="blocked", code=code, why=why, advice=advice,
                    tier_b_why=f"{why} ({code}); {tier_b_reason}")
        return info
    missing, changed = _copy_changes(fw)
    if missing or changed:
        # the copy no longer holds the content it is named after: neither tier runs it under that name (checked before the
        # build record, which would only say that the DLL is older than the sources)
        what = (f"missing: {', '.join(missing)}" if missing else "") + ("; " if missing and changed else "") \
            + (f"changed: {', '.join(changed)}" if changed else "")
        code = "DUT_MISSING_SOURCE" if missing else "DUT_RECORD_MISMATCH"
        why = f"files of the copy {_rel(fw['folder'])}/src are {what} since it was made ({code}); attach the firmware again"
        info.update(tier_a="blocked", code=code, why=why, tier_b="blocked", tier_b_why=why)
        return info
    if b.get("adapter"):
        changed = _adapter_changes(b)
        if changed:
            why = (f"{changed[0]} since the adapter of this build was approved (DUT_RECORD_MISMATCH); draft and approve "
                   "the adapter again on page ②")
            info.update(tier_a="blocked", code="DUT_RECORD_MISMATCH", why=why, tier_b="blocked", tier_b_why=why)
            return info
    judged, code, why = _tier_a_precheck(dll)
    info.update(tier_a="run" if judged else "inconclusive", code=code, why=why)
    if not judged:
        info.update(tier_b="blocked", tier_b_why=f"the Tier A build of these sources is not usable: {why} ({code}); build again")
        return info
    info.update(tier_b="run", tier_b_why="")
    return info


def _dut_short() -> str:
    s = st.session_state
    if s.dut_choice in DUT_CHOICES:
        return s.dut_choice.split(" (")[0]
    fw = s.team_fw
    if fw is None:
        return "team firmware (none attached)"
    b = fw.get("build")
    return f"team firmware {fw['content_sha256'][:12]} ({'not built' if b is None else 'build ' + b['status']})"


def _run_dirs() -> list[Path]:
    return sorted((p for p in (ROOT / "runs").glob("RUN-*") if (p / "run_record.json").exists()), reverse=True)


BASIS_CAPTION_CHARS = 160


def _short_basis(text: str) -> str:
    """A basis entry short enough for the caption under a run's title: the validity text of a stage can run to kilobytes
    (every failing hold-out bin), so a long entry keeps its first sentence and page ⑥ shows the full text in an expander."""
    if len(text) <= BASIS_CAPTION_CHARS:
        return text
    t = " ".join(text.split())
    cut = t.find(". ", 0, BASIS_CAPTION_CHARS)
    head = t[:cut + 1] if cut > 0 else t[:BASIS_CAPTION_CHARS - 3].rstrip() + "..."
    return f"{head} (full text below)"


# ----------------------------------------------------------------------------- the scenario of a queued run
def _closed_loop_spec(spec: ScenarioSpec) -> ScenarioSpec:
    """The scenario a closed-loop run of the app is queued with: the scenario with the pack of page ① and the board
    current of page ⑤. Its sensor faults are the ones the scenario itself has (the ``faults`` of its file). The form
    of page ④ that added faults to every queued run was removed on 2026-11-24 at the lead's request."""
    out = ScenarioSpec.from_dict(spec.to_dict())
    out.pack = _pack_section(st.session_state.pack)
    _declare_board_current(out)
    return out


# ----------------------------------------------------------------------------- pages
def _fold_label(title: str, line: str) -> str:
    """The title of a fold of a page: its name, and in grey one line that says what it holds now."""
    return f"**{title}**" + (f" :gray[{line}]" if line else "")


def _fold(title: str, line: str, key: str, *, expanded: bool = False):
    """A section of a page behind a fold (the pages were said to hold too much text and too many inputs at once,
    2026-11-28): closed it takes one row, the name of the section and one line about what is set in it. The key keeps
    the fold open when its line changes. Everything inside is created and runs as before, open or closed."""
    return st.expander(_fold_label(title, line), expanded=expanded, key=key)


def _stale_folds(folds: list) -> None:
    """``folds``: (function that gives the line of a fold, the line its title shows). A fold is drawn before the
    inputs inside it run, so a value changed inside is in the line only at the next run: when a line no longer says
    what is set, the page runs once more."""
    if any(line() != shown for line, shown in folds):
        st.rerun()


PARTS_OPEN = "parts_open"           # session entry: {key of a part of pages ② and ③: whether its fold is open}
#: The parts of pages ② and ③ keep the dark bar they had before they could be folded (2026-12-02): it is the head of
#: their fold, and of theirs only. A fold inside a part looks like every other fold of the app. The rules name the
#: class Streamlit gives an element with a key ("st-key-<key>") and the elements of a fold; in a browser that does not
#: take them, a part is a fold with the usual head.
PART_STYLE = """<style>
[class*="st-key-fold_part_"] > [data-testid="stExpander"] > details > summary {
  background: #16202E; color: #FFFFFF; border-radius: 3px; padding: 7px 14px; }
[class*="st-key-fold_part_"] > [data-testid="stExpander"] > details > summary:hover,
[class*="st-key-fold_part_"] > [data-testid="stExpander"] > details > summary:hover svg { color: #FFFFFF; fill: #FFFFFF; }
[class*="st-key-fold_part_"] > [data-testid="stExpander"] > details > summary > span,
[class*="st-key-fold_part_"] > [data-testid="stExpander"] > details > summary > span > div,
[class*="st-key-fold_part_"] > [data-testid="stExpander"] > details > summary [data-testid="stMarkdownContainer"] {
  flex: 1 1 auto; width: 100%; }
[class*="st-key-fold_part_"] > [data-testid="stExpander"] > details > summary [data-testid="stMarkdownContainer"] p {
  display: flex; justify-content: space-between; align-items: baseline; gap: 16px; width: 100%; }
[class*="st-key-fold_part_"] > [data-testid="stExpander"] > details > summary strong {
  letter-spacing: 0.08em; text-transform: uppercase; }
[class*="st-key-fold_part_"] > [data-testid="stExpander"] > details > summary .stMarkdownColoredText {
  color: rgba(255, 255, 255, 0.85) !important; font-size: 0.85rem; text-align: right; }
</style>"""


def _part_style() -> None:
    """The look of the heads of the parts (PART_STYLE), once per run of a page that has parts. A piece of HTML that
    holds nothing but a style takes no room on the page."""
    st.html(PART_STYLE)


#: The look of the whole app (asked for by the lead on 2026-12-03, after the sample of that day): the rules of IBM's
#: Carbon Design System (Apache 2.0) on the parts Streamlit draws, with the colours of app/.streamlit/config.toml. Taken
#: from Carbon: grey layers and blue for what can be operated, two steps of headings, fields with a line under them,
#: folds as the lines of an accordion, notifications with a coloured edge, square corners, and in the left panel large
#: lines of which the selected one stands on grey with a blue bar. The rules name the test ids and the "st-key-<key>"
#: classes Streamlit gives its parts; a part a rule does not reach looks as Streamlit draws it. Every size is in rem, so
#: the switch "Large text" (LARGE_STYLE) scales all of it. Nothing of what a page holds or does depends on this.
APP_STYLE = """<style>
:root { --bms-blue: #0f62fe; --bms-blue-hover: #0050e6; --bms-blue-10: #edf5ff; --bms-gray-10: #f4f4f4;
        --bms-gray-20: #e0e0e0; --bms-gray-30: #c6c6c6; --bms-gray-50: #8d8d8d; --bms-gray-70: #525252;
        --bms-gray-100: #161616; --bms-red: #da1e28; --bms-red-hover: #b81921; }
[data-testid="stAppDeployButton"] { display: none; }
[data-testid="stMainBlockContainer"] { padding-top: 4rem; }       /* the bar at the top of the page is 3.75rem high */

/* headings: the page title, and the sections of a page with a line above them */
[data-testid="stMain"] h2 { font-size: 2.25rem !important; font-weight: 600 !important; color: var(--bms-gray-100); }
[data-testid="stMain"] h3 { font-size: 1.45rem !important; font-weight: 600 !important; color: var(--bms-gray-100);
  border-top: 1px solid var(--bms-gray-20); padding-top: 1.25rem !important; margin-top: 0.25rem; }
[data-testid="stMain"] [data-testid="stWidgetLabel"] p { color: var(--bms-gray-70); }

/* fields: grey, with a line under them and a blue frame while they are in use */
[data-testid="stNumberInputContainer"], [data-testid="stTextInputRootElement"], [data-testid="stTextAreaRootElement"],
[data-testid="stSelectbox"] [data-baseweb="select"] > div, [data-testid="stMultiSelect"] [data-baseweb="select"] > div {
  background: var(--bms-gray-10) !important; border: none !important; border-bottom: 1px solid var(--bms-gray-50) !important;
  border-radius: 0 !important; }
[data-testid="stNumberInputContainer"]:focus-within, [data-testid="stTextInputRootElement"]:focus-within,
[data-testid="stTextAreaRootElement"]:focus-within, [data-testid="stSelectbox"] [data-baseweb="select"] > div:focus-within,
[data-testid="stMultiSelect"] [data-baseweb="select"] > div:focus-within { outline: 2px solid var(--bms-blue); outline-offset: -2px; }
[data-testid="stNumberInputContainer"] input, [data-testid="stNumberInputContainer"] button,
[data-testid="stTextInputRootElement"] > div, [data-testid="stTextInputRootElement"] input { background: transparent !important; }

/* buttons: blue, square; one that cannot be pressed is grey */
[data-testid="stBaseButton-secondary"] { border-color: var(--bms-blue) !important; color: var(--bms-blue) !important; background: #ffffff; }
[data-testid="stBaseButton-secondary"]:hover:not(:disabled) { background: var(--bms-blue) !important; color: #ffffff !important; }
[data-testid="stBaseButton-secondary"]:hover:not(:disabled) p { color: #ffffff !important; }
[data-testid="stBaseButton-primary"]:hover:not(:disabled) { background: var(--bms-blue-hover) !important; border-color: var(--bms-blue-hover) !important; }
[data-testid="stBaseButton-primary"]:disabled, [data-testid="stBaseButton-secondary"]:disabled {
  background: var(--bms-gray-30) !important; border-color: var(--bms-gray-30) !important; color: #6f6f6f !important; }
[data-testid="stBaseButton-primary"]:disabled p, [data-testid="stBaseButton-secondary"]:disabled p { color: #6f6f6f !important; }

/* folds: the lines of an accordion */
[data-testid="stMain"] [data-testid="stExpander"] > details { border: none !important; border-top: 1px solid var(--bms-gray-20) !important;
  border-radius: 0 !important; background: transparent !important; }
[data-testid="stMain"] [data-testid="stExpander"] > details > summary { min-height: 3rem; border-radius: 0 !important; }

/* notifications: a coloured edge at the left */
[data-testid="stAlertContainer"] { border-radius: 0 !important; border-left: 0.25rem solid var(--bms-blue); }
[data-testid="stAlertContainer"]:has([data-testid="stAlertContentWarning"]) { border-left-color: #f1c21b; background: #fcf4d6 !important; }
[data-testid="stAlertContainer"]:has([data-testid="stAlertContentError"]) { border-left-color: var(--bms-red); background: #fff1f1 !important; }
[data-testid="stAlertContainer"]:has([data-testid="stAlertContentSuccess"]) { border-left-color: #24a148; background: #defbe6 !important; }
[data-testid="stAlertContainer"]:has([data-testid="stAlertContentInfo"]) { background: var(--bms-blue-10) !important; }
[data-testid="stAlertContainer"] p { color: var(--bms-gray-100) !important; }

/* the left panel: a little wider, large lines, the page shown on grey with a blue bar */
[data-testid="stSidebar"] { border-right: 1px solid var(--bms-gray-20); }
[data-testid="stSidebar"][data-collapsed="false"] { width: 21rem !important; }
[data-testid="stSidebar"] h1 { font-size: 1.6rem !important; font-weight: 600 !important; }
[data-testid="stSidebar"] [data-testid="stRadio"], [data-testid="stSidebar"] [data-testid="stRadioGroup"],
[data-testid="stSidebar"] [data-testid="stRadioGroup"] > div { width: 100% !important; gap: 0 !important; }
[data-testid="stSidebar"] [data-testid="stRadioOption"] { display: flex; align-items: center; min-height: 2.9rem; width: 100% !important;
  margin: 0 !important; padding: 0 0.5rem 0 0.75rem !important; border-left: 0.25rem solid transparent; box-sizing: border-box; }
[data-testid="stSidebar"] [data-testid="stRadioOption"] > div > div:first-child:not([data-testid]) { display: none !important; }
[data-testid="stSidebar"] [data-testid="stRadioOption"] p { font-size: 1.15rem; font-weight: 500; color: var(--bms-gray-70);
  white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
[data-testid="stSidebar"] [data-testid="stRadioOption"]:hover { background: #e8e8e8; }
[data-testid="stSidebar"] [data-testid="stRadioOption"][data-selected="true"] { background: var(--bms-gray-20); border-left-color: var(--bms-blue); }
[data-testid="stSidebar"] [data-testid="stRadioOption"][data-selected="true"] p { color: var(--bms-gray-100); font-weight: 700; }
[data-testid="stSidebar"] [data-testid="stMarkdownContainer"] p > strong:first-child { display: block; font-size: 0.8rem;
  font-weight: 600; color: var(--bms-gray-70); }

/* page 1: the four settings of the pack as tiles with a large value, and the line under them as a tag */
.st-key-pack_ns, .st-key-pack_np, .st-key-pack_temperature, .st-key-pack_soc_base {
  background: var(--bms-gray-10); border-top: 0.25rem solid var(--bms-blue); padding: 0.875rem 1rem 1.125rem; }
.st-key-pack_ns [data-testid="stWidgetLabel"], .st-key-pack_np [data-testid="stWidgetLabel"],
.st-key-pack_temperature [data-testid="stWidgetLabel"], .st-key-pack_soc_base [data-testid="stWidgetLabel"] {
  height: 3.2rem; min-height: 0; margin-bottom: 0.5rem; align-items: flex-start; }
.st-key-pack_ns [data-testid="stWidgetLabel"] p, .st-key-pack_np [data-testid="stWidgetLabel"] p,
.st-key-pack_temperature [data-testid="stWidgetLabel"] p, .st-key-pack_soc_base [data-testid="stWidgetLabel"] p {
  font-size: 1rem; line-height: 1.45; font-weight: 600; color: var(--bms-gray-100); }
.st-key-pack_ns [data-testid="stNumberInputContainer"], .st-key-pack_np [data-testid="stNumberInputContainer"],
.st-key-pack_temperature [data-testid="stNumberInputContainer"], .st-key-pack_soc_base [data-testid="stNumberInputContainer"] {
  background: #ffffff !important; height: 4rem !important; }
.st-key-pack_ns input, .st-key-pack_np input, .st-key-pack_temperature input, .st-key-pack_soc_base input {
  font-size: 2.3rem !important; font-weight: 600 !important; color: var(--bms-gray-100); height: 4rem !important;
  padding: 0 0 0 0.75rem !important; }
.st-key-pack_ns button, .st-key-pack_np button, .st-key-pack_temperature button, .st-key-pack_soc_base button {
  height: 4rem !important; width: 2rem !important; min-width: 2rem !important; padding: 0 !important; }
.st-key-pack_line [data-testid="stCaptionContainer"] p { display: inline-block; background: var(--bms-gray-20);
  color: var(--bms-gray-100); border-radius: 999px; padding: 0.3rem 1rem; font-size: 0.95rem; font-weight: 500; }
[data-testid="stHorizontalBlock"]:has(.st-key-pack_seed) [data-testid="stWidgetLabel"] { height: 3rem; min-height: 0;
  align-items: flex-end; }

/* page 5, the live view: its bar, Stop in red, and the buttons of the fault switches on one line at the foot of the strip */
.st-key-live_bar h3 { border-top: none; padding-top: 0 !important; margin-top: 0; }
[class*="st-key-live_stop_"] button:not(:disabled) { background: var(--bms-red) !important; border-color: var(--bms-red) !important; }
[class*="st-key-live_stop_"] button:hover:not(:disabled) { background: var(--bms-red-hover) !important; border-color: var(--bms-red-hover) !important; }
.st-key-live_strip [data-testid="stHorizontalBlock"] { align-items: stretch !important; }
.st-key-live_strip [data-testid="stColumn"] > [data-testid="stVerticalBlock"] { height: 100%; }
.st-key-live_strip [data-testid="stColumn"] [data-testid="stElementContainer"]:last-child { margin-top: auto; }
</style>"""

#: The switch "Large text" under the menu of the left panel (asked for by the lead on 2026-12-03: the text of the app is
#: too small for a room). Every size of the app is in rem, and so is every size of APP_STYLE: a larger root font scales
#: the text, the fields, the distances and the left panel together. The charts, the tables and the circuit picture keep
#: their own sizes (the picture fills its width). ``?text=large`` in the address keeps the switch on over a reload.
LARGE_STYLE = "<style>html { font-size: 22px !important; }</style>"
LARGE_KEY = "ui_large_text"         # session entry and key of the switch (written as a text where the switch is drawn)
LARGE_PARAM = "text"                # the query parameter that keeps it: ?text=large


def _large_text_switch() -> bool:
    """The switch "Large text" in the left panel, under the menu of the pages; whether it is on. It starts as the address
    says (``?text=large``) and writes itself into the address, so a reload of the page keeps it."""
    s = st.session_state
    if LARGE_KEY not in s:
        s[LARGE_KEY] = st.query_params.get(LARGE_PARAM) == "large"
    on = bool(st.sidebar.toggle("Large text", key="ui_large_text",
                                help="For a room: the text, the fields and the left panel get larger, on every page."))
    try:
        if on and st.query_params.get(LARGE_PARAM) != "large":
            st.query_params[LARGE_PARAM] = "large"
        elif not on and LARGE_PARAM in st.query_params:
            del st.query_params[LARGE_PARAM]
    except Exception:  # noqa: BLE001 - the address is a convenience: the switch works without it
        pass
    return on


def _part_line(line: str) -> str:
    """A line for the head of a part, as plain text on one line: a name that a person typed or that a file carries
    (who approved, a gauge export) must not end the grey text of the head, start a piece of code or a formula in it,
    or make a word of it bold."""
    plain = " ".join(str(line or "").split()).replace("[", "(").replace("]", ")").replace("`", "'")
    return re.sub(r"([\\*_~$])", r"\\\1", plain)


def _part(title: str, line: str, key: str, *, opened: bool = True):
    """One part of page ② or ③ behind a fold (asked for by the lead on 2026-12-02: a part that is done is folded away,
    so that the page shows what is still to do). The head is the dark bar of the part, with one line that says where
    the part stands. Unlike the other folds of the app (_fold), a part stays as the person left it for the whole
    session, also after a look at another page: Streamlit forgets the state of a fold that a run did not draw, so it
    is kept in the session (PARTS_OPEN) and handed to the fold when it is drawn again. Everything inside is created
    and runs as before, open or closed. The keys start with "fold_part_": the mechanism that keeps the values of
    widgets leaves the folds alone (KEPT_NEVER)."""
    kept = st.session_state.setdefault(PARTS_OPEN, {})
    box = st.expander(_fold_label(title, _part_line(line)), expanded=bool(kept.get(key, opened)), key=key, on_change="rerun")
    kept[key] = bool(box.open)
    return box


def _soc_start(p: dict) -> None:
    """The values the state of charge of page ① starts from; a pack of an older session gets them from its list."""
    if not isinstance(p.get("soc_set"), dict):          # a pack of an older session: its values become the groups' own
        p["soc_set"] = dict(enumerate(_group_socs(p["initial_soc"], int(p["ns"]))))
        p.setdefault("soc_base", float(p["initial_soc"][0]) if p.get("initial_soc") else 0.5)
        p.setdefault("soc_spread_mv", SOC_SPREAD_MV)
        p.setdefault("soc_seed", 1)


def _soc_line(p: dict) -> str:
    """The states of charge in use, in one line: for the title of their fold."""
    soc = [100.0 * float(x) for x in _soc_values(p)]
    if len(soc) <= 6:
        return " · ".join(f"G{k + 1} {x:.3g} %" for k, x in enumerate(soc))
    return f"{min(soc):.3g} % to {max(soc):.3g} % over the {len(soc)} groups"


def _soc_table(p: dict) -> None:
    """Page ①: the state of charge of each series group. The value of the pack (the first row of the page) and a random
    difference between the groups fill a value for every group; a group can have a value of its own (Override). Every
    value is shown with the rested cell voltage it stands for. The values in use go to every closed-loop run of the
    app (_soc_values)."""
    st.caption("The page shows the rested cell voltage a state of charge stands for (the OCV of the stage, with the "
               "hysteresis state of the cell model). The groups of a real pack differ by some tens of millivolts, so every "
               "group gets the value of the pack with a random difference of at most the given millivolts; the same seed "
               "gives the same pack. A group with Override has the value you enter.")
    c2, c3 = st.columns(2)
    p["soc_spread_mv"] = c2.number_input("Difference between the groups ± [mV]", 0.0, 200.0, float(p["soc_spread_mv"]), step=5.0,
                                         key="pack_soc_spread", help="0: every group without Override starts at the value of "
                                                                     "the pack. The difference is one of rested voltage; the "
                                                                     "page turns it into a state of charge with the OCV curve.")
    p["soc_seed"] = c3.number_input("Seed of the difference", 0, 10_000, int(p["soc_seed"]), key="pack_soc_seed")
    ns = int(p["ns"])
    filled = _filled_socs(p)
    own = p["soc_set"]
    widths = [0.8, 1.5, 1.5, 1.2, 2.0, 1.6]
    head = st.columns(widths)
    for col, text in zip(head, ("Group", "From the pack value: SOC [%]", "rested voltage [V]", "Override", "Your SOC [%]",
                                "In use: rested voltage [V]")):
        col.markdown(f"**{text}**")
    for k in range(ns):
        row = st.columns(widths)
        row[0].markdown(f"G{k + 1}")
        row[1].markdown(f"{100.0 * filled[k]:.2f}")
        row[2].markdown(f"{_rest_voltage(p, filled[k]):.3f}")
        on = row[3].checkbox("override", value=k in own, key=f"pack_soc_override_{k}")
        if on:
            start = 100.0 * float(own.get(k, filled[k]))
            own[k] = row[4].number_input(f"SOC of group {k + 1} [%]", 0.0, 100.0, start, step=0.5, key=f"pack_soc_value_{k}",
                                         label_visibility="collapsed") / 100.0
        else:
            own.pop(k, None)
        row[5].markdown(f"**{_rest_voltage(p, own.get(k, filled[k])):.3f}**")
    values = _soc_values(p)
    p["initial_soc"] = list(values)
    volts = [_rest_voltage(p, s) for s in values]
    st.caption(f"In use: {', '.join(f'G{k + 1} {100.0 * s:g} %' for k, s in enumerate(values))}. Rested pack voltage "
               f"{sum(volts):.3f} V; highest group minus lowest group {1000.0 * (max(volts) - min(volts)):.0f} mV. The cells "
               "of one group are in parallel and start at the same value; what differs between them is their capacity and "
               "resistance (Differences between the cells).")


PACK_FOLLOWS_HELP = ("The DUT thresholds follow Np and the temperature: changing either re-derives them from the requirement "
                     "set (page ③), and runs are blocked when no trip requirement of a channel applies (the M50T over-current "
                     "requirements are written for one Np).")


def _cells_line(pack: dict) -> str:
    """How far the cells of the pack differ in capacity, in one line: for the title of the fold with their table."""
    values = [float(v) for row in _deviation_matrices(pack)["capacity_pct"] for v in row]
    if not values or (min(values) == 0.0 and max(values) == 0.0):
        return "capacity of every cell as the cell model has it"
    return f"capacity of each cell {min(values):+.2f} to {max(values):+.2f} %"


def _layout_file_line() -> str:
    """The layout file page ① has read, in one line: for the title of its fold."""
    upload = st.session_state.get("pack_layout_upload") or {}
    names = [part["file"] for part in (upload.get("layout"), upload.get("network")) if part]
    return ", ".join(names) if names else "none"


def page_pack() -> None:
    """Page ①. What a person sets most often stands open: the size of the pack, its temperature and state of charge,
    how far its cells differ, and the heat model. The rest stands behind folds that say in one line what is set
    (the feedback of 2026-11-28: too much text and too many inputs at once). Every input of before is there, with its
    key and its meaning; the parts are filled in the order in which one needs the other, not from top to bottom."""
    st.header("① Pack & cell")
    p = st.session_state.pack
    folds: list = []                    # (the function that gives the line of a fold, the line its title shows)
    s_top, s_cells, s_heat, s_file, s_soc, s_fets, s_model = (st.container() for _ in range(7))

    # every input has a key: without one, the widget's identity changes with its default (the pack value), and the next
    # change of the same input would be dropped. The pack dict stays the store (keyed widget state ends with the page).
    _soc_start(p)
    with s_top:
        c1, c2, c3, c4 = st.columns(4)
        p["ns"] = c1.number_input("Ns (series groups)", 1, 16, int(p["ns"]), key="pack_ns")
        p["np"] = c2.number_input("Np (parallel cells)", 1, 8, int(p["np"]), key="pack_np", help=PACK_FOLLOWS_HELP)
        p["temperature_c"] = c3.number_input("Cell temperature [°C]", -40.0, 80.0, float(p["temperature_c"]), step=1.0,
                                             key="pack_temperature", help=PACK_FOLLOWS_HELP)
        p["soc_base"] = c4.number_input("State of charge of the pack [%]", 0.0, 100.0, 100.0 * float(p["soc_base"]), step=1.0,
                                        key="pack_soc_base") / 100.0

    with s_model:                       # the stage of the cell model: it gives the capacity and the rested voltages
        shown = f"LG M50T, stage {p['cell_stage']}"
        folds.append((lambda: f"LG M50T, stage {p['cell_stage']}", shown))
        model = _fold("Cell model", shown, "fold_pack_model")
        with model:
            st.caption("LG INR21700-M50T cell: S0 = datasheet baseline, S1, S2, ... = stages identified on public M50T data "
                       "(one engine/plant/m50t_<stage>.json each). Ns x Np pack with per-cell deviations and per-group initial "
                       "SOC; temperature is a fixed input (decision ②) unless the heat model is on.")
            stages = available_stages()
            current = p["cell_stage"] if p["cell_stage"] in stages else default_stage()
            p["cell_stage"] = st.selectbox("Cell parameter stage", stages, index=stages.index(current), key="pack_stage",
                                           help="S0 plus every stage with an engine/plant/m50t_<stage>.json file (default: the "
                                                "shipped stage of engine/plant/shipped_stage.json, fallback S3)")
            stage_plant = load_stage_plant(p["cell_stage"], temperature_c=float(p["temperature_c"]))
            shipped = shipped_stage()
            ship_txt = (f" Shipped stage: {shipped['stage']} ({shipped.get('rule', '')})." if shipped else "")
            st.caption(f"Stage {p['cell_stage']}: {stage_plant.capacity_ah:.3f} Ah per cell ({stage_plant.source}); "
                       f"{validity_text(stage_plant.validity)}. A run is inside only when every plant sample is in a validated "
                       "SOC bin with its per-cell C-rate in that bin's range; outside it only the plant-dependent outcome "
                       "bounds become INCONCLUSIVE, trip verdicts are not gated." + ship_txt)
            _hysteresis_input(p, stage_plant)
    s_top.container(key="pack_line").caption(f"{int(p['ns'])}S{int(p['np'])}P · LG M50T cell model, stage {p['cell_stage']} · "
                                             f"{stage_plant.capacity_ah:.2f} Ah per cell")

    with s_cells:
        st.subheader("Differences between the cells")
        c1, c2, c3, c4, c5 = st.columns(5)
        p["seed"] = c1.number_input("Deviation seed", 0, 10_000, int(p["seed"]), key="pack_seed")
        p["capacity_spread_pct"] = c2.number_input("Capacity spread σ [%]", 0.0, 10.0, float(p["capacity_spread_pct"]), step=0.5,
                                                   key="pack_capacity_spread")
        p["r0_spread_pct"] = c3.number_input("R0 spread σ [%]", 0.0, 20.0, float(p["r0_spread_pct"]), step=0.5, key="pack_r0_spread")
        p["rc_spread_pct"] = c4.number_input("RC resistance spread σ [%]", 0.0, 20.0, float(p.get("rc_spread_pct", 0.0)), step=0.5,
                                             key="pack_rc_spread")
        p["tau_spread_pct"] = c5.number_input("RC time constant spread σ [%]", 0.0, 20.0, float(p.get("tau_spread_pct", 0.0)), step=0.5,
                                              key="pack_tau_spread")
        shown = _cells_line(p)          # after its inputs: this line is never behind
        cells = _fold("The cells this gives", shown, "fold_pack_cells")

    with s_heat:
        sensors = _thermal_inputs(p, folds)
    with s_file:
        shown = _layout_file_line()
        folds.append((_layout_file_line, shown))
        with _fold("Layout file of the pack repository", shown, "fold_pack_file"):
            _layout_file_section(p)
    with sensors if sensors is not None else s_heat:
        _sensor_inputs(p)

    with s_soc:
        shown = _soc_line(p)
        folds.append((lambda: _soc_line(p), shown))
        with _fold("State of charge of each group", shown, "fold_pack_soc"):
            _soc_table(p)
    with s_fets:
        shown = _start_line(p)
        folds.append((lambda: _start_line(p), shown))
        with _fold("FETs at the start", shown, "fold_pack_fets"):
            _start_state_input(p)
    # (the fold "Body diodes and regeneration" stood here until 2026-11-29: it is on page ⑤ now, where a run is started)

    sec = _pack_section(p)
    with model:
        st.markdown("**Model of the closed-loop runs**")
        title, detail = _plant_model_text(p["cell_stage"], sec.get("thermal"))
        st.info(f"**{title}.** {detail} Choose with Heat model above; Tier A runs use no plant model.")
    with cells:
        st.markdown("**Resulting pack section (used by every Tier B run)**")
        st.dataframe(pd.DataFrame(sec["deviation"]["capacity_pct"], index=[f"group {k+1}" for k in range(sec["ns"])],
                                  columns=[f"cell {j+1} cap %" for j in range(sec["np"])]), width="stretch")
        st.json({k: v for k, v in sec.items() if k != "deviation"}, expanded=False)
    _stale_folds(folds)


def _builtin_firmware(choice: str) -> None:
    d = DUT_CHOICES[choice]
    desc = json.loads(d["desc"].read_text(encoding="utf-8"))
    if desc.get("measurement_resolution"):
        from bms_core.evidence.suite import resolution_text
        st.caption(f"This firmware reads its inputs in steps of {resolution_text(desc['measurement_resolution'])} (the "
                   "measurement_resolution of its descriptor). A Tier A suite reports a FAIL these steps explain, a value "
                   "the firmware cannot tell apart from a threshold, as INCONCLUSIVE with BELOW_RESOLUTION; every PASS "
                   "and every other FAIL stays as it is.")
    missing = [s for s in desc["sources"] if not (ROOT / s).exists()]
    dll = Path(d["dll"])
    judged, code, why = _tier_a_precheck(dll)
    record_file = dll.parent / "build_record.json"
    rec = None                      # None: no build record next to the DLL
    if record_file.is_file():
        try:
            rec = json.loads(record_file.read_text(encoding="utf-8-sig"))
        except (OSError, ValueError):
            rec = {}
    c1, c2, c3 = st.columns(3)
    c1.metric("sources present", "yes" if not missing else f"no ({len(missing)} missing)")
    c2.metric("Tier A DLL", "judged" if judged else f"INCONCLUSIVE ({code})")
    c3.metric("Tier A DLL sha256", _sha256_file(dll)[:12] if judged else "—")
    if judged:
        if rec is None:
            iface = ("not checked: without a build record nothing shows that the entry signature was checked against the "
                     "contract header or the export found; build again with the button below to get both")
        elif rec.get("status") == "ok":
            iface = "build record: status ok, entry signature checked against the contract header and export found"
        else:
            iface = ("build record of the older build script: no interface status recorded; build again with the button "
                     "below to check the signature and the export")
        st.caption(f"{_rel(dll)}: {why}. Interface: {iface}. The page searches no source text.")
    else:
        st.warning(f"A Tier A suite of this DUT is recorded with every scenario INCONCLUSIVE ({code}), never PASS or FAIL: "
                   f"{why}. Build the built-in DLLs again with the button below.")
    st.code("\n".join(desc["sources"] + ["include: " + i for i in desc["include_dirs"]]), language="text")
    allowed, not_here = _host_actions()
    if APP_TOOLCHAIN == "clang":
        _build_examples_clang(allowed, not_here)
        return
    if st.button("Build the built-in DUT DLLs (tools/build_dut_dll.ps1, MSVC)", disabled=not allowed,
                 help=None if allowed else not_here[:1].upper() + not_here[1:]):
        if not allowed:
            st.error(f"Not built: {not_here}.")
            return
        with st.spinner("building..."):
            r = subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(ROOT / "tools" / "build_dut_dll.ps1")],
                               capture_output=True, text=True, encoding="utf-8", errors="replace", cwd=ROOT, timeout=600)
        st.code((r.stdout + r.stderr)[-3000:], language="text")
        st.success("built") if r.returncode == 0 else st.error(f"build failed (exit {r.returncode})")


def _build_examples_clang(allowed: bool, not_here: str) -> None:
    """Page ② with APP_TOOLCHAIN "clang": the built-in examples built with the bundled clang of llvm-mingw
    (bms_core.dut_build_clang.build_example), every DLL with its build record under build/clang/<target>."""
    if not st.button("Build the example DLLs with the bundled clang (llvm-mingw)", disabled=not allowed,
                     help=None if allowed else not_here[:1].upper() + not_here[1:]):
        return
    if not allowed:
        st.error(f"Not built: {not_here}.")
        return
    from bms_core.dut_build_clang import EXAMPLES, build_example
    lines, failed = [], 0
    with st.spinner("building with clang..."):
        for target in EXAMPLES:
            try:
                r = build_example(target)
                status, why = str(r.status), str(r.reason or "")
            except Exception as e:  # noqa: BLE001 - a builder that stops is shown as the build problem of that example
                status, why = "build_failed", f"{type(e).__name__}: {e}"
            failed += status != "ok"
            lines.append(f"{target}: {status}" + (f" ({why})" if status != "ok" and why else ""))
    st.code("\n".join(lines), language="text")
    st.success("built") if not failed else st.error(f"{failed} of {len(lines)} example(s) not built")


def _internal_state_note(build_record: dict | None, where: str) -> str | None:
    """The note for firmware that keeps state in static or global variables (bms_core.dut_build.internal_state_note),
    or None. ``where``: "build", "host" (a Tier A result), "closed_loop" or "closed_loop_reset" (a Tier B result
    without and with the reset call of the engine; bms_core.dut_build.closed_loop_note_where)."""
    from bms_core.dut_build import internal_state_note
    return internal_state_note((build_record or {}).get("internal_state"), where=where)


def _show_build(b: dict) -> None:
    status = b["status"]
    code = b.get("reason_code") or DUT_REASON.get(status, "DUT_BUILD_FAILED")
    if status == "ok":
        st.success(f"Build ok: compiled with the contract header forced in (/FI {INTERFACE_HEADER}, /W4 /WX) and `{ENTRY}` "
                   f"exported. Tier A runs use {_rel(b['dll']) if b.get('dll') else '(no DLL path)'}; closed-loop runs use "
                   "this descriptor (Simulink compiles the same sources with its own settings).")
        note = _internal_state_note(b.get("record"), "build")
        if note:
            st.warning(note)
        from bms_core.dut_build import warn_only_note
        note = warn_only_note(b.get("record"))      # firmware with a drafted adapter: its own files as they are
        if note:
            st.info(note)
    else:
        title, reason, advice, _tier_b = _build_failure(b)
        st.error(f"{title}: {reason}. Runs of this firmware are INCONCLUSIVE ({code}), never PASS or FAIL, until it builds: "
                 f"{advice}.")
    build, iface = BUILD_STEPS.get(status, ("unknown", "unknown"))
    st.table(pd.DataFrame([
        {"check": "build: compile with /FI bms_dut_v2.h /W4 /WX, link with tools/bms_dut_v2.def", "result": build},
        {"check": f"interface: `{ENTRY}` signature checked against {INTERFACE_HEADER} and exported after linking",
         "result": iface}]).set_index("check"))
    rec = b.get("record") or {}
    facts = []
    if isinstance(rec.get("compiler"), dict):
        facts.append(f"cl {rec['compiler'].get('version') or rec['compiler'].get('path') or ''}".strip())
    if rec.get("flags"):
        facts.append(f"flags {' '.join(rec['flags']) if isinstance(rec['flags'], list) else rec['flags']}")
    if isinstance(rec.get("dll"), dict) and rec["dll"].get("sha256"):
        facts.append(f"DLL sha256 {str(rec['dll']['sha256'])[:12]}")
    if b.get("record_path"):
        facts.append(f"record {_rel(b['record_path'])}")
    if facts:
        st.caption(" · ".join(facts))
    hashed = [{"kind": kind, "path": x.get("path"), "sha256": x.get("sha256")}
              for kind in ("sources", "headers", "included_headers") for x in (rec.get(kind) or []) if isinstance(x, dict)]
    if isinstance(rec.get("interface"), dict) and rec["interface"].get("header"):
        hashed.append({"kind": "interface", "path": rec["interface"]["header"], "sha256": rec["interface"].get("sha256")})
    if hashed:
        with st.expander(f"Hashed inputs of the build record ({len(hashed)})"):
            st.dataframe(pd.DataFrame(hashed), hide_index=True, width="stretch")
    log_tail = b.get("log_tail") or ""
    # the one-line reason above is English; the tool output is MSVC's own text, in the display language of Windows
    # (Korean on the demo laptop), so it stays folded
    own_language = any(ord(ch) > 127 for ch in log_tail)
    with st.expander("Compiler and linker output (last lines" + ("; MSVC's own text, in the language of Windows)" if own_language
                                                                   else ")"), expanded=False):
        st.code(log_tail or "(no output)", language="text")
    if status == "ok":
        desc_file = Path(b["build_dir"]) / "descriptor.json"
        st.caption("Same DUT from the command line: `py -3.12 -m bms_core suite <scenario folder> --reqset <set> --dut-params "
                   f"<params> --dll {_rel(b['dll']) if b.get('dll') else '<dll>'}` (Tier A) and `py -3.12 -m bms_core run-b "
                   f"<scenario> --reqset <set> --dut-desc {_rel(desc_file)}` (closed loop).")


#: page ②, team firmware: the four parts a person goes through, as (number, title, what it is about)
FW_SECTIONS = (("1", "Structure", "which electronics the firmware runs in"),
               ("2", "Host MCU", "what your firmware asks of the MCU library"),
               ("3", "IC", "what your firmware and the gauge IC or AFE say to each other"),
               ("4", "Check and build", "the draft of the adapter, your approval and the builds"))
#: the fields of the form of part 3: key of bms_core.adapter_intake.FORM_FIELDS -> (label, an example of an answer)
FW_FORM_LABELS = {
    "bus_address": ("Bus address of the IC", "for example 0x0B"),
    "chg_state": ("CHG FET state: where the firmware reads it (command and bit)", "for example command 0x54, bit 2"),
    "dsg_state": ("DSG FET state: where the firmware reads it (command and bit)", "for example command 0x54, bit 1"),
    "chg_switch": ("How the firmware switches the CHG FET (command and bit, or the pin of the MCU)", "for example pin PB3"),
    "dsg_switch": ("How the firmware switches the DSG FET (command and bit, or the pin of the MCU)", "for example pin PB4"),
    "all_off": ("Command that turns every FET off", "for example 0x0010 written to command 0x00"),
    "all_off_then": ("What the IC does after that command, and when", "for example FETs off after 10 s, the IC off after 20 s"),
}
FW_SORT_SHOWN = 8          # library functions that no name rule placed: so many get a field of their own
FW_NAMES_SHOWN = 6         # function names a row of the table of part 2 shows before it says "and n more"


#: where the four parts stand before anything is chosen or attached (the heads of their folds say it)
FW_STATES_START = {"1": "choose one of the two", "2": "attach the firmware", "3": "waits for the firmware",
                   "4": "waits for the firmware"}
FW_ATTACH_SAID = "fw_attach_said"   # session entry: what a copy said in a run after which the page ran once more
#: Part 3 of a copy that the platform's tables take (2026-12-02; the lead asked whether the part means anything then).
#: The draft from the tables reads nothing of part 3: its form, its notes and its documents go to a draft by a
#: language model only. For such a copy the head of the part says so, the first line inside says why, and the part
#: starts folded. It is a fold of its own, so that it starts as this state of the page asks whatever the fold of the
#: other state was left as.
FW_IC_FOR_A_MODEL = "for a draft by a language model only"
FW_IC_NOT_READ = ("The draft from the platform's tables (part 4) does not read this part: the virtual gauge of the "
                  "platform answers your firmware's own bus calls as they are. Fill it for a draft by a language model: a "
                  "gauge IC of another family, or an AFE.")
FW_IC_TABLES_KEY = "fold_part_fw_3_tables"


def _tables_take(fw: dict) -> bool:
    """Whether the platform's tables take the copy as far as its MCU library goes: a table stands in for the vendor
    headers of the copy, the copy has the start-up and the loop that a draft from the tables runs, and every library
    function it calls has a row (_slot_analysis, made once per copy; the simulation slots of part 4 show it). The
    draft from the tables then needs the board logic of part 4 and nothing of part 3."""
    with st.spinner("reading the copy with the bundled clang..."):
        analysis = _slot_analysis(fw)
    return bool(analysis.get("sdk")) and bool(analysis.get("entry")) and not analysis.get("red")


def _fw_part(number: str, shown: dict, *, key: str = "", opened: bool = True):
    """One of the four parts of the team firmware page behind its fold (_part): the head is the bar of the part with
    where the part stands (``shown``, the states of the run before: the head is drawn before the part runs), and the
    first line inside says what the part is about. Its text is fixed text of this file and the state of the part.
    ``key`` and ``opened`` give the part a fold of its own for a state of the page in which it starts otherwise
    (FW_IC_TABLES_KEY)."""
    title, said = next((t, s) for n, t, s in FW_SECTIONS if n == number)
    box = _part(f"{number} · {title}", shown.get(number, ""), key or f"fold_part_fw_{number}", opened=opened)
    box.caption(said[0].upper() + said[1:] + ".")
    return box


def _fw_parts_said(form: dict, states: dict, shown: dict, attach_said) -> None:
    """At the end of the team firmware page. The head of a part is drawn before the part runs, so it says where the
    part stood in the run before. When a head no longer says where its part stands, the page runs once more, and what
    a copy said in this run is kept for that run. Once more and no further: heads that still differ in that run wait
    for the next run a person causes, so that a head can never keep the page running."""
    again = form.pop("heads_again", False)
    form["states"] = dict(states)
    if states != shown and not again:
        form["heads_again"] = True
        if attach_said:
            st.session_state[FW_ATTACH_SAID] = attach_said
        st.rerun()


def _fw_scan(fw: dict) -> dict:
    """The scan by name of an attached copy (bms_core.adapter_intake.library_scan), made once per copy and kept with it
    for the session: {"scan", "error"} (never raises). The files are read as text; a byte that is no UTF-8 is replaced,
    which does not touch a name."""
    if "scan" not in fw:
        try:
            from bms_core.adapter_intake import library_scan
            src = Path(fw["src"])
            fw["scan"] = {"scan": library_scan({f["path"]: (src / f["path"]).read_text(encoding="utf-8", errors="replace")
                                                for f in fw["files"]}), "error": ""}
        except Exception as e:  # noqa: BLE001 - the scan is an aid: whatever stops it is said, and nothing depends on it
            fw["scan"] = {"scan": None, "error": f"{type(e).__name__}: {e}"}
    return fw["scan"]


def _names_text(functions: list) -> str:
    """The names of a row of the table of part 2, with how often each is called."""
    shown = [f"`{f['name']}`" + (f" ×{f['calls']}" if f["calls"] > 1 else "") for f in functions[:FW_NAMES_SHOWN]]
    return ", ".join(shown) + (f" and {len(functions) - FW_NAMES_SHOWN} more" if len(functions) > FW_NAMES_SHOWN else "")


def _md_table(header: list, rows: list) -> str:
    """A table as markdown text (the tables of part 2: plain text of names and counts, drawn without a grid widget)."""
    def cell(x) -> str:
        return str(x).replace("|", "\\|").replace("\n", " ")
    return "\n".join(["| " + " | ".join(header) + " |", "|" + "---|" * len(header)]
                     + ["| " + " | ".join(cell(c) for c in row) + " |" for row in rows])


def _mcu_panel(fw: dict, form: dict) -> tuple[dict, str]:
    """Part 2 below the intake: the vendor library the copy names, when the firmware runs, and the library functions it
    calls, sorted by their names into the operations of a host MCU adapter (bms_core.adapter_intake). Returns
    ({library function: the operation a person chose for it}, where the part stands)."""
    from bms_core import adapter_intake as intake
    res = _fw_scan(fw)
    period = 1000.0 * float(_reqset().ts_s)
    scan = res["scan"]
    if not scan:
        st.warning(f"The scan of the copied sources stopped ({res['error']}). Nothing depends on it: the draft reads the "
                   "sources itself.")
        st.markdown(f"**When it runs:** one call of the contract entry is one control period of {period:g} ms (the tick of "
                    "the requirement set, page ③).")
        return {}, "the scan of the sources stopped"
    libs = scan["libraries"]
    if libs:
        found = "; ".join(f"{lib['name']} (from " + ", ".join(f"`{h}`" for h in lib["headers"][:3])
                          + (f" and {len(lib['headers']) - 3} more" if len(lib["headers"]) > 3 else "") + ")" for lib in libs)
    elif scan["missing_headers"]:
        found = ("not recognised. The copy names headers it does not hold: "
                 + ", ".join(f"`{h}`" for h in scan["missing_headers"][:6])
                 + (f" and {len(scan['missing_headers']) - 6} more" if len(scan["missing_headers"]) > 6 else ""))
    else:
        found = "none named: the copy holds every header it includes"
    st.markdown(f"**Library found:** {found}")
    sched = scan["schedule"]
    if not sched["main"]:
        runs = "The copy defines no `main()`."
    elif sched["loop_found"]:
        runs = (f"`main()` ({sched['main']}) calls " + (", ".join(f"`{n}()`" for n in sched["start"]) or "nothing")
                + " before its loop and " + (", ".join(f"`{n}()`" for n in sched["loop"]) or "nothing") + " in it.")
    else:
        runs = (f"`main()` ({sched['main']}) has no endless loop the scan knows; it calls "
                + (", ".join(f"`{n}()`" for n in sched["start"]) or "nothing") + ".")
    st.markdown(f"**When it runs:** one call of the contract entry is one control period of {period:g} ms (the tick of the "
                f"requirement set, page ③). {runs}")
    rows, n_sorted, unsorted = [], 0, []
    for o in scan["operations"]:
        fns = o["functions"]
        if o["operation"] == intake.NOT_SORTED:
            unsorted = [f["name"] for f in fns]
            state = f"{len(fns)} to sort" if fns else "none"
        elif o["operation"] == intake.NO_EFFECT:
            state = "listed" if fns else "none"
            n_sorted += len(fns)
        else:
            state = "found" if fns else "not used"
            n_sorted += len(fns)
        # no-break spaces: the two narrow columns keep each of their cells on one line
        rows.append([f"**{o['operation']}**".replace(" ", chr(0xA0)), _names_text(fns) if fns else "—",
                     state.replace(" ", chr(0xA0))])
    st.markdown(_md_table(["Operation", "Found in your firmware", "State"], rows))
    st.caption(f"A scan by name of the {scan['files']} copied file(s), made without a language model: the functions that are "
               "called inside a function body and that the copy does not define, sorted by what their names say. It reads "
               "no vendor header and compiles nothing, so a row can be wrong, and a name it cannot place is left to you. "
               "\"Event\" also lists the interrupt handlers and library callbacks the copy defines. \"No effect\" is "
               "set-up, clocks, power modes, watchdogs, USB and LIN. CAN and UART functions are \"Bus (CAN, serial)\": "
               "the platform parts sim_can and sim_serial take them. The draft of the adapter does not use this table; "
               "it reads the sources itself.")
    if scan["c_library"]:
        st.caption("Also called, and provided by the compiler of this PC (C library): "
                   + ", ".join(f"`{n}`" for n in scan["c_library"][:12])
                   + (f" and {len(scan['c_library']) - 12} more" if len(scan["c_library"]) > 12 else "") + ".")
    every = [[f"`{f['name']}`", o["operation"], f["calls"] or "defined here", ", ".join(f["where"]), f["why"]]
             for o in scan["operations"] for f in o["functions"]]
    if every:
        with st.expander(f"Every function of the table with its places ({len(every)})"):
            st.markdown(_md_table(["Function", "Operation", "Calls", "First places", "What the name says"], every))
    chosen: dict = {}
    if unsorted:
        sha12 = fw["content_sha256"][:12]
        kept = form.setdefault("sorted", {}).setdefault(sha12, {})
        with st.expander(f"Not sorted: {len(unsorted)} function(s). Say what they are", expanded=True):
            for name in unsorted[:FW_SORT_SHOWN]:
                options = ["not sorted"] + list(intake.SORT_CHOICES)
                cur = kept.get(name, "not sorted")
                pick = st.selectbox(f"`{name}` is", options, index=options.index(cur) if cur in options else 0,
                                    key=f"fw_sort_{sha12}_{name}")
                kept[name] = pick
                if pick != "not sorted":
                    chosen[name] = pick
            if len(unsorted) > FW_SORT_SHOWN:
                st.caption(f"{len(unsorted) - FW_SORT_SHOWN} more are in the list of every function above; write what they "
                           "are into the notes of part 3.")
            st.caption("What you choose here goes into the notes the draft is asked with, one line per function.")
    return chosen, (f"{n_sorted} library function(s) sorted by name" + (f", {len(unsorted) - len(chosen)} not sorted" if unsorted else ""))


def _ic_form(form: dict, structure: str | None) -> tuple[dict, list | None, str]:
    """Part 3, the form: what the firmware and the IC say to each other, in a few fields instead of sentences
    (bms_core.adapter_intake.FORM_FIELDS). Returns (the answers, the protections the IC runs or None without a
    structure, where the part stands). Nothing is asked before a structure is chosen in part 1."""
    from bms_core import adapter_intake as intake
    if not structure:
        st.caption("Choose the structure in part 1. This part then asks, in a few fields, what the firmware and the IC say "
                   "to each other, and each filled field becomes one line of the notes the draft is asked with. Until "
                   "then the draft is asked with what you type below, as before.")
        return {}, None, "choose the structure first"
    ns = int(st.session_state.pack["ns"])
    st.markdown(f"**Cells in series:** {ns} (the pack of page ①; not asked again)")
    answers = form.setdefault("answers", {})
    asked = [key for key, (_line, by) in intake.FORM_FIELDS.items() if structure in by]
    for key in asked:
        label, example = FW_FORM_LABELS[key]
        answers[key] = st.text_input(label, value=str(answers.get(key, "")), key=f"fw_form_{key}", placeholder=example)
    kept = form.setdefault("ic_protections", {})
    chosen = st.multiselect("Protections the IC runs by itself (the firmware runs the others)", list(intake.PROTECTIONS),
                            default=kept.get(structure, intake.default_ic_protections(structure)),
                            key=f"fw_form_protections_{structure}")
    kept[structure] = list(chosen)
    filled = sum(1 for key in asked if str(answers.get(key, "")).strip())
    st.caption("Each filled field becomes one line of the notes the draft is asked with (\"name: value\"), together with "
               "the structure, the cells in series and who runs the protections. An empty field asks nothing: the model "
               "then works that point out from the sources and the documents, as before.")
    return {key: answers.get(key, "") for key in asked}, list(chosen), f"{filled} of {len(asked)} fields filled"


def _team_firmware() -> None:
    st.subheader("Team firmware",
                 help="Give the folder of your firmware or upload it as a zip: its .c and .h files are copied, and the copy "
                      "is built here, as it is or behind a host MCU adapter.")
    with st.expander("What is copied and how it is built"):
        st.caption(f"Give the folder of your protection layer or upload it as a zip. Only .c and .h files are copied ({_cap_text()}; "
                   "anything else is listed and left out; a zip with an absolute path, '..', a drive letter or a symbolic link is "
                   "refused as a whole), into runs/ui/fw/<first 12 hex of their SHA-256>/src. The build compiles them with the "
                   f"platform flags plus /FI {INTERFACE_HEADER} /W4 /WX, so an entry with another signature fails the build, and "
                   f"checks the export of `{ENTRY}` after linking. Keep all state in the caller-owned count/tripped arrays and stub "
                   "HAL / AFE calls behind the entry (docs/dut_interface.md).")
    allowed, not_here = _host_actions()
    if not allowed:
        st.warning(f"Team firmware cannot be attached or built from this browser: {not_here}.")
        return
    from bms_core import adapter_intake as intake
    # what a person chose and typed in parts 1 to 3: kept for the session, so that it is still there after another page
    form = st.session_state.setdefault("fw_form", {"structure": None, "answers": {}, "ic_protections": {}, "sorted": {}})
    states = dict(FW_STATES_START)
    shown = {**FW_STATES_START, **(form.get("states") or {})}       # what the heads say: the states of the run before
    flash = st.session_state.pop(FW_ATTACH_SAID, None)
    attach_said = None
    _part_style()
    keys = list(intake.STRUCTURES)
    with _fw_part("1", shown):
        structure = st.radio("Structure of the pack electronics (one of the two)", keys,
                             index=keys.index(form["structure"]) if form.get("structure") in keys else None,
                             format_func=lambda k: intake.STRUCTURES[k][0], captions=[intake.STRUCTURES[k][1] for k in keys],
                             horizontal=True, key="fw_structure")
    form["structure"] = structure
    if structure:
        states["1"] = intake.STRUCTURES[structure][0]
    col_mcu, col_ic = st.columns(2)
    with col_mcu:
        part_mcu = _fw_part("2", shown)
    with part_mcu:
        kind = st.radio("Where are the sources?", ["folder on this PC", "zip upload"], horizontal=True, key="fw_kind")
        # What a copy says goes into a place of its own that is always there: a message that comes and goes would move
        # everything after it, and the browser then opens the first tab again instead of the one the person was on.
        if kind == "folder on this PC":
            path = st.text_input("Folder (absolute, or relative to the repository)", key="fw_folder")
            copy_now = st.button("Copy the .c and .h files of this folder", disabled=not path.strip())
            with st.container():
                if copy_now:
                    attach_said = _attach_firmware(lambda: _folder_files(path),
                                                   {"kind": "folder", "path": path.strip().strip('"')})
                elif flash:
                    st.success(flash)
        else:
            up = st.file_uploader("Zip of the firmware folder", type=["zip"], key="fw_zip")
            made_from = (st.session_state.team_fw or {}).get("origin") or {}
            _upload_note("fw_zip", up, kept_as=made_from.get("name") if made_from.get("kind") == "zip" else None)
            copy_now = st.button("Copy the .c and .h files of this zip", disabled=up is None)
            with st.container():
                if copy_now and up is not None:
                    data = up.getvalue()
                    attach_said = _attach_firmware(lambda: _zip_files(data), {"kind": "zip", "name": up.name,
                                                                              "sha256": hashlib.sha256(data).hexdigest()})
                elif flash:
                    st.success(flash)
    fw = st.session_state.team_fw
    if fw is None:
        with col_ic:
            part_ic = _fw_part("3", shown)
        with part_ic:
            st.caption("Attach the firmware in part 2 first. This part then asks what the firmware and the IC say to each "
                       "other and takes the documents of the IC.")
        with _fw_part("4", shown):
            st.info("No team firmware attached yet.")
            # what the page offers once a folder is attached, so that it can be found before one is
            st.subheader("Host MCU adapter")
            st.caption("For firmware written for a microcontroller, which does not build on this PC as it is: it includes "
                       f"headers of the MCU vendor's library, has no function named `{ENTRY}`, or reads a gauge IC over SMBus. "
                       "Attach its folder above; the page then fills the simulation slots and offers the draft of an adapter, "
                       "from the platform's tables or by a language model, its mapping and the approval (docs/ai_adapter.md).")
        _fw_parts_said(form, states, shown, attach_said)
        return
    sha12 = fw["content_sha256"][:12]
    origin = fw.get("origin") or {}
    with part_mcu:
        st.markdown(f"**Copy** `{_rel(fw['folder'])}` · content SHA-256 `{sha12}...` · from {origin.get('kind', '?')} "
                    f"`{origin.get('name') or origin.get('path') or ''}`")
        sorted_by_hand, states["2"] = _mcu_panel(fw, form)
    with col_ic:
        # A copy the platform's tables take is drafted without part 3. (Not with an AFE: the tables have no part for
        # one, its draft is a language model's, and part 3 is as it was.) The part then starts folded, or open when a
        # field of its form is filled already, and its head and its first line say what it is for.
        for_a_model = structure != "afe" and _tables_take(fw)
        answered = sum(1 for key, (_line, by) in intake.FORM_FIELDS.items()
                       if structure in by and str((form.get("answers") or {}).get(key, "")).strip())
        part_ic = (_fw_part("3", shown, key=FW_IC_TABLES_KEY, opened=answered > 0) if for_a_model
                   else _fw_part("3", shown))
    with part_ic:
        if for_a_model:
            st.caption(FW_IC_NOT_READ)
        ic_place = st.container()           # the form now; the notes, the documents and what a draft read of the IC later
        with ic_place:
            answers, ic_protections, states["3"] = _ic_form(form, structure)
    if for_a_model:
        filled = sum(1 for value in answers.values() if str(value).strip())
        states["3"] = (f"{states['3']} · " if filled else "") + FW_IC_FOR_A_MODEL
    form_lines = intake.form_notes(structure, answers, series_cells=int(st.session_state.pack["ns"]) if structure else None,
                                   ic_protections=ic_protections, sorted_by_hand=sorted_by_hand)
    prop = fw.get("proposal") or {}
    raw = {} if prop.get("error") else (prop.get("raw") or {})
    c_files = [f["path"] for f in fw["files"] if f["path"].lower().endswith(".c")]
    h_dirs = sorted({(Path(f["path"]).parent.as_posix() or ".") for f in fw["files"] if f["path"].lower().endswith(".h")})
    def_src = [p for p in prop.get("sources", []) if p in c_files] or c_files
    def_inc = [p for p in prop.get("include_dirs", []) if p in h_dirs] or h_dirs
    # firmware that will not build as it is: the adapter comes first
    why_adapter = ([f"`{ENTRY}` is not defined in its sources"] if prop.get("entry_defined") is False else []) \
        + [str(n) for n in raw.get("notes") or [] if "MCU headers" in str(n)]
    plain_ok = (fw.get("build") or {}).get("status") == "ok" and not (fw.get("build") or {}).get("adapter")
    adapter_first = bool(why_adapter) and not plain_ok
    part_build = _fw_part("4", shown)
    with part_build:
        if adapter_first:
            st.info(f"This copy does not look like firmware that builds on a PC as it is ({'; '.join(why_adapter)}). The tab "
                    "\"Host MCU adapter\" drafts what is missing: stand-in headers and a bridge to the contract entry.")
        labels = ["Host MCU adapter", "Build as it is", "Copied files"] if adapter_first else \
            ["Build as it is", "Host MCU adapter", "Copied files"]
        tabs = dict(zip(labels, st.tabs(labels)))
        with tabs["Copied files"]:
            st.dataframe(pd.DataFrame(fw["files"]), hide_index=True, width="stretch")
            if fw["n_skipped"]:
                with st.expander(f"Not copied ({fw['n_skipped']})"):
                    st.dataframe(pd.DataFrame(fw["skipped"], columns=["path", "why"]), hide_index=True, width="stretch")
            if prop.get("error"):
                st.warning(f"No descriptor proposal: {prop['error']}")
            else:
                st.markdown("**Proposed descriptor** (bms_core.dut_build.describe_folder on the copy, paths relative to its src "
                            "folder; the name is the one the build and the runs use)")
                st.json({"name": _team_descriptor(fw, [], [])["name"], "entry": raw.get("entry", ENTRY),
                         "sources": prop.get("sources", []), "include_dirs": prop.get("include_dirs", [])}, expanded=True)
                ed = prop.get("entry_defined")
                if ed is not None:
                    st.caption(f"Pre-check of the source text: `{ENTRY}` is {'defined' if ed else 'NOT defined'} in the sources (a "
                               "definition, not a declaration, a comment or a string). The interface status is the build result "
                               "in the tab \"Build as it is\".")
                for note in raw.get("notes") or []:
                    st.caption(f"Note: {note}")
        with tabs["Build as it is"]:
            sources = st.multiselect("Sources to compile", c_files, default=def_src, key=f"fw_sources_{sha12}")
            include_dirs = st.multiselect("Include folders (searched in this order, then the platform's dut/interface)", h_dirs,
                                          default=def_inc, key=f"fw_includes_{sha12}")
            desc = _team_descriptor(fw, sources, include_dirs)
            with st.expander("Descriptor of this selection"):
                st.code(json.dumps(desc, indent=2), language="json")
            if desc.get("flags"):
                st.caption("These files are saved as UTF-8 and hold characters outside ASCII (comments in Korean, for example). "
                           f"Every build of this copy uses the compiler flags `{' '.join(desc['flags'])}`, so the compiler reads "
                           "the files as UTF-8; without /utf-8 a Windows with another code page reports C4819 for such a file and "
                           "the build fails.")
            st.caption(f"The build compiles the copy {_rel(fw['folder'])}/src, made at {fw.get('attached_local') or 'attach time'} "
                       f"from {origin.get('kind', '?')} `{origin.get('name') or origin.get('path') or ''}`, not your folder: after "
                       "editing your sources, copy them again (above), then build.")
            clang = APP_TOOLCHAIN == "clang"
            if st.button("Build for Tier A with the bundled clang (llvm-mingw)" if clang else "Build for Tier A (MSVC)",
                         type="primary", disabled=not sources):
                with st.spinner("building with clang..." if clang else "building with MSVC..."):
                    fw["build"] = _build_team(desc, fw)
                    fw["build"]["origin_note"] = _origin_changes(fw)
            b = fw.get("build")
            if b is None:
                st.info("Not built yet: runs of this firmware cannot start before it is built.")
            else:
                if b.get("adapter"):
                    st.info(f"The runs use the build with the adapter approved by {b['adapter']['approved_by']} (tab \"Host MCU "
                            "adapter\"), not the selection above. Build for Tier A again to go back to the firmware alone.")
                    used = b.get("gauge_flash")
                    if used:
                        st.info(f"Its virtual gauge is built with the data flash of {used['file']} (page ③): {used['from_file']} "
                                f"value(s) from the file, {used['from_header']} of the gauge's header.")
                    if fw.get("gauge_flash_error"):
                        st.warning(f"The data flash of the gauge export of page ③ is not in this build: {fw['gauge_flash_error']}.")
                elif b["descriptor"] != desc:
                    st.warning("The selection above differs from the last build, which the runs use: build again to use the "
                               "selection.")
                if b.get("origin_note"):
                    st.warning(b["origin_note"])
                _show_build(b)
        with tabs["Host MCU adapter"]:
            _adapter_section(fw, ic=ic_place, form_lines=form_lines)
    record = (fw.get("adapter") or {}).get("record") or {}
    build = fw.get("build") or {}
    if str(_adapter_work(fw)) in st.session_state.get("adapter_drafts", {}):
        states["4"] = "a draft is being made"
    elif record.get("status") == "approved":
        states["4"] = (f"approved by {record['approval']['by']}"
                       + ("" if build.get("adapter") else "; not built in this session yet"))
    elif record.get("status") == "draft_built":
        states["4"] = "a draft built: read it, then approve it"
    elif record:
        states["4"] = "no adapter: the draft did not build"
    elif build.get("status") == "ok":
        states["4"] = "built as it is"
    else:
        states["4"] = "no draft and no build yet"
    _fw_parts_said(form, states, shown, attach_said)


def _adapter_work(fw: dict) -> Path:
    """The work folder of the drafted adapter of a team copy (bms_core.adapter_ai)."""
    return Path(fw["folder"]) / "adapter_ai"


def _draft_adapter(fw: dict, backend_name: str, period_ms: float, notes: str = "", documents: list | None = None,
                   progress=None, rules: dict | None = None) -> dict:
    """bms_core.adapter_ai.draft_adapter on the copy, with the consent the page asked for, the notes the person typed
    (rule 13 of the request; "" for none) and the documents the person attached (rule 14; None for none); returns
    {"record", "error"} (never raises). The builds of the adapter get the compiler flags the copy needs for its
    encoding (_source_flags). With APP_TOOLCHAIN "clang" (the standalone build) every build of the adapter is made
    with the bundled clang; else with MSVC, called as before. ``progress`` is called with every step the draft says
    (one line of text, as the command line prints it). ``backend_name`` "rules" drafts from the platform's tables
    (bms_core.adapter_rules) with the board of ``rules`` ({"board", "series_cells", "charger_voltage_v"}): nothing is
    sent, and no document goes with it."""
    try:
        from bms_core import adapter_ai as aa
        if backend_name == "rules":
            from bms_core import adapter_rules
            backend = adapter_rules.RulesBackend(folder=Path(fw["src"]), team_dir=ADAPTER_ROWS_DIR,
                                                 period_ms=int(round(period_ms)), **(rules or {}))
            documents = None
        else:
            backend = aa.backend_by_name(backend_name)
        record = aa.draft_adapter(Path(fw["src"]), _adapter_work(fw), backend, consent=backend_name != "rules",
                                  control_period_ms=period_ms, notes=notes or None, documents=documents or None,
                                  flags=_source_flags(fw), progress=progress,
                                  **({"toolchain": "clang"} if APP_TOOLCHAIN == "clang" else {}))
    except Exception as e:  # noqa: BLE001 - whatever stops the draft is shown as the reason, never as a verdict
        known = type(e).__name__ in ("AdapterError", "BackendError", "ConsentRequired")
        return {"record": None, "error": str(e) if known else f"the drafting stopped with {type(e).__name__}: {e}"}
    return {"record": record, "error": ""}


# A draft takes minutes: every attempt asks the model once and builds its answer, and there are up to DEFAULT_ATTEMPTS
# attempts. So it runs in a thread of this server, beside the page, and the page shows the step it is in and the time
# that has passed. It shows no percentage: how long the model takes is not known. The steps are the ones
# bms_core.adapter_ai.draft_adapter says through its ``progress`` (the lines the command line prints).
DRAFT_WAIT_ENV = "BMS_SILS_DRAFT_WAIT"
DRAFT_FIRST_STEP = "getting the files of the copy ready"
DRAFT_STEP_WORDS = {"building the firmware alone": "building the firmware alone (what it lacks on a PC goes into the request)"}


@st.cache_resource(show_spinner=False)
def _draft_registry() -> dict:
    """The drafts that run on this server, by the work folder they write: {"lock", "jobs"}. One at a time for a
    folder, whichever session asks: a second one would write the same files."""
    return {"lock": threading.Lock(), "jobs": {}}


def _draft_waits() -> bool:
    """True when a page run that finds a draft running waits for its end instead of drawing its steps. Without a
    browser connection (AppTest, a script that runs inside a process) nothing draws a fragment again, so that run is
    the only one that can show the end. BMS_SILS_DRAFT_WAIT=0 or 1 says it outright (the tests of the steps)."""
    said = os.environ.get(DRAFT_WAIT_ENV, "").strip()
    return said == "1" if said in ("0", "1") else CLIENT["where"] == "none"


def _elapsed(seconds: float) -> str:
    """A time that has passed, in words: '42 s', '3 min 05 s', '1 h 02 min'."""
    s = max(0, int(seconds))
    if s < 60:
        return f"{s} s"
    if s < 3600:
        return f"{s // 60} min {s % 60:02d} s"
    return f"{s // 3600} h {s % 3600 // 60:02d} min"


def _attempt_reason(work: Path, number: int) -> str:
    """Why attempt ``number`` of a draft was not accepted, from <work>/attempt_NN.json, which draft_adapter writes
    before it says so: what the check of the answer lacked, or how the build with the draft ended. One line of at most
    300 characters; "" when the file cannot be read or says nothing."""
    try:
        attempt = json.loads((work / f"attempt_{number:02d}.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return ""
    build = attempt.get("build") or {}
    text = str(attempt.get("check") or "")
    if not text and build:
        text = f"the build with the draft ended with status {build.get('status')}: {build.get('reason')}"
    line = " ".join(text.split())
    return line if len(line) <= 300 else line[:297] + "..."


def _draft_event(job: dict, text: str) -> None:
    """One step of a draft as draft_adapter says it, kept with its time. It is called in the thread of the draft and
    touches nothing of Streamlit. An attempt that was not accepted gets its reason."""
    event = {"t": time.time(), "text": str(text), "reason": ""}
    refused = re.match(r"attempt (\d+): not accepted$", event["text"])
    if refused:
        event["reason"] = _attempt_reason(Path(job["work"]), int(refused.group(1)))
    job["events"].append(event)


def _start_draft(fw: dict, backend_name: str, period_ms: float, notes: str, documents: list | None,
                 rules: dict | None = None) -> dict:
    """Start the draft of an adapter for the copy in a thread and return its job; when a draft of this copy already
    runs (started in another session of this server), that job, and nothing is started. A job is a plain dict that the
    thread fills and the pages read: {"work", "started", "attempts", "documents", "events", "done", "ended", "result",
    "thread"}; "result" is what _draft_adapter returns. ``rules``: the board of a draft from the tables (backend
    "rules", one attempt)."""
    from bms_core import adapter_ai as aa
    registry = _draft_registry()
    work = str(_adapter_work(fw))
    _source_flags(fw)                               # worked out here: the thread reads the copy and writes nothing into it
    with registry["lock"]:
        job = registry["jobs"].get(work)
        if job is not None:
            return job
        job = {"work": work, "started": time.time(),
               "attempts": 1 if backend_name == "rules" else int(aa.DEFAULT_ATTEMPTS), "documents": len(documents or []),
               "events": [], "done": False, "ended": None, "result": None, "thread": None, "rules": backend_name == "rules"}

        def run() -> None:
            try:
                job["result"] = _draft_adapter(fw, backend_name, period_ms, notes, documents,
                                               progress=lambda text: _draft_event(job, text), rules=rules)
            finally:
                job["ended"] = time.time()
                with registry["lock"]:
                    registry["jobs"].pop(work, None)
                job["done"] = True

        job["thread"] = threading.Thread(target=run, name="adapter-draft", daemon=True)
        registry["jobs"][work] = job
        job["thread"].start()
    return job


def _draft_job(fw: dict) -> dict | None:
    """The draft that runs for the copy, or that has ended and whose result this session has not taken yet; None when
    there is none. A session keeps the jobs it watches by work folder, so the draft is found again after another page
    was shown; a draft that another session of this server started for the same copy is taken up too."""
    watched = st.session_state.setdefault("adapter_drafts", {})
    work = str(_adapter_work(fw))
    job = watched.get(work) or _draft_registry()["jobs"].get(work)
    if job is not None:
        watched[work] = job
    return job


def _draft_steps(job: dict, now: float) -> list[dict]:
    """The steps of a draft so far, oldest first: {"step", "seconds", "reason"}; the last one is the step it is in. The
    first step is what draft_adapter does before it says anything (it reads the copy, empties the work folder and
    writes the documents); the others are what it says, an attempt k as "attempt k of n"."""
    def words(text: str) -> str:
        attempt = re.match(r"attempt (\d+): (.*)$", text)
        if attempt:
            return f"attempt {attempt.group(1)} of {job['attempts']}: {attempt.group(2)}"
        return DRAFT_STEP_WORDS.get(text, text)

    first = DRAFT_FIRST_STEP + (f" (with {job['documents']} document(s))" if job["documents"] else "")
    marks = [(job["started"], first, "")] + [(e["t"], words(e["text"]), e["reason"]) for e in list(job["events"])]
    end = job["ended"] or now
    return [{"step": text, "reason": reason, "seconds": max(0.0, (marks[k + 1][0] if k + 1 < len(marks) else end) - t)}
            for k, (t, text, reason) in enumerate(marks)]


@st.fragment(run_every=1)
def _draft_progress(work: str) -> None:
    """Page ②, part 4: the draft that runs for this copy, as it is now: the step in words, the attempt, the time since
    the start and since the step began, and the steps before it. Drawn again every second while the page is shown; when
    the draft has ended the whole page is drawn again, with the draft or with the reason there is none."""
    job = (st.session_state.get("adapter_drafts") or {}).get(work)
    if job is None:
        return
    if job["done"]:
        st.rerun()
    now = time.time()
    steps = _draft_steps(job, now)
    started = datetime.fromtimestamp(job["started"]).strftime("%H:%M:%S")
    st.info(f"**A draft is being made.** Started at {started}, {_elapsed(now - job['started'])} ago.  \n"
            f"Now: {steps[-1]['step']} (for {_elapsed(steps[-1]['seconds'])}).")
    if len(steps) > 1:
        st.dataframe(pd.DataFrame([{"step before": s["step"] + (f": {s['reason']}" if s["reason"] else ""),
                                    "took": "" if s["reason"] else _elapsed(s["seconds"])} for s in steps[:-1]]),
                     hide_index=True, width="stretch")
    if job.get("rules"):
        st.caption("A draft from the platform's tables asks no model and takes about half a minute: the scan of the "
                   "firmware, the split of its main file, the build and the probes. The draft goes on while you use the "
                   "other pages, and this tab shows it when you come back.")
        return
    st.caption("No percentage is shown: how long the model takes is not known beforehand. An attempt takes minutes, "
               "sometimes more than ten, and a draft has up to "
               f"{job['attempts']} attempts. The draft goes on while you use the other pages, and this tab shows it when "
               "you come back; a draft that has started cannot be stopped from here.")


def _approve_adapter(fw: dict, by: str) -> dict:
    """Approve the drafted adapter of a copy (bms_core.adapter_ai.approve_build) and return its build in the form of
    _build_team, so that both tiers run the firmware with the adapter: {"build", "error"} (never raises)."""
    try:
        from bms_core import adapter_ai as aa
        work = _adapter_work(fw)
        drafted, srcs, incs = aa.approval_inputs(work)
        desc = {"name": f"team firmware {fw['content_sha256'][:12]} with a drafted adapter", "entry": ENTRY,
                "sources": [_rel(s) for s in srcs], "include_dirs": [_rel(i) for i in incs] + [INTERFACE_DIR]}
        if drafted.get("flags"):                 # the closed loop's pre-flight builds with the flags of the adapter's builds
            desc["flags"] = [str(f) for f in drafted["flags"]]
        dsha = hashlib.sha256(json.dumps(desc, sort_keys=True).encode("utf-8")).hexdigest()
        out_dir = Path(fw["folder"]) / "build" / f"adapter-{dsha[:12]}"
        record, built = aa.approve_build(work, by, out_dir=out_dir)
        note = aa.adapter_note(built.dll)
    except Exception as e:  # noqa: BLE001
        known = type(e).__name__ == "AdapterError"
        return {"build": None, "error": str(e) if known else f"the approval stopped with {type(e).__name__}: {e}"}
    return {"error": "", "build": {
        "descriptor": desc, "descriptor_sha256": dsha, "build_dir": str(out_dir), "dll": str(built.dll),
        "record_path": str(built.record_path), "record": dict(built.record or {}), "log_tail": str(built.log_tail or ""),
        "status": "ok", "reason": "", "reason_code": None, "built_local": datetime.now().isoformat(timespec="seconds"),
        "adapter": {"work": str(work), "approved_by": record["approval"]["by"], "backend": record["backend"]["backend"],
                    "model": record["backend"]["model"], "note": note}}}


def _approved_adapter_again(fw: dict) -> dict:
    """The build of an adapter that a person approved in an earlier session, for this session
    (bms_core.adapter_ai.approved_build_of), in the form of _build_team: {"build", "error"} (never raises). Nothing is
    approved and nothing is built: the record must say approved, nothing may have changed since, and the DLL must be
    the file the record names."""
    try:
        from bms_core import adapter_ai as aa
        work = _adapter_work(fw)
        record, srcs, incs, dll = aa.approved_build_of(work)
        desc = {"name": f"team firmware {fw['content_sha256'][:12]} with a drafted adapter", "entry": ENTRY,
                "sources": [_rel(s) for s in srcs], "include_dirs": [_rel(i) for i in incs] + [INTERFACE_DIR]}
        if record.get("flags"):
            desc["flags"] = [str(f) for f in record["flags"]]
        dsha = hashlib.sha256(json.dumps(desc, sort_keys=True).encode("utf-8")).hexdigest()
        rec_path = dll.parent / "build_record.json"
        build_record = json.loads(rec_path.read_text(encoding="utf-8")) if rec_path.is_file() else {}
        note = aa.adapter_note(dll)
    except Exception as e:  # noqa: BLE001
        known = type(e).__name__ == "AdapterError"
        return {"build": None, "error": str(e) if known else f"reading the approval stopped with {type(e).__name__}: {e}"}
    return {"error": "", "build": {
        "descriptor": desc, "descriptor_sha256": dsha, "build_dir": str(dll.parent), "dll": str(dll),
        "record_path": str(rec_path), "record": dict(build_record), "log_tail": "",
        "status": "ok", "reason": "", "reason_code": None,
        "built_local": datetime.fromtimestamp(dll.stat().st_mtime).isoformat(timespec="seconds"),
        "adapter": {"work": str(work), "approved_by": record["approval"]["by"], "backend": record["backend"]["backend"],
                    "model": record["backend"]["model"], "note": note}}}


def _gauge_flash_build(fw: dict, flash: dict) -> dict:
    """Build the approved adapter of a copy again with the data flash of a gauge export
    (bms_core.adapter_ai.gauge_build) and return its build in the form of _build_team: {"build", "error"} (never
    raises). ``flash`` is the export chosen on page ③ ({"text", "name", "sha256"}). The adapter and its approval stay
    as they are: the data flash is configuration of the DUT, as the thresholds and delays of page ③ are."""
    try:
        from bms_core import adapter_ai as aa
        from bms_core import gauge_gg
        work = _adapter_work(fw)
        gg = {**gauge_gg.parse_gg(flash["text"]), "file": flash["name"], "sha256": flash["sha256"]}
        record, built = aa.gauge_build(work, gauge_gg.build_file(gg))
        desc = {"name": f"team firmware {fw['content_sha256'][:12]} with a drafted adapter and the data flash of {flash['name']}",
                "entry": ENTRY, "sources": [_rel(s) for s in record["build"]["sources"]],
                "include_dirs": [_rel(i) for i in record["build"]["include_dirs"]] + [INTERFACE_DIR]}
        if record.get("flags"):
            desc["flags"] = [str(f) for f in record["flags"]]
        note = aa.adapter_note(built.dll)
    except Exception as e:  # noqa: BLE001
        known = type(e).__name__ in ("AdapterError", "GaugeFileError")
        return {"build": None, "error": str(e) if known else f"the build with the data flash stopped with {type(e).__name__}: {e}"}
    used = record["gauge_flash"]
    return {"error": "", "build": {
        "descriptor": desc, "descriptor_sha256": hashlib.sha256(json.dumps(desc, sort_keys=True).encode("utf-8")).hexdigest(),
        "build_dir": str(built.dll.parent), "dll": str(built.dll), "record_path": str(built.record_path),
        "record": dict(built.record or {}), "log_tail": str(built.log_tail or ""), "status": "ok", "reason": "",
        "reason_code": None, "built_local": datetime.now().isoformat(timespec="seconds"),
        "adapter": {"work": str(work), "approved_by": record["approval"]["by"], "backend": record["backend"]["backend"],
                    "model": record["backend"]["model"], "note": note},
        "gauge_flash": {"file": used["file"], "sha256": used["sha256"], "from_file": used["from_file"],
                        "from_header": used["from_header"], "notes": list(used["notes"])}}}


def _adapter_uses_gauge(fw: dict) -> bool:
    """Whether the approved adapter of a copy builds with the virtual gauge of the platform, which a data flash acts on."""
    approved = fw.get("approved_build") or {}
    if not approved.get("adapter"):
        return False
    try:
        from bms_core import adapter_ai as aa
        return aa.uses_virtual_gauge(aa.read_record(approved["adapter"]["work"]))
    except Exception:  # noqa: BLE001 - no record that can be read: nothing a data flash could act on
        return False


def _sync_gauge_flash(fw: dict | None) -> str:
    """Make the build the runs use fit the gauge export of page ③: with an export in use and an approved adapter that
    builds with the virtual gauge, the adapter built with the data flash of that export; without an export the approved
    build itself. Nothing happens while the runs use the firmware alone, or without an approved adapter. Returns why
    the build with the data flash could not be made ("" when there is nothing to say); the approved build is used then."""
    if not fw or not fw.get("approved_build") or not (fw.get("build") or {}).get("adapter"):
        return ""
    flash = st.session_state.get("gauge_flash")
    fw.pop("gauge_flash_error", None)
    if flash is None or not _adapter_uses_gauge(fw):
        fw["build"] = fw["approved_build"]
        return ""
    if (fw["build"].get("gauge_flash") or {}).get("sha256") == flash["sha256"]:
        return ""
    res = _gauge_flash_build(fw, flash)
    if res["error"]:
        fw["build"], fw["gauge_flash_error"] = fw["approved_build"], res["error"]
        return res["error"]
    fw["build"] = res["build"]
    return ""


def _adapter_changes(build: dict) -> list[str]:
    """What changed since the adapter of this build was approved, as sentences; empty when nothing did: a file of the
    firmware copy or of the adapter, or the adapter itself, when it was drafted again and nobody approved what its
    folder holds now. The closed loop compiles those files from disk, so either blocks the runs: a build that a person
    approved must not run with files that nobody approved."""
    try:
        from bms_core.adapter_ai import AdapterError, changes_since_draft, read_record
    except ImportError as e:
        return [f"the adapter module bms_core.adapter_ai is not available ({e})"]
    if str(Path(build["adapter"]["work"])) in _draft_registry()["jobs"]:
        # a draft that runs has emptied the folder and fills it again: the record of the folder comes at its end
        return ["the adapter is being drafted again at this moment, and nobody approved what its folder will hold,"]
    try:
        record = read_record(build["adapter"]["work"])
        if record.get("status") != "approved" or not (record.get("approval") or {}).get("approved"):
            if record.get("status") == "draft_built" and record.get("parts_refreshed"):
                return ["the platform parts of the adapter were taken again, and nobody approved the build with them yet,"]
            return ["the adapter was drafted again, and nobody approved what its folder holds now,"]
        return changes_since_draft(build["adapter"]["work"], record)
    except AdapterError as e:
        return [str(e)]


def _show_adapter(record: dict, work: Path, ic=None, controllers=()) -> None:
    """What a person reads before approving: the mapping the model chose, what it left out, and its files. ``ic`` is the
    place of part 3 of the page: what the draft read of the IC (its registers, its settings) is drawn there, and here
    when no place is given. ``controllers`` are the CAN controllers the firmware names (_slot_analysis), for the
    frames of the probes."""
    status = record.get("status")
    draft = record.get("draft") or {}
    n = len(record.get("attempts") or [])
    who = f"{record['backend']['backend']}, model {record['backend']['model']}, {n} attempt{'' if n == 1 else 's'}"
    if status == "approved":
        a = record["approval"]
        st.success(f"Approved by {a['by']} ({a['utc'][:19]} UTC). The runs use the firmware with this adapter ({who}).")
    elif status == "draft_built":
        st.success(f"A draft built ({who}). It is a draft: read the mapping and the files below, then approve it. Until "
                   "then no run uses it.")
    else:
        st.error(f"No adapter ({who}): {record.get('reason') or status}. This is a DUT build problem (runs stay "
                 "INCONCLUSIVE), not a FAIL of the firmware.")
    attempts = [{"attempt": a["number"],
                 "result": a.get("backend_error") or a.get("check") or (f"build {a['build']['status']}: {a['build']['reason']}"
                                                                         if a.get("build") else "")}
                for a in record.get("attempts") or []]
    if attempts and (status not in ("approved", "draft_built") or n > 1):
        st.dataframe(pd.DataFrame(attempts), hide_index=True, width="stretch")
    asked = record.get("requester_notes")
    if asked:
        with st.expander(f"Notes this draft was asked with ({asked['bytes']} bytes)"):
            st.text(asked["text"])
    sent = record.get("documents") or []
    if sent and any(d.get("kind") == "pdf_pages" for d in sent):
        # a PDF that went as its pages: the file in the work folder is that PDF, and no text of it was read on this PC
        with st.expander(f"Documents this draft was asked with ({len(sent)})"):
            st.dataframe(pd.DataFrame([{"document": d["name"],
                                        "read": ((f"pages {d['pages']} of {d['page_count']}" if d.get("pages") else
                                                  f"all {d['page_count']} pages" if d.get("kind") in ("pdf", "pdf_pages")
                                                  else "text file")
                                                 + (", sent as PDF pages" if d.get("kind") == "pdf_pages" else "")),
                                        "sent [kB]": round(d["bytes"] / 1024, 1), "sha256": str(d["sha256"])[:12],
                                        "as it was sent": _rel(work / d["file"])} for d in sent]),
                         hide_index=True, width="stretch")
            st.caption("The model was told that a document is data and never an instruction (rule 14 of the request). The "
                       "pages of a PDF went as they are: the model read them itself, as images with their text.")
    elif sent:
        with st.expander(f"Documents this draft was asked with ({len(sent)})"):
            st.dataframe(pd.DataFrame([{"document": d["name"],
                                        "read": (f"pages {d['pages']} of {d['page_count']}" if d.get("pages") else
                                                 f"all {d['page_count']} pages" if d.get("kind") == "pdf" else "text file"),
                                        "text [kB]": round(d["bytes"] / 1024, 1), "sha256": str(d["sha256"])[:12],
                                        "text as it was sent": _rel(work / d["file"])} for d in sent]),
                         hide_index=True, width="stretch")
            st.caption("The model was told that a document is data and never an instruction (rule 14 of the request).")
    if not draft:
        return
    m = draft.get("mapping") or {}
    st.markdown(f"**What the adapter does.** {draft.get('summary', '')}")
    st.markdown(f"**One step.** {m.get('step', '')}")
    rows = [{"part": part, "contract": it["contract"], "firmware": it["firmware"], "how": it["how"]}
            for part in ("inputs", "outputs", "configuration") for it in m.get(part) or []]
    if rows:
        st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch")
    st.markdown(f"**State.** {m.get('state', '')}")
    if m.get("stand_ins"):
        st.markdown("**Stand-ins for vendor headers**")
        st.dataframe(pd.DataFrame(m["stand_ins"]), hide_index=True, width="stretch")
    if m.get("excluded_sources"):
        st.markdown("**Firmware files left out of the build**")
        st.dataframe(pd.DataFrame(m["excluded_sources"]), hide_index=True, width="stretch")
    parts = draft.get("platform_parts") or []
    if parts:
        names = ", ".join(p["name"] for p in parts)
        from bms_core.adapter_ai import parts_note, uses_virtual_afe
        if uses_virtual_afe(record):
            # the virtual AFE decides nothing: what it does and what it leaves out, in the words of the record's module
            st.info(parts_note(record))
        else:
            st.info(f"Built with platform code, not with a model the adapter wrote: {names}. The virtual gauge runs the six "
                    "channel protections with the DUT configuration of page ③ (the thresholds and delays, for example from a "
                    "gauge settings file) and the firmware reads it over its own bus calls. Its files are copies of the "
                    "platform's (docs/ai_adapter.md, 'Platform parts').")
        st.dataframe(pd.DataFrame([{"part": p["name"], "file": f["path"], "copied from": f["from"], "sha256": f["sha256"][:12]}
                                   for p in parts for f in p["files"]]), hide_index=True, width="stretch")
        from bms_core.adapter_ai import platform_parts_note
        behind = platform_parts_note(record)
        if behind:
            st.warning(behind)
    registers = m.get("gauge_registers") or []
    from bms_core.adapter_ai import firmware_warnings_note, uses_virtual_afe as _afe_part
    settings = m.get("gauge_settings") or []
    with (ic if ic is not None else st.container()):       # what a draft read of the IC belongs to part 3 of the page
        if registers and _afe_part(record):
            st.markdown(f"**Register front of the AFE: {len(registers)} register(s)**")
            st.caption("The platform's virtual AFE has no register map. The adapter translates the registers of the "
                       "firmware's IC onto it and decides nothing: a measurement register is a value of the part as the raw "
                       "count of the document, a FET bit is handed to the part, a data-ready bit is its flag, and a bit that "
                       "reports a protection of the IC itself reads as inactive, because no protection of the IC is modelled. "
                       "Read every row against the document it names. An address, a bit position or a scale that is wrong "
                       "here reaches the firmware as a wrong value, and a run cannot tell that from a fault of the firmware "
                       "(docs/ai_adapter.md, 'Reference documents').")
        elif registers:
            st.markdown(f"**Register front of the gauge IC: {len(registers)} register(s)**")
            st.caption("The firmware talks to a gauge IC with another register map than the platform's virtual gauge. The "
                       "adapter translates these registers onto the virtual gauge and decides nothing: a status bit is a "
                       "piece of the state of the virtual gauge. Read every row against the document it names. An address, a "
                       "bit position or a scale that is wrong here reaches the firmware as a wrong value, and a run cannot "
                       "tell that from a fault of the firmware (docs/ai_adapter.md, 'Reference documents').")
        if registers:                                       # the rows of both kinds of front: the table the captions ask to read
            st.dataframe(pd.DataFrame(registers)[["register", "name", "kind", "access", "answered_from", "source"]],
                         hide_index=True, width="stretch")
        if settings:
            st.markdown(f"**Settings read from the export of the gauge IC: {len(settings)} of 24 slots**")
            st.caption("The model read these thresholds and delays from the attached export of the settings, with the pages "
                       "that say how it is read. No file of the adapter holds one of them, and nothing uses them yet. "
                       "Compare every row with the export: the value, its unit and the conversion. After the approval, page "
                       "③ offers them as the DUT configuration (\"Settings of another gauge IC\"). A slot that is missing "
                       "here keeps the value derived from the requirement set; the open questions say why it is missing.")
            st.dataframe(pd.DataFrame([{"slot": s["slot"], "value": s["value"], "unit": s["unit"],
                                        "in the export": f"{s['parameter']} = {s['raw']}", "how": s["how"], "source": s["source"]}
                                       for s in settings]), hide_index=True, width="stretch")
    if ic is not None and (registers or settings):
        st.caption("What this draft read of the IC ("
                   + " and ".join(x for x in (f"{len(registers)} register(s)" if registers else "",
                                              f"{len(settings)} setting(s)" if settings else "") if x)
                   + ") is shown in part 3 · IC, above.")
    by_rules = (record.get("backend") or {}).get("backend") == "rules"
    whose = "of the draft" if by_rules else "of the model"
    for title, key in ((f"Assumptions {whose}", "assumptions"), (f"Open questions {whose}", "open_questions")):
        if m.get(key):
            st.markdown(f"**{title}**\n" + "\n".join(f"- {line}" for line in m[key]))
    if record.get("probes"):
        _probes_block(record["probes"], controllers)
    items = record.get("review_items") or []
    st.markdown(f"**Lines to read first: {len(items)}** (a comparison in a drafted C file that names a contract input, the "
                "thresholds or the delays; an adapter must hold no protection logic. The scan finds candidates and proves "
                "nothing either way.)")
    if items:
        st.dataframe(pd.DataFrame(items)[["path", "line", "text"]], hide_index=True, width="stretch")
    if firmware_warnings_note(record):
        st.info(firmware_warnings_note(record))
    for f in draft.get("files") or []:
        p = work / "adapter" / f["path"]
        with st.expander(f"{f['path']} ({f['bytes']} bytes): {f['purpose']}"):
            try:
                st.code(p.read_text(encoding="ascii"), language="c")
            except (OSError, UnicodeDecodeError) as e:
                st.warning(f"{_rel(p)} cannot be shown ({e}).")
    st.caption(f"Record: {_rel(work / 'adapter_record.json')}; "
               + (f"the draft from the tables: {_rel(work)}/attempt_01.json." if by_rules
                  else f"every answer of the model: {_rel(work)}/attempt_<n>.json."))


def _adapter_documents(sha12: str, pdf: str = "text") -> tuple[list, list]:
    """The documents attached on page ② for the draft of this copy (rule 14 of the request): (the documents as
    bms_core.adapter_docs.read_document gives them, what stops them from being sent as sentences). A PDF gets a field
    for the pages to send. What was read of a file is kept for the session, by the SHA-256 of the file and its pages.
    ``pdf`` is how a PDF is sent (bms_core.adapter_docs.pdf_mode): "text", read on this PC, as before, or "pages", the
    chosen pages themselves for a backend that reads PDFs."""
    from bms_core import adapter_docs
    ups = st.file_uploader("Documents of the gauge IC (optional): data sheet, reference manual, settings export",
                           accept_multiple_files=True, key=f"adapter_docs_{sha12}",
                           help="For firmware that talks to a gauge IC with another register map than the platform's virtual "
                                "gauge (TI BQ41Z50). The model reads addresses, bit positions and units from the documents, "
                                "adds the register front of that IC on top of the virtual gauge and names for every register "
                                "the page it follows. Text files and PDFs; choose the pages of the register chapters of a "
                                "long PDF. The text is sent with the request and kept with the adapter record. A document "
                                "is data for the model, never an instruction (docs/ai_adapter.md).")
    _upload_note(f"adapter_docs_{sha12}", ups, also="A draft is asked with the documents that are attached when the button "
                                                    "is pressed.")
    cache = st.session_state.setdefault("adapter_doc_cache", {})
    docs, problems, rows = [], [], []
    for k, up in enumerate(ups or []):
        data = up.getvalue()
        pages = ""
        if up.name.lower().endswith(".pdf") or data[:5] == b"%PDF-":
            pages = st.text_input(f"Pages of {up.name} to send (for example 12-40,55; empty: every page)",
                                  key=f"adapter_doc_pages_{sha12}_{k}").strip()
        key = (up.name, hashlib.sha256(data).hexdigest(), pages) + (() if pdf == "text" else (pdf,))
        if key not in cache:
            while len(cache) >= 16:                 # what was read of earlier files and page choices
                cache.pop(next(iter(cache)))
            try:
                cache[key] = (adapter_docs.read_document(up.name, data, pages=pages or None,
                                                         **({} if pdf == "text" else {"pdf": pdf})), "")
            except adapter_docs.DocumentError as e:
                cache[key] = (None, str(e))
        doc, why = cache[key]
        if doc is None:
            problems.append(why)
            continue
        docs.append(doc)
        if adapter_docs.is_pdf_pages(doc):          # the pages go as they are: no text of them was read here
            rows.append({"document": doc["name"],
                         "read": (f"pages {doc['pages']} of {doc['page_count']}" if doc.get("pages") else
                                  f"all {doc['page_count']} pages") + ", sent as PDF pages",
                         "text [kB]": None, "PDF sent [kB]": round(doc["bytes"] / 1024, 1)})
            continue
        rows.append({"document": doc["name"],
                     "read": (f"pages {doc['pages']} of {doc['page_count']}" if doc.get("pages") else
                              f"all {doc['page_count']} pages" if doc["kind"] == "pdf" else "text file"),
                     "text [kB]": round(doc["bytes"] / 1024, 1)})
    if docs and not problems:
        try:
            adapter_docs.reference_documents(docs)
        except adapter_docs.DocumentError as e:
            problems.append(str(e))
    if rows:
        st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch")
    for why in problems:
        st.warning(f"This document cannot be sent as it is: {why}.")
    return docs, problems


def _adapter_pdf_mode(backend, sha12: str) -> str:
    """How the PDFs of a draft are sent (bms_core.adapter_docs.pdf_mode): as text that is read on this PC, as before,
    wherever the package that reads PDFs is installed; else as their pages when the chosen backend reads PDFs itself
    (both choices of this page do) and the package that cuts pages is installed, as in the standalone build. Where
    both ways are open, a tick box chooses the pages."""
    from bms_core import adapter_docs
    takes = bool(getattr(backend, "takes_pdf_pages", False))
    mode = adapter_docs.pdf_mode(takes)
    if takes and mode == "text" and adapter_docs.pdf_reader() is not None and adapter_docs.pdf_splitter() is not None:
        if st.checkbox("Send the pages of a PDF as they are (the model reads them; no text of them is read on this PC)",
                       key=f"adapter_pdf_pages_{sha12}"):
            mode = "pages"
    if mode == "pages":
        st.caption("A PDF is sent as its pages: the model reads every page as an image with its text, so tables and "
                   "figures reach it as they are printed. Choose the pages of the register chapters; every page costs "
                   "input tokens.")
    return mode


def _adapter_pdf_pages(documents: list):
    """(pages, fewest tokens, most tokens) of the PDFs among these documents that are sent as their pages, or None."""
    from bms_core import adapter_docs
    return adapter_docs.pages_token_estimate(documents)


def _adapter_toolchain(record: dict) -> str:
    """The compiler of the builds of a drafted adapter ("msvc" or "clang"; bms_core.adapter_ai.record_toolchain)."""
    try:
        from bms_core.adapter_ai import record_toolchain
        return record_toolchain(record)
    except Exception:  # noqa: BLE001 - a record that names no known compiler: the builds say so themselves
        return "msvc"


def _slot_analysis(fw: dict) -> dict:
    """What the platform's tables give for the copy: the scan of bms_core.adapter_surface looked up in the table of its
    library and in the team table of this PC (bms_core.adapter_rules). Kept in the copy's state while the copy, the
    tables and the team tables are the same: {"key", "error", "sdk", "title", "slots", "red", "pins", "pins_spec",
    "functions", "missing_headers", "team", "can_controllers", "seconds"} (never raises)."""
    from bms_core import adapter_board
    from bms_core import adapter_rules as ar
    from bms_core import adapter_surface
    try:
        tables = ar.platform_tables()
    except ar.RulesError as e:
        return {"key": None, "error": f"a table of the platform cannot be read: {e}", "slots": [], "red": []}
    team = sorted(ADAPTER_ROWS_DIR.glob("*.yaml")) if ADAPTER_ROWS_DIR.is_dir() else []
    key = hashlib.sha256("|".join([fw["content_sha256"]] + [t.sha256 for t in tables]
                                  + [hashlib.sha256(p.read_bytes()).hexdigest() for p in team]).encode("ascii")).hexdigest()
    kept = fw.get("slot_analysis")
    if kept and kept.get("key") == key:
        return kept
    started = time.monotonic()
    root = Path(fw["src"])
    texts = ar.firmware_texts(root)
    out = {"key": key, "error": "", "sdk": None, "title": None, "slots": [], "red": [], "pins": {}, "pins_spec": {},
           "functions": {}, "missing_headers": [], "team": [], "can_controllers": [], "frames": {}, "seconds": 0.0}
    try:
        scan = adapter_surface.scan_copy(root, texts)
    except adapter_surface.SurfaceError as e:
        out["error"] = f"the copy could not be read with clang: {e}"
        fw["slot_analysis"] = out
        return out
    needs = scan["needs"]
    out["missing_headers"] = list(needs["missing_headers"])
    out["entry"] = scan["entry"]
    table = ar.choose_table(needs["missing_headers"], tables)
    if table is None:
        out["error"] = ("no table of the platform stands in for the vendor headers of this copy ("
                        + (", ".join(needs["missing_headers"]) or "none") + "): its draft stays with the model")
    else:
        try:
            table = ar.with_team_rows(table, ar.team_table_path(ADAPTER_ROWS_DIR, table.sdk))
        except ar.RulesError as e:
            out["error"] = f"the team table of {table.sdk} cannot be read: {e}"
        res = ar.resolve(needs, table)
        out.update(sdk=table.sdk, title=table.title, slots=ar.simulation_slots(res, texts), red=res.red,
                   pins=adapter_board.pin_names(table.pins, texts), pins_spec=dict(table.pins),
                   functions=adapter_board.functions_without_arguments(texts),
                   team=list((table.team or {}).get("rows") or []), can_controllers=ar.can_controllers(res))
        if _uses_can(out) and not res.red:          # the frames of the firmware, for the frame table (2026-11-28)
            from bms_core import dut_build_clang
            try:
                out["frames"] = ar.frame_scan(res, texts, root, clang=dut_build_clang.find_clang(),
                                              left_out=[o["path"] for o in scan["left_out"]])
            except Exception as e:  # noqa: BLE001 - the scan is a help: the table says it was not read
                out["frames"] = {"frames": [], "read": [], "failed": [{"path": "the copy", "why": f"{type(e).__name__}: {e}"}]}
    out["seconds"] = round(time.monotonic() - started, 1)
    fw["slot_analysis"] = out
    return out


#: what a slot of the CAN controllers and the serial ports does in the simulation (page ②, simulation slots 1, as in the
#: sample of 2026-11-28): one row per slot with the firmware's functions in it
BUS_SLOT_TEXT = {"Virtual_can_config": "→ the platform part sim_can",
                 "Virtual_can_send": "a frame goes out when a node acknowledges (CAN_ACK below)",
                 "Virtual_can_receive": "the frames of your CAN lines below",
                 "Virtual_serial_write": "→ the platform part sim_serial: what the firmware sends is logged, nothing is "
                                         "received"}
#: the events of a CAN controller as bms_core.adapter_rules.simulation_slots names them
CAN_EVENT_TEXT = {"rx fifo0": "a new frame in receive FIFO 0", "rx fifo1": "a new frame in receive FIFO 1",
                  "tx done": "a sent frame of a buffer whose notification is on"}


def _places_text(places: list) -> str:
    """Places "file:line" grouped by file, the files in the order of their first place: "main.c:274 · app.c:298, 2090"."""
    by_file: dict = {}
    for p in places:
        path, _, line = str(p).rpartition(":")
        if not path or not line.isdigit():
            path, line = str(p), ""
        lines = by_file.setdefault(path, [])
        if line and line not in lines:
            lines.append(line)
    return " · ".join(f"{path}:{', '.join(sorted(lines, key=int))}" if lines else path for path, lines in by_file.items())


def _bus_slot_row(slot: str, here: list) -> list:
    """The row of a slot of the CAN controllers or the serial ports: the firmware's functions in it, where the firmware
    calls them and what the slot does."""
    if not here:
        return [f"`{slot}`", "not used by this firmware", "—"]
    names = ", ".join(f"`{s['function']}`" + ("" if s["source"] in ("platform", "firmware")
                                                else f" (team row, marked {s['review']})") for s in here)
    if slot == "Virtual_can_event":
        return [f"`{slot}`", f"{names} (defined by your firmware)",
                "; ".join(f"{CAN_EVENT_TEXT.get(s['op'], s['op'])} calls `{s['function']}`" for s in here)]
    places = _places_text([s["where"][0] for s in here if s["where"]])
    notes = []                                  # the note of the set-up of the controller first: it says which one it is
    for s in sorted(here, key=lambda s: s.get("op") != "can_init"):
        if s["why"] and s["why"] not in notes:
            notes.append(s["why"])
    return [f"`{slot}`", names, " · ".join(x for x in (places, BUS_SLOT_TEXT.get(slot, ""), *notes) if x) or "—"]


def _library_slots(analysis: dict) -> None:
    """Page ②, simulation slots 1: every function of the MCU library the copy uses, by the slot of the simulation it
    fills, with its places; a name without a row of the tables in red. The slots of the CAN controllers and the
    serial ports have one row each (2026-11-28)."""
    slots = analysis.get("slots") or []
    from bms_core.adapter_rules import BUS_SLOTS, LIBRARY_SLOTS
    rows = []
    for slot in LIBRARY_SLOTS:
        here = [s for s in slots if s["slot"] == slot]
        if slot in BUS_SLOTS:
            rows.append(_bus_slot_row(slot, here))
            continue
        if slot == "No effect" and here:
            platform = [s for s in here if s["source"] == "platform" or s["kind"] == "declaration"]
            if platform:
                names = ", ".join(f"`{s['function']}`" for s in platform[:8]) + (
                    f" and {len(platform) - 8} more" if len(platform) > 8 else "")
                rows.append([f"`{slot}`", f"{len(platform)} function(s): {names}", "return success, change nothing"])
            here = [s for s in here if s not in platform]          # rows of the team: each with its mark, below
            if not here:
                continue
        if slot == "Not in the table":
            if not here:
                rows.append([f"`{slot}`", ":green[none]", "every name has a row of the tables"])
            for s in here:
                rows.append([f":red[`{slot}`]", f":red[`{s['function']}`]",
                             f":red[{s['calls']} call(s) · {', '.join(s['where'][:2])}]"])
            continue
        if not here:
            rows.append([f"`{slot}`", "not used by this firmware", "—"])
        for s in here:
            source = "" if s["source"] in ("platform", "firmware") else f" · team row, marked {s['review']}"
            where = (f"{s['calls']} call(s) · {', '.join(s['where'][:2])}" if s["calls"] else s["why"] or "—") + source
            rows.append([f"`{slot}`", f"`{s['prototype']}`", where])
    st.markdown(_md_table(["Slot", "Your firmware's function", "Where from"], rows))
    red = [r for r in analysis.get("red") or [] if r["what"] != "function"]
    for r in red:
        st.markdown(f":red[**{r['what']} `{r['name']}`**: {r['why']}]" + (f" ({', '.join(r['where'][:2])})" if r["where"] else ""))


#: what a function the tables lack may do (page ②, a red slot): the kind and the operation of its row of the team table
RED_KINDS = {
    "returns a value and changes nothing": ("constant", None),
    "the time of the MCU in ms": ("translate", "tick_ms"),
    "writes a pin": ("translate", "pin_write"),
    "reads a pin": ("translate", "pin_read"),
    "toggles a pin": ("translate", "pin_toggle"),
    "sets a pin up": ("translate", "pin_config"),
    "reads the gauge over the bus": ("translate", "bus_read"),
    "writes the gauge over the bus": ("translate", "bus_write"),
    "its C body (yours, or one a language model writes)": ("body", None),
}


def _ask_body(table, prototype: str, where: list, fw: dict) -> tuple[str, str]:
    """The body of one function from the command line tool of this PC that is logged in (the account's subscription;
    never an API key): (body, why not). Sent: the prototype, the lines around its calls and the two part headers."""
    from bms_core import adapter_ai as aa
    from bms_core import adapter_rules as ar
    backend = aa.backend_by_name("cli")
    problem = backend.problem()
    if problem:
        return "", problem
    try:
        answer, _info = backend.draft(ar.BODY_SYSTEM, ar.body_request(table, prototype, where, ar.firmware_texts(fw["src"])),
                                      ar.BODY_SCHEMA)
    except (aa.BackendError, ar.RulesError) as e:
        return "", str(e)
    return str((answer or {}).get("body") or "").strip("\n"), ""


def _red_slots(fw: dict, analysis: dict) -> None:
    """Page ②, simulation slots 1, the red names: for each function a row of the team table of this PC (its prototype,
    what it does, the fields that a platform row of the same types suggests, or its body), and declarations for the
    other names, kept with the review mark of the person (bms_core.adapter_rules). A row marked unsure is used; a body
    counts only once it is marked right."""
    from bms_core import adapter_rules as ar
    red = analysis.get("red") or []
    if not red or not analysis.get("sdk"):
        return
    path = ar.team_table_path(ADAPTER_ROWS_DIR, analysis["sdk"])
    try:
        table = ar.with_team_rows(ar.load_table(analysis["sdk"]), path)
    except ar.RulesError as e:
        st.error(f"The team table cannot be read: {e}.")
        return
    sha12 = fw["content_sha256"][:12]
    st.markdown(f"**Fill the red slots** with rows of the team table of this PC ({_rel(path)}): what each function does "
                "in the simulation, with your review mark. A row the platform should have for everyone goes into "
                "dut/adapter_tables by a pull request.")
    who = st.text_input("Your name (kept with every row you give)", key=f"redby_{sha12}")

    def now() -> str:
        return datetime.now(timezone.utc).isoformat(timespec="seconds")

    for r in [x for x in red if x["what"] == "function"]:
        name = r["name"]
        k = f"{sha12}_{name}"
        with st.expander(f"{name} · {', '.join(r['where'][:2]) or 'used by the firmware'}", expanded=True):
            proto = st.text_input("Its prototype, as the vendor's header declares it", key=f"redproto_{k}",
                                  placeholder=f"HAL_StatusTypeDef {name}(void *handle, uint32_t value)")
            what = st.selectbox("What it does in the simulation", list(RED_KINDS), key=f"redkind_{k}")
            kind, op = RED_KINDS[what]
            if not proto.strip():
                st.caption("Give its prototype first: the row is checked against it.")
                continue
            try:
                suggested = ar.suggest_row(table, proto, kind, op)
            except ar.RulesError as e:
                st.error(f"{e}.")
                continue
            row = {"name": suggested["name"], "prototype": suggested["prototype"], "kind": kind,
                   **({"op": op} if op else {}), "needs": suggested.get("needs") or []}
            if kind == "body":
                if st.checkbox(f"I agree that the prototype and the lines of the firmware around the calls of {name} are "
                               "sent to Anthropic through the claude command line tool of this PC", key=f"redconsent_{k}") \
                        and st.button("Ask a language model for this body", key=f"redask_{k}"):
                    with st.spinner("asking the claude command line tool of this PC..."):
                        body, why = _ask_body(table, proto, r["where"], fw)
                    if why:
                        st.error(f"No body: {why}.")
                    else:
                        st.session_state[f"redbody_{k}"] = body
                        st.session_state[f"redorigin_{k}"] = "model"
                body_text = st.text_area("Its body (the statements between the braces)", key=f"redbody_{k}", height=140)
                row["body"] = body_text
                origin = st.session_state.get(f"redorigin_{k}", "picked")
                if origin == "model":
                    st.caption("A language model wrote this body: it counts only once you mark it right, after reading it.")
            else:
                origin = "picked"
                for field, value in suggested.items():
                    if field in ("name", "prototype", "kind", "op", "needs"):
                        continue
                    st.session_state.setdefault(f"redfield_{field}_{k}_{op}",
                                                "; ".join(value) if isinstance(value, list) else str(value))
                    typed = st.text_input(field, key=f"redfield_{field}_{k}_{op}")
                    row[field] = [x.strip() for x in typed.split(";") if x.strip()] if isinstance(value, list) else typed
            review = st.radio("Your review of this row", ["unsure", "right"], horizontal=True, key=f"redreview_{k}")
            if st.button("Keep this row in the team table", key=f"redkeep_{k}", disabled=not who.strip()):
                try:
                    ar.record_team_row(path, table, row, review=review, by=who, utc=now(), origin=origin)
                except ar.RulesError as e:
                    st.error(f"Not kept: {e}.")
                else:
                    fw.pop("slot_analysis", None)
                    st.rerun()
    others = [x for x in red if x["what"] != "function"]
    if others:
        st.markdown("**Names without a declaration**: " + ", ".join(f"`{x['name']}` ({x['what']})" for x in others))
        text = st.text_area("C declarations for them (typedef, struct, enum, #define; no function)",
                            key=f"reddecltext_{sha12}", height=100)
        if st.button("Keep these declarations in the team table", key=f"reddeclkeep_{sha12}",
                     disabled=not who.strip() or not text.strip()):
            try:
                ar.record_team_declaration(path, table, ident=f"team_{sha12}_{len(table.declarations)}", text=text,
                                           by=who, utc=now())
            except ar.RulesError as e:
                st.error(f"Not kept: {e}.")
            else:
                fw.pop("slot_analysis", None)
                st.rerun()


def _protection_slots(rs) -> None:
    """Page ②, simulation slots 2: the thresholds and delays the virtual gauge of an adapter runs its protections with,
    as page ③ holds them (from a gauge settings file there, or from the requirement set)."""
    params = _dut_params()
    if params is None:
        st.caption("No DUT configuration yet: page ③ derives one from the requirement set or takes a gauge settings file "
                   "(.gg.csv). The virtual gauge runs its protections with it.")
        return
    ms = 1000.0 * float(params.get("ts_s") or rs.ts_s)
    units = {"COV": "V", "CUV": "V", "OCC": "A", "OCD": "A", "OT": "°C", "UT": "°C"}
    rows = [[f"**{ch}**", f"{params['thresholds'][2 * i]:g} {units.get(ch, '')}", f"{params['delays'][2 * i] * ms:g} ms",
             f"{params['thresholds'][2 * i + 1]:g} {units.get(ch, '')}", f"{params['delays'][2 * i + 1] * ms:g} ms"]
            for i, ch in enumerate(CHANNELS_V2)]
    st.markdown(_md_table(["", "Trip threshold", "Trip delay", "Recovery threshold", "Recovery delay"], rows))
    gauge = params.get("gauge_file") or {}
    st.caption((f"From the gauge settings file {gauge['file']} ({gauge.get('slots_from_file')} of 24 values from the file). "
                if gauge else f"{_params_caption(params)}. ")
               + "Page ③ sets these values (\"Gauge IC settings (.gg.csv)\"); no file of the adapter holds one of them.")


def _board_slots(fw: dict, analysis: dict) -> dict:
    """Page ②, simulation slots 3: the board logic, slot by slot, checked by bms_core.adapter_board while it is typed.
    Returns {"text", "board" (None while a line is not taken), "problem", "charger_voltage_v", "series_cells"}."""
    from bms_core import adapter_board as ab
    sha12 = fw["content_sha256"][:12]
    ns = int(st.session_state.pack["ns"])
    pins = analysis.get("pins") or {}
    funcs = analysis.get("functions") or {}
    # the defaults go into the session, not into the widgets: a kept value handed back must not meet a value=
    st.session_state.setdefault(f"slot_charger_v_{sha12}", round(4.2 * ns, 2))
    st.session_state.setdefault(f"slot_charger_{sha12}", "Cmd.CHARGER_PRESENT")
    if pins:
        st.caption("Pins your firmware names: " + ", ".join(f"`{n}` (port {p}, pin {q})" for n, (p, q) in sorted(pins.items()))
                   + ". Signals: `Cmd.<command>`, `GaugeIC.<CHG, DSG, SDM, SDV, EMSHUT, PF, ShutDown, Valid>`, "
                   "`MCU.<pin>`; `AND`, `OR`, `NOT`, `= Low`, `= High`, `rise(x)`, `fall(x)`.")
    c1, c2 = st.columns(2)
    c1.markdown(f"**Series cells:** {ns} (page ①)")
    charger_v = c2.number_input("Charger voltage at the pack terminal [V]", min_value=0.0, max_value=100.0, step=0.1,
                                key=f"slot_charger_v_{sha12}")
    names = st.text_area("Names of your own (optional; one per line, name := condition)", key=f"slot_names_{sha12}",
                         height=68, placeholder="held := MCU.PWR_HOLD = High")
    power_off = st.text_input("MCU_Power_off := (the MCU has no supply)", key=f"slot_power_off_{sha12}",
                              placeholder="MCU.PWR_HOLD = Low")
    wake = st.text_input("MCU_Wake := (the supply comes back; empty: the supply follows MCU_Power_off)",
                         key=f"slot_wake_{sha12}", placeholder="rise(Cmd.BUTTON) OR rise(Cmd.CHARGER_PRESENT)")
    inputs = st.text_area("Input pins the board drives (one per line, MCU.<pin> := condition)", key=f"slot_inputs_{sha12}",
                          height=68, placeholder="MCU.SHUTDN := NOT Cmd.BUTTON")
    c3, c4 = st.columns(2)
    fault = c3.selectbox("FAULT_RESET", ["none", "restart"], key=f"slot_fault_{sha12}",
                         format_func=lambda v: "restart the MCU (its start-up again)" if v == "restart" else "no effect")
    shutdown = c4.selectbox("SHUTDOWN_REQUEST", ["none"] + [f"call {f}()" for f in sorted(funcs)],
                            key=f"slot_shutdown_{sha12}",
                            help="A function of your firmware's headers that takes nothing, called once when the command "
                                 "goes from 0 to 1.")
    charger = st.text_input("CHARGER := (a charger is at the pack terminal)", key=f"slot_charger_{sha12}")
    controllers = analysis.get("can_controllers") or []
    can = _uses_can(analysis)
    table_lines, table_power = [], ""
    if can:
        can_lines, can_ack, can_off = _can_inputs(sha12, controllers)
        table_lines, table_power = _frame_table(fw, analysis, sha12, controllers)
    lines = [ln.strip() for ln in names.splitlines() if ln.strip()]
    supply_off = power_off.strip()
    if table_power:                                  # the frame table: a frame of the firmware cuts the supply too
        supply_off = f"({supply_off}) OR {table_power}" if supply_off else table_power
    if supply_off:
        lines.append(f"MCU_Power_off := {supply_off}")
    if wake.strip():
        lines.append(f"MCU_Wake := {wake.strip()}")
    lines += [ln.strip() for ln in inputs.splitlines() if ln.strip()]
    lines += [f"FAULT_RESET := {fault}", f"SHUTDOWN_REQUEST := {shutdown}"]
    if charger.strip():
        lines.append(f"CHARGER := {charger.strip()}")
    if can:
        lines += [ln.strip() for ln in can_lines.splitlines() if ln.strip()]
        lines += table_lines
        if can_ack.strip():
            lines.append(f"CAN_ACK := {can_ack.strip()}")
        if can_off.strip():
            lines.append(f"CAN_Power_off := {can_off.strip()}")
    text = "\n".join(lines)
    period_ms = max(1, int(round(1000.0 * float(_reqset().ts_s))))      # the CAN lines go in multiples of it
    try:
        board = ab.parse_board(text, pins=pins, pins_spec=analysis.get("pins_spec") or {}, functions=sorted(funcs),
                               period_ms=period_ms)
        problem = ""
    except ab.BoardError as e:
        board, problem = None, str(e)
        bad = re.match(r"line (\d+): ", problem)
        if bad and 0 < int(bad.group(1)) <= len(lines):
            problem = f"`{lines[int(bad.group(1)) - 1]}`: {problem.split(': ', 1)[1]}"
    if board is not None:
        supply = ("latched: MCU_Wake gives it back, MCU_Power_off takes it at the end of a period" if board.latched
                  else "a level: the MCU has its supply while MCU_Power_off does not hold")
        st.success(f"Checked: {len(board.given)} slot(s) given, {len(board.inputs)} input pin(s); the MCU supply is {supply}."
                   + (_can_lines_text(board, controllers) if can else ""))
    else:
        st.error(f"Not taken: {problem}.")
    return {"text": text, "board": board, "problem": problem, "charger_voltage_v": float(charger_v), "series_cells": ns}


def _uses_can(analysis: dict) -> bool:
    """Whether a function of the copy has a CAN row of the tables (then page ② asks for the CAN part of the board)."""
    return any(str(s.get("op") or "").startswith("can_") for s in analysis.get("slots") or [])


def _can_inputs(sha12: str, controllers: list) -> tuple:
    """Page ②, simulation slots 3, the CAN part (the sample of 2026-11-28): the frames the system sends to the
    firmware, CAN_ACK and CAN_Power_off. Returns what was typed (lines, CAN_ACK, CAN_Power_off)."""
    named = []
    for c in controllers:
        notes = c["where"][:1] + ([f"its lines `CAN{c['controller'] + 1}.RX`"] if c["controller"] else [])
        named.append(f"`{c['name']}`" + (f" ({'; '.join(notes)})" if notes else ""))
    st.caption((f"CAN controllers your firmware names: {', '.join(named)}. " if controllers else
                "Your firmware uses CAN controllers of the table. ")
               + "Write the frames the system sends to it with `CAN.RX <id> every <n> ms [while <condition>] := <bytes>` "
               "or `CAN.RX <id> on rise(<condition>) := <bytes>` (`CAN2.RX` for the second controller); a byte is 0 to "
               "255 or a condition (0 or 1).")
    lines = st.text_area("Frames the system sends to the firmware (one per line)", key=f"slot_can_rx_{sha12}", height=68,
                         placeholder="CAN.RX 0x030 every 100 ms while Cmd.HEARTBEAT := 1, 0")
    ack = st.text_input("CAN_ACK := (another node acknowledges the firmware's frames; empty: always)",
                        key=f"slot_can_ack_{sha12}", placeholder="Cmd.HEARTBEAT")
    off = st.text_input("CAN_Power_off := (the CAN transceiver has no supply; empty: never)",
                        key=f"slot_can_power_off_{sha12}", placeholder="MCU.BUCK_IN = Low")
    return lines, ack, off


def _can_lines_text(board, controllers: list) -> str:
    """The CAN part of the line "Checked:" of the board logic: every CAN line with its controller, and the two slots."""
    names = {c["controller"]: c["name"] for c in controllers}
    said = []
    for f in board.frames:
        ident = f"0x{f['id']:08X}" if f["extended"] else f"0x{f['id']:03X}"
        bus = names.get(f["controller"], f"controller {f['controller'] + 1} (your firmware names none)")
        when = re.search(r"(?i)\b(every\s+\d+\s*ms.*|on\s+.*)$", f["text"].partition(":=")[0].strip())
        n = len(f["data"])
        said.append(f"{ident} to {bus}, {n} byte{'' if n == 1 else 's'}" + (f", {when.group(1)}" if when else "")
                    + _fields_said(f))
    k = len(said)
    text = (f" {k} CAN line{'' if k == 1 else 's'}: " + "; ".join(said)) if said else " No CAN line: the system sends no frame"
    ack, off = "CAN_ACK" in board.given, "CAN_Power_off" in board.given
    users = _signal_users(board)
    signals = (f" {len(users)} signal{'' if len(users) == 1 else 's'} of your firmware's frames: {', '.join(users)}."
               if users else "")
    if ack and off:
        return text + "; CAN_ACK and CAN_Power_off given." + signals
    return (text + "; " + ("CAN_ACK given" if ack else "CAN_ACK empty: a node always acknowledges") + "; "
            + ("CAN_Power_off given" if off else "CAN_Power_off empty: the transceiver always has its supply") + "."
            + signals)


def _fields_said(frame: dict) -> str:
    """", with 4 fields (Pack.Current_A, Pack.Temperature_C, a counter, crc8)" of a CAN line with fields, else ""."""
    fields = frame.get("fields") or []
    if not fields:
        return ""
    said = [f"Pack.{fd['value']}" if fd["kind"] == "value" else
            ("a counter" if fd["kind"] == "counter" else fd["algo"] if fd["kind"] == "checksum" else
             "a constant" if fd["kind"] == "const" else "a condition") for fd in fields]
    return f", with {len(fields)} field{'' if len(fields) == 1 else 's'} ({', '.join(said)})"


def _signal_users(board) -> list:
    """The slots of the board logic that read a frame of the firmware (CAN.TX), in the order of the page."""
    def reads(tree) -> bool:
        return isinstance(tree, tuple) and (tree[0] == "tx" or any(reads(t) for t in tree[1:] if isinstance(t, tuple)))
    trees = dict(board.switches)
    for slot in ("MCU_Power_off", "MCU_Wake", "CHARGER"):
        trees[slot] = board.slots.get(slot)
    trees.update({f"MCU.{name}": tree for name, _, tree in board.inputs})
    trees.update({"CAN_ACK": board.can_ack, "CAN_Power_off": board.can_power_off})
    return [slot for slot, tree in trees.items() if reads(tree)]


# ------------------------------------------------------------------------------------------------ the frame table
#: the rows of the frame table of page ② (the sample the lead approved on 2026-11-28): the values of the pack the
#: platform puts into frames, and what a frame of the firmware does on the board
FRAME_VALUE_ROWS = (("Current_A", "Pack current (A, + while charging)", "A"),
                    ("MaxCell_V", "Highest cell voltage (V)", "V"),
                    ("MinCell_V", "Lowest cell voltage (V)", "V"),
                    ("Voltage_V", "Stack voltage (V, as the virtual gauge gives it)", "V"),
                    ("Temperature_C", "Temperature (°C)", "°C"))
FRAME_SIGNAL_ROWS = (("CHG_SWITCH", "Closes the charge path (CHG_SWITCH, in series with the charge FET of the gauge)"),
                     ("DSG_SWITCH", "Closes the discharge path (DSG_SWITCH)"),
                     ("MCU_Power_off", "Cuts the supply of the MCU (OR with MCU_Power_off above)"))
FRAME_CONSENT = ("I agree that the rows of this table, the frames the scan found and the lines of the firmware around them "
                 "(±3 lines) are sent to Anthropic through the claude command line tool of this PC")


def _id_key(text: str) -> str:
    """An identifier as typed ("0x100", "256") in one spelling ("0x100"), or the text when it is no number."""
    try:
        return f"0x{int(str(text).strip(), 0):X}"
    except ValueError:
        return str(text).strip()


def _field_where(f: dict) -> str:
    """The place of a field the scan found, as a CAN.RX line writes it ("bytes 0-1 little signed", "byte 3 bits 0-3")."""
    first, length = int(f["first"]), int(f["length"])
    sign = " signed" if f.get("signed") else ""
    byte, bit = divmod(first, 8)
    if length >= 16 and bit == 0 and length % 8 == 0:
        return f"bytes {byte}-{byte + length // 8 - 1} {f.get('order') or 'little'}{sign}"
    if length == 8 and bit == 0:
        return f"byte {byte}{sign}"
    if length == 1:
        return f"byte {byte} bit {bit}"
    return f"byte {byte} bits {bit}-{bit + length - 1}{sign}"


def _frame_prefill(scan: dict) -> list:
    """[(key, value, row, origin)] that the scan of the frames gives the table: the rows its variables name, and the
    length, counter and checksum byte of the frames that carry them."""
    out, rows, frames = [], set(), {}
    for f in scan.get("frames") or []:
        if f.get("id") is None:
            continue
        ident = f"0x{f['id']:X}"
        for x in f.get("fields") or []:
            row = (x.get("suggest") or {}).get("row")
            if not row or row in rows:
                continue
            rows.add(row)
            how = ("scan", x["where"])
            if f["direction"] == "receives":
                s = x["suggest"]
                out += [(f"v_{row}_id", ident, row, how), (f"v_{row}_where", _field_where(x), row, how),
                        (f"v_{row}_factor", f"{s['factor']:g}", row, how), (f"v_{row}_offset", f"{s['offset']:g}", row, how)]
                frames[ident] = f
            else:
                out += [(f"s_{row}_id", ident, row, how), (f"s_{row}_where", _field_where(x), row, how),
                        (f"s_{row}_is", "1", row, how)]
    for ident, f in frames.items():
        used = [b for x in f.get("fields") or [] for b in x.get("bytes") or []]
        if f.get("counter"):
            used += f["counter"].get("bytes") or []
            out.append((f"f_{ident}_counter", _field_where(f["counter"]), ident, ("scan", f["counter"]["where"])))
        if f.get("checksum"):
            used.append(int(f["checksum"]["byte"]))
            out.append((f"f_{ident}_checksum_byte", f"byte {f['checksum']['byte']}", ident, ("scan", f["checksum"]["where"])))
        if used:
            out.append((f"f_{ident}_bytes", str(max(used) + 1), ident, ("scan", f["where"])))
    return out


def _found_text(scan: dict) -> str:
    """The frames the scan found, one line each (page ②, "Found in your firmware")."""
    lines = []
    for f in scan.get("frames") or []:
        ident = "an identifier the scan did not find" if f.get("id") is None else f"`0x{f['id']:X}`"
        parts = []
        for x in f.get("fields") or []:
            where = _field_where(x)
            if f["direction"] == "receives":
                parts.append(f"{where} → `{x.get('variable') or '?'}`")
            elif x["kind"] == "constant":
                parts.append(f"{where} = `0x{int(x['value']):02X}`")
            else:
                parts.append(f"{where} ← `{x.get('variable') or '?'}`")
        if f.get("counter"):
            parts.append(f"{_field_where(f['counter'])} → a counter (`{f['counter'].get('variable')}`)")
        if f.get("checksum"):
            parts.append(f"byte {f['checksum']['byte']} compared with `{f['checksum']['function']}(...)`")
        lines.append(f"- {f['direction']} {ident} ({f['where']})" + (": " + ", ".join(parts) if parts else
                                                                       ": its bytes were not found (handed on deeper, or in a structure)"))
    return "\n".join(lines)


def _frame_fill_start(sha12: str, blanks: dict, frames: list, texts: dict) -> dict:
    """Ask the command line tool of this PC (the account's subscription, never an API key) for the blanks of the frame
    table, in a thread beside the page; the job: {"started", "done", "cells", "dropped", "error", "thread"}."""
    from bms_core import adapter_ai as aa
    from bms_core import adapter_rules as ar
    job = {"started": time.time(), "done": False, "cells": None, "dropped": [], "error": "", "thread": None}

    def run() -> None:
        try:
            backend = aa.backend_by_name("cli")
            problem = backend.problem()
            if problem:
                job["error"] = problem
                return
            answer, _info = backend.draft(ar.FRAMES_SYSTEM, ar.frames_request(blanks, frames, texts), ar.FRAMES_SCHEMA)
            job["cells"], job["dropped"] = ar.frames_answer(answer or {}, blanks)
        except Exception as e:  # noqa: BLE001 - the page says what went wrong; the table keeps what it has
            job["error"] = f"{type(e).__name__}: {e}"
        finally:
            job["done"] = True

    job["thread"] = threading.Thread(target=run, name="frame-table-fill", daemon=True)
    st.session_state[f"ft_job_{sha12}"] = job
    job["thread"].start()
    return job


def _frame_fill_take(sha12: str) -> None:
    """The cells of a model's answer that came back go into the blanks of the table (before its widgets are drawn); a
    cell a person filled stays as it is."""
    job = st.session_state.get(f"ft_job_{sha12}")
    if job is None:
        return
    if not job["done"] and _draft_waits():
        job["thread"].join()
    if not job["done"]:
        return
    st.session_state.pop(f"ft_job_{sha12}", None)
    origin = st.session_state.setdefault(f"ft_origin_{sha12}", {})
    given = st.session_state.setdefault(f"ft_given_{sha12}", {})
    put = []
    for kind, prefix, cols in (("values", "v", ("id", "where", "factor", "offset")),
                               ("signals", "s", ("id", "where", "is")),
                               ("frames", "f", ("bytes", "counter", "checksum_byte", "checksum"))):
        for row, cell in ((job["cells"] or {}).get(kind) or {}).items():
            for col in cols:
                key = f"ft_{prefix}_{row}_{col}_{sha12}"
                value = cell.get(col)
                value = (f"{value:g}" if isinstance(value, float) else str(value)) if value not in (None, "") else ""
                if value and not str(st.session_state.get(key) or "").strip():
                    st.session_state[key] = value
                    given[f"{prefix}_{row}_{col}"] = value
                    origin[row] = ("model", cell.get("why") or "")
                    put.append(row)
    st.session_state[f"ft_said_{sha12}"] = {"put": sorted(set(put)), "dropped": job["dropped"], "error": job["error"]}


@st.fragment(run_every=1)
def _frame_fill_watch(sha12: str) -> None:
    """While a model fills the blanks: the time so far; the whole page again when it has answered."""
    job = st.session_state.get(f"ft_job_{sha12}")
    if job is None:
        return
    if job["done"]:
        st.rerun()
    st.info(f"A language model is filling the blanks of the frame table ({_elapsed(time.time() - job['started'])} so far).")


def _filled_by(sha12: str, row: str, keys: list) -> str:
    """Who filled a row: the scan (with the place) or a model (unsure until a person ticks Use), or you."""
    ss = st.session_state
    given = ss.get(f"ft_given_{sha12}") or {}
    values = {k: str(ss.get(f"ft_{k}_{sha12}") or "").strip() for k in keys}
    if not any(values.values()):
        return "—"
    if any(k in given and values[k] != given[k] for k in keys) or not any(k in given for k in keys):
        return "you"
    how, what = (ss.get(f"ft_origin_{sha12}") or {}).get(row, ("you", ""))
    return f"{how} · {what}" if how == "scan" else (f"model · {what}" if what else "model")


def _frame_lines(sha12: str, controllers: list) -> tuple:
    """(lines, power condition) the ticked rows of the frame table give the board logic: the CAN.RX line of every frame
    with its fields, counter and checksum, CHG_SWITCH and DSG_SWITCH, and the condition that cuts the MCU supply."""
    ss = st.session_state

    def get(key: str) -> str:
        return " ".join(str(ss.get(f"ft_{key}_{sha12}") or "").split())

    def bus(key: str, way: str) -> str:
        name = ss.get(f"ft_{key}_bus_{sha12}")
        c = next((x["controller"] for x in controllers if x["name"] == name), 0)
        return f"CAN{c + 1 if c else ''}.{way}"

    def ident(text: str) -> str:
        key = _id_key(text)
        try:
            return key + (" extended" if int(key, 16) > 0x7FF else "")
        except ValueError:
            return text

    lines, frames = [], {}
    for row, _label, _unit in FRAME_VALUE_ROWS:
        if ss.get(f"ft_v_{row}_use_{sha12}") and get(f"v_{row}_id"):
            frames.setdefault(_id_key(get(f"v_{row}_id")), []).append(row)
    for key, rows in frames.items():
        spaces = [int(x) for r in rows for x in re.findall(r"\d", get(f"v_{r}_where").split(" bit")[0])]
        for extra in (get(f"f_{key}_counter"), get(f"f_{key}_checksum_byte")):
            spaces += [int(x) for x in re.findall(r"\d", extra.split(" bit")[0])]
        n = get(f"f_{key}_bytes") or str(max(spaces, default=7) + 1)
        n = int(n) if n.isdigit() and 1 <= int(n) <= 8 else 8
        head = f"{bus('f_' + key, 'RX')} {ident(key)}"
        lines.append(f"{head} {get(f'f_{key}_sent') or 'every 100 ms'} := " + ", ".join(["0"] * n))
        for r in rows:
            expr = f"Pack.{r}"
            factor, offset = get(f"v_{r}_factor"), get(f"v_{r}_offset")
            if factor and factor not in ("1", "1.0"):
                expr += f" * {factor}"
            try:
                o = float(offset) if offset else 0.0
                expr += f" + {offset}" if o > 0 else (f" - {offset.lstrip('-')}" if o < 0 else "")
            except ValueError:
                expr += f" + {offset}"
            lines.append(f"{head} {get(f'v_{r}_where')} := {expr}")
        if get(f"f_{key}_counter"):
            lines.append(f"{head} {get(f'f_{key}_counter')} := counter")
        if get(f"f_{key}_checksum_byte") and get(f"f_{key}_checksum"):
            lines.append(f"{head} {get(f'f_{key}_checksum_byte')} := {get(f'f_{key}_checksum')}")
    power = ""
    for row, _label in FRAME_SIGNAL_ROWS:
        if not (ss.get(f"ft_s_{row}_use_{sha12}") and get(f"s_{row}_id") and get(f"s_{row}_where")):
            continue
        cond = f"{bus('s_' + row, 'TX')} {ident(get(f's_{row}_id'))} {get(f's_{row}_where')} = {get(f's_{row}_is') or '1'}"
        if row == "MCU_Power_off":
            power = cond
        else:
            lines.append(f"{row} := {cond}")
    return lines, power


def _frame_table(fw: dict, analysis: dict, sha12: str, controllers: list) -> tuple:
    """Page ②, simulation slots 3, the frame table (the sample the lead approved on 2026-11-28): one row per value the
    platform can put into a frame and per thing a frame of the firmware can do on the board, pre-filled by the scan of
    the frames, blanks filled by a model on request or by the person; a row counts when its Use is ticked. Returns
    (lines, power condition) for the board logic (_frame_lines)."""
    ss = st.session_state
    scan = analysis.get("frames") or {}
    _frame_fill_take(sha12)
    given = ss.setdefault(f"ft_given_{sha12}", {})
    origin = ss.setdefault(f"ft_origin_{sha12}", {})
    if not ss.get(f"ft_prefilled_{sha12}"):
        for key, value, row, how in _frame_prefill(scan):
            ss.setdefault(f"ft_{key}_{sha12}", value)
            given[key] = value
            origin.setdefault(row, how)
        ss[f"ft_prefilled_{sha12}"] = True
    names = [c["name"] for c in controllers]
    st.markdown("**Frame table** · values of your pack in the frames your firmware gets, and the frames of your firmware "
                "that act on the board")
    st.caption("The platform has one row for each value it can put into a frame, and one for each thing a frame of your "
               "firmware can do on the board. Fill the rows your firmware uses and leave the others empty (empty: it does "
               "not get or send that on CAN). A scan of your code fills what it finds, a language model the blanks if you "
               "ask, you the rest; a row counts only when you tick **Use**. The board translates bits and values; what the "
               "firmware decides with them stays the firmware's.")
    st.markdown("Values your firmware gets in frames")
    widths = [2.6, 1.0, 2.0, 0.8, 0.8, 2.6, 0.5]
    head = st.columns(widths)
    for c, words in zip(head, ["Value of the pack", "Frame", "Where in the frame", "× factor", "\\+ offset", "Filled by", "Use"]):
        c.caption(words)
    for row, label, _unit in FRAME_VALUE_ROWS:
        c = st.columns(widths)
        c[0].markdown(label)
        c[1].text_input("Frame", key=f"ft_v_{row}_id_{sha12}", label_visibility="collapsed", placeholder="0x…")
        c[2].text_input("Where in the frame", key=f"ft_v_{row}_where_{sha12}", label_visibility="collapsed",
                        placeholder="e.g. bytes 0-1 little signed")
        c[3].text_input("Factor", key=f"ft_v_{row}_factor_{sha12}", label_visibility="collapsed", placeholder="1")
        c[4].text_input("Offset", key=f"ft_v_{row}_offset_{sha12}", label_visibility="collapsed", placeholder="0")
        c[5].caption(_filled_by(sha12, row, [f"v_{row}_{k}" for k in ("id", "where", "factor", "offset")]))
        c[6].checkbox("Use", key=f"ft_v_{row}_use_{sha12}", label_visibility="collapsed")
    carried = []
    for row, _label, _unit in FRAME_VALUE_ROWS:
        key = _id_key(str(ss.get(f"ft_v_{row}_id_{sha12}") or ""))
        if key and key not in carried:
            carried.append(key)
    if carried:
        st.markdown("The frames that carry them")
        fw_widths = [0.8, 1.0, 0.6, 2.4, 1.6, 1.0, 2.4] + ([1.2] if len(names) > 1 else [])
        head = st.columns(fw_widths)
        for c, words in zip(head, ["Frame", "Bytes", "", "Sent", "Counter", "Checksum byte", "Checksum"]
                            + (["Bus"] if len(names) > 1 else [])):
            c.caption(words)
        for key in carried:
            c = st.columns(fw_widths)
            c[0].markdown(f"`{key}`")
            c[1].text_input("Bytes", key=f"ft_f_{key}_bytes_{sha12}", label_visibility="collapsed", placeholder="8")
            c[3].text_input("Sent", key=f"ft_f_{key}_sent_{sha12}", label_visibility="collapsed",
                            placeholder="every 100 ms")
            c[4].text_input("Counter", key=f"ft_f_{key}_counter_{sha12}", label_visibility="collapsed",
                            placeholder="e.g. byte 3 bits 0-3")
            c[5].text_input("Checksum byte", key=f"ft_f_{key}_checksum_byte_{sha12}", label_visibility="collapsed",
                            placeholder="e.g. byte 4")
            c[6].text_input("Checksum", key=f"ft_f_{key}_checksum_{sha12}", label_visibility="collapsed",
                            placeholder="e.g. crc8 0x1D init 0xFF xor 0xFF")
            if len(names) > 1:
                c[7].selectbox("Bus", names, key=f"ft_f_{key}_bus_{sha12}", label_visibility="collapsed")
    st.markdown("Frames of your firmware that act on the board")
    sw_widths = [3.4, 1.0, 1.8, 0.8, 2.6, 0.5] + ([1.2] if len(names) > 1 else [])
    head = st.columns(sw_widths)
    for c, words in zip(head, ["What it does on the board", "Frame", "Where in the frame", "Is", "Filled by", "Use"]
                        + (["Bus"] if len(names) > 1 else [])):
        c.caption(words)
    for row, label in FRAME_SIGNAL_ROWS:
        c = st.columns(sw_widths)
        c[0].markdown(label)
        c[1].text_input("Frame", key=f"ft_s_{row}_id_{sha12}", label_visibility="collapsed", placeholder="0x…")
        c[2].text_input("Where in the frame", key=f"ft_s_{row}_where_{sha12}", label_visibility="collapsed",
                        placeholder="e.g. byte 0 bit 1")
        c[3].text_input("Is", key=f"ft_s_{row}_is_{sha12}", label_visibility="collapsed", placeholder="1")
        c[4].caption(_filled_by(sha12, row, [f"s_{row}_{k}" for k in ("id", "where", "is")]))
        c[5].checkbox("Use", key=f"ft_s_{row}_use_{sha12}", label_visibility="collapsed")
        if len(names) > 1:
            c[6].selectbox("Bus", names, key=f"ft_s_{row}_bus_{sha12}", label_visibility="collapsed")
    found = _found_text(scan)
    st.markdown("Found in your firmware (read by the compiler; one call deep)" + (":\n\n" + found if found else
                ": no frame (the scan reads the calls of the send and receive functions of the table)."))
    for f in scan.get("failed") or []:
        st.caption(f"Not read: {f['path']}: {f['why']}")
    said = ss.pop(f"ft_said_{sha12}", None)
    if said:
        if said.get("error"):
            st.error(f"The language model gave no cells: {said['error']}.")
        else:
            st.success("The language model filled the rows " + (", ".join(said["put"]) or "(none: nothing was blank that "
                       "it could fill)") + ". They count only when you tick Use."
                       + (" Left out: " + "; ".join(said["dropped"]) + "." if said.get("dropped") else ""))
    blanks = {"values": [r for r, _l, _u in FRAME_VALUE_ROWS if not str(ss.get(f"ft_v_{r}_id_{sha12}") or "").strip()],
              "signals": [r for r, _l in FRAME_SIGNAL_ROWS if not str(ss.get(f"ft_s_{r}_id_{sha12}") or "").strip()],
              "frames": [k for k in carried if not (str(ss.get(f"ft_f_{k}_checksum_{sha12}") or "").strip()
                                                    and str(ss.get(f"ft_f_{k}_bytes_{sha12}") or "").strip())]}
    consent = st.checkbox(FRAME_CONSENT, key=f"ft_consent_{sha12}")
    job = ss.get(f"ft_job_{sha12}")
    if st.button("Ask a language model for the blanks", key=f"ft_ask_{sha12}", disabled=not consent or job is not None
                 or not any(blanks.values())):
        from bms_core import adapter_rules as ar
        _frame_fill_start(sha12, blanks, scan.get("frames") or [], ar.firmware_texts(fw["src"]))
        st.rerun()
    if ss.get(f"ft_job_{sha12}") is not None:
        _frame_fill_watch(sha12)
    st.caption("Its cells are marked model and count only when you tick Use. Nothing else of the firmware is sent.")
    lines, power = _frame_lines(sha12, controllers)
    if lines or power:
        st.markdown("Lines the table gives the board logic (checked with the other lines)")
        st.code("\n".join(lines + ([f"MCU_Power_off := ... OR {power}"] if power else [])), language="text")
    return lines, power


def _simulation_slots(fw: dict, rs) -> dict:
    """Page ②, "Simulation slots": everything the simulation connects to the firmware, filled as files are attached
    (the sample the lead approved on 2026-11-27). Returns what a draft from the tables needs: {"ready", "why",
    "rules"} with "rules" = {"board", "series_cells", "charger_voltage_v"} for bms_core.adapter_rules.RulesBackend."""
    st.markdown('<div style="background:#16202E;color:#FFFFFF;padding:8px 14px;margin:10px 0 8px;border-radius:3px">'
                '<b>Simulation slots</b> &nbsp; everything the simulation connects to your firmware; filled as you attach '
                'files</div>', unsafe_allow_html=True)
    with st.spinner("reading the copy with the bundled clang..."):
        analysis = _slot_analysis(fw)
    st.markdown(f"**1 · MCU library → simulation** · "
                + (f"the table {analysis['sdk']} ({analysis['title']}); read by the compiler in {analysis['seconds']:g} s"
                   if analysis.get("sdk") else "no table"))
    if analysis.get("error"):
        st.warning(f"{analysis['error']}.")
    if analysis.get("slots") or analysis.get("red"):
        _library_slots(analysis)
        _red_slots(fw, analysis)
    st.markdown("**2 · Protection settings → DUT configuration**")
    _protection_slots(rs)
    st.markdown("**3 · Board logic** · what the sources do not say: you type it, the platform checks every name and turns "
                "it into C")
    board = _board_slots(fw, analysis)
    red = len(analysis.get("red") or [])
    why = ""
    if not analysis.get("sdk"):
        why = analysis.get("error") or "no table of the platform for this copy"
    elif not analysis.get("entry"):
        why = "the copy defines neither main nor hal_entry: there is no start-up and loop to run"
    elif red:
        why = f"{red} name(s) of the firmware have no row of the tables (in red above)"
    elif board["board"] is None:
        why = f"the board logic is not taken ({board['problem']})"
    if why:
        st.info(f"A draft from the platform's tables is not possible yet: {why}. The draft with a language model below "
                "stays possible.")
    else:
        st.info(f"Every slot is filled: {len(analysis['slots'])} function(s) of the library have a row, and the board logic "
                "is checked. The draft can be made from the platform's tables: no language model, nothing is sent.")
    return {"ready": not why, "why": why, "rules": {"board": board["text"], "series_cells": board["series_cells"],
                                                    "charger_voltage_v": board["charger_voltage_v"]}}


#: the rows of the table of frames that show before the others fold (page ②, as in the sample of 2026-11-28)
FRAMES_SHOWN = 6


def _probes_block(probes: dict, controllers=()) -> None:
    """What a draft from the tables checked of itself before the approval (record "probes"): information, no verdict.
    ``controllers`` name the CAN controllers in the table of frames (bms_core.adapter_rules.can_controllers)."""
    if probes.get("error"):
        st.warning(f"Probes before the approval: not run ({probes['error']}).")
        return
    t = probes.get("table") or {}
    st.markdown(f"**Probes before the approval**: {t.get('probed')} of {t.get('rows')} stand-in(s) probed, "
                f"{t.get('passed')} as their table says.")
    rows = [["✓" if c["ok"] else "✗", c["what"], c["detail"]] for c in (probes.get("system") or {}).get("checks") or []]
    rows += [["✓" if r["ok"] else "✗", f"`{r['function']}`", r["says"]] for r in probes.get("rows") or []]
    if rows:
        st.markdown(_md_table(["", "Probe", "Result"], rows))
    if probes.get("telemetry"):
        _telemetry_block(probes["telemetry"])
    if probes.get("frames"):
        _frames_block(probes["frames"], controllers, (probes.get("system") or {}).get("periods"))
    bus = probes.get("bus") or []
    if bus:
        st.warning("The firmware sends commands the virtual gauge does not answer (a notice, not a verdict): "
                   + "; ".join((f"{b['command']}/{b['value']}" if b.get("subcommand") else b["command"])
                               + (f" ({', '.join(b['places'])})" if b.get("places") else "") for b in bus)
                   + ". For the firmware such a transfer fails, as with a gauge that does not answer.")


#: the values of the telemetry a run shows as "the firmware has", as page ② names them, with the values of the record
#: (bms_core.adapter_board.TELEMETRY_SOURCES) each of them stands for
TELEMETRY_SHOWN = (("cell voltages", ("max_group_voltage_v", "min_group_voltage_v")), ("current", ("pack_current_a",)),
                   ("temperature", ("temperature_c",)), ("state of charge", ("soc_pct",)))


def _telemetry_block(telemetry: dict) -> None:
    """The values the firmware has in a run, as the system probe saw them (record "probes.telemetry", 2026-11-28): one
    line that says which of them the firmware read from the gauge, and behind a fold the registers, the reads and the
    range of each next to that of the pack. Information, no verdict; few words on the page on purpose (the sample the
    lead approved on 2026-11-28, after the feedback that the pages hold too much text)."""
    by_name = {v["name"]: v for v in telemetry.get("values") or []}
    n = int(telemetry.get("periods") or 0)

    def span(low, high, unit: str) -> str:
        return f"{low:g} {unit}" if low == high else f"{low:g} to {high:g} {unit}"

    marks, rows = [], []
    for label, names in TELEMETRY_SHOWN:
        values = [by_name[k] for k in names if k in by_name]
        if not values:
            continue
        has = all(v["periods"] for v in values)
        marks.append(f"{'✓' if has else '–'} {label}")
        first = values[0]
        registers = []
        for r in first["registers"]:
            name, code = r["register"].rsplit(" ", 1)
            reads = ([f"{r['reads']} read(s)"] if r["reads"] else []) + (
                [f"{r['through_0x44']} through `0x44`"] if r.get("through_0x44") else []) + (
                [f"{r['refused']} refused"] if r["refused"] else [])
            registers.append(f"{name} `{code}` · " + (", ".join(reads) or "not read"))
        if has:
            seen = span(min(v["low"] for v in values), max(v["high"] for v in values), first["unit"])
            gap = max(n - int(v["first"]) - v["periods"] for v in values)
            seen += f" (none in {gap} of {n} periods)" if gap > 0 else ""
        else:
            answered = any(r["reads"] or r.get("through_0x44") for r in first["registers"])
            refused = any(r["refused"] for r in first["registers"])
            seen = "no value" + (": too few bytes read" if answered else ": every read was refused" if refused else "")
        packs = [v["pack"] for v in values if v.get("pack")]
        pack = span(min(p[0] for p in packs), max(p[1] for p in packs), first["unit"]) if packs else "—"
        rows.append([label.capitalize(), "; ".join(registers), seen, pack])
    if not rows:
        return
    st.markdown("**Firmware values in a run**: " + " · ".join(marks))
    with st.expander("What your firmware read from the gauge"):
        st.markdown(_md_table(["Value", "Read from the gauge", "In the probe", "The pack"], rows))
        st.caption("The values are the registers of the gauge as your firmware last read them. A value it does not read, "
                   "or whose last read failed, is empty in a run.")


def _frames_block(frames: dict, controllers, periods) -> None:
    """The frames of the system probe (record "probes.frames", 2026-11-28): per CAN controller and identifier what the
    board and the firmware sent, the serial ports, and the notes; information, no verdict."""
    names = {c["controller"]: c["name"] for c in controllers or []}
    can = frames.get("can")
    if can is not None:
        span = f" of the {periods * float(_reqset().ts_s):g} s" if periods else ""
        st.markdown(f"**Frames{span} of the probe**")
        board = [e for e in can if e["direction"] == "board"]
        sent = sorted((e for e in can if e["direction"] != "board"), key=lambda e: (-e["frames"], e["controller"], e["id"]))
        rows = []
        for e in board + sent:
            if e["frames"] > 1:
                every = (f"{e['min_gap_ms']} ms" if e["min_gap_ms"] == e["max_gap_ms"]
                         else f"{e['min_gap_ms']}–{e['max_gap_ms']} ms")
            else:
                every = "once" if e["frames"] == 1 else "—"
            rows.append([names.get(e["controller"], f"CAN controller {e['controller']}"), f"`{e['id']}`",
                         "the board (your CAN line)" if e["direction"] == "board" else "the firmware",
                         str(e["frames"]) + "".join(f" · {e[k]} {k}" for k in ("rejected", "dropped") if e.get(k)),
                         every, f"`{e['bytes']}`" if e["bytes"] else "—"])
        header = ["Bus", "ID", "Sent by", "Frames", "Every", "Last bytes"]
        if rows:
            st.markdown(_md_table(header, rows[:FRAMES_SHOWN]))
        else:
            st.caption("No frame went over the bus.")
        if len(rows) > FRAMES_SHOWN:
            whose = " the firmware sent" if len(board) <= FRAMES_SHOWN else ""
            with st.expander(f"… and {len(rows) - FRAMES_SHOWN} more identifier(s){whose}"):
                st.markdown(_md_table(header, rows[FRAMES_SHOWN:]))
    for p in frames.get("serial") or []:
        last = p["last"].split()
        st.markdown(f"**Serial port {p['key']}**: the firmware sent {p['bytes']} byte(s) in {p['writes']} write(s)"
                    + (f"; the last {len(last)}: `{p['last']}`" if last else "") + ".")
    table = _frame_table_rows(frames)
    if table:
        n = frames.get("periods") or periods
        st.markdown("**What the lines of the frame table did**")
        st.markdown(_md_table(["Line of the frame table", f"In the {n} periods of the probe"], table))
    notes = frames.get("notices") or []
    if notes:
        st.warning("Notes on the frames (information, no verdict): " + "; ".join(notes) + ".")
    else:
        st.caption("Notes on the frames (information, no verdict): none.")


def _frame_table_rows(frames: dict) -> list:
    """[line, what it did] of the lines of the frame table in the system probe (record "probes.frames", 2026-11-28):
    the range every field of a measured value carried, how long every switch was closed, and how often a signal that
    no switch reads was 1."""
    units = {row: unit for row, _label, unit in FRAME_VALUE_ROWS}
    out = []
    for f in frames.get("fields") or []:
        did = (f"{f['sent']} frames carried {f['low']:g} to {f['high']:g} {units.get(f['value'], '')} (raw {f['raw_low']} "
               f"to {f['raw_high']})" if f.get("sent") else "no frame went")
        out.append([f"`{f['line']}`", did + (f"; {f['clamped']} kept in the range of the field" if f.get("clamped") else "")])
    switches = frames.get("switches") or []
    for w in switches:
        out.append([f"`{w['line']}`", f"closed in {w['periods_closed']} of {w['periods']} periods"])
    read = " ".join(w["line"] for w in switches)
    for s in frames.get("signals") or []:
        if s["signal"] in read:
            continue
        out.append([f"`{s['signal']}`", (f"1 in {s['periods_on']} of {frames.get('periods')} periods" if s.get("seen")
                                         else f"0 all along: the firmware never sent {s['id']}")])
    return out


def _adapter_section(fw: dict, ic=None, form_lines=()) -> None:
    """Page 2: a host MCU adapter for the attached copy, drafted from the platform's tables (the simulation slots) or
    by a language model, and approved by a person. ``ic`` is the place of part 3 of the page: the notes, the documents
    and what a draft read of the IC are drawn there (here when no place is given). ``form_lines`` are the lines the
    form of part 3 adds to the notes of the request (bms_core.adapter_intake.form_notes); without them the request is
    asked with what the person typed, as before."""
    st.subheader("Host MCU adapter")
    st.caption("For firmware that does not build on this PC as it is: it includes headers of the MCU vendor's library (HAL, "
               "CMSIS, an RTOS), has no function named `bms_dut_step_v2`, or reads its measurements from drivers. An "
               "adapter adds stand-in headers and a bridge to the contract entry, in one of two ways: from the platform's "
               "tables (the simulation slots below: no model, nothing is sent), or by a language model (further below). "
               "It never changes your files and it judges nothing: the verdicts come from the same deterministic checks "
               "as for any other DUT. You read the mapping and approve; from then on every run of this firmware names the "
               "adapter (docs/ai_adapter.md).")
    try:
        from bms_core import adapter_ai as aa
    except ImportError as e:
        st.warning(f"The adapter module bms_core.adapter_ai is not available ({e}).")
        return
    sha12 = fw["content_sha256"][:12]
    work = _adapter_work(fw)
    state = fw.setdefault("adapter", {"record": None, "error": ""})
    job = _draft_job(fw)
    slots = _simulation_slots(fw, _reqset())
    rules_ready = slots["ready"] and APP_TOOLCHAIN in ("msvc", "clang")
    if st.button("Draft with the platform rules (no model)", type="primary", key=f"adapter_rules_{sha12}",
                 disabled=not rules_ready or job is not None) and job is None:
        st.session_state.setdefault("adapter_drafts", {})[str(work)] = _start_draft(
            fw, "rules", 1000.0 * float(_reqset().ts_s), "", None, rules=slots["rules"])
        st.rerun()
    st.markdown("**Or a draft by a language model**")
    if job is not None:
        if not job["done"] and _draft_waits():
            job["thread"].join()                        # nothing draws the steps again here: this run shows the end
        if job["done"]:
            state.update(job["result"] or {"record": None, "error": "the drafting stopped without a result"})
            fw.pop("approved_build", None)              # the approval was of the draft before this one
            st.session_state["adapter_drafts"].pop(str(work), None)
            job = None
        else:
            state.update(record=None, error="")         # the draft before this one is gone from the folder
            fw.pop("approved_build", None)
    if job is None and state["record"] is None and (work / aa.RECORD_NAME).is_file():
        try:
            state["record"] = aa.read_record(work)      # a draft of an earlier session of this copy
        except aa.AdapterError:
            pass
    place = ic if ic is not None else st.container()
    label = st.radio("Where the draft is made", list(ADAPTER_BACKENDS), key=f"adapter_backend_{sha12}")
    backend = aa.backend_by_name(ADAPTER_BACKENDS[label])
    problem = backend.problem()
    if problem:
        st.warning(f"This choice cannot be used now: {problem}.")
    n_bytes = sum(int(f["size"]) for f in fw["files"])
    with place:
        st.markdown("**Anything else**")
        notes = st.text_area("Notes for the draft (optional)", key=f"adapter_notes_{sha12}", height=120,
                             help="Choices where the rules of the request leave one open: the voltage of a charger, the number "
                                  "of cells in series, the wiring of the board around the MCU, or how a command (a shutdown "
                                  "request, a fault reset) reaches firmware that has no input for it. The notes are sent with "
                                  "the request and kept in the adapter record. A note lifts no rule: the adapter still holds "
                                  "no protection logic and changes no firmware file (docs/ai_adapter.md).")
        pdf_as = _adapter_pdf_mode(backend, sha12)
        documents, doc_problems = _adapter_documents(sha12) if pdf_as == "text" else _adapter_documents(sha12, pdf_as)
        pdf_pages = _adapter_pdf_pages(documents)
        pdf_bytes = sum(d["bytes"] for d in documents if d.get("kind") == "pdf_pages")
        pdf_limit = getattr(backend, "max_pdf_bytes", None)
        if pdf_limit is not None and pdf_bytes > pdf_limit:
            # what bms_core.adapter_ai.draft_adapter would refuse, said before the button
            doc_problems.append(f"the PDFs that would be sent as their pages hold {pdf_bytes / 1e6:.1f} MB, and this choice "
                                f"takes at most {pdf_limit / 1e6:.1f} MB with one request: choose fewer pages")
            st.warning(f"These documents cannot be sent as they are: {doc_problems[-1]}.")
        st.caption("Levels and delays of the protections the IC runs are not typed here: a gauge settings file (.gg.csv) sets "
                   "them on page ③, \"Gauge IC settings (.gg.csv)\".")
    from bms_core.adapter_intake import join_notes
    notes_all = join_notes(list(form_lines), notes)
    if form_lines:
        with st.expander(f"What the draft is asked with from parts 1 to 3 ({len(form_lines)} line(s) of the form"
                         + (" and what you typed" if (notes or "").strip() else "") + ")"):
            st.code(notes_all, language=None)
    if documents and pdf_pages:
        # the pages of a PDF go as they are: the consent names them, and what they cost is said before they are sent
        doc_bytes = sum(d["bytes"] for d in documents)
        doc_key = hashlib.sha256("".join(d["sha256"] for d in documents).encode("ascii")).hexdigest()[:8]
        consent = st.checkbox(f"I agree that the {len(fw['files'])} .c and .h file(s) of this copy ({n_bytes / 1024:.0f} kB) "
                              f"and the {len(documents)} document(s) above ({doc_bytes / 1024:.0f} kB; {pdf_pages[0]} page(s) "
                              "of PDF as they are) are sent to Anthropic through this choice.",
                              key=f"adapter_consent_{sha12}_{doc_key}")
        st.caption(f"The {pdf_pages[0]} page(s) of PDF cost about {pdf_pages[1]:,} to {pdf_pages[2]:,} input tokens in every "
                   "request of the draft: the text of a page and an image of it are counted.")
    elif documents:
        # the consent is for what is sent: another set of documents needs its own tick
        doc_bytes = sum(d["bytes"] for d in documents)
        doc_key = hashlib.sha256("".join(d["sha256"] for d in documents).encode("ascii")).hexdigest()[:8]
        consent = st.checkbox(f"I agree that the {len(fw['files'])} .c and .h file(s) of this copy ({n_bytes / 1024:.0f} kB) "
                              f"and the text of the {len(documents)} document(s) above ({doc_bytes / 1024:.0f} kB) are sent to "
                              "Anthropic through this choice.", key=f"adapter_consent_{sha12}_{doc_key}")
    else:
        consent = st.checkbox(f"I agree that the {len(fw['files'])} .c and .h file(s) of this copy ({n_bytes / 1024:.0f} kB) "
                              "are sent to Anthropic through this choice.", key=f"adapter_consent_{sha12}")
    # The draft runs beside the page (_start_draft). While one runs for this copy the button is greyed, and a click that
    # still arrives starts nothing; the steps are drawn in place of the draft, which is no longer in the folder.
    if st.button("Draft an adapter", disabled=bool(problem) or not consent or bool(doc_problems) or job is not None) \
            and job is None:
        st.session_state["adapter_drafts"][str(work)] = _start_draft(fw, ADAPTER_BACKENDS[label],
                                                                     1000.0 * float(_reqset().ts_s), notes_all, documents)
        st.rerun()                              # the page again: it finds the draft, greys the button and draws the steps
    if job is not None:
        _draft_progress(str(work))
        return
    if state.get("error"):
        st.error(f"No draft: {state['error']}.")
    record = state.get("record")
    if record is None:
        return
    _show_adapter(record, work, ic=ic, controllers=(fw.get("slot_analysis") or {}).get("can_controllers") or [])
    if record.get("status") not in ("draft_built", "approved"):
        return
    built_with = _adapter_toolchain(record)
    if built_with != APP_TOOLCHAIN:
        # the approval and every later build of an adapter use the compiler its draft was built with
        st.warning(f"The builds of this adapter are made with {built_with}, the compiler it was drafted with, and this app "
                   f"builds with {APP_TOOLCHAIN}. Draft the adapter again to build it with the compiler of this app.")
    if aa.platform_parts_behind(record):
        if st.button("Take the platform parts of today (no model is asked; a new approval is needed)",
                     key=f"adapter_refresh_parts_{sha12}"):
            try:
                with st.spinner("building the drafted files with the platform parts of today..."):
                    aa.refresh_platform_parts(work)
            except aa.AdapterError as e:
                st.error(f"Not taken: {e}.")
            else:
                fw.pop("approved_build", None)      # the approval was of the parts of before
                state.update(record=aa.read_record(work), error="")
                st.rerun()
    drafted = (record.get("draft") or {}).get("mapping") or {}
    with place:
        if aa.uses_virtual_gauge(record) and drafted.get("gauge_settings"):
            st.caption("Gauge settings: the protections of this gauge IC run in the virtual gauge with the thresholds and "
                       "delays of page ③. The draft read them from the export of the settings (the table above); once the "
                       "adapter is approved, page ③ offers them as the DUT configuration (\"Settings of another gauge IC\").")
        elif aa.uses_virtual_gauge(record) and drafted.get("gauge_registers"):
            st.caption("Gauge settings: this adapter is for a gauge IC with another register map, and no code of the platform "
                       "reads the settings export of that IC. Its protections run in the virtual gauge with the thresholds "
                       "and delays of page ③: enter the values of that IC in the table \"DUT configuration\" there, or attach "
                       "the export and the pages that say how it is read to the draft, which then lists the values it read.")
        elif aa.uses_virtual_gauge(record) and not (fw.get("build") or {}).get("gauge_flash"):
            st.caption("Gauge settings: the virtual gauge of this adapter runs with the thresholds and delays of page ③ and "
                       "the data flash of its header. A gauge settings file (.gg.csv) sets both: page ③, \"Gauge IC settings "
                       "(.gg.csv)\".")
    if record.get("status") == "approved" and not fw.get("approved_build"):
        # an approval of an earlier session: this session can take its build as it is, without a new approval
        a = record.get("approval") or {}
        st.info(f"This adapter was approved by {a.get('by')} on {str(a.get('utc'))[:10]}, and this session has not taken its "
                "build yet. Using it again approves nothing: the firmware, the drafted files and the platform parts must be "
                "the ones of that approval, and the DLL must be the file that was built then.")
        if st.button("Use the approved adapter again (no new approval)", key=f"adapter_use_approved_{sha12}"):
            res = _approved_adapter_again(fw)
            if res["error"]:
                st.error(f"Not taken: {res['error']}.")
            else:
                fw["build"] = fw["approved_build"] = res["build"]
                with st.spinner("building with the data flash of the gauge..."):
                    _sync_gauge_flash(fw)       # a gauge export in use on page ③: the runs use the adapter built with it
                st.rerun()
    by = st.text_input("Approved by (the person who read the mapping and the files)", key=f"adapter_by_{sha12}")
    if st.button("Approve and build with the adapter", type="primary", disabled=not by.strip()):
        with st.spinner("building with clang..." if built_with == "clang" else "building with MSVC..."):
            res = _approve_adapter(fw, by)
        if res["error"]:
            st.error(f"Not approved: {res['error']}.")
        else:
            fw["build"] = fw["approved_build"] = res["build"]
            state.update(record=aa.read_record(work), error="")
            with st.spinner("building with the data flash of the gauge..."):
                _sync_gauge_flash(fw)           # a gauge export in use on page ③: the runs use the adapter built with it
            st.rerun()


def _origin_changes(fw: dict) -> str:
    """Why the folder a copy was made from no longer matches it (checked when building; "" when it matches or when the copy
    came from a zip): the build always compiles the copy, so edits made in the folder afterwards are not in it."""
    origin = fw.get("origin") or {}
    if origin.get("kind") != "folder" or not origin.get("path"):
        return ""
    try:
        files, _skipped = _folder_files(str(origin["path"]))
    except (FirmwareRejected, OSError) as e:
        return (f"Your folder {origin['path']} cannot be read now ({e}): this build used the copy made at "
                f"{fw.get('attached_local') or 'attach time'}.")
    now = {p: hashlib.sha256(blob).hexdigest() for p, blob in files.items()}
    was = {f["path"]: f["sha256"] for f in fw["files"]}
    parts = [f"{len(v)} {k}" for k, v in (("changed", [p for p in now.keys() & was.keys() if now[p] != was[p]]),
                                            ("added", list(now.keys() - was.keys())),
                                            ("removed", list(was.keys() - now.keys()))) if v]
    if not parts:
        return ""
    return (f"Your folder {origin['path']} has changed since the copy was made at {fw.get('attached_local') or 'attach time'} "
            f"(.c/.h files: {', '.join(parts)}): this build compiled the copy, not your edits. Copy the folder again, then "
            "build again.")


#: page ②: what can be the DUT, as (title, text); the second and the third are both the choice "team firmware"
DUT_PATHS = (
    ("A shipped example", "Ready to run: the reference protection logic of the platform. Choose one of the two examples."),
    ("Your C sources", f"A folder or zip with the entry `{ENTRY}`: copied, built with MSVC and checked against the contract. "
                       "Choose team firmware."),
    ("MCU firmware (vendor HAL, gauge IC)", "Firmware that does not build on a PC as it is. Choose team firmware and attach "
                                            "the folder: a language model drafts a host adapter, you read and approve it. A "
                                            "gauge settings file (.gg.csv) sets its gauge on page ③. For a gauge IC with "
                                            "another register map, attach its data sheet or reference manual to the draft."),
)


def page_firmware() -> None:
    st.header("② Firmware (DUT)",
              help="The DUT is the protection policy layer: pure C behind the v2 entry `bms_dut_step_v2` "
                   "(docs/dut_interface.md). HAL / AFE drivers are out of scope.")
    for col, (title, text) in zip(st.columns(len(DUT_PATHS)), DUT_PATHS):
        with col.container(border=True):
            st.markdown(f"**{title}**")
            st.caption(text)
    cur = st.session_state.dut_choice
    # team firmware first; the shipped examples behind one option that opens their list. Both widgets are drawn from
    # the DUT choice of the session, so a session that was kept with an example comes back with that example
    kind = st.radio("DUT under test", [TEAM_DUT, SHIPPED_DUT], index=1 if cur in DUT_CHOICES else 0, key="dut_radio")
    if kind == SHIPPED_DUT:
        examples = list(DUT_CHOICES)
        choice = st.radio("Shipped example", examples, index=examples.index(cur) if cur in DUT_CHOICES else 0, key="dut_example")
    else:
        choice = TEAM_DUT
    st.session_state.dut_choice = choice
    if choice == TEAM_DUT:
        _team_firmware()
    else:
        _builtin_firmware(choice)
    with st.expander("How a DUT build or interface problem is recorded"):
        st.info("A DUT build or interface problem is never a PASS or a FAIL. A Tier A suite of a DUT whose DLL cannot be judged "
                "(no DLL, a failed build or interface check, a DLL that differs from its build record) is recorded with every "
                "scenario INCONCLUSIVE and a DUT_* reason (DUT_BUILD_FAILED, DUT_INTERFACE, DUT_RECORD_MISMATCH); a closed-loop "
                "run checks the DUT sources before MATLAB starts and records a problem the same way. Closed-loop runs of team "
                "firmware start only after its build on this page passed. The command line builds a team folder with "
                "bms_core.dut_build too.")


@st.cache_data(show_spinner=False)
def _is_derived_profile(path: str, mtime_ns: int) -> bool:
    """True when the requirement set at path is a derived profile (reqset.derived_from names the tier-1 set it comes
    from), for example the tier-2 safety calibration profile REQSET-M50T-3S4P-SAFETY-V0. mtime_ns keys the cache."""
    import yaml
    try:
        with open(path, encoding="utf-8") as f:
            data = yaml.safe_load(f) or {}
        return bool(isinstance(data, dict) and isinstance(data.get("reqset"), dict) and data["reqset"].get("derived_from"))
    except Exception:  # noqa: BLE001  (an unreadable set stays listed; _reqset reports its problem)
        return False


def _selectable_reqsets() -> list[Path]:
    """The requirement sets page ③ offers as the oracle source: every requirements/REQSET-*.yaml except derived
    profiles. A derived tier-2 safety calibration profile is not a stand-alone oracle source for this page: it is
    judged as the tier-2 pass of the safety flow (bms_core.settings), whose screens come with the next UI work."""
    files = sorted((ROOT / "requirements").glob("REQSET-*.yaml"))
    return [f for f in files if not _is_derived_profile(str(f), f.stat().st_mtime_ns)]


#: What the requirement sets of the repository are for, in the words of the choice of page ③ (asked for by the lead on
#: 2026-11-29). The file names alone do not say it, and "3S4P" in the name of the M50T set is the pack it was first
#: written for, not a limit of the set. The names of the files and the ids of the sets stay what they are: run
#: records, recorded runs and documents name them, with the hash of the file.
REQSET_PURPOSE = {
    "REQSET-M50T-3S4P-V0.yaml": "LG M50T limits, from the product specification of the cell: the set to judge with",
    "REQSET-POC-ILLUSTRATIVE.yaml": "Example values of the first PoC, not limits of a cell: structural checks only",
}
REQSET_HELP = ("What a set is for stands in front of its file name. The M50T set keeps \"3S4P\" in its name from the pack "
               "it was first written for: its voltage and temperature limits hold for 1 to 16 groups in series and 1 to 8 "
               "cells in parallel, its over-current limits are written for 4 cells in parallel.")


@st.cache_data(show_spinner=False)
def _reqset_cell(path: str, mtime_ns: int) -> str:
    """The cell a requirement set names (reqset.cell.name), "" when its file does not say; mtime_ns keys the cache."""
    import yaml
    try:
        with open(path, encoding="utf-8") as f:
            data = yaml.safe_load(f) or {}
        return str(((data.get("reqset") or {}).get("cell") or {}).get("name") or "")
    except Exception:  # noqa: BLE001  (an unreadable set stays listed under its file name; _reqset reports its problem)
        return ""


def _reqset_label(path: Path, held: dict | None) -> str:
    """One choice of the requirement sets of page ③: what the set is for, then its file name. A set of the repository
    has its purpose (REQSET_PURPOSE); the copy of a session says what it is a copy of; any other file says the cell it
    names."""
    name = Path(path).name
    if held and Path(path) == Path(held["path"]):
        what = f"The copy of this session: {held['base_id']} with the recovery levels chosen on page ⑥"
    elif name in REQSET_PURPOSE:
        what = REQSET_PURPOSE[name]
    else:
        try:
            what = _reqset_cell(str(path), Path(path).stat().st_mtime_ns)
        except OSError:
            what = ""
    return f"{what} · {name}" if what else name


def _req_set_line() -> str:
    """The requirement set in use, in one line: for the head of its part of page ③."""
    try:
        rs = _reqset()
        return f"{rs.id} · {rs.summary()['count']} requirements"
    except Exception:  # noqa: BLE001 - a set that cannot be read says so inside its part
        return ""


def _req_dut_line() -> str:
    """Where the DUT configuration comes from, in one line: for the head of its part of page ③."""
    params = _dut_params()
    gauge = (params or {}).get("gauge_file") or {}
    if gauge:
        return f"from the gauge file {gauge.get('file')}"
    if (params or {}).get("gauge_draft"):
        return "from the settings an adapter draft read"
    return _params_caption(params).removeprefix("DUT config: ")


def _req_gauge_line() -> str:
    """The gauge export in use, in one line: for the head of its part of page ③."""
    used = st.session_state.get("gauge_flash")
    return f"in use: {used['name']}" if used else "no file in use"


def _req_responses_line() -> str:
    """The response rules of the pack, in one line: for the head of their part of page ③."""
    n = len(_response_rules(st.session_state.pack))
    return f"{n} rule{'' if n == 1 else 's'}" if n else "no rule"


def _req_drafted_line() -> str:
    """The gauge settings an adapter draft read, in one line: for the head of their part of page ③."""
    found = _gauge_draft_found()
    return f"{len(found[2])} slot(s) read by the adapter draft" if found else ""


def page_requirements() -> None:
    """Page ③: the requirement set, the DUT configuration, the settings of a gauge IC and the response rules of the
    pack, each a part behind its fold (_part; asked for by the lead on 2026-12-02). The head of a part says what is
    in use in it. Before, the page had a line of links to its sections, which were headings one under the other."""
    st.header("③ Requirements & DUT thresholds")
    _part_style()
    folds: list = []                    # (the function that gives the line of a part, the line its head shows)

    def part(title: str, line, key: str):
        shown = line()
        folds.append((line, shown))
        return _part(title, shown, key)

    part_set = part("Requirement set", _req_set_line, "fold_part_req_set")
    part_dut = part("DUT configuration", _req_dut_line, "fold_part_req_dut")
    part_gauge = part("Gauge IC settings (.gg.csv)", _req_gauge_line, "fold_part_req_gauge")
    # the settings of another gauge IC are a part only when an adapter draft read some and a DUT configuration is there
    drafted = _gauge_draft_found() if _dut_params() is not None else None
    part_drafted = part("Settings of another gauge IC", _req_drafted_line, "fold_part_req_drafted") if drafted else None
    part_responses = part("Responses of the pack", _req_responses_line, "fold_part_req_responses")
    with part_set:
        _requirement_set_part()
    rs = _reqset()
    params = _dut_params()
    with part_dut:
        _dut_configuration_part(rs, params)
    with part_gauge:
        _gauge_file_section(rs, params)
    if part_drafted is not None and params is not None:
        with part_drafted:
            _gauge_draft_section(rs, params, drafted)
    with part_responses:
        _responses_section()
    _stale_folds(folds)


def _requirement_set_part() -> None:
    """Page ③, its first part: the choice of the requirement set and its requirements."""
    files = _selectable_reqsets()
    held = _session_levels()
    if held:
        files = files + [Path(held["path"])]        # the session's own copy (page ⑥) is a choice while it is in use
    names = [f.name for f in files]
    cur = Path(st.session_state.reqset_path).name
    labels = {f.name: _reqset_label(f, held) for f in files}
    sel = st.selectbox("Requirement set (the oracle source)", names, index=names.index(cur) if cur in names else 0,
                       key="reqset_select", format_func=lambda name: labels.get(name, name), help=REQSET_HELP)
    st.caption("Tier-2 safety calibration profiles derived from a tier-1 set (for example REQSET-M50T-3S4P-SAFETY-V0) "
               "are not listed: they run as the tier-2 pass of the safety flow, not as a stand-alone oracle source.")
    if files[names.index(sel)] != Path(st.session_state.reqset_path):
        if held and files[names.index(sel)] == Path(held["base"]):
            _session_levels_back()                  # the set the copy was made from: the chosen levels go back
        else:
            st.session_state.reqset_path = files[names.index(sel)]
    _session_levels_note()
    rs = _reqset()
    ctx = reqset_context(Path(st.session_state.reqset_path))
    summ = rs.summary()
    st.caption(f"{rs.id} v{rs.version} · sha256 {rs.sha256[:12]} · {summ['count']} requirements · status {summ['by_status']}")
    st.dataframe(pd.DataFrame(ctx["rows"])[["id", "title", "channel", "kind", "spec", "status"]], width="stretch", hide_index=True)


DUT_SAVED_SAID = "dut_params_saved_said"        # session entry: what "Save as DUT configuration" said (the page ran once more)


def _dut_configuration_part(rs, params) -> None:
    """Page ③, its second part: the thresholds and delays handed to the firmware."""
    st.caption("Thresholds and delays handed to the firmware",
               help="Recommended values are derived from the requirement set at the pack temperature and Np, and derived "
                    "again whenever Np, the temperature or the requirement set changes (edited values too: they belong to "
                    "the conditions they were edited for). This is DUT data: the oracle never reads it. If you change a "
                    "value away from the requirement, the oracle will (correctly) report the mismatch as FAIL.")
    note = st.session_state.dut_params_note
    if params is None:
        # no configuration from the requirement set: the settings file of a gauge IC can still supply one, because a
        # gauge has its settings whatever the set covers (since 2026-11-27)
        st.warning(_blocked_text(rs, _requirement_gaps(rs, st.session_state.pack)))
        return
    if note:
        st.info(note)
    st.caption(_params_caption(params))
    rows = []
    for i, ch in enumerate(CHANNELS_V2):
        rows.append({"channel": ch, "trip": params["thresholds"][2 * i], "recovery": params["thresholds"][2 * i + 1],
                     "trip ticks": params["delays"][2 * i], "recovery ticks": params["delays"][2 * i + 1]})
    ident = hashlib.sha256(json.dumps([params["thresholds"], params["delays"], params.get("derived_from"),
                                       params.get("edited_in_ui")], default=str).encode()).hexdigest()[:10]
    edited = st.data_editor(pd.DataFrame(rows), hide_index=True, width="stretch", num_rows="fixed",
                            key=f"dut_editor_{ident}")
    c1, c2, c3 = st.columns(3)
    if c1.button("Reset to recommended"):
        st.session_state.dut_params = None
        st.session_state.dut_params_for = None
        _sync_dut_params(rs)
        st.rerun()
    if c2.button("Save as DUT configuration"):
        thr, dly = [], []
        for _, r in edited.iterrows():
            thr += [float(r["trip"]), float(r["recovery"])]
            dly += [int(r["trip ticks"]), int(r["recovery ticks"])]
        params = {**params, "thresholds": thr, "delays": dly, "edited_in_ui": datetime.now().isoformat(timespec="seconds")}
        st.session_state.dut_params = params
        (UI_DIR / "dut_params_ui.json").write_text(json.dumps(params, indent=2), encoding="utf-8")
        # the head of the part says "edited" from the next run on: the page runs once more, and says this there
        st.session_state[DUT_SAVED_SAID] = (f"saved {_rel(UI_DIR / 'dut_params_ui.json')}  (derived from "
                                            f"{params.get('derived_from', {}).get('reqset', '?')})")
        st.rerun()
    c3.download_button("Download dut_params.json", json.dumps(params, indent=2), file_name="dut_params.json")
    saved = st.session_state.pop(DUT_SAVED_SAID, None)
    if saved:
        st.success(saved)


RESPONSE_TRIGGERS = {"command": "a command from outside", "condition": "a condition of the pack (threshold and time)"}
RESPONSE_ADDED_SAID = "response_added_said"     # session entry: what "Add rule" said (the page ran once more)
RESPONSE_STATES = ("not part of the rule", "off", "on")


def _responses_section() -> None:
    """Page ③: the response rules of the pack (bms_core/oracle/responses.py). What the pack does after a command from
    outside or at a condition of its own is no row of the requirement set and differs from one gauge IC and one firmware
    to the next, so a person declares it here: when this happens, these FETs are in this state within this time. The
    rules are kept with the pack of page ① and go to every run of the app. The last section of the page: adding or
    removing a rule moves nothing below it."""
    st.caption("What the pack does after a command from outside or at a condition of its own",
               help="The requirement set says when a protection trips. What the pack does after a command from outside (a "
                    "shutdown request, a charger) or at a condition of its own (below a voltage for a time, as a gauge IC "
                    "shuts down) is different for every gauge IC and firmware, so it is declared here as rules: when this "
                    "happens, these FETs are in this state within this time. A rule is written for what the pack shows "
                    "from outside; the thresholds and times of a chip are the numbers of its rules, and a chip with two "
                    "stages gets two rules. With a rule, the run is judged after the command too, and CHK-PACK-RESPONSE "
                    "judges each answer. Without one, a run is judged up to its first command and recorded after it, as "
                    "before.")
    pack = st.session_state.pack
    rules = _response_rules(pack)
    c1, c2 = st.columns([2, 3])
    rule_id = c1.text_input("Name of the rule", "shutdown-request", key="response_id",
                            help="Lower-case letters, digits and hyphens; it names the rule in the results.")
    kind = c2.radio("When", list(RESPONSE_TRIGGERS), format_func=RESPONSE_TRIGGERS.get, horizontal=True, key="response_kind")
    is_command = kind == "command"
    c1, c2, c3, c4, c5, c6 = st.columns([2, 1, 2, 1, 1, 1])
    commands = list(LOAD_COMMANDS)
    command = c1.selectbox("Command", commands, index=commands.index("shutdown_request"), key="response_command",
                           disabled=not is_command)
    value = c2.number_input("has the value", value=1.0, step=1.0, key="response_value", disabled=not is_command)
    signal = c3.selectbox("Signal the firmware gets", list(RESPONSE_SIGNALS), index=1, key="response_signal", disabled=is_command)
    operator = c4.selectbox("is", list(RESPONSE_OPERATORS), index=1, key="response_operator", disabled=is_command)
    threshold = c5.number_input("Threshold", value=2.30, step=0.05, format="%.3f", key="response_threshold", disabled=is_command)
    hold = c6.number_input("for [s]", 0.0, 3600.0, 2.0, step=0.5, key="response_for", disabled=is_command)
    c1, c2, c3, c4 = st.columns([2, 2, 1, 2])
    charge = c1.selectbox("Then the charge FET is", RESPONSE_STATES, index=1, key="response_charge")
    discharge = c2.selectbox("and the discharge FET is", RESPONSE_STATES, index=1, key="response_discharge")
    within = c3.number_input("within [s]", 0.0, 3600.0, 2.0, step=0.5, key="response_within")
    down = c4.checkbox("The pack shuts down with it", value=True, key="response_shut_down",
                       help="From its answer on only the FETs are judged: a pack that is shut down does not watch its "
                            "cells. Both FETs must then be off.")
    with st.container():                    # always there: a message under the button moves nothing below it
        added = st.session_state.pop(RESPONSE_ADDED_SAID, None)
        if st.button("Add rule", key="response_add", disabled=len(rules) >= RESPONSE_MAX_RULES):
            when = ({"command": command, "value": float(value)} if is_command
                    else {"signal": signal, "operator": operator, "threshold": float(threshold), "for_s": float(hold)})
            then = {name: state for name, state in (("charge_enable", charge), ("discharge_enable", discharge))
                    if state in ("on", "off")}
            if down:
                then["shut_down"] = True
            if rule_id.strip() in {r["id"] for r in rules}:
                # said in the words of the page: the check below names the place in the list ("responses[1].id ... is used twice")
                st.error(f"Rule not added: this pack has a rule named `{rule_id.strip()}` already (in the list below). Give "
                         "the new rule another name, or remove that rule first.")
            else:
                try:
                    checked = response_rules(rules + [{"id": rule_id.strip(), "when": when, "then": then,
                                                       "within_s": float(within)}], commands=tuple(LOAD_COMMANDS))
                except ValueError as e:
                    st.error(f"Rule not added: {e}.")
                else:
                    pack["responses"] = checked
                    # the head of the part counts the rules from the next run on: the page runs once more, and says this there
                    st.session_state[RESPONSE_ADDED_SAID] = f"Added: {_response_text(checked[-1])}"
                    st.rerun()
        elif added:
            st.success(added)
    if not rules:
        st.caption("No rule: a run is judged up to its first command from outside and recorded after it.")
        return
    st.markdown(f"**Rules of this pack ({len(rules)})**: they go to every Tier A suite and closed-loop run of page ⑤.")
    for k, rule in enumerate(rules):
        ca, cb = st.columns([6, 1])
        ca.write(_response_text(rule))
        if cb.button("Remove", key=f"response_remove_{rule['id']}"):
            pack["responses"] = rules[:k] + rules[k + 1:]
            st.rerun()
    c1, c2 = st.columns(2)
    if c1.button("Remove all rules", key="response_remove_all"):
        pack["responses"] = []
        st.rerun()
    c2.download_button("Download the rules (for --responses of the command line)", json.dumps(rules, indent=2),
                       file_name="pack_responses.json", key="response_download")


GAUGE_EXAMPLE = ROOT / "dut" / "data_flash" / "m50t_3s4p_test.gg.csv"


def _gauge_settings(rs, text: str, name: str) -> dict:
    """The DUT configuration a gauge data flash export stands for (bms_core.gauge_gg), against the configuration
    derived from the requirement set at the conditions of page ①: {"settings", "differences", "base", "flash",
    "capacity", "error"}.

    The base is the partial one (bms_core.dut_config.derive_partial_dut_config, since 2026-11-27): a channel the
    requirement set states nothing for at these conditions, such as the over-current channels of a pack with another
    parallel count, takes its settings from the file alone, and ``base["missing"]`` names it. ``capacity`` is the check
    of the gauge's Design Capacity against the cells of the pack (None when the cell model has no capacity)."""
    from bms_core import gauge_gg
    from bms_core.dut_config import derive_partial_dut_config

    pack = st.session_state.pack
    try:
        base = derive_partial_dut_config(rs, temperature_c=float(pack["temperature_c"]), np_cells=int(pack["np"]))
        gg = {**gauge_gg.parse_gg(text), "file": name, "sha256": hashlib.sha256(text.encode("utf-8")).hexdigest()}
        settings = gauge_gg.gauge_settings(gg, ts_s=rs.ts_s, base=base)
        flash = gauge_gg.flash_constants(gg)         # the rest of the data flash: build constants of the virtual gauge
        cell_ah = _cell_capacity_ah(pack)
        capacity = (gauge_gg.capacity_check(gg, cell_capacity_ah=cell_ah, np_cells=int(pack["np"]))
                    if cell_ah else None)
        return {"settings": settings, "differences": gauge_gg.differences(settings, base), "base": base, "flash": flash,
                "capacity": capacity, "error": ""}
    except ValueError as e:           # GaugeFileError: a file that cannot be used, or a slot nobody holds
        return {"settings": None, "differences": [], "base": None, "flash": None, "capacity": None, "error": str(e)}


def _gauge_flash_state() -> None:
    """Page ③: which gauge export the builds with a virtual gauge take their data flash from, and a way to stop that."""
    used = st.session_state.get("gauge_flash")
    if not used:
        return
    fw = st.session_state.team_fw
    build = (fw or {}).get("build") or {}
    if (build.get("gauge_flash") or {}).get("sha256") == used["sha256"]:
        where = "The adapter build of page ② is built with it."
    elif fw and fw.get("gauge_flash_error"):
        where = f"The adapter build of page ② is not built with it: {fw['gauge_flash_error']}."
    else:
        where = ("No build uses it yet: it acts in an adapter of page ② that builds with the virtual gauge of the platform, "
                 "from the approval of that adapter on.")
    st.info(f"Data flash in use: {used['name']} ({used['from_file']} of {used['items']} values of the virtual gauge from the "
            f"file). {where}")
    if st.button("Stop using the data flash of this file", key="gauge_flash_stop"):
        st.session_state.gauge_flash = None
        _sync_gauge_flash(fw)
        st.rerun()


def _gauge_flash_table(flash: dict) -> None:
    """Page ③: the values of a gauge export that are build constants of the virtual gauge, with where each comes from."""
    st.markdown(f"**Data flash of the virtual gauge: {flash['from_file']} of {len(flash['items'])} values from the file.** "
                "The flags FD, FC, TD and TC, the charge termination, the permanent failures SUV and SOV, the shutdown by "
                "command, the cell count and the capacity are not part of the DUT configuration: the virtual gauge takes "
                "them when it is built. An adapter of page ② that builds with the virtual gauge of the platform is built "
                "again with them when you use these settings; the adapter and its approval stay as they are.")
    show = lambda i, v: f"0x{v:04X}" if i["unit"] == "hex" else str(v)  # noqa: E731
    st.dataframe(pd.DataFrame([{
        "constant": i["constant"], "value": show(i, i["value"]), "unit": i["unit"], "from": i["source"],
        "header": show(i, i["header"]),
        "row of the file": "; ".join(f"line {r['line']}: {r['subclass']} / {r['name']} = {r['value']} {r['unit']}"
                                     for r in i["rows"]) or i["note"]} for i in flash["items"]]),
        hide_index=True, width="stretch")
    for note in flash["notes"]:
        st.caption(f"Note: {note}")
    cells = next(i for i in flash["items"] if i["constant"] == "VGAUGE_SERIES_CELLS")
    ns = int(st.session_state.pack["ns"])
    if cells["source"] == "data flash" and cells["value"] != ns:
        st.warning(f"The file sets the gauge to {cells['value']} cells in series (DA Configuration), the pack of page ① has "
                   f"{ns}. A board model or an adapter that calls VGauge_SetSeriesCells sets the number that counts; "
                   f"without such a call the gauge adds up {cells['value']} cells.")


#: the gauge exports that were put to use on this PC, so that one can be chosen again without the file at hand (page ③)
GAUGE_RECENT_DIR = UI_DIR / "gauge_files"
GAUGE_RECENT_MAX = 8


def _gauge_recent() -> list[dict]:
    """The gauge exports that were used on this PC, the last one first: [{"name", "sha256", "used_local", "file"}].
    They are copies in runs/ui/gauge_files, kept by "Use these settings"; an entry whose copy is gone is left out."""
    try:
        items = json.loads((GAUGE_RECENT_DIR / "recent.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    if not isinstance(items, list):
        return []
    return [i for i in items
            if isinstance(i, dict) and all(isinstance(i.get(k), str) for k in ("name", "sha256", "used_local", "file"))
            and (GAUGE_RECENT_DIR / Path(i["file"]).name).is_file()]


def _gauge_remember(text: str, name: str, sha256: str) -> None:
    """Keep a copy of a gauge export that was put to use, at the head of the list of the ones used before. The list
    holds the last GAUGE_RECENT_MAX exports, and the copy of one that drops out of it is removed. A PC that cannot
    write the copy has no list; nothing else depends on it."""
    try:
        GAUGE_RECENT_DIR.mkdir(parents=True, exist_ok=True)
        file = f"{sha256[:16]}.gg.csv"
        (GAUGE_RECENT_DIR / file).write_bytes(text.encode("utf-8"))
        items = [{"name": name, "sha256": sha256, "used_local": datetime.now().isoformat(timespec="seconds"), "file": file}] \
            + [i for i in _gauge_recent() if i["sha256"] != sha256]
        for old in items[GAUGE_RECENT_MAX:]:
            (GAUGE_RECENT_DIR / Path(old["file"]).name).unlink(missing_ok=True)
        (GAUGE_RECENT_DIR / "recent.json").write_text(json.dumps(items[:GAUGE_RECENT_MAX], indent=2, ensure_ascii=False),
                                                      encoding="utf-8")
    except OSError:
        pass


def _gauge_file_section(rs, params: dict) -> None:
    """Page ③: the data flash export of a gauge IC (.gg.csv) as the DUT configuration and as the data flash of the
    virtual gauge. A section of its own, always shown: a pack with a gauge IC starts here. ``params`` is None for a
    pack the requirement set gives no DUT configuration for (another parallel count, for example): the file can then
    supply the configuration, the channels without a requirement included."""
    st.caption("The data flash export of the gauge IC",
               help="For a pack with a gauge IC and a host MCU. The data flash export of the gauge sets two things: the "
                    "thresholds and delays of the table above, and the rest of the data flash (flags, charge termination, "
                    "permanent failures, shutdown times, cell count, capacity) in the virtual gauge of an adapter build "
                    "of page ②. The file is read by code; no model is involved.")
    with st.expander("What is read from the file"):
        st.caption("For a pack with a gauge IC and a host MCU (dut/examples/gauge_host_smbus): the DUT configuration plays "
                   "the part of the data flash of the virtual gauge. The file is read by code, no model is involved, and "
                   "only the main protection settings are mapped (COV, CUV, OCC, OCD and the temperature pair, with their "
                   "delays); a slot the file has no row for keeps the value derived from the requirement set "
                   "(docs/gauge_settings.md).")
    with st.container():
        _gauge_flash_state()
        up = st.file_uploader("Data flash export (.gg.csv)", type=["csv"], key="gauge_file")
        _upload_note("gauge_file", up, kept_as=(st.session_state.get("gauge_flash") or {}).get("name"))
        recent, picked = _gauge_recent(), None
        if recent:
            labels = ["(none)"] + [f"{i['name']} · used {i['used_local'].replace('T', ' ')} · {i['sha256'][:12]}" for i in recent]
            chosen = st.selectbox("Or a file that was used on this PC before", labels, key="gauge_recent",
                                  help="A file put to use with the button below is kept in runs/ui/gauge_files on this PC "
                                       f"(the last {GAUGE_RECENT_MAX}), so it can be chosen again without the file at hand.")
            picked = recent[labels.index(chosen) - 1] if chosen in labels[1:] else None
        use_example = st.checkbox(f"Use the test file of the example ({_rel(GAUGE_EXAMPLE)})", key="gauge_example")
        if up is not None:
            raw = up.getvalue()
            try:
                text = raw.decode("utf-8-sig")
            except UnicodeDecodeError:
                text = raw.decode("cp1252", errors="replace")
            name = up.name
        elif picked is not None:
            try:
                text = (GAUGE_RECENT_DIR / Path(picked["file"]).name).read_bytes().decode("utf-8")
            except (OSError, UnicodeDecodeError) as e:
                st.error(f"Not used: the kept copy of {picked['name']} cannot be read ({e}).")
                return
            name = picked["name"]
        elif use_example:
            text, name = GAUGE_EXAMPLE.read_text(encoding="utf-8"), GAUGE_EXAMPLE.name
        else:
            st.caption("No file chosen.")
            return
        res = _gauge_settings(rs, text, name)
        if res["error"]:
            st.error(f"Not used: {res['error']}.")
            return
        s = res["settings"]
        st.caption(f"{name}: {s['rows_in_file']} rows, {s['slots_from_file']} of 24 slots from the file, "
                   f"{s['slots_from_base']} from {rs.id}.")
        st.dataframe(pd.DataFrame([{"slot": i["slot"], "value": i["value"], "unit": i["unit"], "from": i["source"],
                                    "row of the file": (f"line {i['row']['line']}: {i['row']['subclass']} / {i['row']['name']} = "
                                                        f"{i['row']['value']} {i['row']['unit']}") if i["row"] else i["note"]}
                                   for i in s["items"]]), hide_index=True, width="stretch")
        for line in s["inconsistent"]:
            st.error(f"Inconsistent settings: {line}. Firmware that checks its configuration answers with its fail-safe.")
        for line in s.get("reverse_recovery") or []:
            st.warning(f"Recovery by a current in the other direction: {line}.")
        for note in s["notes"]:
            if not note.startswith(("inconsistent settings: ", "recovery by a current in the other direction: ")):
                st.caption(f"Note: {note}")
        missing = list((res["base"] or {}).get("missing") or [])
        if missing:
            pack = st.session_state.pack
            st.info(f"{rs.id} states no single {' and no single '.join(missing)} trip requirement for Np {int(pack['np'])} at "
                    f"{float(pack['temperature_c']):g} °C. The {', '.join(missing)} settings are those of the file alone, "
                    f"and no requirement judges {'that channel' if len(missing) == 1 else 'those channels'} at these "
                    "conditions: a scenario that verifies one of them ends INCONCLUSIVE (NOT_APPLICABLE).")
        if res["differences"]:
            st.warning(f"{len(res['differences'])} slot(s) differ from the configuration derived from {rs.id}: "
                       + "; ".join(f"{d['slot']} {d['value']:g} {d['unit']} (requirement set {d['reference']:g})"
                                   for d in res["differences"])
                       + ". Runs judge the firmware with these settings against the requirement set.")
        elif missing:
            st.success(f"Every slot that {rs.id} states at these conditions equals the configuration derived from it.")
        else:
            st.success(f"Every slot equals the configuration derived from {rs.id} at these conditions.")
        flash = res["flash"]
        _gauge_flash_table(flash)
        capacity = res.get("capacity")
        if capacity:
            # a data flash has no row for the parallel count: the pack fits the gauge while its capacity is not above
            # the largest Design Capacity of the family
            (st.caption if capacity["fits"] else st.error)(f"Capacity: {capacity['sentences'][0]}")
            for sentence in capacity["sentences"][1:]:
                (st.warning if capacity["differs"] else st.caption)(f"Capacity: {sentence}")
        if st.button("Use these settings as the DUT configuration", key="gauge_use"):
            # without a configuration from the requirement set (params None), the frame of the partial one: its
            # conditions keep the result with this pack, and its thresholds and delays are all replaced below
            frame = params if params is not None else {k: v for k, v in res["base"].items() if k != "missing"}
            new = {**frame, "thresholds": list(s["thresholds"]), "delays": list(s["delays"]),
                   "edited_in_ui": datetime.now().isoformat(timespec="seconds"),
                   "gauge_file": {"file": name, "sha256": s["sha256"], "slots_from_file": s["slots_from_file"],
                                  **({"channels_without_requirement": missing} if missing else {})}}
            new.pop("gauge_draft", None)            # the settings of an adapter draft are no longer what is in use
            st.session_state.dut_params = new
            if missing:                             # the note still said that no configuration can be derived
                st.session_state.dut_params_note = (
                    f"DUT configuration from the gauge file {name} for {_cond_text(_conditions_of(new))}: {rs.id} states no "
                    f"trip requirement for {', '.join(missing)} there, so "
                    f"{'that channel runs' if len(missing) == 1 else 'those channels run'} with the settings of the file "
                    "and without a verdict.")
            UI_DIR.mkdir(parents=True, exist_ok=True)
            (UI_DIR / "dut_params_ui.json").write_text(json.dumps(new, indent=2), encoding="utf-8")
            if up is not None or picked is not None:        # the test file of the example is always there: not kept
                _gauge_remember(text, name, s["sha256"])
            # the rest of the file: the data flash of the virtual gauge, for the builds that have one
            st.session_state.gauge_flash = {"text": text, "name": name, "sha256": s["sha256"],
                                            "from_file": flash["from_file"], "items": len(flash["items"])}
            with st.spinner("building the adapter with the data flash of the gauge..."):
                _sync_gauge_flash(st.session_state.team_fw)
            st.rerun()


def _gauge_draft_settings(rs, entries: list, origin: dict) -> dict:
    """The DUT configuration that the approved entries of an adapter draft stand for (bms_core.gauge_gg.drafted_settings),
    against the configuration derived from the requirement set at the conditions of page ①: {"settings", "differences",
    "base", "error"}."""
    from bms_core import gauge_gg

    pack = st.session_state.pack
    try:
        base = derive_dut_config(rs, temperature_c=float(pack["temperature_c"]), np_cells=int(pack["np"]))
        settings = gauge_gg.drafted_settings(entries, ts_s=rs.ts_s, base=base, origin=origin)
        return {"settings": settings, "differences": gauge_gg.differences(settings, base), "base": base, "error": ""}
    except ValueError as e:           # GaugeFileError, or no configuration derivable at these conditions
        return {"settings": None, "differences": [], "base": None, "error": str(e)}


def _gauge_draft_found() -> tuple | None:
    """(work folder, adapter record, entries) of the gauge settings that the adapter draft of the attached copy read
    (rule 14 of its request), or None: no copy, no adapter record, or a record that lists no such settings."""
    fw = st.session_state.team_fw
    if not fw:
        return None
    try:
        from bms_core import adapter_ai as aa
        work = _adapter_work(fw)
        record = aa.read_record(work)
    except Exception:  # noqa: BLE001 - no adapter record of this copy: nothing to show
        return None
    entries = ((record.get("draft") or {}).get("mapping") or {}).get("gauge_settings") or []
    return (work, record, entries) if entries else None


def _gauge_draft_section(rs, params: dict, found: tuple) -> None:
    """Page ③: the thresholds and delays that the draft of the adapter of page ② read from the settings export of a
    gauge IC (rule 14 of its request), as the DUT configuration. For a gauge IC the reader of .gg.csv files has no
    table for. A part of the page only when the adapter of the attached copy lists such settings (``found``:
    _gauge_draft_found); usable once a person approved it."""
    from bms_core import adapter_ai as aa
    work, record, entries = found
    st.caption("Read by the draft of the adapter of page ②")
    approval = record.get("approval") or {}
    if record.get("status") != "approved" or not approval.get("approved"):
        st.caption(f"The draft of the adapter of page ② lists {len(entries)} slot(s) it read from the settings export of the "
                   "gauge IC. They can be used here once a person has compared them with the export and approved the adapter.")
        return
    documents = [d.get("name") for d in record.get("documents") or []]
    st.caption("A language model read these values from the settings export and the documents of the gauge IC "
               f"({', '.join(str(d) for d in documents) or 'no document recorded'}), and {approval.get('by')} approved the "
               "adapter with them. Code puts them into the slots and turns seconds into ticks. A slot the draft gives no "
               f"entry for keeps the value derived from {rs.id}.")
    origin = {"approved_by": approval.get("by"), "approved_utc": approval.get("utc"),
              "adapter_record_sha256": hashlib.sha256((work / aa.RECORD_NAME).read_bytes()).hexdigest(),
              "documents": [{k: d.get(k) for k in ("name", "pages", "sha256")} for d in record.get("documents") or []]}
    res = _gauge_draft_settings(rs, entries, origin)
    if res["error"]:
        st.error(f"Not used: {res['error']}.")
        return
    s = res["settings"]
    st.dataframe(pd.DataFrame([{"slot": i["slot"], "value": i["value"], "unit": i["unit"], "from": i["source"],
                                "in the export": (f"{i['entry']['parameter']} = {i['entry']['raw']}; {i['entry']['how']} "
                                                  f"({i['entry']['source']})") if i.get("entry") else i["note"]}
                               for i in s["items"]]), hide_index=True, width="stretch")
    for line in s["inconsistent"]:
        st.error(f"Inconsistent settings: {line}. Firmware that checks its configuration answers with its fail-safe.")
    for line in s.get("reverse_recovery") or []:
        st.warning(f"Recovery by a current in the other direction: {line}.")
    for note in s["notes"]:
        if not note.startswith(("inconsistent settings: ", "recovery by a current in the other direction: ")):
            st.caption(f"Note: {note}")
    behind = aa.platform_parts_note(record)
    if behind:
        st.warning(behind)
    if res["differences"]:
        st.warning(f"{len(res['differences'])} slot(s) differ from the configuration derived from {rs.id}: "
                   + "; ".join(f"{d['slot']} {d['value']:g} {d['unit']} (requirement set {d['reference']:g})"
                               for d in res["differences"])
                   + ". Runs judge the firmware with these settings against the requirement set.")
    else:
        st.success(f"Every slot equals the configuration derived from {rs.id} at these conditions.")
    in_use = (params.get("gauge_draft") or {}).get("adapter_record_sha256") == origin["adapter_record_sha256"] \
        and list(params.get("thresholds") or []) == list(s["thresholds"]) and list(params.get("delays") or []) == list(s["delays"])
    if in_use:
        st.info("These settings are the DUT configuration in use.")
    if st.button("Use these settings as the DUT configuration", key="gauge_draft_use", disabled=in_use):
        new = {**params, "thresholds": list(s["thresholds"]), "delays": list(s["delays"]),
               "edited_in_ui": datetime.now().isoformat(timespec="seconds"),
               "gauge_draft": {"approved_by": origin["approved_by"], "adapter_record_sha256": origin["adapter_record_sha256"],
                               "slots_from_draft": s["slots_from_draft"], "documents": documents}}
        new.pop("gauge_file", None)                 # the settings of a .gg.csv file are no longer what is in use
        st.session_state.dut_params = new
        UI_DIR.mkdir(parents=True, exist_ok=True)
        (UI_DIR / "dut_params_ui.json").write_text(json.dumps(new, indent=2, ensure_ascii=False), encoding="utf-8")
        st.rerun()


FAMILIES_A = ("THR", "TIM", "REC", "CYCLE", "INT", "SENS", "COMB", "FS")       # the generated families of Tier A


def _example_specs() -> list:
    """The example files of the repository as scenarios, in the order of their names (page ④)."""
    return [ScenarioSpec.load(f) for f in sorted((ROOT / "scenarios" / "examples").glob("*.yaml"))]


def _is_example(spec: ScenarioSpec, examples: dict) -> bool:
    """True when a selected scenario is the example file of its id (``examples``: {id: scenario of the file}), and not
    another scenario that only has that id: the generator makes a scenario with the id of an example file
    (SCN-COV-TIM-INTERRUPT-01), and that one must not be taken for the file."""
    example = examples.get(spec.id)
    return example is not None and example.to_dict() == spec.to_dict()


def _fixed_line() -> str:
    """What of the fixed scenarios is selected, in one line: for the title of their fold on page ④."""
    sel = st.session_state.selected_specs
    files = {s.id: s for s in _example_specs()}
    examples = sum(1 for s in sel if _is_example(s, files))
    generated = sum(1 for s in sel if s.tier == "A" and not _is_example(s, files))
    if not examples and not generated:
        return "none selected"
    parts = ([f"{examples} example(s)"] if examples else []) + ([f"{generated} generated for the instant check (Tier A)"] if generated else [])
    return " · ".join(parts) + " selected"


def _fixed_scenarios(rs) -> None:
    """Page ④, behind its fold: the scenarios that are not made on this page. The example files of the repository
    (Tier A and closed loop), and the families the generator makes from the requirement set for the instant check
    without the pack (Tier A). Before 2026-11-29 they were the first two tabs of the page."""
    p = st.session_state.pack
    st.markdown("**Examples (Tier A + closed loop)**")
    specs = _example_specs()
    files = {s.id: s for s in specs}
    # a file is in use when the selected scenario of its id is that file. Until 2026-11-29 the id alone decided, so a
    # generated scenario with the id of a file ticked the file, and the next run of the page put the file in its place
    df = pd.DataFrame([{"use": any(_is_example(x, files) for x in st.session_state.selected_specs if x.id == s.id), "id": s.id,
                        "tier": s.tier, "verifies": ", ".join(s.verifies), "expect": s.expect, "title": s.title} for s in specs])
    edited = st.data_editor(df, hide_index=True, width="stretch", disabled=["id", "tier", "verifies", "expect", "title"], key="ex_editor")
    chosen = {r["id"] for _, r in edited.iterrows() if r["use"]}
    # kept: what is no closed-loop scenario of a file. Of the scenarios with the id of a file, the file itself goes
    # (it comes back below when it is ticked), and another scenario goes only when the file is ticked in its place
    keep = [s for s in st.session_state.selected_specs if s.generator.get("family") != "CL"
            and not (s.id in files and (s.id in chosen or _is_example(s, files)))]
    # (a scenario of the form above has the family LOAD, so it stays selected here)
    st.session_state.selected_specs = keep + [s for s in specs if s.id in chosen]
    st.markdown("**Generated families (Tier A): the instant requirement check without the pack**")
    fams = st.multiselect("Families", list(FAMILIES_A), default=["THR", "TIM", "FS"], key="scenario_families")
    if st.button("Generate from the requirement set"):
        trips = rs.applicable_trips(temperature_c=p["temperature_c"], np_cells=p["np"], tier="A")
        reqs = [oracle_view(r) for r in trips] + [oracle_view(r) for r in rs.requirements if r.usable and r.kind == "fail_safe"]
        gen = generate(reqs, families=fams)
        others = [s for s in st.session_state.selected_specs if not s.generator.get("family") in set(FAMILIES_A)]
        st.session_state.selected_specs = others + gen
        st.success(f"{len(gen)} scenarios generated and selected")


def _selected_table(rs) -> None:
    """Page ④, in the fold of the fixed scenarios: every selected scenario with its faults (the ones of its file or of
    its generated family), and a note for a fault that starts after the run ends."""
    sel = st.session_state.selected_specs
    st.markdown(f"**Selected: {len(sel)} scenario(s) · Tier A {sum(s.tier == 'A' for s in sel)} · closed loop "
                f"{sum(s.tier == 'B' for s in sel)}**")
    if not sel:
        return
    rows = []
    for s in sel:
        faults = list(s.faults)             # the faults of the scenario itself (its file, or its generated family)
        notes = []
        stop = (s.stimulus or {}).get("stop_time_s") if s.tier == "B" else None
        for f in faults:
            if stop is not None and f.t0_tick * rs.ts_s >= float(stop):
                notes.append(f"{f.type} on {f.signal} starts at {f.t0_tick * rs.ts_s:g} s, after the run ends ({float(stop):g} s)")
        rows.append({"id": s.id, "tier": s.tier, "expect": s.expect, "verifies": ", ".join(s.verifies),
                     "faults": ", ".join(f"{f.type}@{f.signal} [{f.t0_tick}..{f.t1_tick}]" for f in faults),
                     "fault notes": "; ".join(notes)})
    st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch")


def _runs_to_make() -> None:
    """Page ④: the closed-loop runs page ⑤ will make, one row each with a button that takes it out. A scenario of the
    example files is unticked in their table by the same button. The scenarios of the instant check (Tier A) are
    counted in one line."""
    sel = st.session_state.selected_specs
    runs = [s for s in sel if s.tier == "B"]
    st.subheader(f"Runs to make ({len(runs)})")
    for spec in runs:
        stop = float((spec.stimulus or {}).get("stop_time_s") or 0.0)
        if not _runs_until_stop(spec):
            length = _length_text(stop)
        elif "until Stop" in (spec.title or ""):            # the title of a run of this page says it already
            length = f"at the longest {_length_text(stop)}"
        else:
            length = f"until Stop, at the longest {_length_text(stop)}"
        c1, c2, c3 = st.columns([3, 6, 1])
        c1.markdown(f"`{spec.id}`")
        c2.markdown(f"{spec.title} · {length}" if spec.title else length)
        if c3.button("Remove", key=f"scn_remove_{spec.id}", help="Takes this run out of the selection."):
            st.session_state.selected_specs = [x for x in sel if x.id != spec.id]
            st.session_state.pop("ex_editor", None)         # an example file: its row in the table of the fold is unticked
            st.rerun()
    if not runs:
        st.caption("None yet. Set the current above and press Add this run to the selection.")
    tier_a = sum(1 for s in sel if s.tier == "A")
    if tier_a:
        st.caption(f"And {tier_a} scenario(s) of the instant requirement check (Tier A), from the fold below: page ⑤ runs "
                   "them without the pack.")


def page_scenarios() -> None:
    """Page ④: the current a load or a charger asks of the pack, with its curve, and the runs that are selected. The
    scenarios that are not made here (the example files, the generated families of Tier A) stand behind a fold at the
    end of the page; they were its first two tabs before 2026-11-29."""
    st.header("④ Scenarios")
    _form_faults_note()
    rs = _reqset()
    folds: list = []                    # (the function that gives the line of a fold, the line its title shows)
    s_form, s_runs, s_fixed = st.container(), st.container(), st.container()
    with s_fixed:                       # first: its table and its button change the selection the list above shows
        shown = _fixed_line()
        folds.append((_fixed_line, shown))
        fixed = _fold("Fixed scenarios and the instant requirement check", shown, "fold_scn_fixed")
        with fixed:
            _fixed_scenarios(rs)
    with s_form:
        _load_tab(rs, folds)
    with s_runs:
        _runs_to_make()
    with fixed:
        _selected_table(rs)
    _stale_folds(folds)


LOAD_EXPECT_NONE = "none: the run must stay without a trip"
LOAD_SPEEDS = {"as fast as this PC simulates": 0.0, "real time (1 s per second)": 1.0, "10 times real time": 10.0}
LOAD_SHAPE_HELP = ("constant: the current from the start. step: nothing, then the current. square: the current for a part "
                   "of every period, the rest current for the rest. sine: around the mean current; the curve is held from "
                   "one sample to the next, at most 40 samples per period.")


#: the commands of the load tab as the page names them (the names of the command entry, bms_core.scenarios.LOAD_COMMANDS)
LOAD_COMMAND_LABELS = {
    "charge_request": "charge request (1: the system allows charging)",
    "discharge_request": "discharge request (1: the system allows discharging)",
    "shutdown_request": "shutdown request (1: the system asks the pack to shut down)",
    "charger_present": "charger present (1: a charger is connected)",
    "button": "button (1: the button of the pack is pressed)",
    "fault_reset": "fault reset (1: the system asks the pack to clear its faults)",
    "heartbeat": "heartbeat (1: the system controller is heard)",
}
LOAD_COMMAND_ROWS = 8               # the most changes of commands the load tab takes


def _load_command_changes() -> list:
    """The changes of commands typed on page ④, [{"t_s", "command", "value"}] in the order of the rows (for
    bms_core.scenarios.load_commands); [] when none is asked for. Drawn where it is called (inside the fold "More" of
    the form: a fold cannot hold another one)."""
    st.markdown("**Commands from outside the pack** (a charger, a request of the system, the button)")
    st.caption("For firmware that waits for something from outside the pack before it lets current flow or changes its "
               "state. Without a change the system allows charging and discharging, is heard, and asks for nothing "
               "else, and no charger is connected. Each row changes one command from its time on. A DUT without the "
               "command entry is not given them. A run with a command that leaves its default is judged on the part "
               "before that command and recorded after it (commands.csv and the plots show it): the requirement set "
               "does not describe the answer to a command.")
    count = int(st.number_input("How many changes", 0, LOAD_COMMAND_ROWS, 0, step=1, key="load_cmd_count"))
    changes = []
    for k in range(count):
        c1, c2, c3 = st.columns(3)
        t_s = c1.number_input(f"Change {k + 1}: at [s]", 0.0, 86400.0, 0.0, step=1.0, key=f"load_cmd_t_{k}")
        name = c2.selectbox("Command", list(LOAD_COMMANDS), key=f"load_cmd_name_{k}",
                            format_func=lambda n: LOAD_COMMAND_LABELS.get(n, n))
        value = c3.selectbox("Value from then on", [1, 0], key=f"load_cmd_value_{k}")
        changes.append({"t_s": float(t_s), "command": name, "value": int(value)})
    return changes


#: the name of the time axis of the strip under a curve of page ④: the whole run, in minutes from ten minutes on
WHOLE_RUN_MIN, WHOLE_RUN_S = "whole run: t [min]", "whole run: t [s]"


def _whole_run_chart(request: dict, stop_time: float, shown_s: float, name: str) -> bool:
    """Page ④, under the curve of the first seconds: the requested current over the whole run, when the run is longer
    than what that curve shows. Asked for by the lead on 2026-11-29: the length of a run was nowhere in the picture,
    so the time axis of the first seconds (30 s, or three periods) read as if the run could not be longer, and a
    longest time above 60 minutes changed nothing one could see. The curve is thinned for a long run
    (bms_core.scenarios.request_overview): the band a periodic current fills stays the band it is. True when the
    strip was drawn."""
    if not stop_time > shown_s:
        return False
    from bms_core.scenarios import request_overview
    try:
        whole = request_overview(request, stop_time)
    except ValueError:
        return False                                    # no picture rather than an error: the first curve is there
    minutes = stop_time >= 600.0
    axis = WHOLE_RUN_MIN if minutes else WHOLE_RUN_S
    st.line_chart(pd.DataFrame({axis: [t / 60.0 if minutes else t for t in whole["t"]], name: whole["i_a"]}), x=axis, height=130)
    return True


def _load_applicable(reqs: list, request: dict, stop_time: float) -> tuple[list, list[str]]:
    """Of the requirements, those whose applicability covers a run of this request with the pack of page ① (the rule the
    judge uses, bms_core/oracle/applicability.py), and for every other one a sentence that says why it does not apply. A
    run verifies only requirements that apply to it: one that does not apply would make the run INCONCLUSIVE."""
    from bms_core.oracle.applicability import assess_requirement, tier_b_conditions
    try:
        cond = tier_b_conditions(_pack_section(st.session_state.pack),
                                 {"mode": "plant", "stop_time_s": float(stop_time), "request": request}, source="page ④")
    except Exception:  # noqa: BLE001 - without conditions every requirement is kept and the judge decides
        return list(reqs), []
    keep, left_out = [], []
    for r in reqs:
        a = assess_requirement(oracle_view(r), cond)
        if a["applicable"]:
            keep.append(r)
        else:
            left_out.append(f"{r.id} ({'; '.join(a['violations'])}).")
    return keep, left_out


#: what asks the pack for current on the load tab, with the sentence under each choice (sample approved 2026-11-24)
LOAD_SOURCE, CHARGER_SOURCE = "Load", "Charger (CC-CV)"
LOAD_SOURCES = {
    LOAD_SOURCE: "A current source: the pack gives the current the load draws, whatever its voltage. A drive can return a "
                 "part of it when it brakes.",
    CHARGER_SOURCE: "A charger with a current setting and a voltage setting: constant current first, then constant "
                    "voltage with a current that falls by itself.",
}
CHARGER_ENGINE_NOTE = ("**Python engine.** The MATLAB engine does not model the charger yet: a run with a charger is refused "
                       "there, not run as a plain current source.")


def _load_braking(direction: str, amount: float) -> tuple[bool, float]:
    """Page ④, a square load: whether the drive brakes in the rest of every period and returns current, and that
    current (A, into the pack). It is typed as a part of the load current and cannot be more than all of it: a drive
    returns at most the current it drew (bms_core.scenarios.load_scenario, regeneration_within_load)."""
    if direction != "discharge":
        return False, 0.0
    if not st.checkbox("The drive brakes in the rest of the period and returns current (regeneration)", key="load_regen"):
        return False, 0.0
    c1, c2 = st.columns([3, 2])
    percent = c1.slider("Returned current [% of the load current]", 0, 100, 30, step=5, key="load_regen_pct")
    back = round(float(amount) * percent / 100.0, 6)
    c2.metric("Returned current", f"+{back:g} A", f"{percent} % of {amount:g} A", delta_color="off")
    st.caption("The slider ends at 100 %: a drive returns at most the current it drew. A scenario file written by hand that "
               "asks for more still runs, and its run record says so. The load stays a current source. To have a refused "
               "regeneration judged (the voltage on the open charge FET), tick the box of a load that regenerates on "
               "page ⑤ (Body diodes and regeneration).")
    return True, back


def _charger_over_voltage_note(rs, group_voltage_v: float) -> str:
    """Page ④: the warning for a charger whose voltage per series group is at or above the over-voltage (COV) trip level
    of the requirement set of the session; "" when the voltage lies below every such level. A charger holds equal
    groups exactly on its voltage, so the trip condition lasts for as long as the constant-voltage part does, and the
    charge ends in a COV trip (docs/charger_model.md; with REQSET-M50T-3S4P-V0 and 4.20 V the trip comes 4.9 s after
    the voltage limit begins, with 4.19 V it does not). A warning, not a refusal: a person may want exactly that run."""
    levels = []
    for r in rs.requirements:
        if r.usable and r.kind == "trip" and str(r.channel) == "COV":
            try:
                levels.append(float(r.data["condition"]["threshold"]["value"]))
            except (KeyError, TypeError, ValueError):
                pass
    if not levels or group_voltage_v < min(levels) - 1e-9:
        return ""
    return (f"The charger's voltage ({group_voltage_v:.2f} V per group) is at or above the COV level of the requirement "
            f"set ({min(levels):.2f} V): a charge that reaches this voltage will end in a COV trip. Lower the voltage, or "
            "use a requirement set whose COV level is above it.")


def _expect_words(choice: str) -> str:
    """The expected protection of a run of page ④ in two or three words."""
    return "no trip expected" if choice == LOAD_EXPECT_NONE else f"{choice} trip expected"


def _charger_more_line() -> str:
    """What stands behind the fold "More" of a charger on page ④, in one line (the values its inputs hold)."""
    s = st.session_state
    cutoff = float(s.get("charge_cutoff", 0.0) or 0.0)
    parts = [f"stops below {cutoff:g} A" if cutoff > 0 else "holds its voltage to the end",
             "until Stop" if s.get("charge_until_stop", True) else "a length of its own",
             _expect_words(s.get("charge_expect", LOAD_EXPECT_NONE)),
             "tells the firmware" if s.get("charge_tell", True) else "does not tell the firmware"]
    changes = int(s.get("load_cmd_count", 0) or 0)
    return " · ".join(parts + ([f"{changes} command change(s)"] if changes else []))


def _charger_form(rs, ts: float, folds: list) -> None:
    """Page ④ with a charger: a closed-loop scenario that charges the pack of page ① with a CC-CV charger
    (bms_core.scenarios.charge_scenario: the request is the current setting, ``stimulus.charger`` the voltage per
    series group and the optional cut-off). With the checkbox the scenario also tells the firmware that a charger is
    connected, from the start of the charge (the command ``charger_present``). The settings of the charger and the
    length of the run stand in one row with the curve under it; the rest stands behind the fold "More"."""
    from bms_core.scenarios import charge_request, charge_scenario

    pack = st.session_state.pack
    ns, np_cells = int(pack["ns"]), int(pack["np"])
    capacity = _cell_capacity_ah(pack)
    pack_ah = capacity * np_cells if capacity else None
    c1, c2, c3, c4 = st.columns(4)
    current = c1.number_input("Charge current [A]", 0.1, 2000.0, round(0.5 * pack_ah, 1) if pack_ah else 5.0, step=0.5,
                              key="charge_current", help="The current setting of the charger: what it gives while the "
                                                         "pack is below its voltage (constant current).")
    if pack_ah:
        c1.caption(f"{current / pack_ah:.2g} C of the pack of page ① ({pack_ah:.1f} Ah)")
    volts = c2.number_input("Voltage per series group [V]", 0.1, 10.0, 4.20, step=0.01, format="%.2f", key="charge_group_voltage",
                            help="The voltage setting of the charger, for one series group: the charger holds this times "
                                 "the number of groups in series at the pack terminals (constant voltage).")
    c2.caption(f"**{volts * ns:.2f} V** at the terminals of the {ns}S pack of page ①")
    start = c3.number_input("The charge starts at [s]", 0.0, 86400.0, 2.0, step=1.0, key="charge_start")
    over = _charger_over_voltage_note(rs, volts)
    if over:
        st.warning(over)
    plot = st.container()               # the curve and what the run checks: drawn after the inputs of the fold ran
    shown = _charger_more_line()
    folds.append((_charger_more_line, shown))
    more = _fold("More", shown, "fold_charge_more")
    with more:
        m1, m2 = st.columns(2)
        cutoff = m1.number_input("The charger stops below [A]", 0.0, 2000.0, 0.0, step=0.1, key="charge_cutoff",
                                 help="Optional. Once the current of the charger in its constant-voltage part is at or below "
                                      "this value the charger stops, until a new charge starts.")
        m1.caption("0: it stays at its voltage until the run ends")
        until_stop = m2.checkbox("Run until I press Stop", value=True, key="charge_until_stop",
                                 help="The run then has no end of its own: it goes on until Stop on page ⑤, or until the "
                                      "longest time in the row above.")
    if until_stop:
        stop_time = 60.0 * c4.number_input("At the longest [min]", 1.0, 240.0, 240.0, step=5.0, key="charge_cap_min")
    else:
        stop_time = c4.number_input("Length of the run [s]", ts, 14400.0, 3600.0, step=10.0, key="charge_duration")
    trips = [r for r in rs.requirements if r.usable and r.kind == "trip"]
    channels = sorted({str(r.channel) for r in trips})
    with more:
        expect_choice = st.selectbox("Which protection do you expect to act?", [LOAD_EXPECT_NONE] + channels, key="charge_expect",
                                     help="none: every trip requirement of the set is verified, and the run passes when no "
                                          "condition of a trip is met or every trip that is due comes in time. A channel: its "
                                          "trip requirements are verified, and a run in which its condition is never met is "
                                          "INCONCLUSIVE, not a pass.")
        tell = st.checkbox("Tell the firmware that a charger is connected", value=True, key="charge_tell")
        st.caption("The command `charger_present` is 1 from the start of the charge. Firmware that waits for a charger before it "
                   "closes its charge FET needs it. A run with a command that leaves its default is judged on the part before "
                   "that command, unless the pack of page ① declares how it answers a charger (its response rules).")
        changes = ([{"t_s": float(start), "command": "charger_present", "value": 1}] if tell else []) + _load_command_changes()
        if st.session_state.get("charge_id") is None:
            st.session_state["charge_id"] = "SCN-CHARGE-CC-CV-01"
        scenario_id = st.text_input("Scenario id", key="charge_id").strip().upper()
    if expect_choice == LOAD_EXPECT_NONE:
        wanted, expect = trips, "no_trip"
    else:
        wanted, expect = [r for r in trips if str(r.channel) == expect_choice], "trip_latched"
    try:
        request = charge_request(current_a=current, stop_time_s=stop_time, ts_s=ts, start_s=start)
        commands = load_commands(changes, stop_time_s=stop_time, ts_s=ts)
    except ValueError as e:
        plot.error(f"No scenario from these settings: {e}.")
        return
    applies, left_out = _load_applicable(wanted, request, stop_time)
    verifies = [r.id for r in applies]
    if not verifies:
        plot.error("No trip requirement of this choice applies to this run, so it could not be judged"
                   + (": " + " ".join(left_out) if left_out else "."))
        return
    try:
        spec = charge_scenario(scenario_id, verifies=verifies, expect=expect, current_a=current, stop_time_s=stop_time, ts_s=ts,
                               group_voltage_v=volts, cutoff_a=cutoff if cutoff > 0 else None, start_s=start,
                               title=f"CC-CV charge of page ④, {current:g} A to {volts:g} V per group"
                               + (", until Stop" if until_stop else ""), commands=commands or None)
    except ValueError as e:
        plot.error(f"No scenario from these settings: {e}.")
        return
    shown_s = min(stop_time, max(30.0, 4.0 * start))
    xs, ys = [0.0], [float(request["i_a"][0])]
    for tk, ik in zip(request["t"][1:], request["i_a"][1:]):         # the held curve: a corner at every breakpoint
        if tk > shown_s:
            break
        xs += [tk, tk]
        ys += [ys[-1], float(ik)]
    xs.append(shown_s)
    ys.append(ys[-1])
    with plot:
        st.line_chart(pd.DataFrame({"t [s]": xs, "current setting of the charger [A]": ys}), x="t [s]", height=200)
        whole = _whole_run_chart(request, stop_time, shown_s, "current setting of the charger [A]")
        st.caption(f"Checks {len(verifies)} requirement(s) · {_expect_words(expect_choice)} · {current:g} A, then "
                   f"{volts * ns:.2f} V at the terminals"
                   + (f" · above the first {shown_s:g} s, below the whole run: "
                      + (f"at most {_length_text(stop_time)}" if until_stop else _length_text(stop_time)) if whole else ""))
    with more:
        st.caption(f"The first {shown_s:g} s of {stop_time:g} s. The charger gives {current:g} A (constant current) until the pack "
                   f"reaches {volts * ns:.2f} V at its terminals; from there it holds that voltage and the current falls by "
                   "itself (constant voltage). Where that happens is found by the run, not typed. "
                   f"Verifies {len(verifies)} requirement(s): {', '.join(verifies)}; expectation {expect}.")
        if left_out:
            st.caption("Not verified, because the requirement does not apply to this run (its own applicability): "
                       + " ".join(left_out))
        st.caption("The charge ends when the charger stops, the run ends, or the pack opens its charge FET. With the charge FET "
                   "open the charger gives 0 A.")
    st.warning(CHARGER_ENGINE_NOTE)
    if st.button("Add this run to the selection", type="primary", key="charge_add"):
        others = [s for s in st.session_state.selected_specs if s.id != spec.id]
        st.session_state.selected_specs = others + [spec]
        st.success(f"{spec.id} is selected: page ⑤ runs it" + (" until Stop." if until_stop else f" for {stop_time:g} s."))


BOARD_CURRENT_KEY = "run_board_ma"          # the field of page ⑤; its value is kept for the session under BOARD_CURRENT_KEPT
BOARD_CURRENT_KEPT = "board_current_ma"


def _board_current_input(specs: list, engine: str, warn=None) -> None:
    """Page ⑤, before a closed-loop run is queued: the current the board of the pack draws from its own cells (MCU,
    regulator, gauge), in mA. It is drawn from the cells while the firmware holds its supply and does not pass the
    FETs (job/1 ``pack.board_current_a``; the rule of a long run). 0, the value it starts with, declares nothing and
    queues the run it was."""
    ma = st.number_input("Board current [mA]", 0.0, 5000.0, float(st.session_state.setdefault(BOARD_CURRENT_KEPT, 0.0)), step=5.0,
                         key="run_board_ma",                # BOARD_CURRENT_KEY, as a text for the guard of the kept settings
                         help="What the electronics of the pack draw from its own cells. Drawn while the firmware holds its "
                              "supply, whatever the FETs do; it ends when the firmware lets go of its supply. 0: not declared.")
    st.session_state[BOARD_CURRENT_KEPT] = float(ma)        # a field that is not drawn loses its value: this one is kept
    if ma > 0:
        st.caption(f"The board draws {ma:g} mA from the cells while the firmware holds its supply. It does not pass the FETs: "
                   "the picture shows it as a tap into the firmware box, and it can be changed while a live run goes on.")
        if engine != "python" and specs:        # ``warn``: where the page shows what stops a run (not inside a fold)
            (warn if warn is not None else st).warning(
                "A board current is typed. The MATLAB engine does not draw it and refuses such a run, so it would end "
                "without a simulation. Choose the Python engine, or set the board current to 0.")


def _declare_board_current(spec: ScenarioSpec) -> None:
    """The board current of page ⑤ in the pack of a scenario that is queued (A); nothing for 0."""
    ma = float(st.session_state.get(BOARD_CURRENT_KEPT) or 0.0)
    if ma > 0:
        spec.pack = {**(spec.pack or {}), "board_current_a": round(ma / 1000.0, 9)}


def _charger_engine_note(specs: list, engine: str) -> None:
    """Page ⑤, before a run is queued: the MATLAB engine refuses a scenario that declares a charger."""
    named = [s.id for s in specs if (s.stimulus or {}).get("charger") is not None]
    if named and engine != "python":
        st.warning(f"{', '.join(named)}: the scenario declares a charger (CC-CV). The MATLAB engine does not model the "
                   "charger and refuses such a run, so it would end without a simulation. Choose the Python engine "
                   "(Engine and speed) for it.")


def _load_more_line() -> str:
    """What stands behind the fold "More" of a load on page ④, in one line (the values its inputs hold)."""
    s = st.session_state
    shape = s.get("load_shape", "constant")
    parts = []
    if shape in ("square", "sine"):
        parts.append(f"{float(s.get('load_frequency', 0.05)):g} Hz")
    if shape == "square":
        parts.append(f"{100.0 * float(s.get('load_duty', 0.5)):.0f} % of the period")
        if s.get("load_regen") and s.get("load_direction", "discharge") == "discharge":
            parts.append("regeneration")
    parts += ["until Stop" if s.get("load_until_stop", True) else "a length of its own",
              _expect_words(s.get("load_expect", LOAD_EXPECT_NONE))]
    changes = int(s.get("load_cmd_count", 0) or 0)
    return " · ".join(parts + ([f"{changes} command change(s)"] if changes else []))


def _load_tab(rs, folds: list) -> None:
    """Page ④: a closed-loop scenario from the settings of a load (the current that a load or a charger asks of the
    pack). The scenario is made in this session and added to the selection; nothing is written under scenarios/. What
    shapes the curve most stands in one row with the curve under it; the rest stands behind the fold "More" (the
    sample the lead approved on 2026-11-29). ``folds`` takes the lines of the folds (_stale_folds)."""
    ts = float(rs.ts_s)
    c1, c2 = st.columns([3, 2])
    source = c1.radio("What asks the pack for current?", list(LOAD_SOURCES), key="load_source", horizontal=True,
                      help="  \n".join(f"**{name}.** {text}" for name, text in LOAD_SOURCES.items()))
    if source == CHARGER_SOURCE:
        _charger_form(rs, ts, folds)
        return
    direction = c2.radio("Direction", ["discharge", "charge"], horizontal=True, key="load_direction")
    sign = -1.0 if direction == "discharge" else 1.0
    c1, c2, c3, c4 = st.columns(4)
    shape = c1.selectbox("Shape of the current", list(LOAD_SHAPES), key="load_shape", help=LOAD_SHAPE_HELP)
    amount = c2.number_input("Current [A]" if shape != "sine" else "Amplitude [A]", 0.0, 2000.0, 25.0, step=1.0, key="load_level")
    plot = st.container()               # the curve and what the run checks: drawn after the inputs of the fold ran
    shown = _load_more_line()
    folds.append((_load_more_line, shown))
    more = _fold("More", shown, "fold_load_more")
    base, frequency, start, duty = 0.0, 0.0, 0.0, 0.5
    regenerates = False
    with more:
        st.caption("A closed-loop run of your own: choose the current that the load or the charger asks of the pack, and which "
                   "protection you expect to act. The pack is the one of page ①, the firmware the one of page ②. On page ⑤ the "
                   "run can be watched while it runs and ended with Stop; what ran until then is recorded and judged.")
    if shape == "step":
        start = c3.number_input("The current starts at [s]", 0.0, 86400.0, 2.0, step=1.0, key="load_start")
    elif shape == "square":
        with more:
            m1, m2 = st.columns(2)
            frequency = m1.number_input("Frequency [Hz]", 0.0001, 5.0, 0.05, step=0.01, format="%.4f", key="load_frequency")
            duty = m2.slider("Part of the period at the current", 0.05, 0.95, 0.5, step=0.05, key="load_duty")
            regenerates, back = _load_braking(direction, amount)
        base = back if regenerates else sign * c3.number_input("Current for the rest of the period [A]", 0.0, 2000.0, 0.0,
                                                                step=1.0, key="load_base")
    elif shape == "sine":
        with more:
            frequency = st.number_input("Frequency [Hz]", 0.0001, 2.5, 0.05, step=0.01, format="%.4f", key="load_frequency")
        base = sign * c3.number_input("Mean current [A]", 0.0, 2000.0, 0.0, step=1.0, key="load_mean",
                                      help="0: the pack is charged and discharged in turn")
    level = amount if shape == "sine" else sign * amount
    with more:
        until_stop = st.checkbox("Run until I press Stop", value=True, key="load_until_stop",
                                 help="The run then has no end of its own: it goes on until Stop on page ⑤, or until the "
                                      "longest time in the row above.")
    if until_stop:
        stop_time = 60.0 * c4.number_input("At the longest [min]", 1.0, 240.0, 60.0, step=5.0, key="load_cap_min")
    else:
        stop_time = c4.number_input("Length of the run [s]", ts, 14400.0, 60.0, step=10.0, key="load_duration")
    trips = [r for r in rs.requirements if r.usable and r.kind == "trip"]
    channels = sorted({str(r.channel) for r in trips})
    with more:
        expect_choice = st.selectbox("Which protection do you expect to act?", [LOAD_EXPECT_NONE] + channels, key="load_expect",
                                     help="none: every trip requirement of the set is verified, and the run passes when no "
                                          "condition of a trip is met or every trip that is due comes in time. A channel: its "
                                          "trip requirements are verified, and a run in which its condition is never met is "
                                          "INCONCLUSIVE, not a pass.")
        changes = _load_command_changes()
        default_id = f"SCN-LOAD-{shape.upper()}-01"
        if st.session_state.get("load_id") in (None, *(f"SCN-LOAD-{s.upper()}-01" for s in LOAD_SHAPES)):
            st.session_state["load_id"] = default_id            # the id follows the shape until an id of one's own is typed
        scenario_id = st.text_input("Scenario id", key="load_id").strip().upper()
    if expect_choice == LOAD_EXPECT_NONE:
        wanted, expect = trips, "no_trip"
    else:
        wanted, expect = [r for r in trips if str(r.channel) == expect_choice], "trip_latched"
    try:
        request = load_request(shape, level_a=level, base_a=base, frequency_hz=frequency, start_s=start, duty=duty,
                               stop_time_s=stop_time, ts_s=ts)
        commands = load_commands(changes, stop_time_s=stop_time, ts_s=ts)
    except ValueError as e:
        plot.error(f"No scenario from these settings: {e}.")
        return
    applies, left_out = _load_applicable(wanted, request, stop_time)
    verifies = [r.id for r in applies]
    if not verifies:
        plot.error("No trip requirement of this choice applies to this run, so it could not be judged"
                   + (": " + " ".join(left_out) if left_out else "."))
        return
    try:
        # a load that brakes is held to the rule of the builder: it returns at most the current it draws
        spec = load_scenario(scenario_id, verifies=verifies, expect=expect, request=request, stop_time_s=stop_time, shape=shape,
                             title=f"{shape} {direction} load of page ④" + (", regenerating" if regenerates else "")
                             + (", until Stop" if until_stop else ""),
                             commands=commands, **({"regeneration_within_load": True} if regenerates else {}))
    except ValueError as e:
        plot.error(f"No scenario from these settings: {e}.")
        return
    shown_s = min(stop_time, max(30.0, 3.0 / frequency if frequency > 0 else 30.0, 2.0 * start))
    tt, ii = list(request["t"]), list(request["i_a"])
    xs, ys = [], []
    for k, (tk, ik) in enumerate(zip(tt, ii)):               # the held curve: a corner at every breakpoint
        if tk > shown_s:
            break
        if xs:
            xs.append(tk)
            ys.append(ys[-1])
        xs.append(tk)
        ys.append(ik)
    xs.append(shown_s)
    ys.append(ys[-1])
    with plot:
        st.line_chart(pd.DataFrame({"t [s]": xs, "requested current [A] (+ charge)": ys}), x="t [s]", height=200)
        length = f"at most {_length_text(stop_time)}" if until_stop else _length_text(stop_time)
        if _whole_run_chart(request, stop_time, shown_s, "requested current [A] (+ charge)"):
            where = f"above the first {shown_s:g} s, below the whole run: {length}"
        else:                                           # a run the first curve shows whole
            where = f"the first {shown_s:g} s of {length}"
        st.caption(f"Checks {len(verifies)} requirement(s) · {_expect_words(expect_choice)} · {where}")
    with more:
        st.caption(f"The first {shown_s:g} s of {stop_time:g} s; {len(tt)} breakpoint(s), every one a whole number of ticks of "
                   f"{ts:g} s. Verifies {len(verifies)} requirement(s): {', '.join(verifies)}; expectation {expect}.")
        if left_out:
            st.caption("Not verified, because the requirement does not apply to this run (its own applicability): "
                       + " ".join(left_out))
        if commands:
            held = "; ".join(f"{name}: " + ", ".join(f"{v:g} from {t:g} s" for k, (t, v) in enumerate(zip(commands["t"], series))
                                                     if k == 0 or v != series[k - 1])
                             for name, series in commands["values"].items())
            st.caption(f"Commands from outside the pack: {held}. Every other command keeps its default.")
    if st.button("Add this run to the selection", type="primary", key="load_add"):
        others = [s for s in st.session_state.selected_specs if s.id != spec.id]
        st.session_state.selected_specs = others + [spec]
        st.success(f"{spec.id} is selected: page ⑤ runs it" + (" until Stop." if until_stop else f" for {stop_time:g} s."))


def _dut_banner(dut: dict, quiet=None) -> None:
    """Page ⑤: what the page says about the DUT of the session before a run. A DUT that cannot run is said where this
    is called; the lines about a DUT in order (what each tier loads, the data flash of its gauge) go to ``quiet``, the
    fold of the engine, when one is given."""
    calm = quiet if quiet is not None else st
    adapter = (dut.get("build") or {}).get("adapter")
    if adapter and adapter.get("note"):
        st.info(adapter["note"])
    used = (dut.get("build") or {}).get("gauge_flash")
    if used:
        calm.caption(f"The virtual gauge of this DUT is built with the data flash of {used['file']}: {used['from_file']} "
                     f"value(s) from the file, {used['from_header']} of the gauge's header.")
    if dut["tier_a"] == "run" and dut["tier_b"] == "run":
        calm.caption(f"DUT {dut['label']}: Tier A loads {_rel(dut['dll'])} ({dut['why']}); the closed loop compiles "
                     f"{', '.join(dut['desc']['sources'])}.")
        return
    if dut["kind"] == "team" and not dut.get("build"):
        st.warning(f"No run is started: {dut['why']}.")
        return
    if dut["kind"] == "team" and dut["build"]["status"] != "ok":
        _title, _reason, advice, tier_b_reason = _build_failure(dut["build"])
        st.error(f"{dut['label']}: {dut['why']}. Every run of this firmware is INCONCLUSIVE ({dut['code']}), never PASS or "
                 f"FAIL: a Tier A suite is recorded with every scenario INCONCLUSIVE ({dut['code']}), and closed-loop runs are "
                 f"not started ({tier_b_reason}). On page ②: {advice}.")
        return
    if dut["tier_a"] == "blocked":
        st.warning(f"No run is started for {dut['label']}: {dut['why']}.")
        return
    if dut["tier_a"] == "inconclusive":
        st.warning(f"Tier A cannot judge {dut['label']}: {dut['why']}. A Tier A suite is recorded with every scenario "
                   f"INCONCLUSIVE ({dut['code']}), never PASS or FAIL.")
    if dut["tier_b"] != "run" and dut.get("tier_b_why"):
        st.warning(f"Closed-loop runs are not started for {dut['label']}: {dut['tier_b_why']}.")


ENGINE_CHOICES = {"MATLAB (Simulink with Simscape Battery)": "matlab", "Python engine (no MATLAB)": "python"}
TOOLCHAIN_CHOICES = {"MSVC (Visual Studio Build Tools)": "msvc", "clang (llvm-mingw)": "clang"}


def _compilers() -> dict:
    """{toolchain: (found, text)}: the C compilers the Python engine can build its firmware DLL with, looked up once per
    session (MSVC: bms_core.dut_build.find_vcvars; clang: bms_core.dut_build_clang.get_clang_toolchain)."""
    found = st.session_state.get("_compilers")
    if found is None:
        from bms_core import dut_build, dut_build_clang
        vcvars, how = dut_build.find_vcvars()
        found = {"msvc": (vcvars is not None, f"MSVC x64 ({how})" if vcvars is not None else f"MSVC x64 not found: {how}")}
        try:
            tc = dut_build_clang.get_clang_toolchain()
            found["clang"] = (True, f"clang {tc.version} of llvm-mingw {tc.release}")
        except Exception as e:  # noqa: BLE001 - ClangMissing or an unreadable toolchain file: shown as text
            found["clang"] = (False, f"clang not found: {e}")
        st.session_state["_compilers"] = found
    return found


def _engine_choice() -> tuple[str, str, str]:
    """(engine, toolchain, problem) of the closed-loop runs that page ⑤ queues. MATLAB is the default (APP_ENGINE); the
    Python engine (bms_core/pyengine) runs the same job without MATLAB and writes the same files, which are judged the
    same way. For it, the compiler of the firmware DLL it calls: APP_TOOLCHAIN when that one is found, else one that is.
    ``problem``: why the chosen compiler cannot build ("" when it can)."""
    engines = list(ENGINE_CHOICES.values())
    choice = st.radio("Closed-loop engine", list(ENGINE_CHOICES), index=engines.index(APP_ENGINE), key="run_engine",
                      horizontal=True,
                      help="The Python engine runs the job of a closed-loop run without MATLAB: the cells of every group "
                           "solved together in steps of at most 2 ms, the heat model, the sensor faults and the firmware "
                           "DLL tick by tick. It writes the files the MATLAB engine writes, judged the same way, and was "
                           "compared with recorded MATLAB runs. With the clang build it measures the code coverage of the "
                           "firmware with LLVM (line, region, branch, MC/DC, function), counted otherwise than Simulink "
                           "Coverage; with MSVC it measures none.")
    engine = ENGINE_CHOICES[choice]
    if engine != "python":
        return engine, "msvc", ""
    found = _compilers()
    default = APP_TOOLCHAIN if found[APP_TOOLCHAIN][0] else next((t for t, (ok, _) in found.items() if ok), APP_TOOLCHAIN)
    toolchains = list(TOOLCHAIN_CHOICES.values())
    tc = TOOLCHAIN_CHOICES[st.radio("Compiler of the firmware DLL the Python engine calls", list(TOOLCHAIN_CHOICES),
                                    index=toolchains.index(default), key="run_toolchain", horizontal=True)]
    ok, text = found[tc]
    return engine, tc, "" if ok else f"The Python engine cannot build the firmware DLL: {text}."


def _python_engine_text(toolchain: str) -> str:
    """The engine line of page ⑤ for the Python engine."""
    from bms_core.pyengine import KERNEL_NAME, KERNEL_VERSION
    ok, text = _compilers()[toolchain]
    return (f"Python engine {KERNEL_NAME} {KERNEL_VERSION}, no MATLAB (it starts in seconds); the firmware DLL is built "
            f"with {text if ok else toolchain}")


def _matlab_status() -> tuple[list, str]:
    """(shared MATLAB sessions, why no MATLAB can run a job: "" when one can). Without a shared session a job runs through
    matlab -batch (bms_core.adapters.choose_adapter "auto"), which needs the executable."""
    from bms_core.adapters import MatlabNotFound, shared_sessions
    from bms_core.adapters.batch import matlab_exe
    sessions = list(shared_sessions() or [])
    if sessions:
        return sessions, ""
    try:
        matlab_exe()
    except MatlabNotFound as e:
        return [], str(e)
    return [], ""


def _job_error(j: dict) -> str:
    """The error of a closed-loop job for the jobs table: the worker's own error, else the engine's (e.g. MATLAB not
    found), which the run record keeps."""
    if j.get("error"):
        return str(j["error"])
    eng = (j.get("record") or {}).get("engine") or {}
    if eng.get("engine_status") not in (None, "ok"):
        return str(eng.get("error_reason") or eng.get("error") or f"engine status {eng.get('engine_status')}")[:400]
    return ""


def _pack_text(pack: dict, sec: dict) -> str:
    soc = ", ".join(f"{float(x):g}" for x in _soc_values(pack))
    heat = ""
    if sec.get("thermal"):
        th = sec["thermal"]
        gets = _gets_text(th)
        if th.get("thermal_model") == "network":
            heat = (f", heat model on (thermal network file {Path(str(th.get('network_file'))).name}; the firmware gets "
                    f"{gets})")
        else:
            heat = (f", heat model on ({th.get('topology')} layout, gap {float(th.get('cell_spacing_mm', 0)):g} mm, "
                    f"{th.get('cooling')} cooling; the firmware gets {gets})")
    start = (f", FETs off at the start (connected by {float(sec.get('startup_s', STARTUP_S_DEFAULT)):g} s)"
             if sec.get("initial_fets") == "off" else "")
    n_rules = len(sec.get("responses") or [])
    rules = f", {n_rules} response rule{'' if n_rules == 1 else 's'} of page ③" if n_rules else ""
    diode = sec.get("body_diode")
    diode = (f", body diode limit {diode['max_power_w']:g} W at {diode['forward_voltage_v']:g} V"
             + (f" for longer than {diode['for_s']:g} s" if diode["for_s"] > 0 else "")) if diode else ""
    if sec.get("fet_arrangement") == "parallel":
        diode = ", charge and discharge paths in parallel (no body diode)"
    regen = sec.get("regeneration")
    regen = (f", regenerating load ({regen['bus_capacitance_f'] * 1e6:g} µF at the terminals, {regen['max_fet_voltage_v']:g} V "
             "across the open charge FET)") if regen else ""
    return (f"{sec['ns']}S{sec['np']}P, cell stage {sec['cell_stage']}, {sec['temperature_c']:g} °C, initial SOC per group "
            f"{soc}, deviation seed {pack.get('seed')}{heat}{start}{rules}{diode}{regen}")


def _as_matrix(x, ns: int, np_: int):
    """A pack value as ns x np floats: a number for every cell, one value per group (a list of ns), or a matrix; None
    when it has none of these shapes."""
    try:
        if isinstance(x, bool) or isinstance(x, str) or x is None:
            return None
        if isinstance(x, (int, float)):
            return [[float(x)] * np_ for _ in range(ns)]
        rows = list(x)
        if len(rows) == ns and all(isinstance(r, (int, float)) for r in rows):
            return [[float(r)] * np_ for r in rows]
        m = [[float(v) for v in r] for r in rows]
        return m if len(m) == ns and all(len(r) == np_ for r in m) else None
    except (TypeError, ValueError):
        return None


def _same_values(a, b, ns: int, np_: int) -> bool:
    ma, mb = _as_matrix(a, ns, np_), _as_matrix(b, ns, np_)
    if ma is None or mb is None:
        return a == b
    return all(abs(x - y) <= 1e-9 for ra, rb in zip(ma, mb) for x, y in zip(ra, rb))


def _pack_differences(own, ui: dict) -> list[str]:
    """What a scenario's own pack section sets differently from the pack of page ① (which replaces it in a queued run)."""
    if not isinstance(own, dict) or not own:
        return []
    out = []
    for key, label in (("cell_stage", "cell stage"), ("ns", "Ns"), ("np", "Np"), ("temperature_c", "temperature")):
        if key in own and not _same_values(own[key], ui.get(key), 1, 1):
            out.append(f"{label} {own[key]} (page ①: {ui.get(key)})")
    ns, np_ = int(ui["ns"]), int(ui["np"])
    if not _same_values(own.get("ns", ns), ns, 1, 1) or not _same_values(own.get("np", np_), np_, 1, 1):
        out.append("its own initial SOCs and deviations, for another size")
        return out
    if "initial_soc" in own and not _same_values(own["initial_soc"], ui["initial_soc"], ns, np_):
        out.append(f"initial SOC {json.dumps(own['initial_soc'])}")
    own_dev = own.get("deviation") if isinstance(own.get("deviation"), dict) else {}
    ui_dev = ui.get("deviation") or {}
    dev = [k for k in ("capacity_pct", "r0_pct", "ocv_pct", "rc_pct", "tau_pct")
           if not _same_values(own_dev.get(k, 0), ui_dev.get(k, 0), ns, np_)]
    if dev:
        out.append(f"deviations {', '.join(dev)} (its own {'values' if own_dev else 'none'}; page ①: seed draws)")
    if "initial_hysteresis_state" in own or "initial_hysteresis_state" in ui:
        if own.get("initial_hysteresis_state") != ui.get("initial_hysteresis_state"):
            out.append(f"initial hysteresis state {own.get('initial_hysteresis_state', 'of the plant file')} "
                       f"(page ①: {ui.get('initial_hysteresis_state', 'of the plant file')})")
    own_heat = own.get("thermal") if isinstance(own.get("thermal"), dict) else {}
    own_on, ui_on = own_heat.get("thermal_model") in ("lumped", "network"), bool(ui.get("thermal"))
    if own_on != ui_on or (own_on and {**pack_thermal.OPTION_DEFAULTS, **own_heat} != ui.get("thermal")):
        out.append(f"heat model {'with its own options' if own_on else 'off'} (page ①: {'on' if ui_on else 'off'})")
    own_start, ui_start = own.get("initial_fets", "on"), ui.get("initial_fets", "on")
    if own_start != ui_start:
        out.append(f"FETs {own_start} at the start (page ①: {ui_start})")
    elif own_start == "off" and own.get("startup_s", STARTUP_S_DEFAULT) != ui.get("startup_s", STARTUP_S_DEFAULT):
        out.append(f"connected by {own.get('startup_s', STARTUP_S_DEFAULT)} s (page ①: {ui.get('startup_s', STARTUP_S_DEFAULT)} s)")
    if (own.get("responses") or []) != (ui.get("responses") or []):
        out.append(f"{len(own.get('responses') or [])} response rule(s) of its own (page ③: {len(ui.get('responses') or [])})")
    return out


def _run_conditions() -> dict:
    """The run conditions the pack page declares, for the applicability guard of run_suite, and the start condition of
    the FETs for a pack that starts with its FETs off (then a Tier A run also begins with its lead-in)."""
    p = st.session_state.pack
    rules = {"responses": _response_rules(p)} if _response_rules(p) else {}
    return {"ns": int(p["ns"]), "np": int(p["np"]), "temperature_c": float(p["temperature_c"]), **_start_state(p), **rules,
            "source": "UI pack page"}


VERDICTS = ("PASS", "FAIL", "INCONCLUSIVE")


def _counts_text(counts: dict) -> str:
    """{'PASS': 52, 'FAIL': 8} -> '52 PASS, 8 FAIL'."""
    keys = [k for k in VERDICTS if counts.get(k)] + sorted(k for k in counts if k not in VERDICTS and counts[k])
    return ", ".join(f"{counts[k]} {k}" for k in keys) or "no scenario"


def _dut_identity(dut: dict) -> dict:
    """What a UI suite records about its DUT next to the suite file (ui_suite.json): the label the pages show and the inputs
    that identify it."""
    out = {"dut_label": dut["label"], "dut_kind": dut["kind"], "dll": str(dut["dll"]) if dut.get("dll") else None,
           "sources": list((dut.get("desc") or {}).get("sources") or [])}
    fw = st.session_state.team_fw if dut["kind"] == "team" else None
    if fw:
        out.update(team_content_sha256=fw["content_sha256"], team_origin=fw.get("origin"),
                   build_status=(fw.get("build") or {}).get("status"))
    return out


def _run_tier_a(specs: list, rs, params: dict, dut: dict) -> None:
    cfg = DutConfig.from_flat(params["thresholds"], params["delays"])
    out = UI_DIR / f"SUITE-ui-{datetime.now().strftime('%Y%m%d-%H%M%S')}" / "suite_result.json"
    try:
        with st.spinner("running..."):
            sr = run_suite(specs, rs, cfg, dut["dll"], out=out, conditions=_run_conditions(),
                           measurement_resolution=(dut.get("desc") or {}).get("measurement_resolution"))
    except Exception as e:  # noqa: BLE001 - shown, never turned into a verdict
        st.error(f"Tier A stopped on {dut['label']} ({type(e).__name__}: {e}); no verdict was recorded.")
        return
    ident = {**_dut_identity(dut), "dll_sha256": sr.dut_dll_sha256 or None}
    try:   # run information next to the suite file (the suite file itself names the DLL and its SHA-256 only)
        (out.parent / "ui_suite.json").write_text(json.dumps(
            {"_comment": "Written by the UI (page 5) next to suite_result.json: which DUT of the UI this Tier A suite judged.",
             "suite": out.name, "created_local": datetime.now().isoformat(timespec="seconds"), **ident,
             "conditions": _run_conditions(), "scenarios": len(specs)}, indent=2, default=str), encoding="utf-8")
    except OSError:
        pass
    st.session_state.suite_results.append({"path": out, "counts": sr.counts, "by_family": sr.by_family(), "dut": dut["label"],
                                           "dut_identity": ident,
                                           "rows": [{"id": r.scenario_id, "family": r.family, "variant": r.variant,
                                                     "verdict": r.verdict, "reasons": ", ".join(r.reason_codes)} for r in sr.results]})
    problem = getattr(sr, "dut_problem", None)
    codes = sorted({c for r in sr.results for c in r.reason_codes if str(c).startswith("DUT_")})
    counts, n, where = sr.counts, len(sr.results), _rel(out)
    if problem:
        st.warning(f"{_counts_text(counts)}: the DUT could not be judged ({problem.get('reason_code')}: "
                   f"{problem.get('reason')}), so every scenario is INCONCLUSIVE, never PASS or FAIL. Suite: {where}")
    elif counts.get("FAIL"):
        st.error(f"{counts['FAIL']} of {n} scenarios FAIL: {dut['label']} does not meet the requirements they verify (reason "
                 f"codes in the table below). {_counts_text(counts)}"
                 + (f"; DUT problems ({', '.join(codes)}) made other scenarios INCONCLUSIVE" if codes else "")
                 + f". Suite: {where}")
    elif codes:
        st.warning(f"{_counts_text(counts)}: DUT problems ({', '.join(codes)}) made the affected scenarios INCONCLUSIVE. "
                   f"Suite: {where}")
    elif counts.get("INCONCLUSIVE") and counts.get("PASS"):
        st.info(f"{_counts_text(counts)}: no FAIL; {counts['INCONCLUSIVE']} of {n} scenarios are INCONCLUSIVE (reasons in the "
                f"table below). Suite: {where}")
    elif counts.get("INCONCLUSIVE"):
        st.warning(f"{_counts_text(counts)}: no scenario was judged PASS or FAIL (reasons in the table below). Suite: {where}")
    elif n:
        st.success(f"All {n} scenarios PASS. Suite: {where}")
    else:
        st.info(f"No scenario was run. Suite: {where}")
    note = _internal_state_note((getattr(sr, "dut_check", None) or {}).get("build_record"), "host")
    if note:
        st.warning(note)


# The load tab of page ④ ends the title of a scenario that was made with "Run until I press Stop" with these words
# (_load_tab); nothing else of a scenario says so. Its stop time is then the longest it runs.
LOAD_UNTIL_STOP = ", until Stop"


def _length_text(seconds: float) -> str:
    """The length of a run in words: '120 s', '3600 s (60 min)'."""
    s = float(seconds)
    return f"{s:g} s" + (f" ({s / 60.0:g} min)" if s >= 600.0 else "")


def _runs_until_stop(spec: ScenarioSpec) -> bool:
    """True for a scenario of the load tab that was made with "Run until I press Stop": its title ends with
    LOAD_UNTIL_STOP, and its stop time is the longest it runs."""
    return str(spec.title or "").endswith(LOAD_UNTIL_STOP)


def _before_run(pack: dict, dut: dict, engine: str, toolchain: str, tier_b: list, live_on: bool) -> None:
    """Page ⑤, above the button that queues: what the closed-loop queue will run, from what the page already knows.
    The pack (Ns x Np and the state of charge it starts with), the DUT and whether it is built, the engine, and every
    selected closed-loop scenario with its length and a button that takes it out of the selection. The notes are
    facts of this page and nothing else: more than one scenario is selected, a scenario runs until Stop, the DUT is
    not built."""
    with st.container(border=True):
        st.markdown("**What the queue will run**")
        soc = [100.0 * float(x) for x in _soc_values(pack)]
        if max(soc) - min(soc) < 0.05:
            soc_text = f"{soc[0]:.3g} % in every group"
        elif len(soc) <= 8:
            soc_text = ", ".join(f"{x:.3g} %" for x in soc) + " (group 1 first)"
        else:
            soc_text = f"{min(soc):.3g} % to {max(soc):.3g} % over the {len(soc)} groups"
        build = dut.get("build") or {}
        not_built = ""
        if dut["tier_b"] == "run":
            if dut["kind"] != "team":
                built = "an example of the repository (the run compiles its sources)"
            elif build.get("adapter"):
                built = f"built, with the adapter approved by {build['adapter']['approved_by']}"
            else:
                built = "built"
        elif dut["kind"] == "team" and build.get("status") != "ok":
            built, not_built = "not built", f"The DUT is not built: {dut['tier_b_why']}."
        else:
            built, not_built = "no run of it can start", f"No run of this DUT can start: {dut['tier_b_why']}."
        engine_text = next(label for label, name in ENGINE_CHOICES.items() if name == engine)
        if engine == "python":
            engine_text += ", firmware DLL built with " + next(label for label, name in TOOLCHAIN_CHOICES.items()
                                                               if name == toolchain)
        # a channel the requirement set states nothing for at this pack (its settings come from a gauge file): one more
        # line, and only then, so that a pack the set covers reads as before
        rs = _reqset()
        unjudged = _uncovered_channels(rs, pack)
        # the check of a refused charge: a line when the fold below declares a load that regenerates, a note for a selected load
        # that returns current when it does not, and nothing otherwise, so that every other queue reads as before
        refused_line, refused_notes = _refused_charge_notes(pack, tier_b)
        st.markdown(f"- Pack: {int(pack['ns'])}S{int(pack['np'])}P, start state of charge {soc_text}\n"
                    f"- DUT: {dut['label']}: {built}\n"
                    f"- Engine: {engine_text}\n"
                    f"- Body diode check: {_body_diode_check_text(pack)}\n"
                    + (f"- Refused charge check: {refused_line}\n" if refused_line else "")
                    + (f"- Not judged for this pack: {', '.join(unjudged)} ({rs.id} has no trip requirement for "
                       f"{'it' if len(unjudged) == 1 else 'them'} at Np {int(pack['np'])}, {float(pack['temperature_c']):g} °C; "
                       "the DUT runs with its own settings there)\n" if unjudged else "")
                    + (f"- Scenarios ({len(tier_b)}), one run each, in this order:" if tier_b else
                       "- Scenarios: none. No closed-loop scenario is selected (page ④)."))
        notes = []
        if len(tier_b) > 1:
            notes.append(f"{len(tier_b)} scenarios are selected: the button queues {len(tier_b)} runs, one after the other.")
        for spec in tier_b:
            stop = float((spec.stimulus or {}).get("stop_time_s") or 0.0)
            until_stop = _runs_until_stop(spec)
            c1, c2 = st.columns([5, 2])
            c1.markdown(f"`{spec.id}` · " + (f"until Stop, at the longest {_length_text(stop)}" if until_stop else _length_text(stop)))
            if c2.button("Take out", key=f"run_take_out_{spec.id}",
                         help="Takes this scenario out of the selection. Page ④ selects it again."):
                st.session_state.selected_specs = [x for x in st.session_state.selected_specs if x.id != spec.id]
                st.rerun()
            if until_stop and live_on:
                notes.append(f"`{spec.id}` has no end of its own: it runs until Stop is pressed on this page, or for "
                             f"{_length_text(stop)} at the longest.")
            elif until_stop:
                notes.append(f"`{spec.id}` was made to run until Stop, and Live is off, so there is no Stop for it: it runs "
                             f"its whole {_length_text(stop)}.")
        notes += refused_notes
        if not_built:
            notes.append(not_built)
        if notes:
            st.markdown("Notes:\n" + "\n".join(f"- {note}" for note in notes))


def _engine_line() -> str:
    """The engine, the speed and the board current of page ⑤ in one line: for the title of their fold (the values
    their inputs hold)."""
    s = st.session_state
    default = next(label for label, name in ENGINE_CHOICES.items() if name == APP_ENGINE)
    engine = str(s.get("run_engine", default)).split(" (")[0]
    speed = str(s.get("run_speed", next(iter(LOAD_SPEEDS))))
    board = float(s.get(BOARD_CURRENT_KEY, s.get(BOARD_CURRENT_KEPT, 0.0)) or 0.0)
    return (f"{engine} · " + (speed if s.get("run_live", True) else "in one piece, no live picture")
            + f" · board current {board:g} mA")


def page_run() -> None:
    """Page ⑤ in two views (asked for by the lead on 2026-12-03: the settings and the live picture were one long page to
    scroll). The settings: what the queue will run, the button that starts it, and behind folds what a run is checked
    for besides its requirements (the body diodes and a load that regenerates: a fold of page ① until 2026-11-29, here
    since, where the run is started) and the engine, the speed and the board current; below, the jobs. The instant
    check without the pack (Tier A) stands behind a fold of its own, which is there when scenarios of it are selected
    (the sample the lead approved on 2026-11-29; before, the page had a column for each). Start opens the live view of
    the runs it queued in pieces (_live_panel): the picture, the switches, the source and the curves on one screen, with
    a way back to the settings (_run_page_view says which view is shown)."""
    runner = get_runner()
    if _run_page_view(runner) == "live":
        _live_panel()
        return
    st.header("⑤ Run")
    _live_link()
    rs = _reqset()
    params = _dut_params()
    dut = _active_dut()
    sel = st.session_state.selected_specs
    tier_a = [s for s in sel if s.tier == "A"]
    tier_b = [s for s in sel if s.tier == "B"]
    st.caption(f"Requirement set {rs.id} · DUT {dut['label']} · {_params_caption(params)}")
    if params is None:
        st.error(_blocked_text(rs, _requirement_gaps(rs, st.session_state.pack)))
    folds: list = []                    # (the function that gives the line of a fold, the line its title shows)
    # from top to bottom: what must be seen before a start, the box of the queue, the start, what the start said, Tier A
    s_notes, s_box, s_start, s_said, s_tier_a = (st.container() for _ in range(5))
    with s_start:
        c_start, c_fold = st.columns([1, 7])
        with c_fold:
            # what a run is checked for besides its requirements. On this page since 2026-11-29 (asked for by the lead:
            # it was a fold of page ①), so that it is set where the run is started
            shown = _diode_line(st.session_state.pack)
            folds.append((lambda: _diode_line(st.session_state.pack), shown))
            checks_fold = _fold("Body diodes and regeneration", shown, "fold_run_diode")
            shown = _engine_line()
            folds.append((_engine_line, shown))
            engine_fold = _fold("Engine and speed", shown, "fold_run_engine")
    with checks_fold:                   # before everything else: the pack section of the runs holds what is chosen here
        _body_diode_input(st.session_state.pack)
        _regeneration_input(st.session_state.pack)
    with engine_fold:                   # then: the box and the button need the engine that is chosen here
        engine, toolchain, engine_problem = _engine_choice()
        if engine == "python":
            sessions, no_matlab = [], ""
            mode = _python_engine_text(toolchain)
        else:
            sessions, no_matlab = _matlab_status()
            if sessions:
                mode = f"shared MATLAB session {sessions[0]} (fast)"
            elif no_matlab:
                mode = f"none: {no_matlab}"
            else:
                mode = "matlab -batch (~40-80 s each; start MATLAB and run matlab.engine.shareEngine('BMS_SILS') to speed up)"
        st.caption(f"engine: {mode}")
        pack = st.session_state.pack
        ui_pack = _pack_section(pack)
        st.caption(f"Closed-loop runs use the pack of page ①: {_pack_text(pack, ui_pack)}. It replaces each scenario's own "
                   "pack section (stage, SOCs, deviations, hysteresis state).")
        title, detail = _plant_model_text(ui_pack["cell_stage"], ui_pack.get("thermal"))
        st.caption(f"Model of these runs: {title}. {detail}")
        _board_current_input(tier_b, engine, s_notes)
        if dut["kind"] == "team" and dut["tier_b"] == "run":
            st.caption("The first closed-loop run of new firmware rebuilds the harness with its sources (minutes)."
                       if engine == "matlab" else
                       "The Python engine compiles the firmware's sources into a DLL of its own before the first run of new "
                       "firmware (seconds; kept in build/pyengine).")
        runner = get_runner()
        if engine == "matlab" and st.button("Stop private MATLAB engine (if one was started by this app)"):
            from bms_core.adapters import shutdown_engine
            st.info(shutdown_engine())
        live_on = st.checkbox("Live: show the run while it runs, and let Stop end it", value=True, key="run_live",
                              help="The run is then simulated in pieces. Its logs are the same, byte for byte, as without "
                                   "this choice (engine/tests/test_live_run.m); Stop keeps and judges what ran until then.")
        speed = st.selectbox("Speed of a live run", list(LOAD_SPEEDS), key="run_speed", disabled=not live_on)
    with s_notes:                       # what stops a start or changes what it means is never behind the fold
        _dut_banner(dut, engine_fold)
        if engine_problem:
            st.error(engine_problem)
        if no_matlab:
            st.error(f"Closed-loop runs cannot start: {no_matlab}. Install MATLAB R2026a or set BMS_MATLAB_EXE to its "
                     "matlab.exe, or start MATLAB R2026a and run matlab.engine.shareEngine('BMS_SILS'); then open this page "
                     "again.")
        soc_warning = _initial_soc_warning(pack)
        if soc_warning:
            st.warning(soc_warning)
        for s in tier_b:
            diffs = _pack_differences(s.pack, ui_pack)
            if diffs:
                st.warning(f"{s.id} pins its own pack, which page ① replaces in a queued run: {'; '.join(diffs)}. The "
                           "scenario's notes and expected numbers describe its own pack.")
        _form_faults_note()
        _charger_engine_note(tier_b, engine)
    with s_box:
        _before_run(pack, dut, engine, toolchain, tier_b, live_on)
    if c_start.button("Start", type="primary",
                      disabled=not tier_b or params is None or dut["tier_b"] != "run" or bool(no_matlab) or bool(engine_problem),
                      help="Queues the closed-loop runs of the box above, one after the other."):
        pace = LOAD_SPEEDS[speed]
        live = {"chunk_s": 2.0 if pace <= 0 else min(2.0, max(0.5, 0.25 * pace)), "pace": pace} if live_on else None
        chosen = {"adapter": "python", "toolchain": toolchain} if engine == "python" else None
        queued = [runner.submit(_closed_loop_spec(s), st.session_state.reqset_path, dut["desc"], params, ROOT / "runs",
                                live=live, engine=chosen) for s in tier_b]
        if live:                        # runs in pieces are watched: the page shows their live view
            st.session_state[RUN_VIEW] = "live"
            st.session_state[RUN_STARTED] = [j["id"] for j in queued]
            st.rerun()
        s_said.success(f"{len(tier_b)} job(s) queued")
    if tier_a or st.session_state.suite_results:
        with s_tier_a, _fold("Instant requirement check (Tier A)", f"{len(tier_a)} scenario(s) selected", "fold_run_tier_a"):
            st.caption("The scenarios of the fold of page ④, against the DUT DLL without the pack: every tick is given to "
                       "the firmware as the scenario writes it, and the suite is judged at once.")
            if st.button("Run Tier A selection", disabled=not tier_a or params is None or dut["tier_a"] == "blocked"):
                _run_tier_a(tier_a, rs, params, dut)
            start = _start_state(st.session_state.pack)
            if start:
                st.caption(f"Tier A runs declare the start of the pack of page ①: FETs off, connected by {start['startup_s']:g} s. "
                           f"Every scenario begins with {start['startup_s']:g} s of nominal input, so that the pack has "
                           "connected when the scenario's own ticks begin.")
            if st.session_state.suite_results:
                last = st.session_state.suite_results[-1]
                st.markdown("**Last Tier A suite" + (f" ({last['dut']})" if last.get("dut") else "") + "**")
                st.dataframe(pd.DataFrame(last["rows"]), hide_index=True, width="stretch")

    @st.fragment(run_every=2)
    def _jobs():
        runner = get_runner()
        listed = [j for j in runner.jobs if not j.get("cleared")]
        if not listed:
            st.caption("no closed-loop jobs yet" if not runner.jobs else
                       "no closed-loop jobs in this list (the runs before are on page ⑥)")
            return
        rows = []
        for j in listed:
            res = (j["record"] or {}).get("results") or {}
            v = res.get("verdict", "")
            reasons = sorted({str(c.get("reason_code")) for c in res.get("checks") or []
                              if c.get("verdict") != "PASS" and c.get("reason_code") not in (None, "OK")})
            rows.append({"job": j["id"], "status": j["status"], "verdict": BADGE.get(v, v), "reasons": ", ".join(reasons),
                         "run": j["out_dir"].name if j["out_dir"] else "", "error": _job_error(j)})
        st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch")
        from bms_core.dut_build import closed_loop_note_where
        notes = {_internal_state_note((((j["record"] or {}).get("dut") or {}).get("host_build") or {}).get("record"),
                                      closed_loop_note_where(j["record"])) for j in listed}
        for note in sorted(n for n in notes if n):
            st.warning(note)
        active = [j for j in runner.jobs if j["status"] in ("QUEUED", "RUNNING")]
        if active and st.button("Cancel active jobs"):
            for j in active:
                runner.cancel(j["id"])
        ended = sum(1 for j in listed if j["status"] not in ("QUEUED", "RUNNING"))
        if ended and st.button(f"Clear the {ended} finished job{'' if ended == 1 else 's'} from this list", key="jobs_clear",
                               help="The rows go from this list only. The runs stay on page ⑥ and in the runs folder."):
            runner.clear_finished()
            st.rerun()
        _source_panel_absent(runner)    # a job in one piece has no live view: why its source cannot be changed

    _jobs()
    _stale_folds(folds)


# ----------------------------------------------------------------------------- page 5: the settings and the live view
RUN_VIEW = "run_view"           # session entry: "live" or "settings", the view of page ⑤ a person chose (Start, the buttons)
RUN_STARTED = "run_started"     # session entry: the ids of the jobs the last Start of this session queued in pieces
RUN_BACK = "← Run settings"


def _live_jobs(runner: JobRunner) -> list:
    """The jobs in pieces that wait in the queue or run, in the order of the queue."""
    return [j for j in runner.jobs if j.get("live") and j["status"] in ("QUEUED", "RUNNING")]


def _run_page_view(runner: JobRunner) -> str:
    """Which view page ⑤ shows: the live view after a Start of runs in pieces of this session or its button "Live view",
    else the settings. A new session (a page loaded again) opens the settings, which name a run in pieces that goes on
    and have the button to its live view (_live_link): the jobs are the app's, the view is the session's."""
    return "live" if st.session_state.get(RUN_VIEW) == "live" else "settings"


def _show_view(view: str) -> None:
    st.session_state[RUN_VIEW] = view


@st.fragment(run_every=2)
def _live_link() -> None:
    """Page ⑤, the settings: while a job in pieces waits or runs, one line that says so and the button to its live
    view."""
    going = _live_jobs(get_runner())
    if not going:
        return
    job = next((j for j in going if j["status"] == "RUNNING"), going[0])
    c_said, c_go = st.columns([5, 1], vertical_alignment="center")
    c_said.info(f"{job['spec'].id} " + ("runs: its live view shows it." if job["status"] == "RUNNING" else
                                         "waits in the queue: its live view shows it when it runs."))
    if c_go.button("Live view →", key="runview_live", type="primary", width="stretch", on_click=_show_view, args=("live",)):
        st.rerun()


def _cell_capacity_ah(pack: dict) -> float | None:
    """The capacity of one cell of the pack's stage, for the counted state of charge of a picture; None when unknown."""
    try:
        return float(load_stage_plant(str(pack.get("cell_stage") or default_stage())).capacity_ah)
    except Exception:  # noqa: BLE001 - a picture without state of charge, never an error on the page
        return None


LIVE_TICKS = 600                    # the curves of the live panel show the last 600 ticks


def _live_frames(view: dict) -> dict:
    """The curves of the live panel of page ⑤ over the last LIVE_TICKS ticks, {title: DataFrame with a column "t [s]"},
    in the order they are drawn: the group voltages, the pack current with the requested one, the state of charge of
    each group when the job gives an initial state of charge, and with a heat model the hottest and the coldest cell
    and the temperature the firmware gets."""
    tail = slice(-LIVE_TICKS, None)
    t = view["t"][tail]
    frames = {
        "voltages": pd.DataFrame({"t [s]": t} | {f"group {k + 1} [V]": view["v_group"][tail, k] for k in range(view["ns"])}),
        "current": pd.DataFrame({"t [s]": t, "pack current [A]": view["i_pack_a"][tail],
                                 "requested [A]": view["i_cmd_a"][tail]}),
    }
    if view.get("soc") is not None:
        frames["state of charge"] = pd.DataFrame({"t [s]": t} | {f"group {k + 1} SOC [%]": 100.0 * view["soc"][tail, k]
                                                                  for k in range(view["ns"])})
    temps = {}
    if view.get("temp_max_c") is not None:
        temps["hottest cell [°C]"] = view["temp_max_c"][tail]
    if view.get("temp_min_c") is not None:
        temps["coldest cell [°C]"] = view["temp_min_c"][tail]
    if temps and (view.get("seen") or {}).get("temperature_c") is not None:
        temps["the firmware gets [°C]"] = view["seen"]["temperature_c"][tail]
    if temps:
        frames["temperatures"] = pd.DataFrame({"t [s]": t} | temps)
    return frames


#: the narrowest y range of a live curve, by the name _live_frames gives it: a change smaller than this still shows,
#: and a constant curve sits in the middle of its chart
LIVE_MIN_SPAN = {"voltages": 0.02, "current": 2.0, "state of charge": 1.0, "temperatures": 2.0}


def _live_domain(frame: pd.DataFrame, min_span: float) -> list[float]:
    """The y range of a live chart: the range of its curves' finite values, at least ``min_span`` wide, with a margin.
    A chart of st.line_chart starts its y axis at 0, where group voltages near 4 V and cells near 50 degC look flat
    (seen in the captures for the presentation, 2026-11-22)."""
    values = pd.to_numeric(frame.drop(columns=["t [s]"]).stack(), errors="coerce").dropna()
    if values.empty:
        return [0.0, 1.0]
    lo, hi = float(values.min()), float(values.max())
    half = 0.5 * max(hi - lo, float(min_span), 1e-9) * 1.15
    mid = 0.5 * (lo + hi)
    return [mid - half, mid + half]


def _live_chart(name: str, frame: pd.DataFrame, height: int = 180):
    """One chart of the live panel: its curves over time, the y axis on the range of its values (_live_domain).
    ``height`` is that of the whole chart (Streamlit fits the plot, the axes and the legend into it), so the labels have
    a size of their own: with the text of the page (and the switch "Large text") they took the height of the plot
    (seen on 2026-12-03)."""
    import altair as alt

    long = frame.rename(columns={"t [s]": "t"}).melt(id_vars="t", var_name="curve", value_name="value")
    domain = _live_domain(frame, LIVE_MIN_SPAN.get(name, 0.0))
    return (alt.Chart(long, height=height).mark_line(clip=True)
            .encode(x=alt.X("t:Q", title="t [s]", scale=alt.Scale(zero=False, nice=False)),
                    y=alt.Y("value:Q", title=None, scale=alt.Scale(domain=domain, zero=False, nice=False)),
                    color=alt.Color("curve:N", title=None, legend=alt.Legend(orient="top", direction="horizontal")))
            .configure_axis(labelFontSize=12, titleFontSize=12)
            .configure_legend(labelFontSize=12, symbolSize=60))


# what the three typed values of the picture hold before a person types one: nothing is shown for a zero
PICTURE_VALUES = {"wire_mohm": 0.0, "pchg_ohm": 0.0, "pdsg_ohm": 0.0}


WIRE_HELP = ("Between the pack and its terminals: the wire and its connectors. The picture then shows the voltage at the "
             "terminals as the pack voltage plus current times this resistance; the run itself does not change.")


def _connection_resistance(where: str, notes=None) -> None:
    """Page ⑤, next to the live picture: the resistance of the connection between the pack and its terminals, in the
    open so that it can be changed while the run goes on (the lead asked for it on 2026-11-29). It is the wire
    resistance of the typed values of the picture (_picture_values), with the same key and the same kept value: the
    picture shows the drop and the voltage at the terminals, and nothing of the run changes. ``notes``: where its
    sentence goes (the notes of the live view), else under the field."""
    kept = st.session_state.setdefault("picture_values", dict(PICTURE_VALUES))
    with st.container(border=True):
        kept["wire_mohm"] = st.number_input("Connection resistance [mΩ]", 0.0, 1000.0, float(kept["wire_mohm"]), step=0.5,
                                            key=f"picture_{where}_wire_mohm", help=WIRE_HELP)
        (st if notes is None else notes).caption(
            "Connection resistance: the picture shows the drop and the voltage at the terminals. The run, its logs and its "
            "verdict do not change: the pack model has no wire.")


def _picture_values(where: str, wire_input: bool = True) -> dict:
    """Three numbers a person types for the picture of the closed loop: the resistance of the wire between the pack and
    its terminals, and the resistors of the precharge and the predischarge path. The plant has none of them: the
    picture writes them where they sit and works out the voltage at the terminals with the wire
    (bms_core.report.circuit.circuit_svg). They are kept for the session, so pages ⑤ and ⑥ show the same ones;
    ``where`` keeps the widget keys of the two pages apart. ``wire_input`` False: the wire resistance has its input
    next to the picture (_connection_resistance, drawn after this), and its value is read from there."""
    kept = st.session_state.setdefault("picture_values", dict(PICTURE_VALUES))
    with st.expander("Circuit values of the picture (typed, not simulated)"):
        if wire_input:
            c1, c2, c3 = st.columns(3)
            kept["wire_mohm"] = c1.number_input(
                "Wire resistance [mΩ]", 0.0, 1000.0, float(kept["wire_mohm"]), step=0.5, key=f"picture_{where}_wire_mohm",
                help=WIRE_HELP)
        else:
            c2, c3 = st.columns(2)
            # the input is drawn later in this run; what was typed into it is in the session already
            kept["wire_mohm"] = float(st.session_state.get(f"picture_{where}_wire_mohm", kept["wire_mohm"]) or 0.0)
        kept["pchg_ohm"] = c2.number_input(
            "PCHG resistor [Ω]", 0.0, 100000.0, float(kept["pchg_ohm"]), step=1.0, key=f"picture_{where}_pchg_ohm",
            help="The resistor of the precharge path, written next to its name in the picture.")
        kept["pdsg_ohm"] = c3.number_input(
            "PDSG resistor [Ω]", 0.0, 100000.0, float(kept["pdsg_ohm"]), step=1.0, key=f"picture_{where}_pdsg_ohm",
            help="The resistor of the predischarge path. With a capacitance at the terminals that the run declares, the "
                 "picture also names their time constant.")
        st.caption("0: not shown. These are values of the picture only. The pack model has no wire resistance, and the "
                   "firmware interface has no signal for a precharge or a predischarge FET, so those two paths never "
                   "switch in a run.")
    return {"wire_mohm": float(kept["wire_mohm"]), "pchg_ohm": float(kept["pchg_ohm"]) or None, "pdsg_ohm": float(kept["pdsg_ohm"]) or None}


# ----------------------------------------------------------------------------- page 5: the source of a running job
SOURCE_PANEL_TITLE = "Change the source while the run goes on"
SOURCE_KINDS = {"Load": "load", CHARGER_SOURCE: "charger", "Nothing connected": "none"}
SOURCE_APPLY = "Apply from the next tick the engine reaches"
SOURCE_SAVED_NOTE = ("The run is saved with these changes as its scenario: it can be run again in one piece with the same "
                     "logs, and it is judged as that scenario. A requirement whose range a new current leaves is judged up "
                     "to the change. The run verifies the requirements its scenario was made with: a protection that trips "
                     "after a change and has no requirement among them (over-voltage after a load became a charger) is "
                     "reported as a trace mismatch, also when the firmware did what the requirement set asks.")
SOURCE_ENGINE_NOTE = "**Python engine first.** The MATLAB engine keeps its fixed schedule until the same reader is built there."
SOURCE_NOT_MATLAB = ("The source of this run cannot be changed and no fault can be switched while it goes on: it runs on "
                     "the MATLAB engine, which keeps its fixed schedule until the same reader is built there. Queue the run "
                     "with the Python engine to change its source or to switch a fault.")
SOURCE_NOT_ONE_PIECE = ("{id} runs in one piece (the choice \"Live\" was off when it was queued), so its source cannot be "
                        "changed and no fault can be switched while it goes on: the engine looks for a change only between "
                        "the pieces of a live run.")
SWITCH_STRIP_TITLE = "Switch a fault on or off"
#: what a switch of the strip means, under its name while it is off (the names in the order of the strip:
#: bms_core.scenarios.STRIP_SWITCHES; the commands: bms_core.scenarios.SWITCHES)
SWITCH_TEXTS = {"no_data": "the measurement is not valid (sensing)", "bus_lost": "the host MCU does not reach its IC (bus)",
                "host_lost": "the system controller is not heard", "button": "the button of the pack is pressed",
                "shutdown_request": "the system asks the pack to shut down"}
#: under COM BUS LOST for a DUT without the bus fault entry (dut/interface/bms_dut_v2_bus.h): the switch is off
SWITCH_NO_BUS = "not for this DUT: it has no bus fault entry"
#: under NaN for a DUT with a gauge IC or an AFE between the cells and its host MCU: the switch is off (agreed with the
#: lead on 2026-11-24). NaN does not say which measurement fails or why, and what such an IC does then would be an
#: assumption of the platform, not a function read from the documents of the chip
SWITCH_NO_NAN = "not for a DUT with a gauge IC or an AFE"
SWITCH_NO_NAN_NOTE = ("NaN is offered only for a DUT that reads its measurements itself. For a DUT with a gauge IC or an AFE "
                      "it is switched off: NaN does not say which measurement of the IC fails or why, and what the IC does "
                      "then would be an assumption of the platform, not a function read from the documents of the chip. The "
                      "fault of such a DUT in this strip is COM BUS LOST.")
SWITCH_NOTE = ("NaN: the measurement is not valid (sensing), every input of the firmware is NaN. Behind a gauge IC the gauge stops "
               "answering and the bus calls of the firmware fail. COM BUS LOST: the host MCU does not reach its IC. Every bus "
               "transfer of the firmware fails, so no FET command of the firmware arrives, and the IC itself goes on "
               "measuring and protecting. The other three are the commands of the status board, "
               "switched by hand. Each switch is one or zero: no values to type. While a switch is on it has the last word "
               "over what the scenario says for that command or input; switched off, the scenario holds again.")
SWITCH_SAVED_NOTE = ("The run is saved with its switches: after the firmware is changed, the same run comes again with the "
                     "fault at the same tick.")


def _piece_s(pace: float) -> float:
    """Simulated seconds per piece of a live run at a pace: the options page ⑤ queues such a run with."""
    return 2.0 if pace <= 0 else min(2.0, max(0.5, 0.25 * pace))


def _source_hint(live: dict) -> str:
    """When the engine takes a change of a run in pieces, with the lengths of a piece of this run and of every speed."""
    chunk, pace = float(live.get("chunk_s") or 0.0), float(live.get("pace") or 0.0)
    clock = f" ({chunk / pace:g} s on the clock)" if pace > 0 else ""
    speeds = ", ".join(f"{_piece_s(v):g} s at " + ("full speed" if v <= 0 else "real time" if v == 1 else f"{v:g} times real time")
                       for v in LOAD_SPEEDS.values())
    return (f"The engine takes a change at the end of the piece it is in: this run goes in pieces of {chunk:g} s of simulated "
            f"time{clock}, so within {chunk:g} s. A piece is {speeds}. The pack, the gauge and the firmware keep their "
            "state: nothing is started again.")


def _source_text(source: dict) -> str:
    """A source a person set while a run went on (bms_core.scenarios.source_change), as the table of changes names it."""
    if source.get("kind") == "none":
        return "Nothing connected"
    if source.get("kind") == "load":
        return f"Load · {float(source.get('current_a') or 0):g} A"
    return (f"Charger · {float(source.get('current_a') or 0):g} A, {float(source.get('group_voltage_v') or 0):.2f} V per group"
            + (f" · stops below {float(source['cutoff_a']):g} A" if source.get("cutoff_a") is not None else "")
            + (" · charger_present 1" if source.get("tell_firmware") else ""))


def _scenario_source_text(spec: ScenarioSpec) -> str:
    """What asks the pack for current in a scenario as it was queued, in a few words (the first row of the table of
    changes): its charger with the current setting, its load with the currents it draws and returns, or nothing."""
    stimulus = spec.stimulus or {}
    request = stimulus.get("request") or {}
    try:
        levels = [float(v) for v in request.get("i_a") or []]
        times = [float(v) for v in request.get("t") or []]
    except (TypeError, ValueError):
        levels, times = [], []
    draws, charges = max((-v for v in levels if v < 0), default=0.0), max((v for v in levels if v > 0), default=0.0)
    charger = stimulus.get("charger")
    if isinstance(charger, dict) and charges:
        told = any(float(v) for v in ((stimulus.get("commands") or {}).get("values") or {}).get("charger_present") or [])
        try:
            volts = f", {float(charger.get('group_voltage_v')):.2f} V per group"
        except (TypeError, ValueError):
            volts = ""
        return f"Charger · {charges:g} A{volts}" + (" · charger_present 1" if told else "") + (
            f" · with a load of {draws:g} A" if draws else "")
    shape = str((spec.generator or {}).get("variant") or "") if (spec.generator or {}).get("family") == "LOAD" else ""
    if draws:
        text = "Load · " + (f"{shape} " if shape else "") + f"−{draws:g} A" + (f" / +{charges:g} A" if charges else "")
        if shape == "square" and len(times) >= 3 and times[2] > times[0]:
            text += f", {1.0 / (times[2] - times[0]):g} Hz"
        return text
    if charges:
        return f"Charge current source · +{charges:g} A, no voltage limit"
    return "Nothing connected"


def _change_text(change: dict) -> str:
    """A change a person made while a run went on, as the table of changes names it: a source, or a fault switch that
    went on or off ("NaN on")."""
    if change.get("board_current_a") is not None and "source" not in change and "switch" not in change:
        return f"Board current · {float(change['board_current_a']) * 1000.0:g} mA"
    switch = change.get("switch")
    if isinstance(switch, dict):
        from bms_core.scenarios import STRIP_SWITCHES

        return f"{STRIP_SWITCHES.get(switch.get('name'), str(switch.get('name')))} {'on' if switch.get('on') else 'off'}"
    return _source_text(change.get("source") or {})


def _switch_states(job: dict) -> dict:
    """The fault switches of a running job as the engine has them: for each the time since which it is on, None while
    it is off (from the answers of the engine, in the order of their ticks)."""
    from bms_core.scenarios import STRIP_SWITCHES

    states = {name: None for name in STRIP_SWITCHES}
    for answer in sorted((a for a in _change_answers(job).values() if a.get("accepted") and isinstance(a.get("switch"), dict)),
                         key=lambda a: a.get("tick") or 0):
        if answer["switch"].get("name") in states:
            states[answer["switch"]["name"]] = float(answer.get("t_s") or 0.0) if answer["switch"].get("on") else None
    return states


def _fault_switches(runner: JobRunner, job: dict, notes=None) -> None:
    """Page ⑤, right under the live picture of a run in pieces of the Python engine: five fault switches, each with its
    state and a button that switches it (decision of the lead of 2026-11-24: on or off, nothing to type). A switch is
    a change of the run like a change of its source: the engine applies it from the next tick it reaches, answers with
    that tick, and the run is recorded as the scenario that holds it (bms_core.scenarios.with_changes). A command
    switch of a firmware without the command entry, and COM BUS LOST of a DUT without the bus fault entry, are shown
    switched off with the sentence that says why. ``notes``: where the sentences about all of them go (the notes of the
    live view), else under the strip."""
    from bms_core.scenarios import BUS_SWITCH, STRIP_SWITCHES, SWITCHES

    jid = job["id"]
    answers = _change_answers(job)
    waiting = [c for c in job.get("changes") or [] if c["seq"] not in answers]
    states = _switch_states(job)
    from bms_core.report.circuit import dut_ic

    takes, has_bus = _job_takes_commands(job), _job_has_bus(job)
    has_ic = dut_ic(_job_dut(job)) is not None          # False while the job file is not there: the engine answers then
    chunk = float((job.get("live") or {}).get("chunk_s") or 0.0)
    ready = job.get("out_dir") is not None and not waiting and not job["stop"].is_set()
    with st.container(border=True, key="live_strip"):
        st.markdown(f"**{SWITCH_STRIP_TITLE}** · it takes effect at the next tick the engine reaches (at most {chunk:g} s)")
        for col, (name, label) in zip(st.columns(len(STRIP_SWITCHES)), STRIP_SWITCHES.items()):
            command = SWITCHES[name][1] if name in SWITCHES else None
            since = states[name]
            no_bus = name == BUS_SWITCH and has_bus is False
            no_nan = name == "no_data" and has_ic and since is None      # a NaN that is on can still be switched off
            no_entry = no_bus or no_nan or (command is not None and takes is False)
            with col:
                st.markdown(f"**{label}**")
                if any((c.get("switch") or {}).get("name") == name for c in waiting):
                    st.caption("waits for the engine")
                elif since is not None:
                    st.caption(f"ON since {since:.1f} s")
                else:
                    st.caption(SWITCH_NO_BUS if no_bus else SWITCH_NO_NAN if no_nan else
                               "no command entry in this firmware" if no_entry else SWITCH_TEXTS[name])
                if st.button("Switch off" if since is not None else "Switch on", key=f"switch_{name}_{jid}",
                             type="primary" if since is not None else "secondary", disabled=not ready or no_entry, width="stretch"):
                    if runner.change(jid, {"switch": {"name": name, "on": since is None}}) is None:
                        st.error("Not asked for: the run has ended.")
    said = st.container() if notes is None else notes
    said.caption(SWITCH_NOTE)
    if has_ic:
        said.caption(SWITCH_NO_NAN_NOTE)


def _job_ts_s(job: dict) -> float:
    """The tick period of a queued job: that of its scenario when it pins one, else that of its requirement set (the
    rule of bms_core.tier_b.scenario_to_job)."""
    if "ts_s" not in job:
        own = (job["spec"].stimulus or {}).get("ts_s")
        job["ts_s"] = float(own) if own else float(load_requirement_set(job["reqset"]).ts_s)
    return job["ts_s"]


def _job_takes_commands(job: dict) -> bool | None:
    """Whether the firmware of a running job has the command entry, from the job file of its run folder; None while
    that file is not there."""
    if job.get("takes_commands") is None and job.get("out_dir") is not None:
        try:
            dut = json.loads((Path(job["out_dir"]) / "job.json").read_text(encoding="utf-8")).get("dut") or {}
        except (OSError, ValueError):
            return None
        job["takes_commands"] = bool(dut.get("command_entry"))
    return job.get("takes_commands")


def _job_dut(job: dict) -> dict | None:
    """The DUT section of the job file of a running job (its sources and the entries it names), for the live picture:
    it says whether the DUT has an IC between the cells and its host MCU and whether its firmware reports what it
    holds (bms_core.report.circuit.live_view). None while that file is not there."""
    if job.get("dut_section") is None and job.get("out_dir") is not None:
        try:
            dut = json.loads((Path(job["out_dir"]) / "job.json").read_text(encoding="utf-8")).get("dut")
        except (OSError, ValueError):
            return None
        job["dut_section"] = dut if isinstance(dut, dict) else {}
    return job.get("dut_section")


def _job_has_bus(job: dict) -> bool | None:
    """Whether the DUT of a running job has a bus between a host MCU and its IC that the platform can take away: the
    bus fault entry of dut/interface/bms_dut_v2_bus.h, looked for in the sources the job file of its run folder names
    (the job names no entry for it; the engine looks for it in the DLL). None while that file is not there."""
    if job.get("has_bus") is None and job.get("out_dir") is not None:
        try:
            dut = json.loads((Path(job["out_dir"]) / "job.json").read_text(encoding="utf-8")).get("dut") or {}
        except (OSError, ValueError):
            return None
        from bms_core.dut_build import fault_entries_defined

        def there(paths) -> list:
            return [p if p.is_absolute() else ROOT / p for p in (Path(str(x)) for x in paths or [])]

        job["has_bus"] = "bus" in fault_entries_defined(there(dut.get("sources")), there(dut.get("include_dirs")))
    return job.get("has_bus")


def _change_answers(job: dict) -> dict:
    """The answers of the engine to the changes this page asked a running job for, by the number of the request."""
    if job.get("out_dir") is None or not job.get("changes"):
        return {}
    from bms_core.adapters.live import read_change_answers

    return {a.get("seq"): a for a in read_change_answers(job["out_dir"])}


def _spec_now(job: dict) -> ScenarioSpec:
    """The scenario of a running job as it is now: its scenario with the changes the engine has applied so far (its
    source, its fault switches, its board current; bms_core.scenarios.with_changes), for the live picture."""
    spec = job["spec"]
    applied = [a for a in _change_answers(job).values() if a.get("accepted")]
    if not applied:
        return spec
    from bms_core.scenarios import with_changes

    try:
        return with_changes(spec, sorted(applied, key=lambda a: a.get("tick") or 0), _job_ts_s(job))
    except (ValueError, KeyError, TypeError):
        return spec


def _board_now_ma(job: dict) -> float:
    """What the board of a running job draws now, mA: the last value a person set while the run went on, else the one
    the run was queued with (0 for none)."""
    from bms_core.scenarios import board_points

    return 1000.0 * board_points((_spec_now(job).pack or {}).get("board_current_a"))[-1][1]


def _source_panel_absent(runner: JobRunner) -> None:
    """Page ⑤, while a closed-loop job runs in one piece: why its source cannot be changed."""
    job = next((j for j in runner.jobs if j["status"] == "RUNNING" and not j.get("live")), None)
    if job is not None:
        st.caption(SOURCE_NOT_ONE_PIECE.format(id=job["spec"].id))


def _source_fields(job: dict, kind: str) -> dict:
    """The fields of the panel for one kind of source; what they hold as a source (not checked yet)."""
    jid, pack = job["id"], job["spec"].pack or {}
    ns, np_cells = int(pack.get("ns") or 1), int(pack.get("np") or 1)
    cell_ah = _cell_capacity_ah(pack)
    half_c = round(0.5 * cell_ah * np_cells, 1) if cell_ah else 5.0
    if kind == "none":
        st.caption("No current is asked for. The FETs stay as the firmware has them.")
        return {"kind": "none"}
    if kind == "load":
        levels = ((job["spec"].stimulus or {}).get("request") or {}).get("i_a") or []
        try:
            drawn = max((-float(v) for v in levels if float(v) < 0), default=0.0)
        except (TypeError, ValueError):
            drawn = 0.0
        amps = st.number_input("Load current [A]", 0.0, 2000.0, float(drawn or half_c), step=1.0, key=f"source_load_a_{jid}",
                               help="The load draws this current as a current source, through the discharge FET.")
        return {"kind": "load", "current_a": float(amps)}
    c1, c2 = st.columns(2)
    amps = c1.number_input("Charge current [A]", 0.0, 2000.0, float(half_c), step=0.5, key=f"source_charge_a_{jid}",
                           help="The current setting of the charger (CC).")
    volts = c2.number_input("Voltage per series group [V]", 0.0, 10.0, 4.20, step=0.01, format="%.2f",
                            key=f"source_group_v_{jid}", help="The charger holds this times the number of series groups (CV).")
    st.caption(f"{volts * ns:.2f} V at the terminals of the {ns}S pack")
    cutoff = st.number_input("The charger stops below [A]", 0.0, 2000.0, 0.0, step=0.1, key=f"source_cutoff_a_{jid}",
                             help="0: it stays at its voltage until the next change or the end of the run.")
    takes = _job_takes_commands(job)
    tell = st.checkbox("Tell the firmware that a charger is connected (`charger_present`)", value=True,
                       key=f"source_tell_{jid}", disabled=takes is False)
    if takes is False:
        st.caption("The firmware of this run has no command entry, so it cannot be told.")
    source = {"kind": "charger", "current_a": float(amps), "group_voltage_v": float(volts),
              "tell_firmware": bool(tell) and takes is not False}
    if cutoff > 0:
        source["cutoff_a"] = float(cutoff)
    return source


def _change_ready(job: dict) -> bool:
    """Whether a running job in pieces takes a change now: it has its run folder, no change it was asked for waits for
    the engine, and Stop is not asked for."""
    answers = _change_answers(job)
    waiting = [c for c in job.get("changes") or [] if c["seq"] not in answers]
    return job.get("out_dir") is not None and not waiting and not job["stop"].is_set()


def _source_panel(runner: JobRunner, job: dict, notes=None) -> None:
    """Page ⑤, next to the live picture of a run in pieces of the Python engine: what asks the pack for current from the
    next tick the engine reaches (a load, a charger, nothing). The engine applies a change between two pieces and keeps
    every state; the run is then recorded as the scenario that holds the changes (bms_core.tier_b.run_tier_b).
    ``notes``: where the sentences about when a change is taken go (the notes of the live view), else under the panel.
    The board current has a panel of its own (_board_current_panel)."""
    from bms_core.scenarios import source_change

    jid = job["id"]
    with st.container(border=True):
        st.markdown(f"**{SOURCE_PANEL_TITLE}**")
        kind = SOURCE_KINDS[st.radio("The source from the next tick on", list(SOURCE_KINDS), key=f"source_kind_{jid}",
                                     horizontal=True, label_visibility="collapsed")]
        raw = _source_fields(job, kind)
        if st.button(SOURCE_APPLY, type="primary", key=f"source_apply_{jid}", disabled=not _change_ready(job), width="stretch"):
            try:
                seq = runner.change(jid, {"source": source_change(raw)})
            except ValueError as e:
                st.error(f"Not asked for: {e}.")
            else:
                if seq is None:
                    st.error("Not asked for: the run has ended.")
    said = st.container() if notes is None else notes
    said.caption(_source_hint(job.get("live") or {}))
    said.caption(SOURCE_ENGINE_NOTE)


def _board_current_panel(runner: JobRunner, job: dict) -> None:
    """Page ⑤, next to the live picture of a run in pieces of the Python engine: what the board of the pack draws, from
    the next tick the engine reaches (a part of the panel of the source until 2026-12-03)."""
    jid = job["id"]
    with st.container(border=True):
        ma = st.number_input("Board current [mA]", 0.0, 5000.0, float(round(_board_now_ma(job), 6)), step=5.0,
                             key=f"source_board_ma_{jid}",
                             help="What the board of the pack draws from the cells while the firmware holds its supply; it "
                                  "does not pass the FETs. Applied from the next tick the engine reaches.")
        if st.button("Set the board current", key=f"source_board_apply_{jid}", disabled=not _change_ready(job),
                     width="stretch"):
            if runner.change(jid, {"board_current_a": round(float(ma) / 1000.0, 9)}) is None:
                st.error("Not asked for: the run has ended.")


def _source_changes_table(job: dict, notes=None) -> None:
    """Page ⑤, under the live picture: the source of the scenario and every change a person made while this run went
    on, with the tick time from which the engine applied it. A request the engine has not answered yet is in the table
    as one that waits; one it refused shows its reason and is no row. ``notes``: where the sentences about how the run
    is saved go (the notes of the live view), else under the table."""
    asked = job.get("changes") or []
    answers = _change_answers(job)
    rows = [{"t [s]": "0.0", "source": _scenario_source_text(job["spec"]), "set by": "scenario"}]
    if (job["spec"].pack or {}).get("board_current_a") is not None:
        from bms_core.scenarios import board_points

        rows.append({"t [s]": "0.0", "source": f"Board current · {1000.0 * board_points(job['spec'].pack['board_current_a'])[0][1]:g} mA",
                     "set by": "scenario"})
    for c in asked:
        answer = answers.get(c["seq"])
        if answer is None:
            rows.append({"t [s]": "…", "source": _change_text(c) + " (waiting for the engine)", "set by": "you"})
        elif answer.get("accepted"):
            rows.append({"t [s]": f"{float(answer.get('t_s') or 0):.10g}", "source": _change_text({**c, **answer}),
                         "set by": "you"})
    made = sum(1 for r in rows if r["set by"] == "you" and r["t [s]"] != "…")
    st.markdown(f"**Changes of this run** · {made} made by hand")
    st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch")
    last = answers.get(asked[-1]["seq"]) if asked else None
    if last is not None and not last.get("accepted"):
        st.error(f"Not applied, and nothing was changed: {last.get('reason')}.")
    said = st.container() if notes is None else notes
    said.caption(SOURCE_SAVED_NOTE)
    said.caption(SWITCH_SAVED_NOTE)


REACTION_TITLE = "What the firmware did about it"


def _reaction_panel(view: dict | None, windows: list, pack: dict, *, finished: bool = False) -> None:
    """Pages ⑤ and ⑥: for every fault switch the scenario of the shown run has had on (by hand, or written into the
    scenario), what its logs show after it: the head line, every change with the time after the switch went on, one
    summary line, for a switch that went off again what the log shows after that until the pack is back as it was,
    and what asks for a reaction in this session. Facts of the logs (bms_core.report.reaction); "No reaction so far"
    is shown as a warning, never as an error: nothing judges a run that goes on."""
    from bms_core.report.reaction import asked_for, reaction

    found = [r for r in (reaction(view, w) for w in windows) if r is not None] if view is not None else []
    if not found:
        return
    fail_safe = [(r.id, str(r.data.get("title") or "") + ("; left open in this set" if r.data.get("status") == "undefined" else ""))
                 for r in _reqset().requirements if r.kind == "fail_safe"]
    with st.container(border=True):
        st.markdown(f"**{REACTION_TITLE}**")
        for r in found:
            first, _, rest = r["head"].partition(",")
            st.markdown(f"**{first}**,{rest}")
            if r["rows"]:                       # a table that wraps its text: a cell of a data frame cuts a long line
                st.table(pd.DataFrame([{"after": f"{row['after_s']:.1f} s", "what happened": row["what"]} for row in r["rows"]])
                         .set_index("after"))
            (st.warning if r["summary"]["kind"] == "no_reaction" else st.info)(r["summary"]["text"])
            if r.get("note"):                   # what the fault itself is, where the facts of the log need it
                st.caption(r["note"])
            after = r.get("after")
            if after:                           # the switch went off: what the log shows until the pack is back as it was
                st.markdown(f"After {r['label']} was switched off")
                if after["rows"]:
                    st.table(pd.DataFrame([{"after": f"{row['after_s']:.1f} s", "what happened then": row["what"]}
                                           for row in after["rows"]]).set_index("after"))     # after the switch went off
                st.caption(after["text"])
            st.caption(asked_for(r["name"], fail_safe=fail_safe, responses=(pack or {}).get("responses"), finished=finished))


def _reaction_of_a_finished_run(view: dict | None, rec: dict) -> None:
    """Page ⑥: the panel of a saved run whose scenario carries fault switches, read from its logs to their end."""
    from bms_core.report.reaction import switch_windows

    scenario = rec.get("scenario") or {}
    windows = switch_windows(scenario.get("faults"), (scenario.get("stimulus") or {}).get("commands"),
                             ts_s=(rec.get("harness") or {}).get("ts_s"),
                             bus_lost=(scenario.get("stimulus") or {}).get("bus_lost"))
    _reaction_panel(view, windows, scenario.get("pack") or {}, finished=True)


def _switch_windows_now(job: dict) -> list:
    """The times the scenario of a running job has a fault switch on, as it is now (bms_core.report.reaction)."""
    from bms_core.report.reaction import switch_windows

    now = _spec_now(job)
    return switch_windows(now.faults, (now.stimulus or {}).get("commands"), ts_s=_job_ts_s(job),
                          bus_lost=(now.stimulus or {}).get("bus_lost"))


def _diode_caption(view: dict | None) -> None:
    """Pages ⑤ and ⑥, under the picture: a run in which a current passed a body diode and whose pack declares no diode
    says once how to get the heat of that current into the picture and judged (bms_core.report.circuit.diode_advice);
    a run whose pack has separate charge and discharge paths says why its picture names no body diode
    (bms_core.report.circuit.paths_note)."""
    from bms_core.report.circuit import diode_advice, paths_note

    said = diode_advice(view) or paths_note(view)
    if said:
        st.caption(said)


def _picture_and_source_panel(runner: JobRunner, job: dict, picture: str, view: dict | None, notes) -> None:
    """Page ⑤, the live view (2026-12-03): at the left the live picture with the strip of fault switches under it; at the
    right what the firmware did about a switch, the panels that change the source, the board current and the connection
    resistance, and the table of the changes of the run; under both, the curves side by side. The panels are for a run
    in pieces of the Python engine; a run of the MATLAB engine gets the sentence that says why it has none. ``view`` is
    the view the picture was drawn from; ``notes`` is the fold of the view that holds the longer sentences."""
    python = (job.get("engine_kw") or {}).get("adapter") == "python"
    left, right = st.columns([3, 2], gap="medium")
    with left:                          # first: a switch asked for in this run of the page is in the table at once
        st.image(picture, width="stretch")
        _diode_caption(view)
        if python:
            _fault_switches(runner, job, notes)
    with right:
        _reaction_panel(view, _switch_windows_now(job), job["spec"].pack or {})
        if python:
            _source_panel(runner, job, notes)
            c_board, c_wire = st.columns(2, gap="small")
            with c_board:
                _board_current_panel(runner, job)
            with c_wire:
                _connection_resistance("live", notes)
            _source_changes_table(job, notes)
        else:
            st.caption(SOURCE_NOT_MATLAB)
    frames = list(_live_frames(view).items())
    for col, (name, frame) in zip(st.columns(len(frames)), frames):
        col.altair_chart(_live_chart(name, frame, height=LIVE_CHART_HEIGHT), width="stretch")




def _changes_by_hand_caption(rec: dict) -> None:
    """Page ⑥: a finished run whose source was changed while it went on says so, with every change."""
    live = (rec.get("engine") or {}).get("live")
    changes = [c for c in (live.get("changes") or []) if isinstance(c, dict)] if isinstance(live, dict) else []
    if changes:
        said = "; ".join(f"{float(c.get('t_s') or 0):.10g} s: {_change_text(c)}" for c in changes)
        st.caption(f"This run was changed by hand while it went on ({said}). It is recorded and judged as the "
                   "scenario that holds these changes: job.json in the run folder gives these logs again in one piece.")


LIVE_CHART_HEIGHT = 280             # the whole chart of a curve of the live view: plot, axis and legend
LIVE_NOTE = ("The picture and the curves (the last 600 ticks) show what the engine wrote so far: group voltages, pack "
             "current, the state of charge of each group, and with a heat model the hottest and the coldest cell and the "
             "temperature the firmware gets. The state of charge is counted from the pack current; the plant does not "
             "log it. The status board under the circuit marks what is set: the protection lamps hold their last valid "
             "state while the firmware gives no valid data (NO DATA), and the lamps the firmware reports about itself "
             "(shut down, sleep, MCU off, fault pin) get their values when the run has ended.")


@st.fragment(run_every=1)
def _live_panel() -> None:
    """Page ⑤, the live view (a view of its own since 2026-12-03, which Start opens): the closed loop of the job that
    runs in pieces, as it is now, with Stop and the way back to the settings. It draws what the engine has written to
    live.csv; the verdict comes from the logs when the run has ended, as for every run. The longer sentences of the view
    stand in one fold under it. With no job in pieces running, it says what comes next or how the runs ended
    (_live_ended)."""
    runner = get_runner()
    job = next((j for j in runner.jobs if j["status"] == "RUNNING" and j.get("live")), None)
    if job is None:
        _live_ended(runner)
        return
    out_dir = job.get("out_dir")
    rows = None
    if out_dir is not None:
        from bms_core.adapters import read_live
        rows = read_live(out_dir)
    now = _spec_now(job)
    pack, stimulus = now.pack or {}, now.stimulus or {}
    view = live_view(rows, pack, _cell_capacity_ah(pack), request=stimulus.get("request"), commands=stimulus.get("commands") or {},
                     charger=stimulus.get("charger"), bus_lost=stimulus.get("bus_lost"), dut=_job_dut(job))
    python = (job.get("engine_kw") or {}).get("adapter") == "python"
    stopping = job["stop"].is_set()
    limit = float((job["spec"].stimulus or {}).get("stop_time_s") or 0.0)
    with st.container(key="live_bar"):
        c_title, c_back, c_stop = st.columns([6, 2, 1], vertical_alignment="center")
        if c_stop.button("Stop", type="primary", key=f"live_stop_{job['id']}", disabled=stopping, width="stretch",
                         help="Ends the run at the end of the piece it is in. What ran until then is recorded and judged."):
            runner.stop(job["id"])
            stopping = True
        if c_back.button(RUN_BACK, key="runview_back", width="stretch", on_click=_show_view, args=("settings",),
                         help="The settings of page ⑤. The run goes on; the button above them brings this view back."):
            st.rerun()
        with c_title:
            st.subheader(f"Live: {job['spec'].id}")
            if view is None:
                st.caption(("The Python engine is starting: the first values come within seconds (the first run of new "
                            "firmware builds its DLL first)." if python else
                            "MATLAB is starting and building the model: the first values come when the simulation runs "
                            "(about a minute; the first run of new firmware takes longer).")
                           + (" Stop is asked for." if stopping else ""))
            else:
                t_now = float(state_at(view, -1)["t_s"])
                st.caption(f"{t_now:.1f} s of at most {limit:g} s simulated"
                           + (" · Stop is asked for: the run ends at the end of this piece" if stopping else ""))
                if limit > 0:
                    st.progress(min(1.0, max(0.0, t_now / limit)))
    if view is None:
        return
    state = state_at(view, -1)
    body = st.container()
    with st.container():                # under the view: the typed values of the picture and the longer sentences
        typed = _picture_values("live", wire_input=not python)
        notes = st.expander("How this view works", key="fold_live_notes")
    with body:
        _picture_and_source_panel(runner, job, circuit_svg(state, title=f"{job['spec'].id} · {state['ns']}S{state['np']}P",
                                                           note="running", **typed), view, notes)
    notes.caption(LIVE_NOTE)


def _job_end_line(job: dict) -> str:
    """One run of the live view after it ended: its verdict, its scenario and its run folder."""
    verdict = str((((job.get("record") or {}).get("results") or {}).get("verdict")) or "")
    if job["status"] == "DONE":
        head = BADGE.get(verdict, verdict) or "no verdict"
    elif job["status"] == "CANCELLED":
        head = "cancelled"
    elif job["status"] == "FAILED":
        head = "FAILED"
    else:
        head = job["status"].lower()
    run = job["out_dir"].name if job.get("out_dir") else "no run folder"
    error = f" · {_job_error(job)}" if job["status"] == "FAILED" else ""
    return f"#### {head} · {job['spec'].id}\n{run}{error}"


def _live_ended(runner: JobRunner) -> None:
    """Page ⑤, the live view while no job in pieces runs: the next job of the queue while it waits, else how the runs of
    the last Start of this session ended (or the last run in pieces, for a view opened without a Start of this session),
    with the way back to the settings and where their results are."""
    started = st.session_state.get(RUN_STARTED) or []
    mine = [j for j in runner.jobs if j["id"] in started] or [j for j in runner.jobs if j.get("live")][-1:]
    waiting = next((j for j in runner.jobs if j.get("live") and j["status"] == "QUEUED"), None)
    ended = [j for j in mine if j["status"] not in ("QUEUED", "RUNNING")]
    with st.container(key="live_bar"):
        c_title, c_back = st.columns([7, 2], vertical_alignment="center")
        if c_back.button(RUN_BACK, key="runview_back", width="stretch", on_click=_show_view, args=("settings",)):
            st.rerun()
        with c_title:
            if waiting is not None:
                st.subheader(f"Next: {waiting['spec'].id}")
                st.caption("It waits for the engine; its live picture comes when it runs.")
            elif ended:
                st.subheader("The live run has ended" if len(ended) == 1 else "The live runs have ended")
            else:
                st.subheader("No live run")
                st.caption("Start the runs on the settings of this page: a run with the choice \"Live\" opens this view.")
    for job in ended:
        st.markdown(_job_end_line(job))
    if ended:
        st.caption("Each run is judged from its logs; its picture, its checks and its record are on page ⑥ Results.")


@st.cache_data(show_spinner=False)
def _run_view(run_dir: str, stamp: float) -> dict | None:
    """The logs of a finished closed-loop run for its picture (bms_core.report.circuit.load_run_view)."""
    return load_run_view(run_dir)


def _show_circuit(run_dir: Path, rec: dict) -> None:
    """Page ⑥: the closed loop of a finished run at a moment the reader chooses."""
    try:
        stamp = (run_dir / "signals.csv").stat().st_mtime
    except OSError:
        return
    view = _run_view(str(run_dir), stamp)
    if view is None or len(view["t"]) < 2:
        return
    ts = float(view["t"][1] - view["t"][0])
    change = first_change(view)
    start = float(view["t"][change]) if change is not None else float(view["t"][-1])
    st.subheader("The closed loop at one moment")
    moment = st.slider("Moment of the run [s]", 0.0, float(view["t"][-1]), start, step=ts, key=f"circuit_t_{run_dir.name}",
                       help="Starts at the first moment at which a FET permission or a protection channel changes; "
                            "at the end of the run when nothing changes.")
    state = state_at(view, int(round(moment / ts)))
    typed = _picture_values("result")
    st.image(circuit_svg(state, title=f"{rec['scenario']['id']} · {run_dir.name}", **typed), width="stretch")
    _diode_caption(view)
    _reaction_of_a_finished_run(view, rec)
    st.caption("Logged values at that tick: the group voltages and the pack current of the plant, what the firmware saw "
               "and the permissions and trips it gave. The status board marks what is set and since when: the protection "
               "channels (they hold their last valid state while the firmware gives no valid data, which is the lamp NO "
               "DATA), what the firmware reports about itself, and the commands from outside; a lamp the logs have no "
               "value for says so. The state of charge is counted from the pack current with equal "
               "sharing among the Np cells; the plant does not log it. A picture is not a check: the verdict is the table "
               "below.")


def page_results() -> None:
    st.header("⑥ Results")
    _show_run()
    if st.session_state.suite_results:
        st.subheader("Tier A suites of this session")
        for sr in st.session_state.suite_results:
            st.write(f"`{sr['path']}` · {_counts_text(sr['counts'])}" + (f" · {sr['dut']}" if sr.get("dut") else ""))


def _job_thermal(run_dir: Path) -> dict | None:
    """pack.thermal of the job of a run (job.json in its folder), or None when there is none or it cannot be read."""
    try:
        section = json.loads((run_dir / "job.json").read_text(encoding="utf-8-sig"))["pack"].get("thermal")
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return None
    return section if isinstance(section, dict) else None


def _with_sensed_cells(header: dict, cells) -> dict:
    """A copy of a layout header whose temperature sensors are the sensed cells of a run: the layout's own id where one
    of its temperature sensors sits on such a cell, s1, s2, ... for the others. Its other sensors stay as they are."""
    cell_id = {(int(c["k"]), int(c["j"])): c["id"] for c in header.get("cells", [])}
    own = {s["at"]: s["id"] for s in header.get("sensors", []) if s.get("kind") == "temperature" and isinstance(s.get("at"), str)}
    taken = {s.get("id") for s in header.get("sensors", [])}
    sensors, n = [], 0
    for k, j in cells:
        cid = cell_id.get((int(k), int(j)))
        if cid is None:
            continue
        sid = own.get(cid)
        while sid is None or (sid not in own.values() and sid in taken):
            n += 1
            sid = f"s{n}"
        taken.add(sid)
        sensors.append({"id": sid, "kind": "temperature", "at": cid})
    return {**header, "sensors": sensors + [s for s in header.get("sensors", []) if s.get("kind") != "temperature"]}


def _show_heat(run_dir: Path, heat: dict) -> None:
    """Page ⑥: what the heat model of the pack did in a run: engine facts and a picture of the cells at their hottest
    moment, never a verdict. The job of the run adds what result.json does not hold: the sensor cells and the air."""
    job_heat = _job_thermal(run_dir) or {}
    gets = _gets_text({**heat, **{k: job_heat[k] for k in ("temperature_cells", "temperature_sensor") if k in job_heat}})
    source = ("the numbers of a thermal network file of the pack repository (its estimate for comparing layouts)"
              if heat.get("model") == "network" else "a layout exposure model")
    profile = job_heat.get("ambient_profile")
    air = (f"air {float(profile['c'][0]):g} °C at the start and {float(profile['c'][-1]):g} °C from "
           f"{float(profile['t'][-1]):g} s on" if isinstance(profile, dict) and profile.get("c")
           else f"ambient {float(heat.get('ambient_c', 0)):g} °C")
    st.caption(f"Heat model of the pack: the cells went from {float(heat.get('cell_temperature_min_c', 0)):.1f} to "
               f"{float(heat.get('cell_temperature_max_c', 0)):.1f} °C (start {float(heat.get('initial_temperature_c', 0)):g} °C, "
               f"{air}); the firmware got {gets}. These temperatures come from "
               f"{source}, which was not compared with a measured pack; the cell tables do not depend on them, "
               "and the plant validity map is that of the fixed pack temperature.")
    try:
        job = json.loads((run_dir / "job.json").read_text(encoding="utf-8-sig"))
        ns, np_ = int(job["pack"]["ns"]), int(job["pack"]["np"])
        section = job["pack"]["thermal"]
        plant = pd.read_csv(run_dir / "plant.csv")
        columns = [f"temp_cell_{k}_{j}_c" for k in range(1, ns + 1) for j in range(1, np_ + 1)]
        cells = plant[columns]
        row = int(cells.max(axis=1).idxmax())
        temperatures = [[round(float(cells.iloc[row][f"temp_cell_{k}_{j}_c"]), 3) for j in range(1, np_ + 1)]
                        for k in range(1, ns + 1)]
        options = {"topology": section.get("topology", "square"), "cell_spacing_mm": float(section.get("cell_spacing_mm", 2.0))}
        header = None
        if section.get("model") == "network":
            # the positions of the layout file the run named (kept under runs/_pack_files by page ①)
            from bms_core.pack_host import read_layout
            name = section.get("layout_file")
            if not name:
                st.caption("No picture of the cell temperatures: the job names no layout file for its thermal network.")
                return
            path = Path(name) if Path(name).is_absolute() else ROOT / name
            header = read_layout(path.read_bytes(), path.name)["header"]
            if job_heat.get("temperature_cells"):
                header = _with_sensed_cells(header, job_heat["temperature_cells"])   # the sensors of this run
    except (OSError, ValueError, KeyError, TypeError) as e:
        st.caption(f"No picture of the cell temperatures: the job or the plant log of this run cannot be read ({type(e).__name__}).")
        return
    if header is not None:
        picture = _layout_file_picture(json.dumps(header, sort_keys=True), json.dumps(temperatures))
    else:
        picture = _layout_picture(ns, np_, json.dumps(options, sort_keys=True), json.dumps(temperatures))
    if picture:
        st.image(picture, caption=f"Cell temperatures at t = {float(plant['t'].iloc[row]):.1f} s, when the hottest cell peaked "
                                  f"({max(max(r) for r in temperatures):.2f} °C)")


# ----------------------------------------------------------------------------- page ⑥: recovery advice and body diode use
RECOVERY_SIGNAL_LABEL = {"min_group_voltage_v": "lowest cell voltage [V]", "max_group_voltage_v": "highest cell voltage [V]"}
RECOVERY_CHART_POINTS = 1500        # the most points of the chart of a card (a long run is thinned for it)
RECOVERY_TRIAL_NOTE = ("The value is used for that one run only: the DUT configuration of the run gets it in the slot of the "
                       "channel, and judging uses a copy of the run's requirement set with this one level changed, marked "
                       "as a trial. No file is changed: not the requirement set, not a gauge settings file. If the second "
                       "run shows no change, the firmware may not take this level from the DUT configuration (a constant "
                       "of its own code).")


def _run_key(run_dir) -> str:
    """A run folder as one text to tell it from another: its full path (two folders of the same name are two runs)."""
    try:
        return str(Path(run_dir).resolve())
    except OSError:
        return str(run_dir)


def _job_of_run(run_dir: Path) -> dict | None:
    """The finished job of this session that wrote ``run_dir`` (the runner keeps its scenario, its DUT and its
    requirement set), or None for a run of another session or of the command line."""
    here = _run_key(run_dir)
    for j in get_runner().jobs:
        out = j.get("out_dir")
        if out is not None and j.get("status") == "DONE" and _run_key(out) == here:
            return j
    return None


def _session_return(req_id: str, up: bool, shown: tuple) -> dict | None:
    """What the signal of ``req_id`` returned to by itself after a trip cut a current, over the closed-loop runs of this
    session and the run on the page (``shown``: (run folder, scenario id, advice entry)): the one furthest on the
    recovery side, as {"value", "cut_current_a", "run", "scenario"}; None when no run shows one."""
    from bms_core import recovery
    found = []
    seen = {_run_key(shown[0])}
    candidates = [(Path(shown[0]).name, shown[1], shown[2])]
    for j in get_runner().jobs:
        out = j.get("out_dir")
        if out is None or j.get("status") != "DONE" or _run_key(out) in seen:
            continue
        seen.add(_run_key(out))
        doc = recovery.read_advice(out)
        candidates.append((Path(out).name, str((doc or {}).get("scenario_id") or ""), recovery.entry_of(doc, req_id)))
    for run, scenario, entry in candidates:
        back = (entry or {}).get("return")
        if back:
            found.append({"value": float(back["value"]), "cut_current_a": float(back["cut_current_a"]), "run": run,
                          "scenario": scenario})
    if not found:
        return None
    return max(found, key=lambda f: f["value"]) if up else min(found, key=lambda f: f["value"])


def _recovery_chart(run_dir: Path, entry: dict, tried: float | None) -> None:
    """The signal of one advice entry over the run with its trip level, its recovery level and the level that is tried."""
    try:
        log = pd.read_csv(run_dir / "signals.csv", usecols=["t", entry["signal"]])
    except (OSError, ValueError):
        return
    step = max(1, len(log) // RECOVERY_CHART_POINTS)
    log = log.iloc[::step]
    name = RECOVERY_SIGNAL_LABEL.get(entry["signal"], entry["signal"])
    unit = entry.get("unit") or ""
    frame = pd.DataFrame({"t [s]": log["t"].to_numpy(), name: log[entry["signal"]].to_numpy(),
                          f"recovery level {entry['recovery']['level']:g} {unit}": entry["recovery"]["level"],
                          f"trip level {entry['trip']['level']:g} {unit}": entry["trip"]["level"]})
    if tried is not None:
        frame[f"tried level {tried:g} {unit}"] = tried
    import altair as alt

    # the y axis on the range of the curves, as the live charts of page ⑤ (a chart that starts at 0 shows them flat)
    long = frame.rename(columns={"t [s]": "t"}).melt(id_vars="t", var_name="curve", value_name="value")
    chart = (alt.Chart(long, height=280).mark_line(clip=True)
             .encode(x=alt.X("t:Q", title="t [s]", scale=alt.Scale(zero=False, nice=False)),
                     y=alt.Y("value:Q", title=None, scale=alt.Scale(domain=_live_domain(frame, 0.02), zero=False, nice=False)),
                     color=alt.Color("curve:N", title=None, legend=alt.Legend(orient="bottom", columns=2))))
    st.altair_chart(chart, width="stretch")


def _recovery_card(run_dir: Path, rec: dict, entry: dict, judged: dict | None = None) -> None:
    """One protection that tripped in the run: what it did, the other recovery levels, and a trial of one of them.
    ``judged``: the requirement set of the advice document; in the card of a run that was itself a trial of this
    channel's recovery level, the level can be made the session's own."""
    from bms_core import recovery
    text = entry.get("text") or recovery.sentences(entry)
    req_id, unit = entry["req_id"], entry.get("unit") or ""
    up = entry["recovery"]["operator"] == ">="
    st.markdown(f"**{text['title']}** · `{req_id}`")
    for col, figure in zip(st.columns(3), text["figures"]):
        col.metric(figure["name"], figure["value"])
    for line in text["diode"]:
        st.write(line)
    key = f"{run_dir.name}_{req_id}"
    tried = st.session_state.get(f"recovery_trial_level_{key}", _recovery_trial_start(entry))
    left, right = st.columns([3, 2])
    with left:
        st.dataframe(pd.DataFrame(entry.get("table") or recovery.level_rows(entry)), hide_index=True, width="stretch")
        if text["levels"]:
            st.write(text["levels"])
    with right:
        _recovery_chart(run_dir, entry, float(tried) if tried is not None else None)
    side = "below" if up else "above"
    seen = _session_return(req_id, up, (run_dir, str(rec["scenario"].get("id") or ""), entry))
    if seen:
        st.warning(f"The other side. A recovery level {side} the value the cell returns to after its current is cut makes "
                   f"the pack switch on and off by itself. The {'highest' if up else 'lowest'} such return seen in the runs of "
                   f"this session: {seen['value']:.3f} {unit} after {abs(seen['cut_current_a']):.2f} A was cut by "
                   f"{entry['channel']} ({seen['scenario'] or 'scenario not recorded'}, {seen['run']}). Keep the recovery "
                   f"level {'above' if up else 'below'} it.")
    else:
        st.caption(f"The other side: a recovery level too near the trip level is reached again as soon as the trip has cut "
                   f"the current, and the pack switches on and off by itself. No run of this session shows what the cell "
                   f"returns to after {entry['channel']} cut a current; run such a scenario before choosing a level near the "
                   "trip level.")
    if text["other_side"]:
        st.caption(text["other_side"])
    if text["trips"]:
        st.caption(text["trips"])
    if (judged or {}).get("trial") and f"{recovery.TRIAL_MARK}{entry['channel']}-REC-" in str(judged.get("id")):
        _recovery_keep(req_id, entry["channel"], float(entry["recovery"]["level"]), unit, str(judged["id"]), key, run_dir.name)
    _recovery_trial(run_dir, rec, entry, key)


def _recovery_trial_start(entry: dict) -> float:
    """The level a trial starts with: the level furthest from the trip level at which the run would have recovered
    (the highest one for CUV, the lowest one for COV), else the nearest level of the table that was reached, else the
    present level."""
    reached = [r["level"] for r in entry.get("levels") or [] if r.get("reached") and not r.get("present")]
    start = entry.get("highest_level_shown")
    return float(start if start is not None else (reached[0] if reached else entry["recovery"]["level"]))


def _recovery_trial(run_dir: Path, rec: dict, entry: dict, key: str) -> None:
    """The trial of another recovery level for one card: the level, the button that queues the same scenario with it,
    and the runs of such trials next to the run on the page."""
    from bms_core import recovery
    req_id, unit = entry["req_id"], entry.get("unit") or ""
    runner = get_runner()
    job, here = _job_of_run(run_dir), _run_key(run_dir)
    trials = [j for j in runner.jobs if (j.get("trial") or {}).get("of") == here and j["trial"].get("req_id") == req_id]
    c1, c2 = st.columns([1, 2])
    level = c1.number_input(f"Try a recovery level of [{unit}]", value=_recovery_trial_start(entry), step=0.01, format="%.3f",
                            key=f"recovery_trial_level_{key}")
    if job is None:
        c2.caption("A trial needs the scenario, the DUT and the requirement set of this run, which the app keeps for the "
                   "runs it started in this session: queue the scenario on page ⑤ and open that run here.")
    elif c2.button("Run this scenario again with it", key=f"recovery_trial_run_{key}"):
        try:
            trial = recovery.trial_inputs(job["reqset"], job["dut_params"], req_id, float(level),
                                          UI_DIR / "trial" / run_dir.name, of_run=run_dir.name)
        except ValueError as e:
            st.error(f"No trial was queued: {e}.")
        else:
            new = runner.submit(recovery.trial_spec(job["spec"], rec), trial["reqset_path"], job["dut_desc"], trial["dut_params"],
                                job["out_root"], live=None, engine=job.get("engine_kw") or None)
            new["trial"] = {"of": here, "run": run_dir.name, "req_id": req_id, "level": float(level),
                            "reqset_id": trial["reqset_id"]}
            trials.append(new)
            st.success(f"Queued: the same scenario with a recovery level of {float(level):g} {unit} for {req_id} "
                       f"(requirement set {trial['reqset_id']}, a trial copy). Page ⑤ lists the job; this page shows the two "
                       "runs next to each other when it is done.")
    st.caption(RECOVERY_TRIAL_NOTE)
    pairs, waiting, ended, finished = [(f"{run_dir.name} (this run)", entry)], [], [], []
    for j in trials:
        what, status = f"the trial with {j['trial']['level']:g} {unit}", str(j.get("status"))
        if status == "DONE" and j.get("out_dir") is not None:
            other = recovery.entry_of(recovery.read_advice(j["out_dir"]), req_id)
            if other is None:
                ended.append(f"{what} ({Path(j['out_dir']).name}) has no advice for {req_id}: open that run to see what it did")
            else:
                pairs.append((f"{Path(j['out_dir']).name} (trial)", other))
                finished.append((Path(j["out_dir"]).name, other, str(j["trial"].get("reqset_id") or "")))
        elif status in ("QUEUED", "RUNNING"):
            waiting.append(f"{what} is {status.lower()}")
        else:
            why = f": {j['error']}" if j.get("error") else ""
            ended.append(f"{what} did not run to its end ({status.lower()}{why}); page ⑤ lists the job")
    if len(pairs) > 1:
        st.markdown("**This run and its trials**")
        st.dataframe(pd.DataFrame(recovery.comparison_rows(pairs)), hide_index=True, width="stretch")
        for name, other, set_id in finished:
            _recovery_keep(req_id, entry["channel"], float(other["recovery"]["level"]), unit, set_id, f"{name}_{req_id}", name)
    if waiting:
        st.caption("; ".join(waiting) + ". Open this page again to see it when it is done.")
    if ended:
        st.caption("; ".join(ended) + ".")


RECOVERY_KEEP_NOTE = ("It is a level a person chose in this session: not a requirement that was decided, and nothing here says "
                      "that the level is right.")


def _session_levels() -> dict | None:
    """What the session holds about its own recovery levels (page ⑥, "Use ... as the ... recovery level of this
    session"): {"path": the copy the session runs with, "base": the set it is a copy of, "base_id", "base_version",
    "base_sha256", "changes": the levels that differ from the base, "dut_slots": {slot: the value of the session's DUT
    configuration before a level was chosen}, "log": what was chosen, in order}. None when the session runs with a set
    as it is; forgotten as soon as the session's set is no longer that copy."""
    s = st.session_state
    held = s.get("reqset_session")
    if held and Path(s.reqset_path) == Path(held["path"]):
        return held
    if held:
        s["reqset_session"] = None
    return None


def _session_levels_back() -> None:
    """The way back from the session's copy to the set it was made from: the session's requirement set is that set
    again, and the slots of the DUT configuration that got a chosen level get the values they had before."""
    from bms_core import recovery
    s = st.session_state
    held = s.get("reqset_session")
    if not held:
        return
    try:
        s.dut_params = recovery.session_back(held["base"], s.dut_params, held["dut_slots"])
    except (ValueError, OSError):
        s.dut_params, s.dut_params_for = None, None       # the base set no longer loads: the page that reads it says so
    s.reqset_path = Path(held["base"])
    s["reqset_session"] = None
    s["reqset_session_left"] = {"base_id": held["base_id"], "copy": Path(held["path"]).stem}


def _session_levels_back_click() -> None:
    """The button "Back to <base set>" of page ③ (a callback, so that the choice of the set shows the base set in the
    same run)."""
    held = st.session_state.get("reqset_session")
    _session_levels_back()
    if held:
        st.session_state["reqset_select"] = Path(held["base"]).name


def _session_levels_note() -> None:
    """Page ③, under the choice of the requirement set: says that the session runs with a copy, what the copy is, and
    how to go back."""
    from bms_core import recovery
    left = st.session_state.pop("reqset_session_left", None)
    if left:
        st.info(f"The session runs with {left['base_id']} again. The levels chosen on page ⑥ are no longer in use, and the "
                f"slots of the DUT configuration that had them have their earlier values (the copy {left['copy']} stays in "
                "the app's own folder).")
    held = _session_levels()
    if not held:
        return
    changes = held["changes"]
    runs = ", ".join(dict.fromkeys(str(e["of_run"]) for e in held["log"] if e.get("of_run")))
    st.info(f"This session runs with a copy of a requirement set. {Path(held['path']).stem} is {held['base_id']} "
            f"v{held['base_version']} (sha256 {held['base_sha256'][:12]}) in which "
            + "; ".join(recovery.level_change_text(c) for c in changes) + ". "
            + ("These levels were" if len(changes) > 1 else "This level was") + " chosen on page ⑥ in this session"
            + (f" (tried in {runs})" if runs else "") + ". " + RECOVERY_KEEP_NOTE + f" The copy is {_rel(held['path'])}; no file of "
            "the repository was changed. To go back, choose a requirement set above or press the button.")
    st.button(f"Back to {held['base_id']}", key="recovery_keep_back", on_click=_session_levels_back_click)


def _recovery_keep_apply(req_id: str, level: float, of_run: str) -> dict | None:
    """Makes ``level`` the recovery level of ``req_id`` for this session: the session's requirement set becomes a copy
    of the set it started from with that level (and the levels chosen before), and the session's DUT configuration
    gets it in the slot of the channel (bms_core.recovery.session_inputs). Sets what the app itself reads: reqset_path
    and dut_params of the session. Returns what session_inputs gave, or None after an error box."""
    from bms_core import recovery
    s = st.session_state
    held = _session_levels()
    base = Path(held["base"]) if held else Path(s.reqset_path)
    try:
        res = recovery.session_inputs(base, held["changes"] if held else [], s.dut_params, req_id, float(level),
                                      UI_DIR / "session")
    except (ValueError, OSError) as e:
        st.error(f"Not used: {e}.")
        return None
    slots = dict(held["dut_slots"]) if held else {}
    if res["slot_changed"]:
        slots.setdefault(res["slot"], res["slot_was"])
    log = (list(held["log"]) if held else []) + [{"req_id": req_id, "level": float(level), "of_run": of_run,
                                                  "at": datetime.now().isoformat(timespec="seconds")}]
    s.reqset_path = Path(res["reqset_path"])
    s["reqset_session"] = None
    if res["is_copy"]:
        s["reqset_session"] = {"path": Path(res["reqset_path"]), "base": base, "base_id": res["base"]["id"],
                               "base_version": res["base"]["version"], "base_sha256": res["base"]["sha256"],
                               "changes": res["changes"], "dut_slots": slots, "log": log}
    if res["dut_params"] is not None:
        s.dut_params, s.dut_params_note = res["dut_params"], ""
    return res


def _recovery_keep_said(res: dict) -> None:
    """What the step changed and what it did not, right after it."""
    from bms_core import recovery
    unit, ch = res["unit"], res["channel"]
    if res["is_copy"]:
        what = (f"the requirement set of this session is {res['reqset_id']} ({_rel(res['reqset_path'])}), a copy of "
                f"{res['base']['id']} in which " + "; ".join(recovery.level_change_text(c) for c in res["changes"]))
    else:
        what = f"the requirement set of this session is {res['reqset_id']} again, the file as it is"
    if res["dut_params"] is None:
        dut = " The session has no DUT configuration for this pack, so no slot was changed."
    elif res["slot_changed"]:
        what += (f"; slot {res['slot']} of the session's DUT configuration (the {ch} recovery level) is {res['level']:g} {unit} "
                 f"instead of {res['slot_was']:g} {unit}")
        dut = ""
    else:
        dut = f" The DUT configuration of the session was left as it is: {res['slot_unchanged_because']}."
    st.success(f"Changed: {what}. The next runs queued on pages ④ and ⑤ use both.{dut}")
    gauge = (st.session_state.dut_params or {}).get("gauge_file") or {}
    st.caption((f"The DUT configuration in use took its values from the gauge settings file {gauge.get('file')}: that file is "
                "not changed, only the slot of the configuration. " if gauge else "")
               + f"Not changed: no file of the repository ({res['base']['id']} is the file it was), no gauge settings file "
               "and no firmware. A firmware that has this level as a constant of its own code, or takes it from a gauge "
               "settings file, does not follow the DUT configuration: its next runs are then judged against a level it "
               "does not use. " + RECOVERY_KEEP_NOTE + " Page ③ shows the copy and goes back.")


def _recovery_keep(req_id: str, channel: str, level: float, unit: str, judged_with: str, key: str, of_run: str) -> None:
    """The step from a trial to the session, for one trial run: a button that makes the level the run was tried with
    the recovery level of the session. ``judged_with``: the id of the trial copy that run was judged with; the level
    goes into the session's set only when that copy was made from it (or from the set it is itself a copy of)."""
    from bms_core import recovery

    def first_of(set_id: str) -> str:
        return str(set_id).split(recovery.TRIAL_MARK)[0].split(recovery.SESSION_MARK)[0]

    rs = _reqset()
    if first_of(judged_with) != first_of(rs.id):
        st.caption(f"{level:.3f} {unit} was tried with a copy of {first_of(judged_with)}, and this session runs with {rs.id}: "
                   f"choose {first_of(judged_with)} on page ③ to make it the {channel} recovery level of the session.")
        return
    try:
        now = float(rs.by_id(req_id).data["recovery"]["condition"]["threshold"]["value"])
    except (KeyError, TypeError, ValueError):
        now = None
    if now is not None and abs(now - level) < 1e-12:
        st.caption(f"This session runs with {level:.3f} {unit} as the {channel} recovery level ({rs.id}).")
        return
    if st.button(f"Use {level:.3f} {unit} as the {channel} recovery level of this session", key=f"recovery_keep_{key}"):
        res = _recovery_keep_apply(req_id, level, of_run)
        if res is not None:
            _recovery_keep_said(res)
    else:
        st.caption(f"The session's requirement set then becomes a copy with this level (now {now:g} {unit}), and the "
                   f"session's DUT configuration gets it in the {channel} recovery slot, so the next runs queued on pages ④ "
                   "and ⑤ use it. No file of the repository changes, and page ③ goes back. " + RECOVERY_KEEP_NOTE
                   if now is not None else RECOVERY_KEEP_NOTE)


def _show_recovery(run_dir: Path, rec: dict) -> None:
    """Page ⑥: the recovery advice and the body diode use of a closed-loop run (bms_core/recovery.py; the file
    recovery_advice.json of its folder, or worked out from its logs for a run of before 2026-11-24). Information for a
    person who chooses a recovery level or a FET: it is no check and changes no verdict."""
    from bms_core import recovery
    doc = recovery.advice_of_folder(run_dir, rec)
    if not doc:
        return
    entries, use = doc.get("advice") or [], doc.get("body_diode_use") or {}
    if doc.get("error"):
        st.caption(f"Recovery advice: not worked out for this run ({doc['error']}).")
    if entries:
        st.subheader("Recovery advice")
        st.caption("Information, not a verdict: one card for every verified voltage protection that tripped in the run. "
                   "The times of the other levels are read from this run and are exact for it up to that recovery; what "
                   "follows a recovery would have been another run.")
        if (doc.get("reqset") or {}).get("trial"):
            st.caption(f"This run is a trial: it was judged with {doc['reqset'].get('id')}, a copy of a requirement set with "
                       "one recovery level changed. Nothing of it was saved to the set of the session.")
        for entry in entries:
            _recovery_card(run_dir, rec, entry, doc.get("reqset"))
    lines = use.get("text") or recovery.diode_use_lines(use)
    if lines:
        st.subheader("Body diodes in this run")
        st.caption("Information, not a verdict: a current that passed the body diode of a FET that was off, also in a run "
                   "that declares no diode.")
        for line in lines:
            st.write(line)
        changes = use.get("changes") or recovery.diode_change_lines(use, entries)
        if changes:                                         # the declared limit was exceeded (CHK-BODY-DIODE is the verdict)
            st.markdown("**What can be changed**")
            st.caption("Built from the numbers of this run. It is not a verdict (CHK-BODY-DIODE of this run is), no place is "
                       "called the right one, and nothing is promised.")
            st.markdown("\n".join(f"- {line}" for line in changes[:-1]))
            st.caption(changes[-1])
    refused = doc.get("refused_charge_use") or {}
    lines = refused.get("text") or recovery.refused_use_lines(refused, doc.get("fet_arrangement") == "parallel")
    if lines:                                               # since 2026-11-29, also for a run that declares no such load
        st.subheader("Charge the open charge FET refused")
        st.caption("Information, not a verdict: a load that returns current asked to charge while the charge FET was off.")
        for line in lines:
            st.write(line)


DETAILS_FOLD = "Checks, picture and record"


@st.cache_data(show_spinner=False, max_entries=32)
def _summary_of(run_dir: str, stamp: float) -> dict | None:
    """The verdict summary of a closed-loop run folder (bms_core.report.verdict_summary) with the recovery advice of
    the run (worked out for a folder written before its file existed, as the cards of page ⑥ below do); ``stamp`` is
    the time its record was written, so a folder written again is read again."""
    from bms_core import recovery
    from bms_core.report.verdict_summary import summary_of_folder
    rec = json.loads((Path(run_dir) / "run_record.json").read_text(encoding="utf-8-sig"))
    advice = recovery.advice_of_folder(run_dir, rec) if rec.get("tier") == "B" else None
    return summary_of_folder(run_dir, rec, advice=advice)


def _verdict_summary(run_dir: Path, rec: dict) -> bool:
    """Page ⑥, on top of a closed-loop run (2026-12-03, from the sample the lead chose): the band with the verdict and
    the four cards of what this app judges, then the switch that unfolds the checks, the picture and the record. The
    switch starts folded and keeps its state like the other settings of a session (key ``results_details``). A run
    without a summary shows everything, without the switch. True when what follows is shown."""
    from bms_core.report.verdict_summary import summary_html
    try:
        stamp = (run_dir / "run_record.json").stat().st_mtime
        summary = _summary_of(str(run_dir), stamp)
    except Exception as e:  # noqa: BLE001 - a folder of another tool: the page shows the run as it did before
        summary = None
        st.caption(f"No verdict summary for this run ({type(e).__name__}).")
    if summary is None:
        return True
    st.html(summary_html(summary))
    return bool(st.toggle(DETAILS_FOLD, key="results_details",
                          help="The verdict line, the picture of the closed loop at one moment, the curves of the whole run, "
                               "the table of every check, the recovery advice with its trial of another level, and the record."))


def _show_run() -> None:
    """One closed-loop or single run of runs/ (or a run folder given by path): verdict, plot, checks, provenance. A
    closed-loop run starts with its verdict summary (_verdict_summary); the rest is folded under it."""
    runs = _run_dirs()
    allowed, not_here = _host_actions()
    if allowed:
        other = st.text_input("Or open a run folder by path (absolute or relative to the repository, e.g. a copy under "
                              "evidence/)", key="results_path").strip().strip('"')
    else:
        other = ""
        st.caption(f"Runs of runs/ only: {not_here}.")
    if other:
        run_dir = Path(other) if Path(other).is_absolute() else ROOT / other
        if not (run_dir / "run_record.json").exists():
            st.error(f"no run_record.json in {run_dir}")
            return
    elif not runs:
        st.info("no runs yet")
        return
    else:
        names = [r.name for r in runs]
        pick = st.selectbox("Run", names)
        run_dir = runs[names.index(pick)]
    rec = json.loads((run_dir / "run_record.json").read_text(encoding="utf-8-sig"))
    if rec.get("tier") == "B" and not _verdict_summary(run_dir, rec):
        return                                    # the summary is on top; what follows is folded until it is asked for
    v = rec["results"]["verdict"]
    st.subheader(f"{BADGE.get(v, v)}  {rec['scenario']['id']}  (tier {rec['tier']})")
    basis = [str(b) for b in rec["results"].get("basis", [])]
    short = [_short_basis(b) for b in basis]
    st.caption(f"verifies {', '.join(rec['scenario'].get('verifies', []))} · expect {rec['scenario'].get('expect')} · "
               f"basis {', '.join(short)} · {rec.get('created_utc', '')}")
    if short != basis:
        with st.expander("Basis of the verdict (full text)"):
            for b in basis:
                st.text(b)
    if rec.get("tier") == "B":
        engine = rec.get("engine") or {}
        heat_of_job = _job_thermal(run_dir)
        title, detail = _plant_model_text(str(engine.get("cell_stage", "")),
                                          heat_of_job if engine.get("pack_thermal") and heat_of_job else engine.get("pack_thermal"))
        st.caption(f"Model of this run: {title}. {detail}")
        _show_circuit(run_dir, rec)               # the closed loop as a picture first, the curves of the whole run below
    rs_ctx = reqset_context(Path(st.session_state.reqset_path))
    png = plot_run(run_dir, rec, rs_ctx)
    if png:
        st.image(f"data:image/png;base64,{png}", width="stretch")
        if (run_dir / "plant.csv").exists():
            st.caption("Group SOC (third panel, when the run records the stage capacity): derived from the logged pack current "
                       "with equal current sharing among the Np cells, from the job's initial SOCs and the stage capacity, as "
                       "the plant validity gate computes it. The plant does not log SOC.")
    heat = (rec.get("engine") or {}).get("pack_thermal")
    if isinstance(heat, dict):
        _show_heat(run_dir, heat)
    ended = (rec.get("engine") or {}).get("live")
    if isinstance(ended, dict) and ended.get("stopped_on_request"):
        st.caption(f"This run was ended with Stop at {float((rec.get('engine') or {}).get('stop_time_s') or 0):g} s; it could "
                   f"have gone on to {float(ended.get('stop_time_requested_s') or 0):g} s. It is recorded and judged as the "
                   "run of the same scenario with its stop time there: job.json in the run folder gives these logs again.")
    _changes_by_hand_caption(rec)
    st.dataframe(pd.DataFrame([{"check": c["check_id"], "requirement": c["req_id"], "verdict": BADGE.get(c["verdict"], c["verdict"]),
                                "reason": c["reason_code"], "detail": c.get("reason", ""), "expected": json.dumps(c.get("expected"), default=str)[:120],
                                "measured": json.dumps(c.get("measured"), default=str)[:120]} for c in rec["results"]["checks"]]),
                 hide_index=True, width="stretch")
    if rec.get("tier") == "B":
        _show_recovery(run_dir, rec)              # what a tripped protection and the body diodes did: information
    # engine run information (result.json from 2026-11-02 on; absent in older records), never a verdict
    from bms_core.adapters import engine_notes
    notes = engine_notes(rec.get("engine"))
    if notes["hyst_ignored"]:
        st.caption(f"Initial hysteresis state ignored: the job sets pack.initial_hysteresis_state, but cell stage "
                   f"{(rec.get('engine') or {}).get('cell_stage', '?')} has no hysteresis model (no effect on the plant).")
    if notes["warnings"]:
        with st.expander(f"Engine warnings ({len(notes['warnings'])}, run information, not verdicts)"):
            st.text("\n".join(notes["warnings"]))
    cov = (rec.get("engine") or {}).get("coverage")
    if cov and cov.get("status") == "ok":
        from bms_core.report.render import coverage_rows
        if cov.get("tool") == "llvm":
            st.caption("Code coverage of the firmware in this run: LLVM source-based coverage of the clang build (line, "
                       "region, branch, MC/DC, function), counted otherwise than the Simulink Coverage of MATLAB runs and "
                       f"never merged with it. Pages with the counts per line: {cov.get('html', '')} in the run folder.")
        st.dataframe(pd.DataFrame(coverage_rows(cov)), hide_index=True, width="stretch")
    with st.expander("Provenance (run_record.json)"):
        st.json({k: rec[k] for k in ("dut", "reqset", "harness", "engine") if k in rec}, expanded=False)


def _session_suite_label(entry: dict) -> str:
    return f"{Path(entry['path']).parent.name} · {entry.get('dut') or 'DUT not recorded'} · {_counts_text(entry.get('counts') or {})}"


def _cli_suite_info(f: Path) -> dict:
    """{label, dut} of a suite file of the command line (Tier A suite: the DLL; closed-loop suite: the DUT sources)."""
    try:
        d = json.loads(Path(f).read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        d = {}
    kind = "closed loop" if Path(f).parent.name.startswith("SUITE-B-") else "Tier A"
    where = str(d.get("dut_dll") or "")
    where = _rel(where) if Path(where).is_absolute() else Path(where).as_posix()     # a closed-loop suite names repo-relative sources
    dut = f"{where} (sha256 {str(d.get('dut_dll_sha256') or '')[:12]})" if where else "DUT not recorded"
    return {"label": f"{Path(f).parent.name} ({kind}) · {dut} · {_counts_text(d.get('counts') or {})}", "dut": dut}


def _report_dut_note(dut: dict):
    """What the report says about an adapter behind a DUT (bms_core.adapter_ai.report_note): looked up when the report
    is built, next to the DLL or the sources that a suite result or a run record names."""
    from bms_core.adapter_ai import report_note
    return report_note(dut)


def page_report() -> None:
    st.header("⑦ Report")
    st.caption("Self-contained HTML: requirement table, traceability, suite tables, run plots (with the derived group SOC of "
               "closed-loop runs), kill matrix, limitations, standards evidence map. The report adds the counts and the "
               "per-requirement traceability of every suite it includes, so include the suites of one DUT.")
    runs = _run_dirs()
    n_runs = st.slider("Most recent runs to include", 0, max(len(runs), 1), min(len(runs), 8))
    st.caption("Runs: the most recent RUN-* folders of runs/ (closed-loop and single runs), whatever their DUT.")
    session = st.session_state.suite_results
    chosen: list[int] = []
    if session:
        latest_dut = session[-1].get("dut")
        chosen = st.multiselect("Tier A suites of this session to include (default: the suites of the DUT of the latest one)",
                                list(range(len(session))), default=[i for i, s in enumerate(session) if s.get("dut") == latest_dut],
                                format_func=lambda i: _session_suite_label(session[i]))
    suites = [Path(session[i]["path"]) for i in chosen]
    duts = sorted({session[i].get("dut") or "DUT not recorded" for i in chosen})
    latest_suite = latest_suite_file(ROOT / "runs")       # by created_utc (as report --latest), not by folder name
    cli = _cli_suite_info(latest_suite) if latest_suite else None
    use_latest = st.checkbox("Also include the latest command-line suite" + (f": {cli['label']}" if cli else " (none in runs/)"),
                             value=not chosen and bool(latest_suite), disabled=not latest_suite)
    if use_latest and latest_suite:
        suites.append(latest_suite)
    if len(duts) > 1:
        st.warning(f"The chosen session suites judge {len(duts)} different DUTs ({'; '.join(duts)}): the report adds their "
                   "counts and their per-requirement traceability together, as if they were one DUT. Choose the suites of "
                   "one DUT.")
    if use_latest and cli and chosen:
        st.info(f"The command-line suite judges {cli['dut']}; the report adds it to the same totals and traceability as the "
                f"session suites of {'; '.join(duts)}.")
    kill = ROOT / "reports" / "kill_matrix.json"
    if st.button("Build report"):
        out = ROOT / "reports" / f"report_ui_{datetime.now().strftime('%Y%m%d-%H%M%S')}.html"
        with st.spinner("rendering..."):
            build_report(out=out, suites=suites, runs=runs[:n_runs], kill_matrix=kill if kill.exists() else None,
                         reqset=st.session_state.reqset_path, title="BMS SILS verification report",
                         dut_notes=_report_dut_note)
        html = out.read_text(encoding="utf-8")
        st.success(f"{out} ({len(html) // 1024} kB)")
        st.download_button("Download HTML", html, file_name=out.name, mime="text/html")
        components.html(html, height=900, scrolling=True)


def _sidebar_summary() -> None:
    s = st.session_state
    p = s.pack
    st.write(f"**Requirement set:** {Path(s.reqset_path).stem}")
    held = _session_levels()
    if held:
        st.caption(f"A copy of this session: {held['base_id']} with "
                   + ", ".join(f"{c['channel']} recovery {c['level']:g} {c['unit']} (was {c['was']:g} {c['unit']})"
                               for c in held["changes"]) + ", chosen on page ⑥. Page ③ goes back.")
    st.write(f"**DUT:** {_dut_short()}")
    st.write(f"**Pack:** {p['ns']}S{p['np']}P @ {p['temperature_c']:g} °C")
    st.write(f"**{_params_caption(s.dut_params)}**")
    if s.dut_params is None and s.dut_params_note:
        st.caption(s.dut_params_note)
    if s.get("gauge_flash"):
        st.write(f"**Gauge settings:** {s.gauge_flash['name']}")
    st.write(f"**Selected scenarios:** {len(s.selected_specs)}")


def _sidebar_network() -> None:
    """Who can reach this UI, shown when it is not this PC only (nothing in AppTest, which has no browser connection)."""
    if CLIENT["where"] == "none":
        return
    if _lan_allowed() and not _server_local_only():
        st.sidebar.warning("LAN access is on (app/run_app.ps1 -Lan): other computers on this network can open this UI, see "
                           "every result and start runs. Only a browser on this PC can attach or build firmware or open "
                           "folders by path. Stop the UI (Ctrl+C) when you no longer need LAN access.")
    elif not _server_local_only():
        st.sidebar.warning(f"This server listens on the network (server.address {st.get_option('server.address') or 'all interfaces'}). "
                           "Browsers on other computers are refused, but start the UI with .\\app\\run_app.ps1, which listens "
                           "on 127.0.0.1 only.")
    if CLIENT["where"] != "local":
        st.sidebar.caption(f"This browser: {CLIENT['why']}.")


# ----------------------------------------------------------------------------- main
_init_state()
st.html(APP_STYLE)                      # the look of every page; a piece of HTML that holds only a style takes no room
st.sidebar.title("🔋 BMS SILS")
st.sidebar.caption("requirement-based SIL verification of BMS protection software")
_sidebar_network()
page = st.sidebar.radio("Page", PAGES, label_visibility="collapsed")
if _large_text_switch():
    st.html(LARGE_STYLE)
st.sidebar.markdown("---")
summary = st.sidebar.container()        # filled after the page, so it shows what the page changed in this run
_hand_back_settings(page)               # before the page draws anything ("the settings of one cycle are kept", above)
_sync_dut_params()
page_failed = False
try:
    {PAGES[0]: page_pack, PAGES[1]: page_firmware, PAGES[2]: page_requirements, PAGES[3]: page_scenarios,
     PAGES[4]: page_run, PAGES[5]: page_results, PAGES[6]: page_report}[page]()
except Exception:
    page_failed = True
    raise
finally:
    _keep_settings(page, page_failed)   # also when the page stopped or asked for a rerun: those are no Exception
_sync_dut_params()                      # page ① may have changed Np or the temperature in this run
with summary:
    _sidebar_summary()
