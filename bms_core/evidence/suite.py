"""Run Tier A scenarios against one DUT DLL and collect per-scenario evidence.

Used by the CLI (``run``, ``suite``), the regression-gate test, the mutation kill matrix
and the traceability matrix of the report.

Failure semantics (docs/capability_status.md, gap G2). A problem of the DUT build or of its
interface is never a FAIL of the DUT's logic and never a PASS: ``open_dut`` checks the DLL
before any scenario runs, and when it cannot be judged every scenario is INCONCLUSIVE with
one CHK-DUT check whose reason code says why, while the suite result is still written:

* DUT_BUILD_FAILED: no DLL at the path, an empty or unloadable DLL, or a build record next
  to it whose status is not ``ok`` (the last build of that folder failed);
* DUT_INTERFACE: the DLL exports neither the v2 entry ``bms_dut_step_v2`` nor the v1 entries,
  its interface does not match the DUT configuration (a v2 configuration never falls back to
  a v1 DLL), the build record says ``interface_failed``, or a call into the DUT raised;
* DUT_RECORD_MISMATCH: the build record next to the DLL does not describe the loaded file
  (its DLL SHA-256 differs, it cannot be read, it names another DLL because the last build of
  that folder made another file, or the sources and headers it records changed after the
  build), or a DLL that exports the v2 entry has no proof that its signature was checked
  (no build record, a record built without the interface header, against another version of
  it, or by the builder before the pragma-proof probe of 2026-11-09); ``allow_unverified``
  (CLI ``--allow-unverified-dll``) judges such a DLL anyway and the suite records it;
* DUT_RUNTIME: the DUT ended the worker process that runs it (exit, abort, a fatal crash) or
  did not return within the time limit of a scenario (bms_core/harness_a/worker.py); that
  scenario is INCONCLUSIVE and the next one runs in a new worker.

The DUT runs in a worker process (``isolate``, default on), so a DUT that ends the process or
never returns cannot end or block the judging process: the suite result is always written.
A v1 DLL without a build record (built by hand, the mutants) is judged; the suite result says
that no record was found. Requirement applicability (bms_core/oracle/applicability.py) is
checked before a requirement is judged, against the conditions declared for the run.

Safety layer (design 4.4, 4.5 T2, 8.4 step 6, decision D-20). Everything below appears only when its input is
given, so a suite of a set without these rows and without these arguments is the same as before:

* CHK-REACTION-BUDGET (bms_core/oracle/safety_checks.py) is judged for every verified trip row that carries
  ``reaction_budget`` (schema 1.1; only the tier-2 rows do), with the set's actuator row. Rows without it get no
  result.
* ``setting_checks`` (the CHK-SETTING-ENVELOPE rows that bms_core/settings.py builds outside the oracle for the
  abnormal settings of the run's tier, D-20(4)) become one pseudo result ``SETTING-<name>-ENVELOPE`` each, family
  SETTINGS, appended after the scenarios (setting_pseudo_results). They verify no DUT requirement, so they never
  change the verdict of a DUT requirement; they keep the FAIL in ``counts`` and so the exit code (1), and the suite
  result also gives ``dut_counts`` (every family but SETTINGS) and ``setting_counts`` (critique C6).
* ``settings`` (the settings record of the run's tier), ``profile`` ({role, label}: the calibration profile; on a
  tier-2 safety calibration profile the label is the DEV-11 sentence, because interface v2 runs the tier-2
  calibration in isolation), ``provenance`` ({safety_concept {id, version, sha256}, settings {sha256}}) and the
  harness ``tier`` are written into the suite result only when given; the profile of a tier-2 set is also found
  from the set itself (calibration_profile).
"""

from __future__ import annotations

import collections
import hashlib
import json
import re
from dataclasses import asdict, dataclass, field, replace
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable, Iterable, Optional

import numpy as np

from bms_core.harness_a import DutConfig, DutDll
from bms_core.harness_a import run_sequence as _run_sequence_here
from bms_core.harness_a.dll_runner import (COMMAND_DEFAULT_OF, DutRuntimeError, command_onset, commands_from_segments,
                                           given_commands, log_before, to_signal_log)
from bms_core.oracle import FAIL, INCONCLUSIVE, PASS, aggregate, evaluate_trip_requirement
from bms_core.oracle.applicability import (applicability_record, assess, assess_requirement, follow_logged_channels,
                                           lead_in_ticks, not_applicable_check, responses_of, startup_of, tier_a_conditions)
from bms_core.oracle.checks import CheckResult, SignalLog, evaluate_fail_safe_requirement
from bms_core.oracle.reference_model import (CHARGE_INHIBIT, DISCHARGE_INHIBIT, compare_trace, reference_trace,
                                            rules_from_requirements)
from bms_core.oracle.responses import response_plan, uncovered_commands
from bms_core.oracle.safety_checks import evaluate_reaction_budget
from bms_core.requirements import RequirementSet, oracle_view
from bms_core.safety_vocab import DEV11_LABEL
from bms_core.scenarios import ScenarioSpec, realise_tier_a, with_lead_in

from .trace import TRACE_BASIS, traceability_matrix

# ----------------------------------------------------------------------------- DUT problems (both tiers)
DUT_BUILD_FAILED = "DUT_BUILD_FAILED"
DUT_INTERFACE = "DUT_INTERFACE"
DUT_MISSING_SOURCE = "DUT_MISSING_SOURCE"
DUT_RECORD_MISMATCH = "DUT_RECORD_MISMATCH"
DUT_RUNTIME = "DUT_RUNTIME"
DUT_REASON_CODES = (DUT_BUILD_FAILED, DUT_INTERFACE, DUT_MISSING_SOURCE, DUT_RECORD_MISMATCH, DUT_RUNTIME)
DUT_CHECK_ID = "CHK-DUT"
BUILD_RECORD = "build_record.json"
ENTRY_V2 = "bms_dut_step_v2"
PLATFORM_INTERFACE_HEADER = Path(__file__).resolve().parents[2] / "dut" / "interface" / "bms_dut_v2.h"
# the DUT builder version whose signature check a warning pragma cannot switch off (bms_core/dut_build.py 1.1.0)
SIGNATURE_PROBE_SINCE = (1, 1, 0)


@dataclass
class DutProblem:
    """Why a DUT cannot be judged: one of DUT_REASON_CODES and one English line for reports."""
    reason_code: str
    reason: str
    detail: dict = field(default_factory=dict)

    def to_dict(self) -> dict:
        return asdict(self)


class DutCallError(RuntimeError):
    """A call into the DUT raised (a crash inside the DUT or an entry signature that does not match the contract)."""

    def __init__(self, problem: DutProblem):
        super().__init__(problem.reason)
        self.problem = problem


def is_dut_problem(reason_code) -> bool:
    return str(reason_code or "") in DUT_REASON_CODES


def dut_problem_check(verifies, problem: DutProblem) -> CheckResult:
    """The one check every scenario gets when its DUT cannot be judged: INCONCLUSIVE, never PASS or FAIL."""
    return CheckResult(DUT_CHECK_ID, ",".join(verifies or []), INCONCLUSIVE, reason_code=problem.reason_code,
                       reason=problem.reason, evidence=[problem.detail] if problem.detail else [])


def _file_sha256(p: Path) -> Optional[str]:
    try:
        return hashlib.sha256(Path(p).read_bytes()).hexdigest()
    except OSError:
        return None


def _verify_contract_record(dll_path: Path, rec: dict) -> tuple[bool, str]:
    """verify_build_record of bms_core.dut_build (the build contract); a local check of the same rule when that
    module is not available: status ok and the recorded DLL SHA-256 equals the file."""
    try:
        from bms_core.dut_build import verify_build_record
    except ImportError:
        verify_build_record = None
    if verify_build_record is not None:
        try:
            ok, reason = verify_build_record(Path(dll_path))
            return bool(ok), str(reason or "")
        except Exception as e:  # noqa: BLE001 - a failing check must not become a traceback
            return False, f"build record check raised {type(e).__name__}: {e}"
    want = str((rec.get("dll") or {}).get("sha256") or "").lower() if isinstance(rec.get("dll"), dict) else ""
    got = _file_sha256(dll_path) or ""
    if not want:
        return False, "the build record names no DLL SHA-256"
    if want != got:
        return False, f"the build record's DLL SHA-256 {want[:12]}... differs from the loaded DLL {got[:12]}..."
    return True, "build record matches the DLL"


def _record_names_dll(rec: dict, dll_path: Path) -> bool:
    """True when a build record describes this DLL (its dll.path, its name or one of its artifacts has the DLL's file
    name), as bms_core.dut_build.record_names_dll decides; a record about another DLL of the folder is not its record."""
    try:
        from bms_core.dut_build import record_names_dll
        return bool(record_names_dll(rec, Path(dll_path)))
    except ImportError:
        pass
    d = rec.get("dll")
    if isinstance(d, dict) and d.get("path"):
        return Path(str(d["path"])).name.lower() == dll_path.name.lower()
    if rec.get("name"):
        return str(rec["name"]).lower() == dll_path.stem.lower()
    return any(Path(str(a.get("path", ""))).name.lower() == dll_path.name.lower()
               for a in rec.get("artifacts") or [] if isinstance(a, dict))


