"""Run a Tier B job through MATLAB Engine for Python (shared session or a private one).

Demo topology (spike S3): start MATLAB first and run ``matlab.engine.shareEngine('BMS_SILS')``;
the app then connects in well under a second and every job skips the ~20 s batch start-up
and the custom-code recompile. If no shared session is found, ``start_matlab`` launches a
private one (first job ~20 s), and if the engine package cannot be imported at all the
caller falls back to the batch adapter. The job/result contract is identical to batch.
"""

from __future__ import annotations

import json
import sys
import threading
import time
from pathlib import Path
from typing import Optional

ROOT = Path(__file__).resolve().parents[2]
ENGINE_DIST = Path(r"C:\Program Files\MATLAB\R2026a\extern\engines\python\dist")
SESSION_NAME = "BMS_SILS"
_lock = threading.Lock()
_engine = None
_engine_kind = ""


def _import_engine():
    try:
        import matlab.engine  # noqa: F401
    except ImportError:
        if ENGINE_DIST.exists() and str(ENGINE_DIST) not in sys.path:
            sys.path.insert(0, str(ENGINE_DIST))
        import matlab.engine  # noqa: F401  (raises ImportError if the dist is missing)
    import matlab.engine as me
    return me


def engine_available() -> bool:
    try:
        _import_engine()
        return True
    except Exception:
        return False


def shared_sessions() -> list[str]:
    try:
        return list(_import_engine().find_matlab())
    except Exception:
        return []


def get_engine(*, allow_start: bool = True):
    """Connect to the shared session (preferred) or start a private one; cached per process."""
    global _engine, _engine_kind
    me = _import_engine()
    with _lock:
        if _engine is not None:
            try:
                _engine.eval("1;", nargout=0)
                return _engine, _engine_kind
            except Exception:
                _engine, _engine_kind = None, ""
        names = list(me.find_matlab())
        if names:
            name = SESSION_NAME if SESSION_NAME in names else names[0]
            _engine, _engine_kind = me.connect_matlab(name), f"shared:{name}"
        elif allow_start:
            _engine, _engine_kind = me.start_matlab(), "private"
        else:
            raise RuntimeError("no shared MATLAB session (run matlab.engine.shareEngine('BMS_SILS') in MATLAB)")
        _engine.cd(str(ROOT), nargout=0)
        _engine.addpath(str(ROOT / "engine"), nargout=0)
        return _engine, _engine_kind


def shutdown_engine(timeout_s: float = 30.0) -> str:
    """End a PRIVATE engine session started by this process (a shared session is left alone).

    eng.quit() does not always terminate MATLAB.exe, so the PID is taken first and the
    process tree is ended if it lingers past timeout_s. Returns what happened.
    """
    global _engine, _engine_kind
    import subprocess
    with _lock:
        eng, kind = _engine, _engine_kind
        _engine, _engine_kind = None, ""
    if eng is None:
        return "no engine"
    if kind != "private":
        return f"left {kind} alone"
    try:
        pid = int(eng.feature("getpid"))
    except Exception:
        pid = None
    try:
        eng.quit()
    except Exception:
        pass
    if pid is None:
        return "quit sent (pid unknown)"
    t0 = time.monotonic()
    while time.monotonic() - t0 < timeout_s:
        alive = subprocess.run(["tasklist", "/FI", f"PID eq {pid}", "/FO", "CSV", "/NH"], capture_output=True, text=True).stdout
        if str(pid) not in alive:
            return f"quit, pid {pid} ended after {time.monotonic() - t0:.0f} s"
        time.sleep(1.0)
    subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"], capture_output=True, timeout=30)
    return f"quit ignored, pid {pid} tree ended after {timeout_s:.0f} s"


def run_job_engine(job_file: Path, out_dir: Path, *, timeout_s: int = 1200, cancel: Optional[threading.Event] = None,
                   live=None, stop: Optional[threading.Event] = None) -> dict:
    """Execute bms_engine.run_job in the engine session; returns the parsed result.json. ``live`` and ``stop`` as for
    bms_core.adapters.batch.run_job_batch: a run in pieces that ``stop`` ends at the end of its piece."""
    from .live import clear_live_files, live_options, request_stop

    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    options = live_options(live)
    clear_live_files(out_dir)
    eng, kind = get_engine()
    t0 = time.monotonic()
    # nargout=0: the result is read from result.json below. Returning the struct through the engine
    # fails ("only scalar structs can be returned") once it holds a struct array such as the plant
    # validity evidence list.
    args = [Path(job_file).resolve().as_posix(), out_dir.resolve().as_posix()] + ([options] if options is not None else [])
    future = eng.bms_engine.run_job(*args, nargout=0, background=True)
    while not future.done():
        if cancel is not None and cancel.is_set():
            future.cancel()
            return {"engine_status": "cancelled", "error": "cancelled by the user", "adapter": kind}
        if options is not None and stop is not None and stop.is_set():
            request_stop(out_dir)                 # the engine ends the run at the end of its piece and writes the logs
        if time.monotonic() - t0 > timeout_s:
            future.cancel()
            return {"engine_status": "timeout", "error": f"engine job exceeded {timeout_s} s", "adapter": kind}
        time.sleep(0.25)
    try:
        future.result()
    except Exception as e:  # noqa: BLE001 - MATLAB error text is the evidence
        return {"engine_status": "error", "error": f"{type(e).__name__}: {e}", "adapter": kind}
    res_file = out_dir / "result.json"
    if not res_file.exists():
        return {"engine_status": "error", "error": "no result.json written by bms_engine.run_job", "adapter": kind}
    result = json.loads(res_file.read_text(encoding="utf-8", errors="replace"))
    result["adapter"] = kind
    result["engine_wall_s"] = round(time.monotonic() - t0, 2)
    return result
