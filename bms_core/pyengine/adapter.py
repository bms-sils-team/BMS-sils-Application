"""The Python engine as the adapter of a Tier B job (``run_job_python``), chosen only by name (``adapter="python"``).

1. The DUT DLL of the job: its sources are built once per content (the entry, every source and header of the include
   folders by SHA-256, the toolchain, the builder version, the descriptor flags and, for firmware with a drafted
   adapter, that its own files are compiled with their warnings counted) into ``build/pyengine/<key>/`` with
   the platform builder (``bms_core.dut_build.build_dut``, MSVC) or the clang builder (``toolchain="clang"``; for a job
   that wants coverage a build with coverage, under a key of its own), and reused while that content is unchanged. A
   source or folder that does not exist, a failed build and an interface problem become the ``error_class`` of the run
   (dut_missing_source, dut_build_failed, dut_interface), as the MATLAB engine reports them.
2. The run, in a child process (``python -m bms_core.pyengine run``), so that a crash of the firmware ends that process
   and not the caller; cancel and timeout end it. A run in pieces (``live``) writes live.csv, and the stop event of the
   caller becomes the stop request of the run folder (``bms_core.adapters.live``).
3. The result: the result.json the run wrote, or an error result when there is none.
"""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Optional

from bms_core.adapters.live import clear_live_files, live_options, request_stop

from .loop import ROOT, EngineError, dut_identity, run_job_file

BUILD_DIR = ROOT / "build" / "pyengine"
TOOLCHAINS = ("msvc", "clang")
DLL_NAME = "bms_dut_v2.dll"


def _sha_file(p: Path) -> str:
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def wants_coverage(job: dict, toolchain: str) -> bool:
    """A job that wants coverage (``sim.coverage``) gets a clang build with coverage; an MSVC build has none."""
    return toolchain == "clang" and bool((job.get("sim") or {}).get("coverage"))


def dll_key(job: dict, toolchain: str, flags: Optional[list] = None, coverage: bool = False,
            warn_only: Optional[str] = None) -> str:
    """The content key of the DUT build of a job (sources and headers by SHA-256, the toolchain and its builder)."""
    from bms_core.dut_build import BUILDER_VERSION
    builder = BUILDER_VERSION
    if toolchain == "clang":
        from bms_core.dut_build_clang import BUILDER_VERSION as CLANG_BUILDER_VERSION
        builder = f"{BUILDER_VERSION}+clang {CLANG_BUILDER_VERSION}"
    ident = dut_identity(job)
    data = {"entry": ident["entry"], "sources": [f["sha256"] for f in ident["source_files"]],
            "names": [Path(f["path"]).name for f in ident["source_files"]],
            "headers": sorted(h["sha256"] for h in ident["headers"]), "include_dirs": len(ident["include_dirs"]),
            "toolchain": toolchain, "builder": builder, "flags": list(flags or [])}
    if coverage:
        data["coverage"] = True
    if warn_only is not None:                   # another build rule for the firmware's own files: a key of its own
        data["warn_only"] = True
    return hashlib.sha256(json.dumps(data, sort_keys=True).encode("utf-8")).hexdigest()


def dut_dll_for_job(job: dict, *, toolchain: str = "msvc", flags: Optional[list] = None, warn_only: Optional[str] = None):
    """(dll path, None) or (None, {"error_class", "error_reason", "error_identifier"}). With clang, a job that wants
    coverage gets a build with coverage (bms_core.dut_build_clang), kept apart from the build without it.
    ``warn_only``: the folder of the firmware's own files of firmware with a drafted adapter, as the pre-flight of the
    closed loop found it (bms_core.tier_b.adapter_firmware_folder); the builder counts their warnings instead of
    refusing them. None is every other DUT."""
    if toolchain not in TOOLCHAINS:
        return None, {"error_class": "engine_error", "error_identifier": "bms_pyengine:toolchain",
                      "error_reason": f"toolchain '{toolchain}' is unknown ({' | '.join(TOOLCHAINS)})"}
    coverage = wants_coverage(job, toolchain)
    try:
        key = dll_key(job, toolchain, flags, coverage, warn_only)
    except EngineError as e:
        return None, {"error_class": e.error_class, "error_identifier": e.identifier, "error_reason": str(e)}
    out = BUILD_DIR / key[:16]
    dll = out / DLL_NAME
    from bms_core.dut_build import build_dut, check_build_record
    extra = {}
    if toolchain == "clang":
        from bms_core.dut_build_clang import build_dut_clang as build_dut
        if coverage:
            extra["coverage"] = True
    if dll.is_file():
        ok, _reason, _code, _rec = check_build_record(dll, _sha_file(dll))
        if ok:
            return dll, None
    ident = dut_identity(job)
    with_flags = {} if flags is None else {"flags": list(flags)}
    if warn_only is not None:
        with_flags["warn_only"] = warn_only
    try:
        res = build_dut([Path(p) for p in ident["sources"]], [Path(p) for p in ident["include_dirs"]], out,
                        entry=ident["entry"], **with_flags, **extra)
    except ValueError as e:
        return None, {"error_class": "dut_build_failed", "error_identifier": "bms_pyengine:dutBuild",
                      "error_reason": f"the DUT build was refused: {e}"}
    status = getattr(res, "status", "build_failed")
    if status == "ok" and getattr(res, "dll", None):
        return Path(res.dll), None
    reason = getattr(res, "reason", "") or status
    cls = "dut_interface" if status == "interface_failed" else "dut_build_failed"
    return None, {"error_class": cls, "error_identifier": f"bms_pyengine:{status}", "error_reason": reason}