def _exports_v2(dll_path: Path) -> bool:
    """True when the file is a DLL that exports the v2 entry (read from its PE export table; nothing is loaded)."""
    try:
        from bms_core.dut_build import pe_info
        return ENTRY_V2 in pe_info(dll_path)[1]
    except Exception:  # noqa: BLE001 - no file or not a PE image: the loader reports that
        return False


def _version_tuple(v) -> tuple:
    try:
        return tuple(int(x) for x in str(v).split(".")[:3])
    except (TypeError, ValueError):
        return ()


def interface_verification(status: str, rec: Optional[dict]) -> tuple[str, str]:
    """Whether the entry signature of a DLL that exports the v2 entry was checked when it was built, from its build
    record as check_build_record found it: ("verified" | "legacy" | "unverified", why).

    verified: a record of the build contract with status ok, made for bms_dut_step_v2 against today's platform
    interface header (its SHA-256) by a builder whose signature check a warning pragma cannot switch off (1.1.0 or
    later, the record has ``interface_probe``). legacy: a record of tools/build_dut_dll.ps1 written before 2026-11-06
    (only the shipped examples have one) whose artifact hash matches; accepted as before. Anything else is
    unverified: no record, a record built without the interface header or against another version of it, or by the
    builder of 2026-11-06."""
    if status == "legacy":
        return "legacy", ("a record of the platform build script before 2026-11-06 (shipped examples only) whose DLL hash "
                          "matches; that script did not check the signature")
    if status != "ok" or not isinstance(rec, dict):
        return "unverified", ("there is no build record next to it, so its entry signature was never checked" if status == "absent"
                              else f"its build record status is {status}")
    iface = rec.get("interface") if isinstance(rec.get("interface"), dict) else {}
    if str(rec.get("entry") or "") != ENTRY_V2:
        return "unverified", f"its build record was made for the entry {rec.get('entry')!r}, not {ENTRY_V2}"
    if not iface.get("header"):
        return "unverified", "it was built without the interface header, so its entry signature was not checked"
    want = _file_sha256(PLATFORM_INTERFACE_HEADER)
    got = str(iface.get("sha256") or "").lower()
    if want and got != want.lower():
        return "unverified", (f"it was built against another version of the interface header ({Path(str(iface.get('header'))).name} "
                              f"sha256 {got[:12]}..., the platform header today {want[:12]}...)")
    version = _version_tuple((rec.get("builder") or {}).get("version") if isinstance(rec.get("builder"), dict) else None)
    if "interface_probe" not in rec and version < SIGNATURE_PROBE_SINCE:
        return "unverified", ("it was built by the DUT builder before 2026-11-09, whose signature check a warning pragma in the "
                              "sources could switch off")
    return "verified", f"its signature was checked at build time against {PLATFORM_INTERFACE_HEADER.name}"


def _unverified_problem(dll_path: Path, why: str, detail: dict) -> DutProblem:
    return DutProblem(DUT_RECORD_MISMATCH, f"the entry signature of {dll_path.name} is not verified: {why}; build it with "
                                           f"bms_core.dut_build (tools/build_dut_dll.ps1 for the shipped examples), or judge it "
                                           f"anyway with --allow-unverified-dll", {**detail, "interface_check": "unverified"})


def check_build_record(dll_path: Path, *, allow_unverified: bool = False) -> tuple[str, Optional[dict], Optional[DutProblem]]:
    """The build record next to a DUT DLL (``build_record.json`` in its folder) against the DLL.

    Returns (status, record, problem). status: ``absent`` (no record, or an old-format record about another DLL of the
    folder), ``ok``, ``legacy`` (a record of tools/build_dut_dll.ps1 written before the build contract: its artifact
    SHA-256 must equal the DLL), ``build_failed`` / ``interface_failed`` / ``toolchain_missing`` / other (the record's
    own status: the last build failed; build_failed and toolchain_missing give DUT_BUILD_FAILED, interface_failed
    DUT_INTERFACE), ``other_dll`` (a record of the build contract about another DLL: the last build of the folder made
    another file, so this one is left over), ``stale`` (the record's sources or opened headers changed after the
    build), ``mismatch`` or ``unreadable`` (all three DUT_RECORD_MISMATCH). A DLL that exports the v2 entry must also
    have a verified signature (interface_verification), else DUT_RECORD_MISMATCH unless ``allow_unverified``.
    problem is None when the DLL may be judged. The same rules as the loader (bms_core.harness_a.dll_runner), checked
    first so that a failed build whose DLL is gone still reports its own status."""
    dll_path = Path(dll_path)
    rec_path = dll_path.parent / BUILD_RECORD
    if not rec_path.is_file():
        if not allow_unverified and _exports_v2(dll_path):
            return "absent", None, _unverified_problem(dll_path, interface_verification("absent", None)[1], {"dll": str(dll_path)})
        return "absent", None, None
    try:
        rec = json.loads(rec_path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError) as e:
        return "unreadable", None, DutProblem(DUT_RECORD_MISMATCH, f"the build record {rec_path} cannot be read ({e}); rebuild the DUT",
                                              {"build_record": str(rec_path)})
    if not isinstance(rec, dict):
        return "unreadable", None, DutProblem(DUT_RECORD_MISMATCH, f"the build record {rec_path} is not a JSON object; rebuild the DUT",
                                              {"build_record": str(rec_path)})
    detail = {"build_record": str(rec_path)}
    if not _record_names_dll(rec, dll_path):
        if "status" in rec:                     # the build contract's record of the last build: another DLL
            other = Path(str((rec.get("dll") or {}).get("path"))).name if isinstance(rec.get("dll"), dict) and (rec.get("dll") or {}).get("path") \
                else f"{rec.get('name') or 'another DLL'}" + (".dll" if rec.get("name") else "")
            last = f"the last build in this folder made {other} (status {rec.get('status')}), not {dll_path.name}"
            if not dll_path.is_file():
                return "other_dll", rec, DutProblem(DUT_BUILD_FAILED, f"DUT DLL not found: {dll_path} ({last}; build the DUT first)",
                                                    {**detail, "names": other})
            return "other_dll", rec, DutProblem(DUT_RECORD_MISMATCH, f"{last}: {dll_path.name} is left over from an earlier build "
                                                                     f"(rebuild it)", {**detail, "names": other})
        if not allow_unverified and _exports_v2(dll_path):
            return "absent", None, _unverified_problem(dll_path, interface_verification("absent", None)[1], {"dll": str(dll_path)})
        return "absent", None, None
    if "status" not in rec:                     # tools/build_dut_dll.ps1 before the build contract: artifacts [{path, sha256}]
        if not dll_path.is_file():
            return "legacy", rec, None          # the missing DLL is reported by open_dut
        arts = rec.get("artifacts") if isinstance(rec.get("artifacts"), list) else []
        want = next((str(a.get("sha256") or "").lower() for a in arts
                     if isinstance(a, dict) and Path(str(a.get("path") or "")).name.lower() == dll_path.name.lower()), "")
        got = _file_sha256(dll_path) or ""
        if not want:
            return "legacy", rec, DutProblem(DUT_RECORD_MISMATCH, f"the build record next to the DLL names no artifact {dll_path.name}; "
                                                                  "it does not describe this DLL (rebuild the DUT)", detail)
        if want != got:
            return "legacy", rec, DutProblem(DUT_RECORD_MISMATCH, f"the build record's artifact SHA-256 {want[:12]}... differs from the "
                                                                  f"loaded DLL {got[:12]}...: the DLL is not the product of the recorded "
                                                                  "build (rebuild the DUT)", {**detail, "recorded": want, "loaded": got})
        return "legacy", rec, None
    status = str(rec.get("status") or "")
    if status != "ok":
        code = DUT_INTERFACE if status == "interface_failed" else DUT_BUILD_FAILED
        what = {"build_failed": "the DUT build failed", "interface_failed": "the DUT interface check failed",
                "toolchain_missing": "the DUT was not built (no compiler toolchain)"}.get(status, f"the DUT build ended with status '{status}'")
        reason = " ".join(str(rec.get("reason") or "").split()) or f"{what} (build record {rec_path.name})"
        if dll_path.is_file():
            reason += f"; the {dll_path.name} in that folder is not a product of that build"
        return status or "unknown", rec, DutProblem(code, reason, {**detail, "status": status})
    if not dll_path.is_file():
        return "ok", rec, DutProblem(DUT_RECORD_MISMATCH, f"the build record says ok but the DLL {dll_path} is missing; rebuild the DUT", detail)
    ok, reason = _verify_contract_record(dll_path, rec)
    if not ok:
        want = str((rec.get("dll") or {}).get("sha256") or "").lower() if isinstance(rec.get("dll"), dict) else ""
        stale = bool(want) and want == (_file_sha256(dll_path) or "")       # the right DLL, built from older code
        return ("stale" if stale else "mismatch"), rec, DutProblem(DUT_RECORD_MISMATCH, reason or "the build record does not match the DLL",
                                                                   detail)
    if not allow_unverified and _exports_v2(dll_path):
        state, why = interface_verification("ok", rec)
        if state == "unverified":
            return "ok", rec, _unverified_problem(dll_path, why, detail)
    return "ok", rec, None


