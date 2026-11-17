"""Run a Tier B job through ``matlab -batch`` (no engine, no shared session needed)."""

from __future__ import annotations

import json
import os
import subprocess
import threading
import time
from pathlib import Path
from typing import Optional

from .live import clear_live_files, live_options, matlab_struct, request_stop

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_MATLAB = Path(r"C:\Program Files\MATLAB\R2026a\bin\matlab.exe")


EXIT_GRACE_S = 60.0   # seconds MATLAB may linger after writing result.json before its process tree is ended


class MatlabNotFound(RuntimeError):
    pass


def matlab_exe() -> Path:
    exe = Path(os.environ.get("BMS_MATLAB_EXE", str(DEFAULT_MATLAB)))
    if not exe.exists():
        raise MatlabNotFound(f"MATLAB R2026a not found at {exe} (set BMS_MATLAB_EXE)")
    return exe


def kill_tree(proc: subprocess.Popen) -> None:
    """Terminate the MATLAB launcher AND its child MATLAB.exe (proc.kill() alone orphans the child)."""
    try:
        subprocess.run(["taskkill", "/PID", str(proc.pid), "/T", "/F"], capture_output=True, timeout=30)
    except Exception:
        pass
    try:
        proc.kill()
    except Exception:
        pass
    try:
        proc.wait(timeout=30)
    except Exception:
        pass


def run_job_batch(job_file: Path, out_dir: Path, *, timeout_s: int = 1200, cancel: Optional[threading.Event] = None,
                  live=None, stop: Optional[threading.Event] = None) -> dict:
    """Execute bms_engine.run_job in a fresh MATLAB and return the parsed result.json.

    The engine never judges: a failed simulation comes back as engine_status "error"
    with the MATLAB report, so the caller turns it into INCONCLUSIVE, never FAIL.
    ``cancel`` (threading.Event) stops the MATLAB process; the result is then "cancelled".

    ``live`` (True or {"chunk_s", "pace"}, bms_core.adapters.live) runs the job in pieces: the run folder gets
    live.csv while the run goes on, and ``stop`` (threading.Event) ends the run at the end of its piece. Unlike
    ``cancel`` that is a normal end: the logs up to there are written and the result is "ok".
    """
    exe = matlab_exe()
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    job_posix = Path(job_file).resolve().as_posix()
    out_posix = out_dir.resolve().as_posix()
    options = live_options(live)
    third = f", {matlab_struct(options)}" if options is not None else ""
    clear_live_files(out_dir)
    cmd = (f"cd('{ROOT.as_posix()}'); addpath('engine'); "
           f"r = bms_engine.run_job('{job_posix}', '{out_posix}'{third}); "
           "exit(double(~strcmp(r.engine_status, 'ok')));")
    log_path = out_dir / "matlab_batch.log"
    res_file = out_dir / "result.json"
    if res_file.exists():
        res_file.unlink()                 # a stale result must never be mistaken for this run's
    exit_forced = False
    with open(log_path, "wb") as log:     # raw bytes: MATLAB writes the console code page (cp949 on this locale)
        proc = subprocess.Popen([str(exe), "-batch", cmd], stdout=log, stderr=subprocess.STDOUT, cwd=ROOT)
        t0 = time.monotonic()
        rc = None
        while True:
            rc = proc.poll()
            if rc is not None:
                break
            # Safety net: if MATLAB lingers after bms_engine.run_job has written result.json, the evidence
            # is complete; end the process tree after a grace period instead of waiting for the timeout.
            if res_file.exists() and time.monotonic() - t0 > 5 and (time.time() - res_file.stat().st_mtime) > EXIT_GRACE_S:
                kill_tree(proc)
                rc, exit_forced = 0, True
                break
            if cancel is not None and cancel.is_set():
                kill_tree(proc)
                return {"engine_status": "cancelled", "error": "cancelled by the user", "matlab_log": str(log_path)}
            if options is not None and stop is not None and stop.is_set():
                request_stop(out_dir)             # the engine ends the run at the end of its piece and writes the logs
            if time.monotonic() - t0 > timeout_s:
                kill_tree(proc)
                return {"engine_status": "timeout", "error": f"matlab -batch exceeded {timeout_s} s", "matlab_log": str(log_path)}
            time.sleep(0.5)
    if res_file.exists():
        result = json.loads(res_file.read_text(encoding="utf-8", errors="replace"))
    else:
        result = {"engine_status": "error", "error": f"no result.json (matlab exit {rc}); see {log_path.name}"}
    result["matlab_exit"] = rc
    result["matlab_exit_forced"] = exit_forced
    result["matlab_log"] = str(log_path)
    return result