def _error_result(job_file: Path, out_dir: Path, problem: dict, wall_s: float) -> dict:
    try:
        job_id = str(json.loads(Path(job_file).read_text(encoding="utf-8-sig")).get("id", ""))
    except (OSError, ValueError):
        job_id = ""
    result = {"job_id": job_id, "engine_status": "error", "error": problem["error_reason"],
              "error_class": problem["error_class"], "error_reason": problem["error_reason"],
              "error_identifier": problem.get("error_identifier", "bms_pyengine:error"),
              "error_report": problem["error_reason"], "wall_s": wall_s}
    Path(out_dir).mkdir(parents=True, exist_ok=True)
    (Path(out_dir) / "result.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    return result


def child_command(job_file: Path, out_dir: Path, dll: Path, toolchain: str, live: Optional[dict]) -> list:
    cmd = [sys.executable, "-P", "-m", "bms_core.pyengine", "run", "--job", str(job_file), "--out", str(out_dir),
           "--dll", str(dll), "--toolchain", toolchain]
    if live:
        cmd += ["--live", json.dumps(live)]
    return cmd


def run_job_python(job_file: Path, out_dir: Path, *, timeout_s: int = 1200, cancel: Optional[threading.Event] = None,
                   live=None, stop: Optional[threading.Event] = None, toolchain: str = "msvc",
                   flags: Optional[list] = None, in_process: bool = False, noise_override: Optional[dict] = None,
                   warn_only: Optional[str] = None) -> dict:
    """Run a Tier B job with the Python engine; returns its result.json (an error result when the run wrote none).
    ``warn_only``: see :func:`dut_dll_for_job`."""
    t0 = time.perf_counter()
    job_file, out_dir = Path(job_file), Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    options = live_options(live)
    if options is not None:
        clear_live_files(out_dir)
    try:
        job = json.loads(job_file.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError) as e:
        return _error_result(job_file, out_dir, {"error_class": "engine_error", "error_identifier": "bms_pyengine:job",
                                                 "error_reason": f"job file not readable: {e}"}, time.perf_counter() - t0)
    dll, problem = dut_dll_for_job(job, toolchain=toolchain, flags=flags, warn_only=warn_only)
    if problem is not None:
        return _error_result(job_file, out_dir, problem, time.perf_counter() - t0)
    if in_process:
        return run_job_file(job_file, out_dir, dll, toolchain=toolchain, noise_override=noise_override, live=options)
    res_file = out_dir / "result.json"
    try:
        res_file.unlink()
    except FileNotFoundError:
        pass
    env = dict(os.environ)
    env["PYTHONPATH"] = str(ROOT) + (os.pathsep + env["PYTHONPATH"] if env.get("PYTHONPATH") else "")
    log = out_dir / "pyengine.log"
    with log.open("wb") as fh:
        proc = subprocess.Popen(child_command(job_file, out_dir, dll, toolchain, options), cwd=str(ROOT), env=env,
                                stdout=fh, stderr=subprocess.STDOUT)
        stop_sent = False
        while proc.poll() is None:
            if cancel is not None and cancel.is_set():
                proc.kill()
                proc.wait()
                return {"engine_status": "cancelled", "error": "cancelled by the user", "engine_log": str(log)}
            if time.perf_counter() - t0 > timeout_s:
                proc.kill()
                proc.wait()
                return {"engine_status": "timeout", "error": f"the Python engine exceeded {timeout_s} s",
                        "engine_log": str(log)}
            if stop is not None and stop.is_set() and not stop_sent and options is not None:
                request_stop(out_dir)
                stop_sent = True
            time.sleep(0.05)
    if res_file.is_file():
        try:
            return json.loads(res_file.read_text(encoding="utf-8"))
        except ValueError:
            pass
    return _error_result(job_file, out_dir, {"error_class": "engine_error", "error_identifier": "bms_pyengine:crash",
                                             "error_reason": f"the engine process ended with exit code {proc.returncode} "
                                                             f"and wrote no result.json (a crash of the firmware?); see "
                                                             f"{log.name}"}, time.perf_counter() - t0)