def _load_problem(e: Exception, dll_path: Path) -> DutProblem:
    """A failed DutDll(...) as a DutProblem. A loader exception that carries a DUT reason code (``reason_code``)
    keeps it; otherwise the exception type decides."""
    code = getattr(e, "reason_code", None)
    msg = " ".join(str(getattr(e, "reason", None) or e).split())
    detail = {"exception": type(e).__name__, "dll": str(dll_path)}
    if code in DUT_REASON_CODES:
        return DutProblem(code, msg, detail)
    if isinstance(e, FileNotFoundError):
        return DutProblem(DUT_BUILD_FAILED, f"DUT DLL not found: {dll_path} (build the DUT first)", detail)
    if isinstance(e, AttributeError):
        return DutProblem(DUT_INTERFACE, f"the DLL {dll_path.name} exports neither bms_dut_step_v2 nor the v1 entries ({msg})", detail)
    if isinstance(e, OSError):
        return DutProblem(DUT_BUILD_FAILED, f"the DLL {dll_path.name} cannot be loaded ({msg}): not a usable x64 build product", detail)
    return DutProblem(DUT_INTERFACE, f"the DLL {dll_path.name} cannot be used: {type(e).__name__}: {msg}", detail)


@dataclass
class DutHandle:
    """A Tier A DUT opened for judging: the loaded DLL (in a worker process when isolated), or the problem that keeps it
    from being judged. ``close()`` stops the worker."""
    path: Path
    dll: Optional[DutDll] = None
    problem: Optional[DutProblem] = None
    sha256: Optional[str] = None
    build: dict = field(default_factory=dict)       # {"record_path", "status", "record"}
    isolation: dict = field(default_factory=dict)   # {"mode": "worker" | "in-process", "why", time limits}
    interface_check: dict = field(default_factory=dict)   # {"state": verified | legacy | unverified | not v2, "why", ...}

    def info(self) -> dict:
        return {"dll": str(self.path), "dll_sha256": self.sha256, "interface": getattr(self.dll, "interface", None),
                "loaded_path": str(getattr(self.dll, "loaded_path", "") or "") or None,
                "build_record_path": self.build.get("record_path"), "build_record_status": self.build.get("status"),
                "build_record": self.build.get("record"), "interface_check": self.interface_check or None,
                "isolation": self.isolation or None, "problem": self.problem.to_dict() if self.problem else None}

    def close(self) -> None:
        closer = getattr(self.dll, "close", None)
        if callable(closer):
            try:
                closer()
            except Exception:  # noqa: BLE001 - stopping a worker never fails the judging
                pass


def expected_interface(cfg: Optional[DutConfig]) -> Optional[str]:
    """The DUT interface a configuration is written for: 12 thresholds -> v2, 8 -> v1."""
    if cfg is None:
        return None
    return "v2" if len(cfg.channels) == 6 else "v1"


def _load(p: Path, entry: str, h: DutHandle, isolate: bool, time_limit_s: Optional[float]):
    """The DLL loaded in a worker process (isolate) or in this one; a worker that cannot start at all (an environment
    problem, not a DUT problem) falls back to this process, and h.isolation records why."""
    if isolate:
        from bms_core.harness_a.worker import TIME_LIMIT_PER_TICK_S, IsolatedDut, WorkerUnavailable, default_time_limit_base_s
        base = default_time_limit_base_s() if time_limit_s is None else float(time_limit_s)
        try:
            dll = IsolatedDut(p, entry=entry, time_limit_base_s=base)
            h.isolation = {"mode": "worker", "time_limit_base_s": base, "time_limit_per_tick_s": TIME_LIMIT_PER_TICK_S}
            return dll
        except WorkerUnavailable as e:
            h.isolation = {"mode": "in-process", "why": f"{e}; the DUT runs in the judging process (a DUT that ends the process "
                                                          f"or never returns would end or block it)"}
    else:
        h.isolation = {"mode": "in-process", "why": "isolation not requested"}
    return DutDll(p, entry=entry)


def open_dut(dll_path, *, entry: str = "caller", cfg: Optional[DutConfig] = None, isolate: bool = True,
             allow_unverified: bool = False, time_limit_s: Optional[float] = None) -> DutHandle:
    """Check and load a Tier A DUT DLL; never raises for a DUT problem (``DutHandle.problem`` says what is wrong).

    ``isolate`` (default) loads it in a worker process (bms_core/harness_a/worker.py); ``time_limit_s`` replaces the
    base of the per-scenario time limit there (default 5 s or BMS_DUT_TIME_LIMIT_S, plus 1 ms per tick). ``allow_unverified`` judges a DLL that
    exports the v2 entry although its signature check is not proven by its build record (interface_verification).
    Call ``close()`` on the handle when done."""
    p = Path(dll_path)
    h = DutHandle(path=p, sha256=_file_sha256(p) if p.is_file() else None)
    status, rec, problem = check_build_record(p, allow_unverified=True)      # the signature rule is applied after loading
    h.build = {"record_path": str(p.parent / BUILD_RECORD) if rec is not None or status != "absent" else None,
               "status": status, "record": rec}
    if problem is not None:
        h.problem = problem
        return h
    if not p.is_file():
        h.problem = DutProblem(DUT_BUILD_FAILED, f"DUT DLL not found: {p} (no build product; build the DUT first)", {"dll": str(p)})
        return h
    if p.stat().st_size == 0:
        h.problem = DutProblem(DUT_BUILD_FAILED, f"the DLL {p.name} is empty (0 bytes): a failed link leaves such a file", {"dll": str(p)})
        return h
    try:
        dll = _load(p, entry, h, isolate, time_limit_s)
    except Exception as e:  # noqa: BLE001 - every loader failure is a DUT problem, never a traceback
        h.problem = _load_problem(e, p)
        return h
    h.sha256 = getattr(dll, "sha256", None) or h.sha256          # the hash of the bytes that were loaded
    want, got = expected_interface(cfg), getattr(dll, "interface", None)
    if want == "v2" and got != "v2":
        h.problem = DutProblem(DUT_INTERFACE, f"the DUT configuration is v2 (12 thresholds) but {p.name} exports no bms_dut_step_v2 "
                                              f"(found the {got} entries); a v2 DUT is never run through the v1 entry", {"dll": str(p)})
    elif want == "v1" and got == "v2":
        h.problem = DutProblem(DUT_INTERFACE, f"{p.name} exports the v2 entry bms_dut_step_v2 but the DUT configuration has 8 thresholds "
                                              "(v1); use a v2 configuration (12 thresholds)", {"dll": str(p)})
    elif got == "v2":
        state, why = interface_verification(status, rec)
        h.interface_check = {"state": state, "why": why, "allow_unverified": bool(allow_unverified)}
        if state == "unverified" and not allow_unverified:
            h.problem = _unverified_problem(p, why, {"dll": str(p), "build_record_status": status})
    else:
        h.interface_check = {"state": "not v2", "why": "the v1 interface has no signature check (the v1 example and its mutants)"}
    if h.problem is not None:
        h.dll = dll
        h.close()
        h.dll = None
        return h
    h.dll = dll
    return h

# INCONCLUSIVE results that are the *designed* outcome of a scenario class, keyed by the
# check they may appear on. They are reported as PASS with reason NOT_REACHED_BY_DESIGN so
# that "condition never reached" on a no-trip scenario is not confused with a genuine
# evidence gap. Every other INCONCLUSIVE (undefined requirement, ambiguous onset, tick-grid
# error, ...) is left untouched.
DESIGNED_INCONCLUSIVE = {
    # CHK-REACTION-BUDGET (rows with reaction_budget only) gives the same designed outcomes as CHK-COND-REACHED: no
    # qualifying run in a no-trip scenario, a fail-safe before the condition in a fail-safe scenario
    "no_trip": {"CHK-COND-REACHED": {"CONDITION_NEVER_MET"}, "CHK-PHYS-CUTOFF": {"CONDITION_NEVER_MET"},
                "CHK-REACTION-BUDGET": {"CONDITION_NEVER_MET"}},
    "no_fail_safe": {"CHK-FS-ON-INVALID": {"CONDITION_NEVER_MET"}},
    "fail_safe": {"CHK-COND-REACHED": {"FAILSAFE_BEFORE_CONDITION"}, "CHK-REACTION-BUDGET": {"FAILSAFE_BEFORE_CONDITION"}},
    # quantised sensor: if the quantised sample never reaches the threshold, the DUT correctly
    # does not trip; that is an observability gap of the sensor, not a DUT defect
    "trip_if_observable": {"CHK-COND-REACHED": {"CONDITION_NEVER_MET"}, "CHK-REACTION-BUDGET": {"CONDITION_NEVER_MET"}},
    # trip that stays latched by design (stimulus never satisfies the recovery condition)
    "trip_latched": {"CHK-RECOVERY-COND": {"CONDITION_NEVER_MET"}, "CHK-PHYS-RESUME": {"NOT_REQUESTED"}},
}


# INCONCLUSIVE results that are the designed outcome AND must stay INCONCLUSIVE: a scenario
# built to show that the oracle refuses to judge (the plant validity demo drives the cell
# model outside its validated envelope on purpose). They are annotated as designed, never
# turned into PASS; the plant validity gate (bms_core/oracle/plant_validity.py) is what
# produces them, on the plant-dependent outcome checks only.
DESIGNED_INCONCLUSIVE_KEPT = {
    "out_of_validity": {"CHK-PLANT-VALIDITY": {"PLANT_OUT_OF_VALIDITY"}, "CHK-OUTCOME-BOUND": {"PLANT_OUT_OF_VALIDITY"}},
}


def reconcile(checks: list[CheckResult], expect: str) -> list[CheckResult]:
    designed = DESIGNED_INCONCLUSIVE.get(expect, {})
    kept = DESIGNED_INCONCLUSIVE_KEPT.get(expect, {})
    out = []
    for c in checks:
        if c.verdict == INCONCLUSIVE and c.reason_code in designed.get(c.check_id, set()):
            c = replace(c, verdict=PASS, reason_code="NOT_REACHED_BY_DESIGN",
                        reason=f"designed outcome of a '{expect}' scenario: {c.reason}")
        elif c.verdict == INCONCLUSIVE and c.reason_code in kept.get(c.check_id, set()):
            c = replace(c, reason=f"designed outcome of a '{expect}' scenario (stays INCONCLUSIVE): {c.reason}")
        out.append(c)
    return out


def designed_outcome_met(expect: str, checks: list[CheckResult]) -> Optional[bool]:
    """For scenarios whose designed outcome is a kept INCONCLUSIVE (``out_of_validity``):
    True when the run produced it, False when it did not (e.g. the run stayed inside a
    widened envelope, so the demonstration did not happen); None for every other class."""
    kept = DESIGNED_INCONCLUSIVE_KEPT.get(expect)
    if kept is None:
        return None
    return any(c.verdict == INCONCLUSIVE and c.reason_code in kept.get(c.check_id, set()) for c in checks)


@dataclass
class ScenarioResult:
    scenario_id: str
    family: str
    variant: str
    verifies: list[str]
    expect: str
    verdict: str
    ticks: int
    reason_codes: list[str]
    checks: list[dict]
    scenario_sha256: str
    # the RUN-* folder of this execution (Tier B suites, written from 2026-11-03 on); "" when the suite writes no run
    # folders (Tier A) or for older files. The report uses it to tell the suite's own executions from later runs.
    run_id: str = ""


# ----------------------------------------------------------------------------- safety layer: settings and profiles
SETTINGS_FAMILY = "SETTINGS"
SETTING_CHECK_ID = "CHK-SETTING-ENVELOPE"
SETTING_REASON_CODE = "SETTING_OUTSIDE_ENVELOPE"
SETTING_EXPECT = "setting_inside_envelope"
PROFILE_TIER1 = "tier1_operating_limits"
PROFILE_TIER2 = "tier2_safety_calibration_profile"
PROFILE_ROLES = (PROFILE_TIER1, PROFILE_TIER2)
#: The bound text of a CHK-SETTING-ENVELOPE row, for rows without inside_when / bound_value: the machine form
#: ('abs<= 34.92 A', '<= 4.23 V') or the display form of bms_core/settings.py ('|value| <= 34.92 A', '<= 57 °C').
_BOUND_TEXT = re.compile(r"^\s*(abs<=|\|value\|\s*<=|<=|>=)\s*([-+]?[0-9][0-9.eE+-]*)")


@dataclass
class SettingResult(ScenarioResult):
    """A pseudo result of family SETTINGS (decision D-20(4)): one setting of the setup table outside its envelope bound,
    as one CHK-SETTING-ENVELOPE row that bms_core/settings.py builds outside the oracle. It is not a scenario: no DUT
    ran for it (ticks 0) and it verifies no DUT requirement (``verifies`` is empty), so it never changes the verdict of
    a requirement; ``scenario_sha256`` is the sha256 of the settings table, ``setting`` says which setting and which
    bound: {name, tier, value (the text as typed), bound, unit, inside_when, source}."""
    setting: dict = field(default_factory=dict)


def is_setting_result(result) -> bool:
    """True for a SETTINGS pseudo result (an object or its dict in a suite file)."""
    fam = result.get("family") if isinstance(result, dict) else getattr(result, "family", None)
    return fam == SETTINGS_FAMILY


def _check_dict(check) -> dict:
    if isinstance(check, dict):
        return dict(check)
    if hasattr(check, "to_dict"):
        return check.to_dict()
    raise TypeError(f"not a check result: {check!r}")


def _settings_row(settings: Optional[dict], name) -> dict:
    """The row of the settings record for one setting name ({} when the record has none)."""
    rows = (settings or {}).get("rows") if isinstance(settings, dict) else None
    for row in rows if isinstance(rows, list) else []:
        if isinstance(row, dict) and name is not None and row.get("name") == name:
            return row
    return {}


def _setting_block(check: dict, settings: Optional[dict]) -> dict:
    """{name, tier, value, bound, unit, inside_when, source} of one CHK-SETTING-ENVELOPE row: from the row itself
    (measured: name, setting, unit, source; expected: inside_when and bound_value, else the bound text) and, where the
    settings record has the setting, from its row there (tier, bound {op, value, unit})."""
    m = check.get("measured") if isinstance(check.get("measured"), dict) else {}
    e = check.get("expected") if isinstance(check.get("expected"), dict) else {}
    name = m.get("name")
    row = _settings_row(settings, name)
    bound = row.get("bound") if isinstance(row.get("bound"), dict) else {}
    op, value = bound.get("op"), bound.get("value")
    if op is None or value is None:              # the row's own data (bms_core/settings.py envelope_checks)
        op = op or e.get("inside_when")
        value = value if value is not None else e.get("bound_value")
    if op is None or value is None:              # an older row: its bound text, machine or display form
        parsed = _BOUND_TEXT.match(str(e.get("bound") or ""))
        if parsed:
            text_op = "abs<=" if parsed.group(1).startswith("|") else parsed.group(1)
            op, value = op or text_op, value if value is not None else parsed.group(2)
    tier = row.get("tier") if row.get("tier") is not None else (settings or {}).get("tier")
    return {"name": name, "tier": tier, "value": m.get("setting", row.get("typed")),
            "bound": None if value is None else str(value), "unit": m.get("unit") or bound.get("unit") or row.get("unit"),
            "inside_when": op, "source": m.get("source") or row.get("source")}


def setting_pseudo_results(setting_checks, settings: Optional[dict] = None) -> list[ScenarioResult]:
    """One pseudo result ``SETTING-<name>-ENVELOPE`` (family SETTINGS, variant <name>) per CHK-SETTING-ENVELOPE row
    (bms_core/settings.py envelope_checks: one FAIL row per abnormal setting of a tier, D-20(4)), in the given order,
    to append after the scenarios of a suite (run_suite; the CLI for Tier B suites). The row is kept as it is (its
    verdict, normally FAIL, is the pseudo result's verdict); ``verifies`` is empty, ``expect`` is
    'setting_inside_envelope', ``ticks`` 0 and ``scenario_sha256`` the settings table's sha256 (``settings['sha256']``).

    Only CHK-SETTING-ENVELOPE rows naming a setting are accepted (ValueError otherwise): nothing else enters a suite
    this way, and the oracle never sees them."""
    out: list[ScenarioResult] = []
    sha = str((settings or {}).get("sha256") or "") if isinstance(settings, dict) else ""
    for c in setting_checks or []:
        d = _check_dict(c)
        if d.get("check_id") != SETTING_CHECK_ID:
            raise ValueError(f"not a {SETTING_CHECK_ID} row: {d.get('check_id')!r}")
        block = _setting_block(d, settings)
        if not block["name"]:
            raise ValueError(f"a {SETTING_CHECK_ID} row must name its setting (measured.name): {d}")
        verdict = str(d.get("verdict") or FAIL)
        code = str(d.get("reason_code") or SETTING_REASON_CODE)
        out.append(SettingResult(
            scenario_id=f"SETTING-{block['name']}-ENVELOPE", family=SETTINGS_FAMILY, variant=str(block["name"]),
            verifies=[], expect=SETTING_EXPECT, verdict=verdict, ticks=0,
            reason_codes=sorted({code} - {"OK"}), checks=[d], scenario_sha256=sha, setting=block))
    return out


def is_tier2_set(rs: RequirementSet) -> bool:
    """True when the requirement set is a tier-2 safety calibration profile: one of its rows carries
    ``reaction_budget`` (schema 1.1). Only the tier-2 rows do (REQSET-M50T-3S4P-SAFETY-V0 and the sets
    bms_core/settings.py builds from it); the tier-1 sets carry none."""
    return any(isinstance(r.data, dict) and "reaction_budget" in r.data for r in rs.requirements)


def calibration_profile(rs: RequirementSet, *, settings: Optional[dict] = None,
                        profile: Optional[dict] = None) -> Optional[dict]:
    """The calibration profile a suite or run record names ({"role", "label"}), or None (no key is written).

    ``profile`` when given ({role: tier1_operating_limits | tier2_safety_calibration_profile, label}); else the tier
    of the settings record (tier 2: role tier2_safety_calibration_profile with the record's label, by default the
    DEV-11 sentence; tier 1: tier1_operating_limits with the record's label, normally none); else a tier-2 set
    (is_tier2_set) gets the tier-2 role and the DEV-11 sentence: interface v2 has one slot per channel, so the tier-2
    calibration runs in isolation and its records say so (design 4.4, known deviation DEV-11). Any other set gets
    None. A settings record of the other tier than the set (a tier-1 record with a tier-2 set or the reverse) is a
    caller error: ValueError, never a silent relabel."""
    if profile is not None:
        if not isinstance(profile, dict) or profile.get("role") not in PROFILE_ROLES:
            raise ValueError(f"profile must be {{'role': one of {PROFILE_ROLES}, 'label': ...}}, not {profile!r}")
        return {"role": profile["role"], "label": profile.get("label")}
    tier = _settings_tier(settings)
    if tier is not None:
        if (tier == 2) != is_tier2_set(rs):
            raise ValueError(f"the settings record is for tier {tier}, but the requirement set {rs.id} is "
                             f"{'a tier-2 safety calibration profile' if is_tier2_set(rs) else 'not a tier-2 profile'}")
        if tier == 2:
            return {"role": PROFILE_TIER2, "label": settings.get("label") or DEV11_LABEL}
        return {"role": PROFILE_TIER1, "label": settings.get("label")}
    if is_tier2_set(rs):
        return {"role": PROFILE_TIER2, "label": DEV11_LABEL}
    return None


def _settings_tier(settings: Optional[dict]) -> Optional[int]:
    """The tier of a settings record (1 or 2; 'tier1' / 'tier2' read the same), or None."""
    tier = settings.get("tier") if isinstance(settings, dict) else None
    return {"1": 1, "2": 2, "tier1": 1, "tier2": 2}.get(str(tier).strip().lower()) if tier is not None else None


def provenance_block(provenance: Optional[dict], settings: Optional[dict] = None) -> Optional[dict]:
    """The provenance a suite or run record names, or None: ``provenance`` as given (safety_concept {id, version,
    sha256}: the concept the run was judged under, design 8.4 step 6), plus settings {sha256} when a settings record is
    given and the provenance names none."""
    if provenance is not None and not isinstance(provenance, dict):
        raise ValueError(f"provenance must be a dict, not {provenance!r}")
    out = {k: v for k, v in (provenance or {}).items() if v is not None}
    sc = out.get("safety_concept")
    if sc is not None and not (isinstance(sc, dict) and {"id", "version", "sha256"} <= set(sc)):
        raise ValueError(f"provenance.safety_concept must name id, version and sha256, not {sc!r}")
    if isinstance(settings, dict) and settings.get("sha256") and "settings" not in out:
        out["settings"] = {"sha256": settings["sha256"]}
    return out or None


def run_record_blocks(rs: RequirementSet, *, settings: Optional[dict] = None, setting_checks=None,
                      profile: Optional[dict] = None, provenance: Optional[dict] = None) -> tuple[dict, dict]:
    """The keys a run record (Tier A ``run``, Tier B run_tier_b) gains from the safety-layer inputs, each only when it
    is given or found: (top level {profile, settings, provenance}, results {setting_checks}). results.checks and
    results.verdict stay the DUT's; the setting rows are listed beside them (``setting_checks``, an empty list when a
    settings record has no abnormal setting)."""
    top: dict = {}
    prof = calibration_profile(rs, settings=settings, profile=profile)
    if prof is not None:
        top["profile"] = prof
    if settings is not None:
        top["settings"] = settings
    prov = provenance_block(provenance, settings)
    if prov is not None:
        top["provenance"] = prov
    res: dict = {}
    if setting_checks is not None or settings is not None:
        res["setting_checks"] = [_check_dict(c) for c in setting_checks or []]
    return top, res


def record_exit_checks(record: dict) -> list[dict]:
    """The checks that decide the exit code of a run record (bms_core.cli exit_code, with results.verdict): the DUT's
    results.checks, then the setting rows (results.setting_checks) and the hazard-limit checks
    (results.hazard_limit_checks, Tier B) that a run with a settings record lists beside them, so an abnormal setting
    or a hazard limit beyond its bound gives exit code 1 (D-20(4), D-20(5)). A record without them gives its checks."""
    res = record.get("results") if isinstance(record, dict) and isinstance(record.get("results"), dict) else {}
    return [*(res.get("checks") or []), *(res.get("setting_checks") or []), *(res.get("hazard_limit_checks") or [])]


def actuator_view(rs: RequirementSet) -> Optional[dict]:
    """The oracle view of the set's first usable actuator row (kind actuator), or None: the d of CHK-REACTION-BUDGET
    (Tier A) and the residual current of the Tier B checks."""
    return next((oracle_view(r) for r in rs.requirements if r.kind == "actuator" and r.usable), None)


@dataclass
class SuiteResult:
    created_utc: str
    dut_dll: str
    dut_dll_sha256: str
    reqset_id: str
    reqset_sha256: str
    dut_entry: str = "caller"
    results: list[ScenarioResult] = field(default_factory=list)
    # Tier A (run_suite): the DUT check before the first scenario ({dll, dll_sha256, interface, build_record_path,
    # build_record_status, build_record, problem}); dut_problem is set when the DUT could not be judged (every scenario then
    # INCONCLUSIVE with a DUT_* reason code); the conditions declared for the run and the applicability of every
    # verified requirement to them (bms_core/oracle/applicability.py). None in Tier B suites and older files.
    dut_check: Optional[dict] = None
    dut_problem: Optional[dict] = None
    run_conditions: Optional[dict] = None
    applicability: Optional[dict] = None
    # safety layer, written only when set (module docstring): the harness tier ("A" / "B"); the calibration profile
    # {role, label} (calibration_profile); the settings record of the run's tier (bms_core/settings.py
    # settings_record); provenance {safety_concept {id, version, sha256}, settings {sha256}} (provenance_block)
    tier: Optional[str] = None
    profile: Optional[dict] = None
    settings: Optional[dict] = None
    provenance: Optional[dict] = None
    # the measurement resolution the DUT declares (Tier A, run_suite): written only when declared
    measurement_resolution: Optional[dict] = None

    @property
    def counts(self) -> dict:
        """Verdict counts over every result, SETTINGS pseudo results included (their FAIL keeps exit code 1)."""
        return dict(collections.Counter(r.verdict for r in self.results))

    @property
    def dut_counts(self) -> dict:
        """Verdict counts of the DUT scenarios only (every family but SETTINGS)."""
        return dict(collections.Counter(r.verdict for r in self.results if not is_setting_result(r)))

    @property
    def setting_counts(self) -> dict:
        """Verdict counts of the SETTINGS pseudo results (one FAIL per abnormal setting)."""
        return dict(collections.Counter(r.verdict for r in self.results if is_setting_result(r)))

    @property
    def abnormal_settings(self) -> int:
        """How many settings of the run's tier lie outside their envelope ("abnormal settings: n", 비정상 설정 n건)."""
        return sum(1 for r in self.results if is_setting_result(r) and r.verdict == FAIL)

    @property
    def dut_problem_codes(self) -> list[str]:
        """DUT_* reason codes found in the results (a DUT that could not be built, loaded or called)."""
        return sorted({c for r in self.results for c in r.reason_codes if is_dut_problem(c)})

    def by_family(self) -> dict:
        out: dict = collections.defaultdict(collections.Counter)
        for r in self.results:
            out[r.family][r.verdict] += 1
        return {k: dict(v) for k, v in sorted(out.items())}

    def traceability(self) -> dict:
        """requirement id -> {PASS, FAIL, INCONCLUSIVE counts, scenarios, not_assessed, ...}: per requirement,
        from the checks that name it (bms_core/evidence/trace.py), not the scenario verdict."""
        return traceability_matrix(self.results)

    def to_dict(self) -> dict:
        d = {"created_utc": self.created_utc, "dut_dll": self.dut_dll, "dut_dll_sha256": self.dut_dll_sha256,
             "dut_entry": self.dut_entry,
             "reqset_id": self.reqset_id, "reqset_sha256": self.reqset_sha256, "counts": self.counts,
             "by_family": self.by_family(), "traceability": self.traceability(), "traceability_basis": TRACE_BASIS,
             "results": [asdict(r) for r in self.results]}
        for key in ("dut_check", "dut_problem", "run_conditions", "applicability"):   # written only when set (Tier A run_suite)
            if getattr(self, key) is not None:
                d[key] = getattr(self, key)
        if self.measurement_resolution is not None:                                  # only when the DUT declares one
            d["measurement_resolution"] = self.measurement_resolution
        for key in ("tier", "profile", "settings", "provenance"):                    # safety layer: only when given
            if getattr(self, key) is not None:
                d[key] = getattr(self, key)
        if self.settings is not None or any(is_setting_result(r) for r in self.results):
            d["dut_counts"] = self.dut_counts
            d["setting_counts"] = self.setting_counts
        return d

    def save(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(self.to_dict(), indent=2, default=str), encoding="utf-8")


def latest_suite_file(runs_root: Path) -> Optional[Path]:
    """The suite_result.json under <runs_root>/SUITE-*/ written last, by its created_utc (every suite file records one;
    the file's modification time when it cannot be read). Folder names are not compared: "SUITE-B-<stamp>" sorts after
    every Tier A "SUITE-<stamp>" whatever the times. None when there is no suite."""
    best: Optional[tuple[float, str, Path]] = None
    for f in Path(runs_root).glob("SUITE-*/suite_result.json"):
        try:
            created = json.loads(f.read_text(encoding="utf-8-sig")).get("created_utc")
            t = datetime.fromisoformat(str(created).replace("Z", "+00:00")).timestamp()
        except (OSError, ValueError, TypeError, AttributeError):
            t = f.stat().st_mtime
        if best is None or (t, f.parent.name) > best[:2]:
            best = (t, f.parent.name, f)
    return best[2] if best else None


def trace_checks(trip_reqs: list[dict], slog, *, out_of_scope: Iterable[str] = (), latency_ticks: Optional[int] = None,
                 follow_from: Optional[dict] = None, startup: Optional[dict] = None,
                 responses: Optional[dict] = None) -> list[CheckResult]:
    """CHK-TRACE-REFMODEL over the applicable trip requirements of a scenario. The trip flags of ``out_of_scope``
    channels (verified requirements that do not apply to the run) are taken from the log, not judged
    (bms_core.oracle.applicability.follow_logged_channels); ``follow_from`` {channel: tick} does the same from that tick
    on for a requirement judged on the leading part of the run only. With neither, this is the trace as before.
    ``startup`` (bms_core.oracle.applicability.startup_of): the start condition of a run whose pack starts with its FETs
    off; the trace then leaves an enable that is still off uncompared until the pack has connected or its deadline is
    reached, and CHK-STARTUP-CONNECT follows it (bms_core.oracle.reference_model.compare_trace).
    ``responses`` (bms_core.oracle.responses.response_plan): the plan of the response rules the run declares; the trace
    expects what they say of the enables, one CHK-PACK-RESPONSE per trigger follows, and from the tick a rule shut
    the pack down the trip flags are taken from the log like those of a channel that is out of scope."""
    if not trip_reqs:
        return []
    try:
        ref = reference_trace(rules_from_requirements(trip_reqs), slog)
        starts = {ch: 0 for ch in set(out_of_scope) - {r["channel"] for r in trip_reqs}}
        for ch, k in (follow_from or {}).items():
            starts[ch] = min(int(k), starts.get(ch, int(k)))
        down = responses.get("shutdown_tick") if responses else None
        if down is not None:                        # a pack that is shut down does not watch its cells
            for ch in ref["tripped"]:
                starts[ch] = min(int(down), starts.get(ch, int(down)))
        ref = follow_logged_channels(ref, slog, starts)
        kw = {} if latency_ticks is None else {"latency_ticks": latency_ticks}
        if startup:
            kw["startup"] = startup
        if responses:
            kw["responses"] = responses
        return compare_trace(ref, slog, req_ids=[r["id"] for r in trip_reqs], **kw)
    except ValueError as e:
        return [CheckResult("CHK-TRACE-REFMODEL", ",".join(r["id"] for r in trip_reqs), INCONCLUSIVE,
                            reason_code="REQ_AMBIGUOUS", reason=str(e))]


def command_response_check(verifies, first: int, names, ticks: int, *, declared: bool = False) -> CheckResult:
    """CHK-COMMAND-RESPONSE: from tick ``first`` on a run gave its DUT commands from outside the pack (``names``, the
    commands that leave their default). The requirement set does not describe how the pack answers them, so the checks
    of the run judge the ticks before ``first`` only, and this check says that the other ``ticks - first`` ticks are
    recorded and not judged. Always INCONCLUSIVE with REQ_UNDEFINED, in both tiers. ``declared``: the run declares
    response rules (bms_core/oracle/responses.py); ``first`` and ``names`` are then the commands with a value that no
    rule names, and the text says so."""
    recorded = int(ticks) - int(first)
    if declared:
        reason = (f"from tick {int(first)} on the DUT is given a command from outside the pack with a value that neither the "
                  f"requirement set nor a declared response of the pack describes ({', '.join(names)}), so these {recorded} "
                  "ticks are recorded, not judged")
    else:
        reason = (f"from tick {int(first)} on the DUT is given commands from outside the pack ({', '.join(names)}); the "
                  f"requirement set does not describe the answer to them, so these {recorded} ticks are recorded, not judged")
    return CheckResult(
        "CHK-COMMAND-RESPONSE", ",".join(verifies), INCONCLUSIVE, reason_code="REQ_UNDEFINED",
        expected="a requirement that describes how the pack answers a command from outside",
        measured={"first_command_tick": int(first), "ticks_judged": int(first), "ticks_recorded_only": recorded,
                  "commands": list(names)},
        reason=reason)


def run_sequence(dll, cfg: DutConfig, stim, **kw) -> dict:
    """One tick sequence through the DUT: in its worker process when open_dut loaded it isolated, else in this process
    (bms_core.harness_a.run_sequence)."""
    if getattr(dll, "isolated", False):
        return dll.run_sequence(cfg, stim, **kw)
    return _run_sequence_here(dll, cfg, stim, **kw)


RESOLUTION_SIGNALS = ("max_group_voltage_v", "min_group_voltage_v", "pack_current_a", "temperature_c")
RESOLUTION_UNITS = {"max_group_voltage_v": "V", "min_group_voltage_v": "V", "pack_current_a": "A", "temperature_c": "degC"}


def resolution_problems(resolution, rs: RequirementSet) -> list[str]:
    """Why a declared measurement resolution cannot be used in a Tier A suite ([] when it can).

    The declaration (the optional ``measurement_resolution`` of a DUT descriptor, decided on 2026-11-21) names, for
    some of the four inputs of the contract, the step in which the firmware reads that value, for example 0.001 V for
    a monitor that reports cell voltages in mV. It must be a mapping of those input names to finite numbers above 0,
    and no step may be coarser than the Tier B tolerance of a requirement on that input (threshold_abs_tierB): a
    coarser declaration could hide a deviation the closed loop would judge."""
    if not isinstance(resolution, dict) or not resolution:
        return ["measurement_resolution must be a mapping of input names to steps, for example "
                "{\"max_group_voltage_v\": 0.001}"]
    out = []
    for name, value in resolution.items():
        if name not in RESOLUTION_SIGNALS:
            out.append(f"measurement_resolution names {name!r}, which is not an input of the contract "
                       f"({', '.join(RESOLUTION_SIGNALS)})")
            continue
        try:
            step = float(value)
        except (TypeError, ValueError):
            out.append(f"measurement_resolution of {name} is not a number: {value!r}")
            continue
        if not np.isfinite(step) or step <= 0.0:
            out.append(f"measurement_resolution of {name} must be a finite number above 0, not {value!r}")
            continue
        views = [oracle_view(r) for r in rs.requirements]
        bounds = [float(v["tolerance"]["threshold_abs_tierB"]) for v in views
                  if (v.get("condition") or {}).get("signal") == name
                  and (v.get("tolerance") or {}).get("threshold_abs_tierB") is not None]
        if bounds and step > min(bounds):
            out.append(f"measurement_resolution of {name} ({step:g} {RESOLUTION_UNITS[name]}) is coarser than the Tier B "
                       f"tolerance of the requirements on it ({min(bounds):g} {RESOLUTION_UNITS[name]})")
    return out


def resolution_text(resolution: dict) -> str:
    """The declared steps in words, for reasons and reports: '1 mV (voltages), 10 mA, 0.1 degC'."""
    parts = []
    volts = {resolution.get("max_group_voltage_v"), resolution.get("min_group_voltage_v")} - {None}
    if volts:
        parts.append(" / ".join(f"{1000 * float(v):g} mV" for v in sorted(volts)) + " (voltages)")
    if resolution.get("pack_current_a") is not None:
        parts.append(f"{1000 * float(resolution['pack_current_a']):g} mA (current)")
    if resolution.get("temperature_c") is not None:
        parts.append(f"{float(resolution['temperature_c']):g} degC (temperature)")
    return ", ".join(parts)


def _shifted_log(slog: SignalLog, resolution: dict, sign: float) -> SignalLog:
    """The log with every declared input moved by one step in direction ``sign``, valid ticks kept valid (voltages not
    below 0, temperatures inside the range of the contract) and invalid ticks left as they are."""
    signals = {}
    for name, x in slog.signals.items():
        x = np.asarray(x, dtype=np.float64)
        step = float(resolution.get(name, 0.0) or 0.0)
        y = x + sign * step
        valid = np.isfinite(x)
        if name in ("max_group_voltage_v", "min_group_voltage_v"):
            valid &= x >= 0.0
            y = np.maximum(y, 0.0)
        elif name == "temperature_c":
            valid &= (x >= -100.0) & (x <= 200.0)
            y = np.clip(y, -100.0, 200.0)
        signals[name] = np.where(valid, y, x)
    return SignalLog(t=slog.t, ts_s=slog.ts_s, signals=signals, tripped=slog.tripped, charge_enable=slog.charge_enable,
                     discharge_enable=slog.discharge_enable, status=slog.status, fault_mask=slog.fault_mask)


def _trace_within_resolution(trip_reqs: list[dict], slog: SignalLog, resolution: dict) -> tuple[int, int]:
    """(mismatching samples of the trace, those of them at ticks the resolution leaves open). A tick is left open for
    an output when the reference trace of the inputs moved one step down or one step up differs there from the exact
    one: for a trip flag that of its channel, for an enable and the channel bits of the mask the channels behind them.
    The status is never left open."""
    rules = rules_from_requirements(trip_reqs)
    exact = reference_trace(rules, slog)
    low = reference_trace(rules, _shifted_log(slog, resolution, -1.0))
    high = reference_trace(rules, _shifted_log(slog, resolution, +1.0))
    open_ch = {ch: (low["tripped"][ch] != exact["tripped"][ch]) | (high["tripped"][ch] != exact["tripped"][ch])
               for ch in exact["tripped"]}

    def union(names):
        acc = np.zeros(len(slog.t), dtype=bool)
        for ch in names:
            if ch in open_ch:
                acc |= open_ch[ch]
        return acc

    defined = ~exact["undefined"]
    total = left_open = 0
    for ch, flags in exact["tripped"].items():
        if ch in slog.tripped:
            bad = (flags != slog.tripped[ch]) & defined
            total += int(bad.sum())
            left_open += int((bad & open_ch[ch]).sum())
    for name, names in (("charge_enable", CHARGE_INHIBIT), ("discharge_enable", DISCHARGE_INHIBIT)):
        bad = (exact[name] != getattr(slog, name)) & defined
        total += int(bad.sum())
        left_open += int((bad & union(names)).sum())
    total += int(((exact["status"] != slog.status) & defined).sum())
    bits = int(exact.get("channel_bits", 0xF))
    bad = ((exact["fault_mask"] & bits) != (slog.fault_mask & bits)) & defined
    total += int(bad.sum())
    left_open += int((bad & union(list(exact["tripped"]))).sum())
    return total, left_open


def _below_resolution(check: CheckResult, resolution: dict) -> CheckResult:
    return replace(check, verdict=INCONCLUSIVE, reason_code="BELOW_RESOLUTION",
                   reason=(f"the exact check gives {check.reason_code}, but every deviation lies where the measurement "
                           f"resolution the DUT declares ({resolution_text(resolution)}) cannot tell the deciding value "
                           "apart from the threshold, so it is not judged"
                           + (f" ({check.reason})" if check.reason else "")))


# the checks of a trip requirement that a declared measurement resolution can excuse: those evaluate_trip_requirement
# writes, and the trace; never a fail-safe check, a reaction budget or anything else
RESOLUTION_EXCUSABLE = ("CHK-FALSE-TRIP", "CHK-TRIP-LATENCY", "CHK-RECOVERY-LATENCY", "CHK-FET-CHARGE_ENABLE-DURING",
                        "CHK-FET-DISCHARGE_ENABLE-DURING", "CHK-FAULTMASK")
# every check whose FAIL the rule can rewrite to INCONCLUSIVE with BELOW_RESOLUTION (contracts/check_registry.yaml)
RESOLUTION_CHECKS = RESOLUTION_EXCUSABLE + ("CHK-TRACE-REFMODEL",)


def excuse_below_resolution(checks: list[CheckResult], trip_reqs: list[dict], part: SignalLog, slog: SignalLog,
                            resolution: dict, *, startup=None, plan=None, out_of_scope=()) -> list[CheckResult]:
    """The asymmetric rule of the measurement resolution (decided on 2026-11-21): a FAIL that the declared resolution
    explains becomes INCONCLUSIVE with BELOW_RESOLUTION, and every other result stays as it is (a PASS shows that the
    firmware did what the requirement asks for these inputs).

    - The checks of one trip requirement: when any of them FAILs, the requirement is judged again with its Tier A
      tolerance band widened to the step of its input and an ambiguous recovery allowed (evaluate_trip_requirement).
      When that judgement has no FAIL, every FAIL of the requirement among RESOLUTION_EXCUSABLE is excused;
      otherwise all of them stand.
    - CHK-TRACE-REFMODEL: a FAIL is excused when every mismatching sample lies at a tick the resolution leaves open
      (_trace_within_resolution). Not for a run with a start condition, response rules or channels out of scope, whose
      trace is compared in another way.
    Fail-safe and every other check are never excused."""
    excused: set = set()
    for req in trip_reqs:
        rid = req["id"]
        if not any(c.req_id == rid and c.verdict == FAIL and c.check_id in RESOLUTION_EXCUSABLE for c in checks):
            continue
        step = float(resolution.get(req["condition"]["signal"], 0.0) or 0.0)
        if step <= 0.0:
            continue
        tol = dict(req.get("tolerance") or {})
        tol["threshold_abs_tierA"] = max(step, float(tol.get("threshold_abs_tierA", 0.0) or 0.0))
        band = evaluate_trip_requirement({**req, "tolerance": tol}, part, tier="A", startup=startup, responses=plan,
                                         ambiguous_recovery=True)
        if not any(c.verdict == FAIL for c in band):
            excused.add(rid)
    trace_open = None
    out = []
    for c in checks:
        if c.verdict != FAIL:
            out.append(c)
        elif c.check_id == "CHK-TRACE-REFMODEL":
            if trace_open is None:
                plain = startup is None and plan is None and not set(out_of_scope)
                trace_open = _trace_within_resolution(trip_reqs, slog, resolution) if plain and trip_reqs else (1, 0)
            total, left_open = trace_open
            out.append(_below_resolution(c, resolution) if total and left_open == total else c)
        elif c.req_id in excused and c.check_id in RESOLUTION_EXCUSABLE:
            out.append(_below_resolution(c, resolution))
        else:
            out.append(c)
    return out


def evaluate_scenario(dll: DutDll, cfg: DutConfig, spec: ScenarioSpec, req_by_id: dict, rs: RequirementSet,
                      *, ts_s: float, conditions=None, resolution: Optional[dict] = None) -> tuple[str, list[CheckResult], dict]:
    """Run one Tier A scenario and judge it. Returns (verdict, checks, raw log dict).

    ``conditions``: the conditions declared for the run (a dict with ns / np / temperature_c, or a RunConditions);
    a verified requirement whose applicability excludes them gets one CHK-APPLICABILITY NOT_APPLICABLE instead of
    its checks. A scenario can give a DUT with the command entry commands from outside the pack (the ``commands`` of
    its segments). The requirement set does not describe how the pack answers them, so the checks judge the ticks
    before the first command that leaves its default, and one CHK-COMMAND-RESPONSE INCONCLUSIVE (REQ_UNDEFINED) says
    that the ticks from there on are recorded and not judged. Conditions that declare a pack that starts with its
    FETs off (``initial_fets`` "off", ``startup_s``) change what the enables are compared with at the start of the
    run and add CHK-STARTUP-CONNECT (bms_core/oracle/reference_model.py); the run then begins with a lead-in of nominal
    input as long as the deadline (conditions ``lead_in_s``, bms_core.scenarios.with_lead_in), which is part of the
    log that is returned and judged. Conditions that declare response rules (``responses``,
    bms_core/oracle/responses.py) say how the pack answers a command or a pack condition: a command whose value a rule
    names does not end the judged part of the run, each trigger gets a CHK-PACK-RESPONSE, and from the answer of a rule
    that shuts the pack down the checks of the single requirements see the log before it only. A call into the DUT that does not complete is a
    DutCallError, never a FAIL: one that raised
    (ctypes OSError, e.g. an access violation inside the DUT) gives DUT_INTERFACE, a DUT that ended its worker process
    or did not return in time gives DUT_RUNTIME. Any other error is the harness's own and is raised as it is.
    ``resolution`` (the measurement_resolution of the DUT, checked by resolution_problems): FAILs it explains become
    INCONCLUSIVE with BELOW_RESOLUTION (excuse_below_resolution). None: as before."""
    cond = tier_a_conditions(conditions)
    # the lead-in of the run (conditions lead_in_s; none: the scenario as it is): nominal input in front of the scenario,
    # so that a pack that starts with its FETs off has connected before the scenario's first tick. The log holds it.
    run_spec = with_lead_in(spec, lead_in_ticks(cond, ts_s))
    stim = realise_tier_a(run_spec, req_by_id)
    if getattr(stim, "ndim", 0) != 2 or not len(stim):
        raise ValueError(f"{spec.id}: the scenario realises no Tier A ticks")
    commands = commands_from_segments(run_spec.segments)     # None: no segment sets a command (the DUT gets the defaults)
    try:
        log = run_sequence(dll, cfg, stim, ts_s=ts_s, **({} if commands is None else {"commands": commands}))
    except DutRuntimeError as e:          # the worker reported it, or the call did not complete there
        raise DutCallError(DutProblem(e.reason_code, " ".join(str(e.reason).split()),
                                      {**e.detail, "scenario": spec.id})) from e
    except OSError as e:                  # ctypes in this process: an exception inside the DUT
        msg = " ".join(str(e).split())
        raise DutCallError(DutProblem(DUT_INTERFACE, f"the call into the DUT raised {type(e).__name__}: {msg} (a crash inside the DUT "
                                                     "or an entry signature that does not match the v2 contract)",
                                      {"exception": type(e).__name__, "scenario": spec.id})) from e
    rules = responses_of(cond)                     # the response rules the run declares; none: as before
    given = given_commands(log) if rules else None
    # (tick, names) of the first command nothing describes: one that leaves its default, or with declared rules one
    # that takes a value no rule names; None when there is none
    command = uncovered_commands(given, COMMAND_DEFAULT_OF, rules) if rules else command_onset(log)
    slog = to_signal_log(log if command is None else log_before(log, command[0]))
    startup = startup_of(cond)                     # None unless the run declares a pack that starts with its FETs off
    plan = response_plan(slog, rules, given=given, defaults=COMMAND_DEFAULT_OF) if rules else None
    down = plan["shutdown_tick"] if plan else None
    part = slog if down is None else slog.head(down)     # what the checks of the single requirements see
    checks: list[CheckResult] = []
    trip_reqs = []
    out_of_scope: set = set()
    for rid in (spec.verifies if len(slog.t) else []):  # a command in the first tick leaves no tick to judge
        lr = rs.by_id(rid)
        r = req_by_id[rid]
        if not lr.usable:
            checks.append(CheckResult("CHK-REQ-USABLE", rid, INCONCLUSIVE, reason_code="REQ_INVALID",
                                      reason="; ".join(lr.problems), basis=lr.effective_status))
            continue
        app = assess_requirement(r, cond)
        if not app["applicable"]:                 # judged for nothing: one NOT_APPLICABLE, none of its checks
            checks.append(not_applicable_check(r, app))
            if r["kind"] == "trip":
                out_of_scope.add(r["channel"])
            continue
        if r["kind"] == "trip":
            trip_reqs.append(r)
            checks += evaluate_trip_requirement(r, part, tier="A", startup=startup, responses=plan)
            if "reaction_budget" in r:            # tier-2 rows only (schema 1.1): CHK-REACTION-BUDGET, Tier A form
                checks += evaluate_reaction_budget(r, actuator_view(rs), part, tier="A")
        elif r["kind"] == "fail_safe":
            checks += evaluate_fail_safe_requirement(r, part)
        else:
            checks.append(CheckResult("CHK-KIND", rid, INCONCLUSIVE, reason_code="KIND_NOT_EVALUATED",
                                      reason=f"kind '{r['kind']}' has no Tier A check yet", basis=lr.effective_status))
    checks += trace_checks(trip_reqs, slog, out_of_scope=out_of_scope, startup=startup, responses=plan)
    if resolution:
        checks = excuse_below_resolution(checks, trip_reqs, part, slog, resolution, startup=startup, plan=plan,
                                         out_of_scope=out_of_scope)
    if command is not None:
        checks.append(command_response_check(spec.verifies, command[0], command[1], len(log["t"]), declared=bool(rules)))
    checks = reconcile(checks, spec.expect)
    return aggregate(checks), checks, log


def run_suite(specs: Iterable[ScenarioSpec], rs: RequirementSet, cfg: DutConfig, dll_path: Path,
              *, out: Optional[Path] = None, entry: str = "caller",
              progress: Optional[Callable[[int, int, ScenarioResult], None]] = None, conditions=None,
              isolate: bool = True, allow_unverified: bool = False, time_limit_s: Optional[float] = None,
              setting_checks=None, settings: Optional[dict] = None, profile: Optional[dict] = None,
              provenance: Optional[dict] = None, tier: Optional[str] = None,
              measurement_resolution: Optional[dict] = None) -> SuiteResult:
    """Judge every scenario against one DUT DLL. A DUT that cannot be judged (open_dut) gives every scenario one
    CHK-DUT INCONCLUSIVE with a DUT_* reason code, and the suite result is still built and written; ``conditions``
    are the run conditions declared for the applicability guard (see evaluate_scenario). The DUT runs in a worker
    process (``isolate``): a scenario whose call ends the worker or does not return within the time limit is
    INCONCLUSIVE with DUT_RUNTIME and the next scenario runs in a new worker. ``allow_unverified`` and
    ``time_limit_s``: see open_dut.

    Safety layer (module docstring; each only when given): ``setting_checks`` (CHK-SETTING-ENVELOPE rows of the
    run's tier, bms_core/settings.py envelope_checks) are appended after the scenarios as SETTINGS pseudo results
    (setting_pseudo_results), also when the DUT cannot be judged; ``settings`` is the settings record of the run's
    tier (settings_record), ``profile`` {role, label} the calibration profile (default: calibration_profile),
    ``provenance`` {safety_concept {id, version, sha256}} and ``tier`` the harness tier ("A"). The scenario verdicts
    do not depend on any of them.

    ``measurement_resolution`` (the optional field of the DUT descriptor): the steps in which the firmware reads its
    inputs; a declaration resolution_problems refuses raises ValueError before anything runs. FAILs the steps explain
    become INCONCLUSIVE with BELOW_RESOLUTION (evaluate_scenario), the suite gets the RES probes of the verified trip
    requirements (bms_core.generator.resolution_probes: two steps from each threshold, so that a threshold of the
    firmware cannot be off unnoticed), and the suite result records the declaration."""
    if measurement_resolution is not None:
        problems = resolution_problems(measurement_resolution, rs)
        if problems:
            raise ValueError("; ".join(problems))
    if tier is not None and tier != "A":
        raise ValueError(f"run_suite judges Tier A: tier must be 'A' (the harness tier of the suite), not {tier!r}")
    if settings is not None and not isinstance(settings, dict):
        raise ValueError(f"settings must be a settings record (dict), not {type(settings).__name__}")
    specs = list(specs)
    pseudo = setting_pseudo_results(setting_checks, settings)        # refuses anything but CHK-SETTING-ENVELOPE rows
    req_by_id = {r.id: oracle_view(r) for r in rs.requirements}
    if measurement_resolution:          # the probes two steps from each threshold of the verified trip requirements
        from bms_core.generator import resolution_probes
        verified_trips = [req_by_id[rid] for rid in dict.fromkeys(rid for s in specs for rid in s.verifies)
                          if rid in req_by_id and req_by_id[rid].get("kind") == "trip"]
        have = {s.id for s in specs}
        specs += [p for p in resolution_probes(verified_trips, measurement_resolution) if p.id not in have]
    cond = tier_a_conditions(conditions)
    prof = calibration_profile(rs, settings=settings, profile=profile)
    prov = provenance_block(provenance, settings)
    dut = open_dut(dll_path, entry=entry, cfg=cfg, isolate=isolate, allow_unverified=allow_unverified, time_limit_s=time_limit_s)
    try:
        verified = list(dict.fromkeys(rid for s in specs for rid in s.verifies if rid in req_by_id))
        sr = SuiteResult(created_utc=datetime.now(timezone.utc).isoformat(), dut_dll=str(dll_path),
                         dut_dll_sha256=dut.sha256 or "", reqset_id=rs.id, reqset_sha256=rs.sha256, dut_entry=entry,
                         dut_check=dut.info(), dut_problem=dut.problem.to_dict() if dut.problem else None,
                         run_conditions=cond.to_dict(),
                         applicability=applicability_record(assess([req_by_id[rid] for rid in verified], cond), cond),
                         tier=tier, profile=prof, settings=settings, provenance=prov,
                         measurement_resolution=dict(measurement_resolution) if measurement_resolution else None)
        for i, spec in enumerate(specs):
            missing = [v for v in spec.verifies if v not in req_by_id]
            if missing:
                checks = [CheckResult("CHK-REQ-USABLE", ",".join(missing), INCONCLUSIVE, reason_code="REQ_UNKNOWN",
                                      reason=f"scenario verifies unknown requirement ids {missing}")]
                verdict, ticks = INCONCLUSIVE, 0
            elif dut.problem is not None:
                checks = [dut_problem_check(spec.verifies, dut.problem)]
                verdict, ticks = INCONCLUSIVE, 0
            else:
                try:
                    verdict, checks, log = evaluate_scenario(dut.dll, cfg, spec, req_by_id, rs, ts_s=rs.ts_s, conditions=cond,
                                                             resolution=measurement_resolution)
                    ticks = int(len(log["t"]))
                except DutCallError as e:
                    checks = [dut_problem_check(spec.verifies, e.problem)]
                    verdict, ticks = INCONCLUSIVE, 0
            res = ScenarioResult(
                scenario_id=spec.id, family=spec.generator.get("family", "?"), variant=spec.generator.get("variant", "?"),
                verifies=list(spec.verifies), expect=spec.expect, verdict=verdict, ticks=ticks,
                reason_codes=sorted({c.reason_code for c in checks if c.reason_code != "OK"}),
                checks=[c.to_dict() for c in checks], scenario_sha256=spec.sha256())
            sr.results.append(res)
            if progress:
                progress(i + 1, len(specs), res)
        sr.results += pseudo                      # after the scenarios: the abnormal settings of the run's tier (D-20(4))
        if sr.dut_check is not None:
            sr.dut_check["worker_restarts"] = int(getattr(dut.dll, "restarts", 0) or 0) if dut.dll is not None else 0
    finally:
        dut.close()
    if out:
        sr.save(out)
    return sr
